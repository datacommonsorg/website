-- Usage logs daily aggregation, v3.
-- Summarizes one America/Los_Angeles calendar day of Mixer v2/observation usage logs
-- and website cache-hit logs into `daily_logs`.
--
-- Design highlights:
--   * Bounded window: one exact America/Los_Angeles calendar day derived from @run_time,
--     with constant timestamp partition filters on both stdout and stderr and a 7-day
--     lookback on stdout so cache hits on older Mixer responses are attributed.
--   * Row bucketing: splits `stat_vars` into <= 10,000 entries per row so busy days
--     stay well below BigQuery's 100 MB row limit while keeping the exact `daily_logs`
--     schema. Top-level `num_queries` is recorded on bucket 0 only (0 on overflow rows).
--   * Provenance enrichment: joins `datcom-store.dc_kg_latest.Provenance` by
--     `provenance_id` (Spanner) with an `import_name` fallback (Bigtable), and projects
--     all 9 `facet_detail` fields in exact `daily_logs` column order.
--   * Schema compatibility: reads optional backend-specific fields (`place_types`, `import_name`,
--     and `provenance_id`) via TO_JSON so Spanner-only, Bigtable-only, and hybrid tables compile cleanly.
--   * Idempotent writes: DELETEs and INSERTs the target window (both guarded by
--     timestamp > 2025-11-22 05:00:10 UTC to preserve legacy v1 rows) without an explicit transaction.

DECLARE window_end_date DATE DEFAULT DATE(@run_time, "America/Los_Angeles");
DECLARE window_end TIMESTAMP DEFAULT TIMESTAMP(window_end_date, "America/Los_Angeles");
DECLARE window_start TIMESTAMP DEFAULT TIMESTAMP(DATE_SUB(window_end_date, INTERVAL 1 DAY), "America/Los_Angeles");
DECLARE lookback_start TIMESTAMP DEFAULT TIMESTAMP_SUB(window_start, INTERVAL 7 DAY);
DECLARE max_stat_vars_per_row INT64 DEFAULT 10000;

CREATE TEMP TABLE new_rows AS
  WITH
    -- Website cache hits that occurred inside the target day window.
    CacheCounts AS (
      SELECT
        mixer_response_id,
        COUNT(*) AS num_fetches
      FROM
        `{{DESTINATION_PROJECT_ID}}.{{CACHE_LOGS_DATASET}}.{{CACHE_LOGS_TABLE}}` AS T_Cache,
        UNNEST(T_Cache.jsonPayload.mixer_response_ids) AS mixer_response_id
      WHERE
        T_Cache.timestamp >= window_start
        AND T_Cache.timestamp < window_end
        AND NULLIF(mixer_response_id, '') IS NOT NULL
      GROUP BY
        mixer_response_id
    ),

    -- Mixer usage logs plus the number of website cache hits they served during the window.
    -- Reads a 7-day lookback so cache hits today on earlier Mixer responses are counted,
    -- and deduplicates at-least-once Cloud Logging deliveries by response_id.
    SourceWithCounts AS (
      SELECT
        T1.jsonPayload,
        T1.timestamp,
        (CASE
          WHEN T1.timestamp >= window_start THEN 1
          ELSE 0
        END) + COALESCE(T2.num_fetches, 0) AS num_fetches_to_replicate
      FROM
        `{{DESTINATION_PROJECT_ID}}.{{DESTINATION_DATASET}}.{{DESTINATION_TABLE}}` AS T1
      LEFT JOIN
        CacheCounts AS T2
        ON NULLIF(T1.jsonPayload.usage_log.response_id, '') = T2.mixer_response_id
      WHERE
        T1.timestamp >= lookback_start
        AND T1.timestamp < window_end
        AND (T1.timestamp >= window_start OR T2.mixer_response_id IS NOT NULL)
      QUALIFY
        T1.jsonPayload.usage_log.response_id IS NULL
        OR T1.jsonPayload.usage_log.response_id = ''
        OR ROW_NUMBER() OVER (
          PARTITION BY T1.jsonPayload.usage_log.response_id
          ORDER BY T1.timestamp DESC
        ) = 1
    ),

    -- Normalizes feature once up front so empty/NULL surface and explicit 'public-api'
    -- always aggregate together rather than fragmenting across rows.
    -- Reads optional `place_types` via TO_JSON (excluding `stat_vars`) so fresh Spanner-only
    -- stdout tables without an inferred `place_types` column still compile cleanly.
    SourceWithID_Temp AS (
      SELECT
        T_Base.num_fetches_to_replicate AS cache_count,
        STRUCT(
          COALESCE(T_Base.jsonPayload.usage_log.feature.is_remote, FALSE) AS is_remote,
          COALESCE(NULLIF(T_Base.jsonPayload.usage_log.feature.surface, ''), 'public-api') AS surface
        ) AS feature,
        T_Base.jsonPayload.usage_log.query_type AS query_type,
        T_Base.jsonPayload.usage_log.stat_vars AS stat_vars,
        JSON_VALUE_ARRAY(
          TO_JSON((SELECT AS STRUCT T_Base.jsonPayload.usage_log.* EXCEPT (stat_vars))),
          '$.place_types'
        ) AS place_types,
        T_Base.timestamp
      FROM
        SourceWithCounts AS T_Base
    ),

    -- Unnests stat vars and facets, reading optional `import_name` (Bigtable) and
    -- `provenance_id` (Spanner) from a single TO_JSON(facet.facet) call so Spanner-only,
    -- Bigtable-only, and hybrid raw tables all compile cleanly.
    UnnestedFacets AS (
      SELECT
        cache_count,
        feature,
        query_type,
        place_types,
        statVarDCID,
        timestamp,
        facet,
        NULLIF(JSON_VALUE(facet_json, '$.import_name'), '') AS facet_import_name,
        NULLIF(JSON_VALUE(facet_json, '$.provenance_id'), '') AS facet_provenance_id
      FROM (
        SELECT
          T1.cache_count,
          T1.feature,
          T1.query_type,
          T1.place_types,
          statVar.stat_var_dcid AS statVarDCID,
          T1.timestamp,
          facet,
          TO_JSON(facet.facet) AS facet_json
        FROM
          SourceWithID_Temp AS T1,
          UNNEST(T1.stat_vars) AS statVar
        -- Keep LEFT JOIN so zero-facet (no_results) stat vars retain their all-NULL facet_detail
        -- element inside `stat_vars[].facets`, preserving compatibility with historical rows and Looker.
        LEFT JOIN UNNEST(statVar.facets) AS facet
      )
    ),

    -- Resolves source organization names from KG metadata using two equijoins
    -- (`provenance_id` for Spanner logs, `import_name` fallback for Bigtable logs).
    -- External users: see https://docs.datacommons.org/bigquery/ for public KG table access.
    UnnestedFacetsWithProvenance AS (
      SELECT
        U.cache_count,
        U.feature,
        U.query_type,
        U.place_types,
        U.statVarDCID,
        U.timestamp,
        STRUCT(
          STRUCT(
            U.facet.facet.provenance_url AS provenance_url,
            U.facet.facet.measurement_method AS measurement_method,
            COALESCE(
              U.facet_import_name,
              prov_by_id.name,
              prov_by_name.name,
              REGEXP_REPLACE(U.facet_provenance_id, '^dc/base/', '')
            ) AS import_name,
            U.facet.facet.unit AS unit,
            U.facet.facet.observation_period AS observation_period,
            U.facet.facet.scaling_factor AS scaling_factor,
            U.facet.facet.is_dc_aggregate AS is_dc_aggregate,
            src.name AS provenance_name,
            COALESCE(
              U.facet_provenance_id,
              prov_by_id.id,
              prov_by_name.id
            ) AS provenance_id
          ) AS facet_detail,
          COALESCE(
            SAFE.PARSE_DATE('%Y', U.facet.earliest),
            DATE(window_start, "America/Los_Angeles")
          ) AS earliest,
          COALESCE(
            SAFE.PARSE_DATE('%Y', U.facet.latest),
            DATE(window_start, "America/Los_Angeles")
          ) AS latest,
          CAST(COALESCE(U.facet.num_series, 0) AS FLOAT64) AS num_series
        ) AS facet
      FROM
        UnnestedFacets AS U
      -- Two equijoins avoid an OR join condition against the Provenance table.
      LEFT JOIN `datcom-store.dc_kg_latest.Provenance` AS prov_by_id
        ON prov_by_id.id = U.facet_provenance_id
      LEFT JOIN `datcom-store.dc_kg_latest.Provenance` AS prov_by_name
        ON prov_by_name.name = U.facet_import_name
      LEFT JOIN `datcom-store.dc_kg_latest.Source` AS src
        ON src.id = COALESCE(prov_by_id.source, prov_by_name.source)
    ),

    -- Unnests each query's own place_types directly without self-joining on response_id,
    -- avoiding NULL-ID drops, empty-ID cartesian products, and an extra multi-million-row join.
    UnnestedLogsWithProvenance AS (
      SELECT
        F.cache_count,
        F.feature,
        COALESCE(place_type_raw, 'unknown') AS place_type,
        F.query_type,
        F.statVarDCID,
        F.timestamp,
        F.facet
      FROM
        UnnestedFacetsWithProvenance AS F
      LEFT JOIN UNNEST(F.place_types) AS place_type_raw
    ),

    -- Query and series counts for each facet by place type (weighted by cache hits).
    FacetCountsByPlaceType AS (
      SELECT
        feature,
        statVarDCID,
        facet.facet_detail,
        place_type,
        SUM(cache_count) AS num_queries,
        SUM(facet.num_series * cache_count) AS num_series,
        MIN(facet.earliest) AS earliest,
        MAX(facet.latest) AS latest
      FROM
        UnnestedLogsWithProvenance
      GROUP BY
        feature,
        statVarDCID,
        facet.facet_detail,
        place_type
    ),

    -- Query and series counts for each facet by query type (weighted by cache hits).
    FacetCountsByQueryType AS (
      SELECT
        feature,
        statVarDCID,
        facet_detail,
        ARRAY_AGG(STRUCT(query_type, num_queries) ORDER BY query_type) AS num_queries_by_query_type,
        ARRAY_AGG(STRUCT(query_type, num_series) ORDER BY query_type) AS num_series_by_query_type,
        SUM(num_series) AS total_num_series,
        SUM(num_queries) AS total_num_queries
      FROM (
        SELECT
          feature,
          statVarDCID,
          facet.facet_detail,
          query_type,
          SUM(facet.num_series * cache_count) AS num_series,
          SUM(cache_count) AS num_queries
        FROM
          UnnestedFacetsWithProvenance
        GROUP BY
          feature,
          statVarDCID,
          facet.facet_detail,
          query_type
      )
      GROUP BY
        feature,
        statVarDCID,
        facet_detail
    ),

    -- Total query counts per stat var broken down by query type.
    StatVarQueriesPerQueryType AS (
      SELECT
        feature,
        stat_var_dcid,
        ARRAY_AGG(STRUCT(query_type, num_queries) ORDER BY query_type) AS num_queries_by_query_type
      FROM (
        SELECT
          T1.feature,
          statVar.stat_var_dcid,
          T1.query_type,
          SUM(T1.cache_count) AS num_queries
        FROM
          SourceWithID_Temp AS T1,
          UNNEST(T1.stat_vars) AS statVar
        GROUP BY
          T1.feature,
          statVar.stat_var_dcid,
          T1.query_type
      )
      GROUP BY
        feature,
        stat_var_dcid
    ),

    -- Queries that returned 0 facets for a requested stat var, by query type.
    NoResultsByQueryType_Raw AS (
      SELECT
        T1.feature,
        statVar.stat_var_dcid,
        T1.query_type,
        SUM(T1.cache_count) AS num_queries
      FROM
        SourceWithID_Temp AS T1,
        UNNEST(T1.stat_vars) AS statVar
      WHERE
        COALESCE(ARRAY_LENGTH(statVar.facets), 0) = 0
      GROUP BY
        T1.feature,
        statVar.stat_var_dcid,
        T1.query_type
    ),

    NoResultsByQueryType AS (
      SELECT
        feature,
        stat_var_dcid,
        ARRAY_AGG(STRUCT(query_type, num_queries) ORDER BY query_type) AS no_results_by_query_type
      FROM
        NoResultsByQueryType_Raw
      GROUP BY
        feature,
        stat_var_dcid
    ),

    NoResultsByPlaceType AS (
      SELECT
        feature,
        stat_var_dcid,
        ARRAY_AGG(STRUCT(place_type, num_queries_per_type) ORDER BY place_type) AS no_results_by_place_type
      FROM (
        SELECT
          T1.feature,
          statVar.stat_var_dcid,
          COALESCE(place_type_raw, 'unknown') AS place_type,
          SUM(T1.cache_count) AS num_queries_per_type
        FROM
          SourceWithID_Temp AS T1,
          UNNEST(T1.stat_vars) AS statVar
        LEFT JOIN UNNEST(T1.place_types) AS place_type_raw
        WHERE
          COALESCE(ARRAY_LENGTH(statVar.facets), 0) = 0
        GROUP BY
          T1.feature,
          statVar.stat_var_dcid,
          place_type
      )
      GROUP BY
        feature,
        stat_var_dcid
    ),

    NoResultsTotal AS (
      SELECT
        feature,
        stat_var_dcid,
        SUM(num_queries) AS total_num_no_results_queries
      FROM
        NoResultsByQueryType_Raw
      GROUP BY
        feature,
        stat_var_dcid
    ),

    -- Combines place-type and query-type breakdowns for each (feature, stat var, facet).
    AggregatedFacetInfo AS (
      SELECT
        T1.feature,
        T1.statVarDCID,
        STRUCT(
          T1.facet_detail,
          ANY_VALUE(T2.total_num_queries) AS num_queries,
          ANY_VALUE(T2.total_num_series) AS num_series,
          ANY_VALUE(T2.num_queries_by_query_type) AS num_queries_by_query_type,
          ANY_VALUE(T2.num_series_by_query_type) AS num_series_by_query_type,
          ARRAY_AGG(STRUCT(T1.place_type, T1.num_queries) ORDER BY T1.place_type) AS num_queries_by_place_type,
          ARRAY_AGG(STRUCT(T1.place_type, T1.num_series) ORDER BY T1.place_type) AS num_series_by_place_type,
          DATE_TRUNC(MIN(T1.earliest), YEAR) AS earliest,
          DATE_TRUNC(MAX(T1.latest), YEAR) AS latest
        ) AS facet
      FROM
        FacetCountsByPlaceType AS T1
      JOIN
        FacetCountsByQueryType AS T2
        ON T1.feature.is_remote = T2.feature.is_remote
        AND T1.feature.surface = T2.feature.surface
        AND T1.statVarDCID = T2.statVarDCID
        AND TO_JSON_STRING(T1.facet_detail) = TO_JSON_STRING(T2.facet_detail)
      GROUP BY
        T1.feature,
        T1.statVarDCID,
        T1.facet_detail
    ),

    AggregatedFacets AS (
      SELECT
        feature,
        statVarDCID,
        ARRAY_AGG(facet) AS facets
      FROM
        AggregatedFacetInfo
      GROUP BY
        feature,
        statVarDCID
    ),

    -- Assigns deterministic buckets of <= max_stat_vars_per_row StatVars per feature
    -- so no single output row approaches BigQuery's 100 MB row size limit.
    StatVarSummaries AS (
      SELECT
        T1.feature,
        T1.stat_var_dcid,
        DIV(
          ROW_NUMBER() OVER (
            PARTITION BY T1.feature.is_remote, T1.feature.surface
            ORDER BY T1.stat_var_dcid
          ) - 1,
          max_stat_vars_per_row
        ) AS bucket_id,
        STRUCT(
          T1.stat_var_dcid AS statVarDCID,
          T1.num_queries_by_query_type,
          COALESCE(T_Total.total_num_no_results_queries, 0) AS total_num_no_results_queries,
          T_QT.no_results_by_query_type,
          T_PT.no_results_by_place_type,
          T2.facets
        ) AS stat_var_entry
      FROM
        StatVarQueriesPerQueryType AS T1
      LEFT JOIN AggregatedFacets AS T2
        ON T1.feature.is_remote = T2.feature.is_remote
        AND T1.feature.surface = T2.feature.surface
        AND T1.stat_var_dcid = T2.statVarDCID
      LEFT JOIN NoResultsTotal AS T_Total
        ON T1.feature.is_remote = T_Total.feature.is_remote
        AND T1.feature.surface = T_Total.feature.surface
        AND T1.stat_var_dcid = T_Total.stat_var_dcid
      LEFT JOIN NoResultsByQueryType AS T_QT
        ON T1.feature.is_remote = T_QT.feature.is_remote
        AND T1.feature.surface = T_QT.feature.surface
        AND T1.stat_var_dcid = T_QT.stat_var_dcid
      LEFT JOIN NoResultsByPlaceType AS T_PT
        ON T1.feature.is_remote = T_PT.feature.is_remote
        AND T1.feature.surface = T_PT.feature.surface
        AND T1.stat_var_dcid = T_PT.stat_var_dcid
    ),

    FinalAgg AS (
      SELECT
        feature,
        bucket_id,
        ARRAY_AGG(stat_var_entry ORDER BY stat_var_dcid) AS stat_vars
      FROM
        StatVarSummaries
      GROUP BY
        feature,
        bucket_id
    ),

    -- Overall query count per feature for the target day.
    OverallQueryCount AS (
      SELECT
        SUM(cache_count) AS num_queries,
        feature
      FROM
        SourceWithID_Temp
      GROUP BY
        feature
    )

  SELECT
    window_start AS timestamp,
    CAST(
      CASE
        WHEN EXTRACT(DAYOFWEEK FROM DATE(window_start, "America/Los_Angeles")) IN (1, 7) THEN 1
        ELSE 0
      END
      AS NUMERIC
    ) AS is_weekend,
    T2.feature,
    IF(COALESCE(T1.bucket_id, 0) = 0, T2.num_queries, 0) AS num_queries,
    T1.stat_vars
  FROM
    OverallQueryCount AS T2
  LEFT JOIN
    FinalAgg AS T1
    ON T1.feature.is_remote = T2.feature.is_remote
    AND T1.feature.surface = T2.feature.surface
;

-- No explicit transaction: lets concurrent backfill runs queue their DELETEs instead of aborting.
-- Raw tables enforce 62-day retention; guarding both DELETE and INSERT with the legacy v1 fence
-- keeps historical re-runs strictly idempotent without touching legacy v1 rows (last v1 window
-- ended 2025-11-22 ~05:00:10 UTC, inside the 2025-11-21 America/Los_Angeles window).
DELETE FROM `{{DESTINATION_PROJECT_ID}}.{{DESTINATION_DATASET}}.{{AGGREGATION_TABLE}}`
WHERE
  timestamp >= window_start
  AND timestamp < window_end
  AND timestamp > TIMESTAMP '2025-11-22 05:00:10 UTC';

INSERT INTO `{{DESTINATION_PROJECT_ID}}.{{DESTINATION_DATASET}}.{{AGGREGATION_TABLE}}`
  (timestamp, is_weekend, feature, num_queries, stat_vars)
SELECT
  timestamp,
  is_weekend,
  feature,
  num_queries,
  stat_vars
FROM
  new_rows
WHERE
  timestamp > TIMESTAMP '2025-11-22 05:00:10 UTC';

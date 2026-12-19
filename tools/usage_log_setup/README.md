# Usage Logger Setup

Usage logs track calls made to Mixer's `v2/observation` endpoint and cached responses served by the website so we can measure which datasets and statistical variables are used across surfaces.

GCP Cloud Logging ingests structured logs written to `stdout` (Mixer) and `stderr` (website cache) and routes them into partitioned BigQuery tables. A daily BigQuery scheduled query summarizes one `America/New_York` calendar day of logs into `daily_logs`, which backs the provenance usage dashboard.

Before running the scripts, install and configure the [BigQuery CLI (`bq`)](https://cloud.google.com/bigquery/docs/quickstarts/load-data-bq), the [`gcloud` CLI](https://cloud.google.com/sdk/docs/install), and `jq`.

## Production Architecture and Defaults

The defaults in `.env` reflect the production setup in `datcom-store`:

* **Raw Mixer logs:** Log sinks in `datcom-website-prod` and `datcom-mixer` filter on `jsonPayload.usage_log:*` and route to `datcom-store.usage_logs.stdout`.
* **Raw website cache logs:** A log sink in `datcom-website-prod` filters on `jsonPayload.mixer_response_ids:*` and routes to `datcom-store.website_cache_usage_logs.stderr`.
* **Retention and partition filters:** Both raw tables keep 62 days of partitioned data and enforce `require_partition_filter = true`. `daily_logs` is kept indefinitely.
* **Scheduled aggregation (`aggregate-usage-logs`):** Runs daily at `05:00 UTC` as the dedicated keyless service account `usage-logs-aggregator@datcom-store.iam.gserviceaccount.com` (never a personal user credential or the App Engine default service account).
* **Window and idempotency:** Each run processes one exact `America/New_York` calendar day derived from `@run_time` (with a 7-day lookback on `stdout` to attribute website cache hits) and deletes then re-inserts that day's rows without an explicit transaction.
* **Row bucketing (100 MB row limit):** Busy days can touch more than 100,000 distinct StatVars for a single feature, exceeding BigQuery's 100 MB per-row limit if packed into one row. `aggregation_query.sql` buckets `stat_vars` at 10,000 entries per row, shares the same `window_start` timestamp across all buckets for that day, and writes top-level `num_queries` on bucket 0 only (`0` on overflow buckets) so the `daily_logs` schema and downstream `SUM` semantics stay unchanged.
* **Provenance resolution:** Joins `datcom-store.dc_kg_latest.Provenance` by `provenance_id` (populated by Spanner) with an `import_name` fallback (populated by legacy Bigtable logs), then joins `datcom-store.dc_kg_latest.Source` to populate `facet_detail.provenance_name`.

## Setup Steps (New Environment)

1. **Emit structured usage logs from Mixer:** Ensure Mixer runs with `--write_usage_logs=true` so [`usagelogger.go`](https://github.com/datacommonsorg/mixer/blob/master/internal/log/usagelogger.go) emits `jsonPayload.usage_log` entries to `stdout`.
2. **Configure `.env`:** Edit `tools/usage_log_setup/.env` for your target GCP projects, datasets, tables, and service account. For non-production or custom Data Commons environments, override `DESTINATION_PROJECT_ID`, `LOG_SOURCE_PROJECT_IDS`, and `SERVICE_ACCOUNT_NAME` before running the scripts.
3. **Create Cloud Logging sinks:** Run `./tools/usage_log_setup/create_log_sink.sh`. This creates the BigQuery destination dataset if needed, configures partitioned BigQuery log sinks for each project in `LOG_SOURCE_PROJECT_IDS`, and grants each sink's writer identity `roles/bigquery.dataEditor` on the dataset.
4. **Wait for raw logs and configure retention:** Wait a few minutes until `stdout` appears with rows, then enforce partition expiration and partition filtering on raw tables:

```bash
source ./tools/usage_log_setup/.env
bq update \
  --time_partitioning_expiration $((RAW_RETENTION_DAYS * 86400)) \
  --require_partition_filter \
  "${DESTINATION_PROJECT_ID}:${DESTINATION_DATASET}.${DESTINATION_TABLE}"
```

5. **Create the scheduled query:** Run `./tools/usage_log_setup/schedule_aggregator_query.sh`. If `AGGREGATION_TABLE` does not exist yet, the script creates it with the `daily_logs` schema before creating the BigQuery scheduled query transfer config (no DTS destination table is configured because the SQL script handles `DELETE` + `INSERT` directly).

## Updating an Existing Scheduled Query and Backfilling

To render the exact SQL with `.env` values substituted (for inspecting, dry-running, or updating an existing transfer config in place):

```bash
./tools/usage_log_setup/schedule_aggregator_query.sh --print-query
```

To update an active scheduled query's SQL in place without altering its service account credentials:

```bash
PARAMS_JSON=$(jq -n --arg q "$(./tools/usage_log_setup/schedule_aggregator_query.sh --print-query)" '{"query": $q}')
bq update --transfer_config \
  --params="${PARAMS_JSON}" \
  projects/429015563165/locations/us/transferConfigs/691c6632-0000-2773-8712-14223bafc422
```

If the scheduled query is currently paused, add `--no_auto_scheduling` so the update keeps it paused instead of re-enabling automatic scheduling.

To manually re-run a single `America/New_York` day (passing `05:00:00Z` on the following UTC date processes the previous `America/New_York` day):

```bash
bq mk --transfer_run \
  --run_time=2026-12-02T05:00:00Z \
  projects/429015563165/locations/us/transferConfigs/691c6632-0000-2773-8712-14223bafc422
```

Submit at most 3 manual backfill runs at a time. Never bulk-backfill dozens of days in parallel, because concurrent runs share the `datcom-store` BigQuery reservation.

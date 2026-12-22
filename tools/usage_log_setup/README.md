# Usage Logger Setup

Usage logs track calls made to Mixer's `v2/observation` endpoint and cached responses served by the website so we can measure which datasets and statistical variables are used across surfaces.

GCP Cloud Logging ingests structured logs written to `stdout` (Mixer) and `stderr` (website cache) and routes them into partitioned BigQuery tables. A daily BigQuery scheduled query summarizes one `America/Los_Angeles` calendar day of logs into `daily_logs`, which backs the provenance usage dashboard.

Before running the scripts, install and configure the [BigQuery CLI (`bq`)](https://cloud.google.com/bigquery/docs/quickstarts/load-data-bq), the [`gcloud` CLI](https://cloud.google.com/sdk/docs/install), and `jq`.

## Environment Configs and Architecture

By default, both scripts load `.env`, which points at autopush (`datcom-mixer-autopush`, fed by `datcom-website-autopush`) so copy-pasted commands never touch production by accident. Pass `--env tools/usage_log_setup/.env.prod` to target production (`datcom-store`) explicitly, or pass a custom `--env <path>` for a dev or custom Data Commons environment.

* **Raw Mixer logs:** Log sinks filter on `jsonPayload.usage_log:*` and route to `<DESTINATION_PROJECT_ID>.usage_logs.stdout` (`datcom-website-autopush` / `datcom-mixer-autopush` -> `datcom-mixer-autopush` in `.env`; `datcom-website-prod` / `datcom-mixer` -> `datcom-store` in `.env.prod`).
* **Raw website cache logs:** A log sink filters on `jsonPayload.mixer_response_ids:*` and routes to `<DESTINATION_PROJECT_ID>.website_cache_usage_logs.stderr`.
* **Retention and partition filters:** Production raw tables keep 62 days of partitioned data (30 days in autopush) and enforce `require_partition_filter = true`. `daily_logs` is kept indefinitely.
* **Scheduled aggregation:** Runs daily at `08:00 UTC` (midnight PST / 1:00 AM PDT). In production (`.env.prod`), `aggregate-usage-logs` runs as the dedicated keyless service account `usage-logs-aggregator@datcom-store.iam.gserviceaccount.com` (never a personal user credential or the App Engine default service account).
* **Window and idempotency:** Each run processes one exact `America/Los_Angeles` calendar day derived from `@run_time` (with a 7-day lookback on `stdout` to attribute website cache hits) and deletes then re-inserts that day's rows without an explicit transaction.
* **Row bucketing (100 MB row limit):** Busy days can touch more than 100,000 distinct StatVars for a single feature, exceeding BigQuery's 100 MB per-row limit if packed into one row. `aggregation_query.sql` buckets `stat_vars` at 10,000 entries per row, shares the same `window_start` timestamp across all buckets for that day, and writes top-level `num_queries` on bucket 0 only (`0` on overflow buckets) so the `daily_logs` schema and downstream `SUM` semantics stay unchanged.
* **Provenance resolution:** Joins `datcom-store.dc_kg_latest.Provenance` by `provenance_id` (populated by Spanner) with an `import_name` fallback (populated by legacy Bigtable logs), then joins `datcom-store.dc_kg_latest.Source` to populate `facet_detail.provenance_name`. Optional Spanner-omitted fields (`place_types`, `import_name`) are read via `TO_JSON` so fresh Spanner-only tables compile cleanly.

## Setup Steps (New Environment)

1. **Emit structured usage logs from Mixer:** Ensure Mixer runs with `--write_usage_logs=true` so [`usagelogger.go`](https://github.com/datacommonsorg/mixer/blob/master/internal/log/usagelogger.go) emits `jsonPayload.usage_log` entries to `stdout`.
2. **Select or customize an env file:** `.env` targets autopush safely by default. For production, pass `--env tools/usage_log_setup/.env.prod`. For custom Data Commons deployments, copy `.env` to a new file and set your own `DESTINATION_PROJECT_ID`, `LOG_SOURCE_PROJECT_IDS`, and `SERVICE_ACCOUNT_NAME`.
3. **Create Cloud Logging sinks:** Run `./tools/usage_log_setup/create_log_sink.sh` (add `--env <path>` to target another environment). This creates the BigQuery destination dataset if needed, configures partitioned BigQuery log sinks for each project in `LOG_SOURCE_PROJECT_IDS`, and grants each sink's writer identity `roles/bigquery.dataEditor` on the dataset via BigQuery DCL.
4. **Wait for raw logs and configure retention:** Wait a few minutes until `stdout` appears with rows, then enforce partition expiration and partition filtering on raw tables:

```bash
source ./tools/usage_log_setup/.env  # or .env.prod for production
bq update \
  --time_partitioning_expiration $((RAW_RETENTION_DAYS * 86400)) \
  --require_partition_filter \
  "${DESTINATION_PROJECT_ID}:${DESTINATION_DATASET}.${DESTINATION_TABLE}"
```

5. **Create the scheduled query:** Run `./tools/usage_log_setup/schedule_aggregator_query.sh` (add `--env <path>` as needed). If `AGGREGATION_TABLE` does not exist yet, the script creates it explicitly with the `daily_logs` schema before creating the BigQuery scheduled query transfer config (BigQuery DTS cannot auto-create the destination table for multi-statement `DELETE` + `INSERT` scripts).

## Updating an Existing Scheduled Query and Backfilling

To render the exact SQL with env values substituted (defaults to `.env` for autopush; pass `--env tools/usage_log_setup/.env.prod` for production):

```bash
./tools/usage_log_setup/schedule_aggregator_query.sh --print-query
./tools/usage_log_setup/schedule_aggregator_query.sh --env tools/usage_log_setup/.env.prod --print-query
```

To update an active scheduled query's SQL in place without altering its service account credentials (replace `<PROJECT_NUMBER>` and `<TRANSFER_CONFIG_ID>` with your target transfer config):

```bash
PARAMS_JSON=$(jq -n --arg q "$(./tools/usage_log_setup/schedule_aggregator_query.sh --env <ENV_FILE> --print-query)" '{"query": $q}')
bq update --transfer_config \
  --params="${PARAMS_JSON}" \
  projects/<PROJECT_NUMBER>/locations/us/transferConfigs/<TRANSFER_CONFIG_ID>
```

If the scheduled query is currently paused, add `--no_auto_scheduling` so the update keeps it paused instead of re-enabling automatic scheduling.

To manually re-run a single `America/Los_Angeles` day (passing `08:00:00Z` on the following UTC date processes the previous `America/Los_Angeles` day):

```bash
bq mk --transfer_run \
  --run_time=2026-12-02T08:00:00Z \
  projects/<PROJECT_NUMBER>/locations/us/transferConfigs/<TRANSFER_CONFIG_ID>
```

Submit at most 3 manual backfill runs at a time. Never bulk-backfill dozens of days in parallel, because concurrent runs share the BigQuery reservation.

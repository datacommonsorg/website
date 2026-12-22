#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${SCRIPT_DIR}/.env"
PRINT_QUERY=false

usage() {
  echo "Usage: $0 [--env <path>] [--print-query]" >&2
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --env)
      if [[ $# -lt 2 || -z "$2" ]]; then
        echo "Error: --env requires a file path." >&2
        usage
        exit 1
      fi
      ENV_FILE="$2"
      shift 2
      ;;
    --env=*)
      ENV_FILE="${1#--env=}"
      if [[ -z "${ENV_FILE}" ]]; then
        echo "Error: --env requires a file path." >&2
        usage
        exit 1
      fi
      shift
      ;;
    --print-query)
      PRINT_QUERY=true
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Error: unknown argument: $1" >&2
      usage
      exit 1
      ;;
  esac
done

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "Error: env file not found: ${ENV_FILE}" >&2
  exit 1
fi

if [[ "${ENV_FILE}" != */* ]]; then
  ENV_FILE="./${ENV_FILE}"
fi

# Load configuration from the selected env file (defaults to .env alongside this script).
source "${ENV_FILE}"

SQL_FILE="${SCRIPT_DIR}/aggregation_query.sql"

render_query() {
  sed \
    -e "s|{{DESTINATION_PROJECT_ID}}|${DESTINATION_PROJECT_ID}|g" \
    -e "s|{{DESTINATION_DATASET}}|${DESTINATION_DATASET}|g" \
    -e "s|{{DESTINATION_TABLE}}|${DESTINATION_TABLE}|g" \
    -e "s|{{AGGREGATION_TABLE}}|${AGGREGATION_TABLE}|g" \
    -e "s|{{CACHE_LOGS_TABLE}}|${CACHE_LOGS_TABLE}|g" \
    -e "s|{{CACHE_LOGS_DATASET}}|${CACHE_LOGS_DATASET}|g" \
    "${SQL_FILE}"
}

# Support `--print-query` so operators can inspect or pass the rendered SQL directly
# to `bq update --transfer_config` without creating a duplicate scheduled query.
if [[ "${PRINT_QUERY}" == true ]]; then
  render_query
  exit 0
fi

TABLE_ID="${DESTINATION_PROJECT_ID}:${DESTINATION_DATASET}.${DESTINATION_TABLE}"
AGGREGATION_TABLE_ID="${DESTINATION_PROJECT_ID}:${DESTINATION_DATASET}.${AGGREGATION_TABLE}"

echo "Checking status of source table: ${TABLE_ID}"

if ! bq show --format=prettyjson "${TABLE_ID}" > /dev/null 2>&1; then
  echo "Error: Source table ${TABLE_ID} does not exist. Ensure the log sink is configured and has ingested logs."
  exit 1
fi

NUM_ROWS=$(bq show --format=prettyjson "${TABLE_ID}" | jq -r '.numRows // "0"')
if [[ -z "${NUM_ROWS}" ]] || [[ "${NUM_ROWS}" -le 0 ]]; then
  echo "Error: Source table ${TABLE_ID} is empty. Wait for logs to be ingested before running this script."
  exit 1
fi

echo "Source table ${TABLE_ID} exists and contains ${NUM_ROWS} rows. Proceeding..."

# BigQuery DTS cannot auto-create the destination table for multi-statement DELETE + INSERT
# scripts, so create it explicitly with the full `daily_logs` schema on first setup.
if ! bq show --format=prettyjson "${AGGREGATION_TABLE_ID}" > /dev/null 2>&1; then
  echo "Creating aggregation table ${AGGREGATION_TABLE_ID}..."
  bq query \
    --project_id="${DESTINATION_PROJECT_ID}" \
    --location="${LOCATION}" \
    --nouse_legacy_sql <<EOF
CREATE TABLE IF NOT EXISTS \`${DESTINATION_PROJECT_ID}.${DESTINATION_DATASET}.${AGGREGATION_TABLE}\` (
  timestamp TIMESTAMP,
  is_weekend NUMERIC,
  feature STRUCT<is_remote BOOL, surface STRING>,
  num_queries INT64,
  stat_vars ARRAY<STRUCT<
    statVarDCID STRING,
    num_queries_by_query_type ARRAY<STRUCT<query_type STRING, num_queries INT64>>,
    total_num_no_results_queries INT64,
    no_results_by_query_type ARRAY<STRUCT<query_type STRING, num_queries INT64>>,
    no_results_by_place_type ARRAY<STRUCT<place_type STRING, num_queries_per_type INT64>>,
    facets ARRAY<STRUCT<
      facet_detail STRUCT<
        provenance_url STRING,
        measurement_method STRING,
        import_name STRING,
        unit STRING,
        observation_period STRING,
        scaling_factor STRING,
        is_dc_aggregate BOOL,
        provenance_name STRING,
        provenance_id STRING
      >,
      num_queries INT64,
      num_series FLOAT64,
      num_queries_by_query_type ARRAY<STRUCT<query_type STRING, num_queries INT64>>,
      num_series_by_query_type ARRAY<STRUCT<query_type STRING, num_series FLOAT64>>,
      num_queries_by_place_type ARRAY<STRUCT<place_type STRING, num_queries INT64>>,
      num_series_by_place_type ARRAY<STRUCT<place_type STRING, num_series FLOAT64>>,
      earliest DATE,
      latest DATE
    >>
  >>
)
PARTITION BY DATE(timestamp)
OPTIONS(
  description = "${AGGREGATION_TABLE_DESCRIPTION}"
);
EOF
  echo "Created aggregation table ${AGGREGATION_TABLE_ID}."
fi

FORMATTED_QUERY="$(render_query)"
PARAMS_JSON=$(jq -n --arg q "${FORMATTED_QUERY}" '{"query": $q}')

BQ_MK_ARGS=(
  --transfer_config
  --project_id="${DESTINATION_PROJECT_ID}"
  --location="${LOCATION}"
  --display_name="${SCHEDULED_QUERY_NAME}"
  --data_source=scheduled_query
  --schedule="${SCHEDULE}"
  --params="${PARAMS_JSON}"
)

if [[ -n "${SERVICE_ACCOUNT_NAME:-}" ]]; then
  BQ_MK_ARGS+=(--service_account_name="${SERVICE_ACCOUNT_NAME}")
fi

EXISTING_CONFIGS_JSON=$(bq ls --transfer_config \
  --project_id="${DESTINATION_PROJECT_ID}" \
  --transfer_location="${LOCATION}" \
  --format=prettyjson)
EXISTING_CONFIG=""
if [[ -n "${EXISTING_CONFIGS_JSON}" ]]; then
  EXISTING_CONFIG=$(printf '%s\n' "${EXISTING_CONFIGS_JSON}" | jq -r --arg name "${SCHEDULED_QUERY_NAME}" \
    '[.[] | select(.displayName == $name) | .name][0] // empty')
fi
if [[ -n "${EXISTING_CONFIG}" ]]; then
  echo "Error: Scheduled query '${SCHEDULED_QUERY_NAME}' already exists (${EXISTING_CONFIG}). Use 'bq update --transfer_config' to update it in place." >&2
  exit 1
fi

bq mk "${BQ_MK_ARGS[@]}"

echo "Scheduled query '${SCHEDULED_QUERY_NAME}' created."

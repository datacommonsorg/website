#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Load configuration from .env alongside this script.
source "${SCRIPT_DIR}/.env"

# Cloud Logging BigQuery sink destinations target the dataset; Cloud Logging creates
# partitioned tables (such as `stdout`) inside the dataset automatically.
DESTINATION="bigquery.googleapis.com/projects/${DESTINATION_PROJECT_ID}/datasets/${DESTINATION_DATASET}"

# Create the destination dataset if it does not exist.
# Docs: https://cloud.google.com/bigquery/docs/datasets#bq
if bq show --format=prettyjson "${DESTINATION_PROJECT_ID}:${DESTINATION_DATASET}" > /dev/null 2>&1; then
    echo "Dataset ${DESTINATION_DATASET} already exists in project ${DESTINATION_PROJECT_ID}. Continuing..."
else
    echo "Dataset ${DESTINATION_DATASET} not found. Creating dataset..."
    bq --location="${LOCATION}" mk \
        --dataset \
        --description="${DATASET_DESCRIPTION}" \
        "${DESTINATION_PROJECT_ID}:${DESTINATION_DATASET}"
    echo "Created dataset ${DESTINATION_DATASET} in project ${DESTINATION_PROJECT_ID}."
fi

# Confirm that the destination table does not already exist so Cloud Logging can infer its schema.
if bq show --format=prettyjson "${DESTINATION_PROJECT_ID}:${DESTINATION_DATASET}.${DESTINATION_TABLE}" > /dev/null 2>&1; then
    echo "Table ${DESTINATION_PROJECT_ID}:${DESTINATION_DATASET}.${DESTINATION_TABLE} already exists. Please choose a destination dataset where ${DESTINATION_TABLE} does not already exist, so the log router can create it and infer its schema."
    exit 1
fi

# Create the logging sink for each project in LOG_SOURCE_PROJECT_IDS.
for project_id in ${LOG_SOURCE_PROJECT_IDS}; do
    echo "Creating sink for project: ${project_id}"

    # Check if sink already exists and skip if so.
    if gcloud logging sinks list --filter="name=${SINK_NAME}" --project="${project_id}" --format="value(name)" | grep -q "."; then
        echo "Sink ${SINK_NAME} already exists in project ${project_id}. Skipping..."
        continue
    fi

    gcloud logging sinks create \
        "${SINK_NAME}" \
        "${DESTINATION}" \
        --description="${DESCRIPTION}" \
        --log-filter="${LOG_FILTER}" \
        --use-partitioned-tables \
        --project="${project_id}"

    echo "Created sink ${SINK_NAME} in project ${project_id} routing logs to ${DESTINATION}"

    # Grant the sink's writer identity BigQuery Data Editor on the destination dataset.
    # `writerIdentity` already includes the `serviceAccount:` prefix in current gcloud versions.
    WRITER_IDENTITY=$(gcloud logging sinks describe "${SINK_NAME}" --format='value(writerIdentity)' --project="${project_id}")
    if [[ "${WRITER_IDENTITY}" != serviceAccount:* ]]; then
        WRITER_IDENTITY="serviceAccount:${WRITER_IDENTITY}"
    fi

    bq query \
        --project_id="${DESTINATION_PROJECT_ID}" \
        --location="${LOCATION}" \
        --nouse_legacy_sql \
        "GRANT \`roles/bigquery.dataEditor\` ON SCHEMA \`${DESTINATION_PROJECT_ID}.${DESTINATION_DATASET}\` TO \"${WRITER_IDENTITY}\";"

    echo "Granted write permission (${WRITER_IDENTITY}) for project ${project_id}"
done

echo "--- Finished creating all log sinks ---"

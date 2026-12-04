# Copyright 2025 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-20.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""
This script triggers the 'stat-var-metadata-generator' Cloud Run job.
It supports multiple run modes for the metadata generation script and can trigger partitioned jobs,
one per Gemini API key stored in Secret Manager (GEMINI_API_KEY_1, GEMINI_API_KEY_2, ...).

API keys are never passed by value: each execution references its Gemini key secret by name, and the
job's service account resolves it at runtime. DC_API_KEY and the default GEMINI_API_KEY are mounted
from Secret Manager on the job itself.

SUPPORTED MODES:
- bigquery: Full metadata generation from BigQuery.
- bigquery_diffs: Generates metadata for new SVs by diffing against a GCS folder.
- retry_failures: Reprocesses SVs from a previous failed run.
- compact: Merges all .jsonl files in a GCS folder into one.

Before running, ensure you are authenticated with Application Default Credentials:
1. gcloud auth application-default login

Then, run this script with the desired --runMode and other flags.
Example:
python3 ./trigger_nl_metadata_job.py --runMode=bigquery_diffs --gcsFolder=my_folder
"""

import argparse

import google.auth
from google.auth.transport.requests import AuthorizedSession

GCP_PROJECT_ID = "datcom-nl"
GCS_JOB_NAME = "stat-var-metadata-generator"
GCS_REGION = "us-central1"
RUN_JOB_URL = f"https://run.googleapis.com/v2/projects/{GCP_PROJECT_ID}/locations/{GCS_REGION}/jobs/{GCS_JOB_NAME}:run"
DEFAULT_GEMINI_KEY_NAME_PREFIX = "GEMINI_API_KEY_"
DEFAULT_NUM_PARTITIONS = 6
REQUEST_TIMEOUT_SECONDS = 60


def extract_args() -> argparse.Namespace:
  """
  Defines and extracts command line arguments.
  """
  parser = argparse.ArgumentParser(description="./trigger_nl_metadata_job.py")
  parser.add_argument(
      "--runMode",
      help="The run mode for the script.",
      choices=["bigquery", "bigquery_diffs", "retry_failures", "compact"],
      required=True,
      type=str)
  parser.add_argument(
      "--gcsFolder",
      help="The folder in the GCS bucket to save the results to or read from.",
      type=str,
      default=None)
  parser.add_argument(
      "--gcsFailureFolder",
      help="For retry_failures mode: Path in GCS to the failed attempts files.",
      type=str,
      default=None)
  parser.add_argument(
      "--output_filename",
      help="For compact mode: The name for the new, compacted file.",
      type=str,
      default=None)
  parser.add_argument(
      "--delete_originals",
      help=
      "For compact mode: If set, deletes the original files after compaction.",
      action="store_true",
      default=False)
  parser.add_argument(
      "--maxStatVars",
      help="The maximum number of statvars to process from BigQuery.",
      type=int,
      default=None)
  parser.add_argument("--language",
                      help="The language for metadata results.",
                      choices=["English", "French", "Spanish"],
                      type=str,
                      default="English")
  parser.add_argument(
      "--numPartitions",
      help=
      "Number of partitioned executions to trigger. Partition i uses the Gemini key in secret <geminiSecretPrefix><i+1>.",
      type=int,
      default=DEFAULT_NUM_PARTITIONS)
  parser.add_argument(
      "--geminiSecretPrefix",
      help="Prefix of the Secret Manager secrets holding the Gemini API keys.",
      type=str,
      default=DEFAULT_GEMINI_KEY_NAME_PREFIX)
  args = parser.parse_args()
  return args


def build_container_args(args: argparse.Namespace, curr_partition: int,
                         total_partitions: int) -> list[str]:
  """
  Builds the container args for a single job execution.
  """
  container_args_list = [
      "generate_nl_metadata.py",
      f"--runMode={args.runMode}",
      "--useGCS",
  ]

  if args.runMode != 'compact':
    container_args_list.extend([
        f"--totalPartitions={total_partitions}",
        f"--currPartition={curr_partition}",
    ])

  if args.gcsFolder:
    container_args_list.append(f"--gcsFolder={args.gcsFolder}")
  if args.language:
    container_args_list.append(f"--language={args.language}")

  if args.runMode in ['bigquery', 'bigquery_diffs'] and args.maxStatVars:
    container_args_list.append(f"--maxStatVars={args.maxStatVars}")

  if args.runMode == 'retry_failures' and args.gcsFailureFolder:
    container_args_list.append(f"--gcsFailureFolder={args.gcsFailureFolder}")

  if args.runMode == 'compact':
    if args.output_filename:
      container_args_list.append(f"--output_filename={args.output_filename}")
    if args.delete_originals:
      container_args_list.append("--delete_originals")

  return container_args_list


def execute_cloud_run_jobs(args: argparse.Namespace):
  """
    Executes the 'stat-var-metadata-generator' Cloud Run job.

    For partitioned modes, it triggers one execution per partition, each using its own
    Gemini API key secret (referenced by name, never by value).
    For compact mode, it runs a single job.

    Args:
        args: The parsed command-line arguments.
    """
  # Compact mode runs as a single job and does not call Gemini.
  if args.runMode == 'compact':
    total_partitions = 1
  else:
    total_partitions = args.numPartitions
    if total_partitions < 1:
      raise ValueError("--numPartitions must be at least 1.")

  credentials, _ = google.auth.default(
      scopes=["https://www.googleapis.com/auth/cloud-platform"])
  session = AuthorizedSession(credentials)

  print(
      f"🚀 Starting {total_partitions} Cloud Run job executions for '{GCS_JOB_NAME}' in '{args.runMode}' mode..."
  )

  failed_partitions: list[int] = []
  for curr_partition in range(total_partitions):
    print(
        f"\n--- Starting Job Execution {curr_partition+1}/{total_partitions} (Partition {curr_partition}) ---"
    )

    container_override = {
        "args": build_container_args(args, curr_partition, total_partitions)
    }
    if args.runMode != 'compact':
      secret_name = f"{args.geminiSecretPrefix}{curr_partition + 1}"
      container_override["env"] = [{
          "name": "GEMINI_API_KEY",
          "valueSource": {
              "secretKeyRef": {
                  "secret": secret_name,
                  "version": "latest"
              }
          }
      }]

    response = session.post(
        RUN_JOB_URL,
        json={"overrides": {
            "containerOverrides": [container_override]
        }},
        timeout=REQUEST_TIMEOUT_SECONDS)
    if response.ok:
      execution = response.json().get("metadata", {}).get("name", "")
      print(
          f"✅ Job Execution {curr_partition+1}/{total_partitions} started: {execution}"
      )
    else:
      print(
          f"❌ Error starting job execution {curr_partition+1}/{total_partitions}: "
          f"HTTP {response.status_code} {response.text}")
      failed_partitions.append(curr_partition)

  if failed_partitions:
    raise RuntimeError(
        f"Failed to start job executions for partitions: {failed_partitions}")


if __name__ == "__main__":
  execute_cloud_run_jobs(extract_args())

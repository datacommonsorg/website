#!/bin/bash
# Copyright 2025 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

# This script clears the Redis cache for a specified target (website or mixer) and environment.
#
# Usage:
#   run.sh <TARGET> <ENVIRONMENT>
#
#   - TARGET: The target to clear cache for ('website' or 'mixer').
#   - ENVIRONMENT: The environment to clear ('dev', 'staging', 'prod', 'autopush').

# TODO: Move this over to a helper repo to be shared across mixer and website.

set -e

# Function to install yq if it's not already in the environment
install_yq() {
  if ! command -v yq &> /dev/null;
 then
    echo "yq not found, installing..."
    curl -L https://github.com/mikefarah/yq/releases/latest/download/yq_linux_amd64 -o /usr/local/bin/yq && chmod +x /usr/local/bin/yq
  fi
}

# Return the first Ready, non-Terminating pod matching the given namespace and label selector.
get_ready_pod() {
  local NAMESPACE=$1
  local SELECTOR=$2
  kubectl get pods -n "$NAMESPACE" -l "$SELECTOR" \
    -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.metadata.deletionTimestamp}{"\t"}{range .status.conditions[?(@.type=="Ready")]}{.status}{end}{"\n"}{end}' \
    | awk -F'\t' '$2 == "" && $3 == "True" {print $1; exit}'
}

# Run /go/bin/tools/clearcache inside a mixer pod.
# Newer mixer pods (with REDIS_INFO / AUTH / TLS support) resolve host & creds from env.
# If an older pre-AUTH/TLS mixer release is running (e.g. staging->prod promotion or rollback),
# fall back to --redis_host ONLY when the binary explicitly reports "Redis host not specified".
exec_mixer_clearcache() {
  local NAMESPACE=$1
  local POD_NAME=$2
  local REDIS_REGION=$3

  local OUTPUT STATUS=0
  OUTPUT=$(kubectl exec "$POD_NAME" -n "$NAMESPACE" -c mixer -- /go/bin/tools/clearcache 2>&1) || STATUS=$?
  echo "$OUTPUT"
  if [ "$STATUS" -eq 0 ]; then
    return 0
  fi

  if [[ "$OUTPUT" == *"Redis host not specified"* ]]; then
    echo "Detected legacy mixer clearcache binary; falling back to --redis_host lookup..."
    local LEGACY_HOST
    LEGACY_HOST=$(gcloud redis instances describe mixer-cache --region="$REDIS_REGION" --format="get(host)" 2>/dev/null || true)
    if [ -z "$LEGACY_HOST" ]; then
      echo "Error: Legacy fallback failed — could not find Redis instance 'mixer-cache' in region '$REDIS_REGION'."
      return 1
    fi
    kubectl exec "$POD_NAME" -n "$NAMESPACE" -c mixer -- /go/bin/tools/clearcache --redis_host="$LEGACY_HOST"
    return $?
  fi

  return "$STATUS"
}

# Function to clear the website cache
clear_website_cache() {
  local PROJECT_ID=$1
  local CLUSTER_NAME=$2
  local LOCATION=$3
  local REDIS_REGION=${4:-$LOCATION}

  echo "--- Clearing website cache for Project: $PROJECT_ID, Cluster: $CLUSTER_NAME, Location: $LOCATION ---"
  gcloud config set project "$PROJECT_ID"
  gcloud container clusters get-credentials "$CLUSTER_NAME" --location="$LOCATION" --project="$PROJECT_ID"

  local POD_NAME
  POD_NAME=$(get_ready_pod website app=website-app)
  if [ -z "$POD_NAME" ]; then
    echo "Error: Could not find Ready website-app pod in namespace 'website'. Exiting."
    return 1
  fi

  # Resolve host, AUTH password, and TLS CA cert directly from the pod's mounted
  # Redis config and secret env vars so blue/green instance names never break deploys.
  kubectl exec "$POD_NAME" -n website -c website -- python -c '
import os, tempfile, redis
from server.lib.redis import get_redis_config

cfg = get_redis_config()
if not cfg:
  print("Redis not configured on website-app pod; skipping cache clear.")
  raise SystemExit(0)

kwargs = {"host": cfg["host"], "port": int(cfg["port"])}
if cfg.get("password"):
  kwargs["password"] = cfg["password"]

ca_path = None
try:
  if cfg.get("ca_cert"):
    with tempfile.NamedTemporaryFile(mode="w", suffix=".pem", delete=False) as f:
      ca_path = f.name
      f.write(cfg["ca_cert"])
    kwargs["ssl"] = True
    kwargs["ssl_ca_certs"] = ca_path
  client = redis.Redis(**kwargs)
  resp = client.flushall(asynchronous=True)
  host = cfg["host"]
  print(f"Clearing website cache on redis host {host}: {resp}")
finally:
  if ca_path and os.path.exists(ca_path):
    os.remove(ca_path)
'
  echo "--- Website cache clearing complete for $PROJECT_ID ---"

  # Clear bundled mixer cache via a mixer pod in namespace 'website' (which has
  # mixer-redis-auth mounted and REDIS_INFO configured).
  local MIXER_POD_NAME
  MIXER_POD_NAME=$(get_ready_pod website app.kubernetes.io/name=mixer || true)
  if [ -n "$MIXER_POD_NAME" ]; then
    echo "--- Clearing bundled mixer cache for Project: $PROJECT_ID, Cluster: $CLUSTER_NAME, Location: $LOCATION using pod: $MIXER_POD_NAME ---"
    exec_mixer_clearcache website "$MIXER_POD_NAME" "$REDIS_REGION"
    echo "--- Bundled mixer cache clearing complete for $PROJECT_ID ---"
  fi
}

# Function to clear the mixer cache
clear_mixer_cache() {
  local PROJECT_ID=$1
  local CLUSTER_NAME=$2
  local LOCATION=$3
  local REDIS_REGION=${4:-$LOCATION}

  echo "--- Clearing mixer cache for Project: $PROJECT_ID, Cluster: $CLUSTER_NAME, Location: $LOCATION ---"
  gcloud config set project "$PROJECT_ID"
  gcloud container clusters get-credentials "$CLUSTER_NAME" --location="$LOCATION" --project="$PROJECT_ID"

  local POD_NAME
  POD_NAME=$(get_ready_pod mixer app.kubernetes.io/name=mixer)
  if [ -z "$POD_NAME" ]; then
    echo "Error: Could not find Ready mixer pod in namespace 'mixer'. Exiting."
    return 1
  fi

  echo "Clearing Redis cache for $PROJECT_ID/$CLUSTER_NAME/$LOCATION using pod: $POD_NAME"
  exec_mixer_clearcache mixer "$POD_NAME" "$REDIS_REGION"
  echo "--- Mixer cache clearing complete for $PROJECT_ID ---"
}

install_yq

TARGET=$1
ENVIRONMENT=$2

if [ -z "$TARGET" ] || [ -z "$ENVIRONMENT" ]; then
  echo "Usage: $0 <TARGET> <ENVIRONMENT>"
  echo "  TARGET: 'website' or 'mixer'"
  echo "  ENVIRONMENT: 'dev', 'staging', 'prod', or 'autopush'"
  exit 1
fi

VALUES_FILE=""
if [ "$TARGET" == "website" ]; then
  VALUES_FILE="deploy/helm_charts/envs/$ENVIRONMENT.yaml"
else
  VALUES_FILE="mixer/deploy/helm_charts/envs/mixer_$ENVIRONMENT.yaml"
fi

if [ ! -f "$VALUES_FILE" ]; then
  echo "Error: Values file not found at $VALUES_FILE"
  if [ "$TARGET" == "mixer" ]; then
    echo "Hint: If this is a mixer environment, ensure submodules are updated."
  fi
  exit 1
fi

PROJECT_ID=$(yq e '.project' "$VALUES_FILE")
CLUSTER_PREFIX=$(yq e '.cluster_prefix' "$VALUES_FILE")

if [ -z "$PROJECT_ID" ] || [ -z "$CLUSTER_PREFIX" ]; then
  echo "Error: Could not extract project or cluster_prefix from $VALUES_FILE"
  exit 1
fi

LOCATIONS=()
if [ "$ENVIRONMENT" == "prod" ]; then
  # TODO: Start reading locations from helm charts once configured properly.
  LOCATIONS=("us-central1" "us-west1")
else
  LOCATIONS=("us-central1")
fi

for LOCATION in "${LOCATIONS[@]}"; do
  CLUSTER_NAME="${CLUSTER_PREFIX}-${LOCATION}"
  if [ "$TARGET" == "website" ]; then
    clear_website_cache "$PROJECT_ID" "$CLUSTER_NAME" "$LOCATION"
  elif [ "$TARGET" == "mixer" ]; then
    clear_mixer_cache "$PROJECT_ID" "$CLUSTER_NAME" "$LOCATION"
  else
    echo "Error: Invalid target. Target must be 'website' or 'mixer'."
    exit 1
  fi
done

exit 0

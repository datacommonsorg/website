#!/bin/bash
# Copyright 2024 Google LLC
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

# Build CDC services Docker image with a test image tag and push to Cloud Container Registry.
# The image tag should be specified as an argument when invoking this script:
# e.g. ./scripts/push_cdc_services_image.sh my-test-image-tag

set -e

IMAGE_TAG=$1
PROJECT_ID=${2:-datcom-ci}

if [[ -z "$IMAGE_TAG" ]]; then
  echo "No image tag specified." >&2
  echo "Usage: ./scripts/push_cdc_services_image.sh <my-test-tag> [project-id]" >&2
  exit 1
fi

if [[ "$IMAGE_TAG" == "latest" || "$IMAGE_TAG" == "stable" ]]; then
  echo "Error: '$IMAGE_TAG' is a reserved tag and cannot be pushed from this dev script." >&2
  echo "Use a personal dev tag instead, e.g. ./scripts/push_cdc_services_image.sh dev-<user>-test" >&2
  exit 1
fi

if [[ "$IMAGE_TAG" =~ ^[0-9a-fA-F]{7,40}-[0-9a-fA-F]{7,40}-[0-9a-fA-F]{7,40}$ ]]; then
  echo "Error: '$IMAGE_TAG' is an invalid dev tag (matches the automated CI '<website>-<mixer>-<import>' commit label format)." >&2
  echo "Use a personal dev tag instead, e.g. ./scripts/push_cdc_services_image.sh dev-<user>-test" >&2
  exit 1
fi

set -x

WEBSITE_HASH=$(git rev-parse --short=7 HEAD)
MIXER_HASH=$(git rev-parse --short=7 HEAD:mixer)

gcloud builds submit . \
  --async \
  --project=$PROJECT_ID \
  --config=build/ci/cloudbuild.push_cdc_services_image.yaml \
  --substitutions=_TAG=$IMAGE_TAG,_PROJECT_ID=$PROJECT_ID,_WEBSITE_HASH=$WEBSITE_HASH,_MIXER_HASH=$MIXER_HASH


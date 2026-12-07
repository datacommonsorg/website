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

set -e

# Navigate to the project root directory
cd "$(dirname "$0")/../../.."

VENV_DIR="tools/nl/nl_metadata/.venv"
if [ ! -f "$VENV_DIR/bin/activate" ]; then
  echo "Creating isolated virtual environment at $VENV_DIR..."
  python3 -m venv "$VENV_DIR"
fi
source "$VENV_DIR/bin/activate"

echo "Running tests within tools/nl/nl_metadata:"
pip install -r tools/nl/nl_metadata/requirements.txt pytest pytest-xdist -q
python3 -m pytest -n auto tools/nl/nl_metadata/ -s "$@"

deactivate
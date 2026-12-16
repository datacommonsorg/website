# Copyright 2023 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

ARG BASE_IMAGE=gcr.io/datcom-ci/webdriver-chrome:2026-12-15
FROM ${BASE_IMAGE}

WORKDIR /resources

# Install python requirements and remove unused stdlib ensurepip bundled wheels
# (website-cron-testing never creates venvs; keeps ensurepip intact in webdriver-chrome).
COPY build/website_cron_testing/requirements.txt .
RUN pip3 install --no-cache-dir -r requirements.txt \
    && rm -rf "$(python3 -c 'import ensurepip, os; print(os.path.join(ensurepip.__path__[0], "_bundled"))')"

# Copy scripts for adversarial tests
COPY server/integration_tests/standalone/adversarial.py .

# Copy scripts for sanity tests
COPY server/webdriver/tests/standalone/sanity.py .

# Copy and make executable the script for running all the tests, and allow
# non-root runtimes (e.g. GKE runAsNonRoot / uid=65534) to write ./output & ./input.
COPY build/website_cron_testing/run_website_cron_tests.sh .
RUN chmod +x run_website_cron_tests.sh && chmod 1777 /resources
ENV HOME=/tmp

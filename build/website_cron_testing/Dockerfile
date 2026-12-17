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

ARG BASE_IMAGE=gcr.io/datcom-ci/webdriver-chrome:latest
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

# Copy and make executable the script for running all the tests
COPY build/website_cron_testing/run_website_cron_tests.sh .
RUN chmod +x run_website_cron_tests.sh

# Run as non-root user (UID/GID 10001). Keep /resources and scripts read-only,
# with writable /resources/input and /resources/output for cron test runs.
ENV PYTHONDONTWRITEBYTECODE=1
ENV HOME=/tmp
RUN groupadd -g 10001 appuser && \
    useradd -u 10001 -g appuser -M -d /tmp -s /usr/sbin/nologin appuser && \
    chmod -R go-w,a+rX /resources && \
    mkdir -p /resources/input /resources/output && \
    chown 10001:10001 /resources/input /resources/output
USER 10001:10001

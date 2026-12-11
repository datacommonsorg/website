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

FROM gcr.io/datcom-ci/webdriver-chrome:2026-05-09

WORKDIR /resources

# Install python requirements
COPY build/website_cron_testing/requirements.txt .
RUN python3 -m pip install --upgrade pip setuptools
RUN pip3 install -r requirements.txt

# Copy scripts for adversarial tests
COPY server/integration_tests/standalone/adversarial.py .

# Copy scripts for sanity tests
COPY server/webdriver/tests/standalone/sanity.py .

# Copy and make executable the script for running all the tests
COPY build/website_cron_testing/run_website_cron_tests.sh .
RUN chmod +x run_website_cron_tests.sh

# Run as non-root user (UID/GID 10001), matching build/web_server/Dockerfile.
# Keep /resources read-only for non-root, with writable input/ and output/
# subdirectories for standalone local runs (mounted as emptyDir in GKE).
ENV PYTHONDONTWRITEBYTECODE=1 \
    HOME=/tmp \
    XDG_CONFIG_HOME=/tmp/.config \
    XDG_CACHE_HOME=/tmp/.cache
RUN groupadd -g 10001 appuser && \
    useradd -u 10001 -g appuser -M -d /tmp -s /usr/sbin/nologin appuser && \
    find /resources ! -type l \( -perm /022 -o ! -perm -444 -o \( -type d ! -perm -111 \) -o \( -perm /111 ! -perm -111 \) \) -exec chmod go-w,a+rX {} + && \
    mkdir -p /resources/input /resources/output && \
    chown 10001:10001 /resources/input /resources/output
USER 10001:10001

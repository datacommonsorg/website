# Copyright 2025 Google LLC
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

# Build stage: install @percy/cli with patched transitive overrides so npm itself
# (and its ~50 bundled CVEs) is not shipped in the final runtime image.
FROM node:24-trixie-slim AS percy_builder

WORKDIR /opt/percy
RUN printf '{\n  "name": "percy-runner-cli",\n  "private": true,\n  "dependencies": {\n    "@percy/cli": "^1.33.2"\n  },\n  "overrides": {\n    "basic-ftp": ">=6.2.4",\n    "fast-xml-parser": ">=5.12.1"\n  }\n}\n' > package.json \
    && npm install --omit=dev --no-audit --no-fund \
    && npm cache clean --force

# Final slim Python runtime stage (avoids Selenium Grid's Java/Go stack and stale OS packages)
FROM python:3.11-slim-trixie

# Copy only the Node 24 binary and installed @percy/cli (no npm/npx/corepack)
COPY --from=percy_builder /usr/local/bin/node /usr/local/bin/node
COPY --from=percy_builder /opt/percy /opt/percy
RUN ln -s /opt/percy/node_modules/.bin/percy /usr/local/bin/percy

# Install Google Chrome, matching ChromeDriver, and minimal fonts
RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends \
      ca-certificates \
      curl \
      gnupg \
      unzip \
      fonts-noto \
      fonts-noto-cjk \
    && install -d -m 0755 /usr/share/keyrings \
    && curl -fsSL https://dl-ssl.google.com/linux/linux_signing_key.pub \
      | gpg --dearmor -o /usr/share/keyrings/google-chrome.gpg \
    && echo "deb [arch=amd64 signed-by=/usr/share/keyrings/google-chrome.gpg] https://dl.google.com/linux/chrome/deb/ stable main" \
      > /etc/apt/sources.list.d/google-chrome.list \
    && apt-get update && apt-get install -y --no-install-recommends \
      google-chrome-stable \
    && CHROME_DRIVER_VERSION=$(curl -fsSL https://googlechromelabs.github.io/chrome-for-testing/LATEST_RELEASE_STABLE) \
    && curl -fsSL -o /tmp/chromedriver.zip \
      "https://storage.googleapis.com/chrome-for-testing-public/${CHROME_DRIVER_VERSION}/linux64/chromedriver-linux64.zip" \
    && unzip -q /tmp/chromedriver.zip -d /tmp/ \
    && cp /tmp/chromedriver-linux64/chromedriver /usr/bin/chromedriver \
    && chown root:root /usr/bin/chromedriver \
    && chmod +x /usr/bin/chromedriver \
    && rm -rf /tmp/chromedriver.zip /tmp/chromedriver-linux64 /var/lib/apt/lists/*

# Ensure percy uses pre-installed Chrome instead of downloading Chromium at runtime
ENV PATH="/usr/local/bin:$PATH"
ENV PERCY_BROWSER_EXECUTABLE="/usr/bin/google-chrome"
ENV HOME="/tmp"

# Default working directory
WORKDIR /app

# Install Python dependencies, clear unused stdlib ensurepip wheels and system setuptools/wheel
COPY requirements.txt .
RUN python3 -m pip install --no-cache-dir --upgrade pip \
    && pip3 install --no-cache-dir -r requirements.txt \
    && python3 -m pip uninstall -y setuptools wheel \
    && rm -rf "$(python3 -c 'import ensurepip, os; print(os.path.join(ensurepip.__path__[0], "_bundled"))')"

# Copy the Python script and the URLs file
COPY per_environment_percy_snapshots.py ./
COPY urls.json ./

# Ensure /app is readable/executable if invoked as a non-root user
# (Cloud Build mounts /builder/home as root:root and overrides HOME=/builder/home,
# so the container defaults to root like other Cloud Build CI images.)
RUN chmod -R a+rX /app

# Entrypoint override (for Cloud Build)
ENTRYPOINT ["bash"]

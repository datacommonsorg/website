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


# Stage 1: Python Builder
# Uses a specific Python patch version on a slim Debian Trixie base
FROM python:3.11.18-slim-trixie AS python-builder
# Upgrade setuptools. The version in the base image bundles copies of
# jaraco.context and wheel that have known vulnerabilities.
RUN pip install --no-cache-dir --upgrade setuptools==84.2.1

# Stage 2: Go Builder
# Uses a specific Go patch version on a Debian Trixie base
FROM golang:1.26.12-trixie AS go-builder

# Stage 3: Protoc Builder
# Downloads and extracts protoc, as there isn't a dedicated "protoc" base image for easy copying.
FROM debian:trixie-slim AS protoc-builder
ENV PROTOC_VERSION="21.12"
RUN apt update && \
    # Explicitly install ca-certificates along with curl and unzip for this stage's curl
    apt install -y --no-install-recommends curl unzip ca-certificates && \
    curl -LO "https://github.com/protocolbuffers/protobuf/releases/download/v${PROTOC_VERSION}/protoc-${PROTOC_VERSION}-linux-x86_64.zip" && \
    unzip protoc-${PROTOC_VERSION}-linux-x86_64.zip -d /usr/local && \
    rm protoc-${PROTOC_VERSION}-linux-x86_64.zip && \
    # Clean up after download and extraction
    apt autoremove -y curl unzip ca-certificates && \
    apt clean && \
    rm -rf /var/lib/apt/lists/*

# Stage 4: Envoy Builder
# Uses the official Envoy proxy image for the specified version to get the Envoy binary
FROM envoyproxy/envoy:v1.31.0 AS envoy-builder

# Stage 5: Google Cloud SDK Builder
FROM google/cloud-sdk:595.0.0-slim AS gcloud-builder

# Stage 6: Node.js Builder
# Uses a specific Node.js patch version.
FROM node:24.24.0-slim AS node-builder

# Mixer-only stage: Combine all components, minus heavyweight runtime ones
# Using debian:trixie-slim as a minimal base for the final image.
FROM debian:trixie-slim AS mixer-only

# Set WORKDIR for potential later commands
WORKDIR /resources

# Copy Python runtime
COPY --from=python-builder /usr/local /usr/local

# Copy Go installation
COPY --from=go-builder /usr/local/go /usr/local/go

# Copy Protoc binary and include files
COPY --from=protoc-builder /usr/local/bin/protoc /usr/local/bin/protoc
COPY --from=protoc-builder /usr/local/include/google /usr/local/include/google

# Copy Google Cloud SDK
COPY --from=gcloud-builder /usr/lib/google-cloud-sdk /usr/lib/google-cloud-sdk

# Upgrade the packages of the base image and install common utilities needed
# for the combined environment. curl and its libraries come from
# trixie-backports, which has security fixes that the trixie package does not
# have. libcurl3t64-gnutls is named because git depends on it. Install curl
# from trixie again when the Debian security tracker lists those fixes for the
# trixie package.
RUN echo "deb [signed-by=/usr/share/keyrings/debian-archive-keyring.pgp] http://deb.debian.org/debian trixie-backports main" > /etc/apt/sources.list.d/trixie-backports.list && \
    apt update && apt upgrade -y && apt install -y --no-install-recommends \
    ca-certificates \
    git \
    && \
    apt install -y --no-install-recommends -t trixie-backports \
    curl \
    libcurl3t64-gnutls \
    && \
    apt autoremove -y && \
    apt clean && \
    rm -rf /var/lib/apt/lists/*

# Set PATH to include all binaries
# --- IMPORTANT: Configure GOPATH and install Go Protobuf plugins ---
ENV GOPATH="/go"
ENV PATH="/usr/local/go/bin:${GOPATH}/bin:/usr/local/bin:/usr/lib/google-cloud-sdk/bin:${PATH}"

# Create GOPATH directories and install Go Protobuf plugins
# This must happen AFTER Go is installed and its PATH is set up
RUN mkdir -p ${GOPATH}/src ${GOPATH}/bin && \
    go install google.golang.org/protobuf/cmd/protoc-gen-go@v1.30.0 && \
    go install google.golang.org/grpc/cmd/protoc-gen-go-grpc@v1.3.0

# Build golangci-lint 2.15.0 from source, so that the binary contains the
# standard library of the Go version in this image. GOTOOLCHAIN=local makes the
# build fail if that Go version cannot build it.
RUN GOTOOLCHAIN=local go install github.com/golangci/golangci-lint/v2/cmd/golangci-lint@v2.15.0 && \
    go clean -cache -modcache

# Install yq, kubectl, and GKE auth plugin for gcloud
RUN apt update && apt install -y --no-install-recommends gnupg unzip wget \
    && \
    wget https://github.com/mikefarah/yq/releases/latest/download/yq_linux_amd64 -O /usr/local/bin/yq && \
    chmod +x /usr/local/bin/yq \
    && \
    curl https://packages.cloud.google.com/apt/doc/apt-key.gpg | gpg --dearmor > /usr/share/keyrings/cloud.google.gpg && \
    echo "deb [signed-by=/usr/share/keyrings/cloud.google.gpg] https://packages.cloud.google.com/apt cloud-sdk main" > /etc/apt/sources.list.d/google-cloud-sdk.list && \
    apt update && \
    apt install -y --no-install-recommends \
    kubectl google-cloud-cli-gke-gcloud-auth-plugin \
    && \
    apt autoremove -y gnupg unzip wget && \
    apt clean && \
    rm -rf /var/lib/apt/lists/*

FROM mixer-only

# Copy Envoy binary
COPY --from=envoy-builder /usr/local/bin/envoy /usr/local/bin/envoy

# Copy the Node.js runtime. npm, npx, and corepack are not copied, because no
# build step runs them in this image.
COPY --from=node-builder /usr/local/bin/node /usr/local/bin/node

# Install Google Chrome, ChromeDriver, default fonts, and `ps` utility.
RUN apt update && apt install -y --no-install-recommends gnupg unzip wget \
    && \
    wget -q -O - https://dl.google.com/linux/linux_signing_key.pub | gpg --dearmor > /etc/apt/keyrings/google-chrome.gpg && \
    echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/google-chrome.gpg] http://dl.google.com/linux/chrome/deb/ stable main" > /etc/apt/sources.list.d/google-chrome.list && \
    apt update && \
    apt install -y --no-install-recommends google-chrome-stable \
    && \
    CHROME_DRIVER_VERSION=$(curl -sS https://googlechromelabs.github.io/chrome-for-testing/LATEST_RELEASE_STABLE) && \
    wget -O /tmp/chromedriver.zip https://storage.googleapis.com/chrome-for-testing-public/${CHROME_DRIVER_VERSION}/linux64/chromedriver-linux64.zip && \
    unzip /tmp/chromedriver.zip -d /tmp/ && \
    cp /tmp/chromedriver-linux64/chromedriver /usr/bin/ && \
    chown root:root /usr/bin/chromedriver && \
    chmod +x /usr/bin/chromedriver \
    && \
    apt install -y --no-install-recommends \
    fonts-indic fonts-noto fonts-noto-cjk \
    procps \
    && \
    apt autoremove -y gnupg unzip && \
    apt clean && \
    rm -rf /var/lib/apt/lists/*

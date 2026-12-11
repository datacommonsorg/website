# Copyright 2024 Google LLC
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

# #### Stage 1: Build mixer. ####
FROM golang:1.26-bookworm AS mixer

WORKDIR /workspace

# Install the protobuf compiler and Go plugins.
RUN apt-get update \
    && apt-get install -y protobuf-compiler \
    && go install google.golang.org/protobuf/cmd/protoc-gen-go@v1.30.0 \
    && go install google.golang.org/grpc/cmd/protoc-gen-go-grpc@v1.3.0

COPY mixer/go.mod mixer/go.sum ./
RUN go mod download -x

# Copy files
COPY mixer/proto/ proto
COPY mixer/internal/ internal
COPY mixer/cmd/ cmd
COPY mixer/esp/ esp
COPY mixer/deploy/featureflags/ deploy/featureflags

# Build protobuf.
RUN protoc \
    --include_source_info \
    --include_imports \
    --proto_path=proto \
    --go_out=paths=source_relative:internal/proto \
    --go-grpc_out=paths=source_relative:internal/proto \
    --go-grpc_opt=require_unimplemented_servers=false \
    --experimental_allow_proto3_optional \
    --descriptor_set_out mixer-grpc.pb \
    proto/*.proto proto/**/*.proto

# Build mixer.
RUN CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -o bin/mixer cmd/main.go


# #### Stage 2: Build python server (website). ####
FROM --platform=linux/amd64 python:3.11.14-slim as py-servers

ARG PIP_DISABLE_PIP_VERSION_CHECK=1
ARG PIP_NO_CACHE_DIR=1

WORKDIR /workspace

# Install git which is needed to install web server requirements
RUN apt-get update && apt-get -y upgrade && apt-get install -y git

# Copy requirements.
COPY server/requirements.txt ./server/requirements.txt

# Create a virtual env, install requirements, and strip packaging tools that are
# not used at runtime so they cannot accumulate vulnerabilities in cached layers.
RUN python -m venv ./venv
ENV PATH="/workspace/venv/bin:$PATH"
RUN pip3 install --no-cache-dir --upgrade pip setuptools \
    && pip3 install --no-cache-dir -r /workspace/server/requirements.txt \
    && python -m pip uninstall -y pip setuptools wheel

# Copy website app script.
COPY web_app.py ./web_app.py
# Copy server module.
COPY server/. ./server/
# Copy the shared module.
COPY shared/. ./shared/


# #### Stage 3: Build static website assets. ####
FROM --platform=linux/amd64 node:24.24.0-slim as static

WORKDIR /workspace

# Insall npm dependencies.
COPY packages/web-components/package.json ./packages/web-components/package.json
COPY packages/web-components/package-lock.json ./packages/web-components/package-lock.json

COPY packages/client/package.json ./packages/client/package.json
COPY packages/client/package-lock.json ./packages/client/package-lock.json

COPY static/package.json ./static/package.json
COPY static/package-lock.json ./static/package-lock.json

RUN npm --prefix /workspace/packages/web-components ci --omit=dev \
    && npm --prefix /workspace/packages/client ci \
    && npm --prefix /workspace/static ci --omit=dev

# Build static assets.
COPY packages/. ./packages/
COPY static/. ./static/
WORKDIR /workspace/static
RUN npm run-script build


# #### Stage 4: Envoy binary. ####
FROM --platform=linux/amd64 envoyproxy/envoy:v1.31.0 AS envoy


# #### Final stage: Runtime env. ####
FROM --platform=linux/amd64 python:3.11.14-slim AS runner

# Copy envoy binary.
COPY --from=envoy /usr/local/bin/envoy /usr/local/bin/envoy

# Apply security patches for OS base packages and install nginx
RUN apt-get update && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends nginx \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Remove packaging tools and bundled wheels from the base image's system Python.
# Runtime processes execute from /workspace/venv and do not use them.
# TODO: Drop setuptools and wheel from this uninstall after upgrading to
# python:3.12-slim or later (Python 3.11 reaches end of life in 2027-10), as
# 3.12+ images only pre-install pip and ensurepip.
RUN python3 -m pip uninstall -y pip setuptools wheel \
    && ensurepip_dir="$(python3 -c 'import ensurepip, os; print(os.path.dirname(ensurepip.__file__))')" \
    && rm -rf "${ensurepip_dir}/_bundled"

ARG MIXER_HASH=""
ARG WEBSITE_HASH=""

ENV MIXER_HASH=$MIXER_HASH \
    WEBSITE_HASH=$WEBSITE_HASH


# Env defaults.
ENV WEBSITE_MIXER_API_ROOT=http://127.0.0.1:8081 \
    ENV_PREFIX=Compose \
    FLASK_ENV=custom \
    ENABLE_ADMIN=false \
    DEBUG=false \
    USE_SQLITE=false \
    USE_CLOUDSQL=false \
    DC_API_ROOT=https://api.datacommons.org \
    ENABLE_MODEL=true \
    DC_TYPE=custom \
    RESOLVE_WITH_SPANNER_EMBEDDINGS=true

WORKDIR /workspace

# Copy scripts, dependencies and files from build stages and from local file system.
# Mixer.
COPY --from=mixer /workspace/bin/ bin
COPY --from=mixer /workspace/esp/ esp
COPY --from=mixer /workspace/internal/ internal
COPY --from=mixer /workspace/deploy/featureflags deploy/featureflags
COPY --from=mixer /workspace/mixer-grpc.pb .
# nginx.
COPY build/cdc_services/nginx.conf .
# Website server.
COPY --from=py-servers /workspace/ .
# Static website assets.
COPY --from=static /workspace/server ./server

# Copy executable script.
COPY build/cdc_services/run.sh .
COPY build/cdc_services/update_dcp_flags.py .

# Make script executable.
RUN chmod +x run.sh

# Add virtual env to the path.
ENV PATH="/workspace/venv/bin:$PATH"

# Set the default command to run the script.
CMD ./run.sh

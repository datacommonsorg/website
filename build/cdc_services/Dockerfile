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
FROM --platform=linux/amd64 ghcr.io/astral-sh/uv:0.13.7 AS uv

FROM --platform=linux/amd64 python:3.11.14-slim as py-servers

COPY --from=uv /uv /bin/uv

WORKDIR /workspace

# Copy locked Python dependency definitions first for Docker layer caching.
COPY server/pyproject.toml server/uv.lock ./server/

# Install locked runtime dependencies into /workspace/venv without
# dev/lint/test groups or packaging tools (pip, setuptools, wheel).
ENV UV_PROJECT_ENVIRONMENT=/workspace/venv \
    UV_PYTHON_DOWNLOADS=never
RUN uv sync --project server --locked --no-default-groups --no-install-project --no-cache

# Copy website app script.
COPY web_app.py ./web_app.py
# Copy server module.
COPY server/. ./server/
# Copy the shared module.
COPY shared/. ./shared/
# Normalize permissions here (not in final stage) so host umask (e.g. 0027)
# cannot block non-root reads without duplicating /workspace/venv in a new layer.
RUN chmod -R go-w,a+rX /workspace/web_app.py /workspace/server /workspace/shared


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
FROM --platform=linux/amd64 envoyproxy/envoy:v1.40.2 AS envoy


# #### Final stage: Runtime env. ####
FROM --platform=linux/amd64 python:3.11.14-slim AS runner

# Copy envoy binary.
# TODO(b/599524082): Split datacommons-services into separate Cloud Run
# multi-container sidecars (website, mixer, official envoyproxy/envoy) instead
# of copying a raw Envoy binary that Artifact Analysis cannot scan.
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

# Make script executable and configure non-root runtime user.
# update_dcp_flags.py writes feature flag configs at container startup, and
# Flask may write to /workspace/.cache when FileSystemCache is used.
RUN chmod 0755 run.sh \
    && chmod 0644 nginx.conf update_dcp_flags.py \
    && groupadd --gid 10001 appuser \
    && useradd --uid 10001 --gid 10001 -M -d /tmp -s /usr/sbin/nologin appuser \
    && mkdir -p /workspace/.cache \
    && chown -R 10001:10001 \
        /workspace/deploy/featureflags \
        /workspace/server/config/feature_flag_configs \
        /workspace/.cache \
        /var/log/nginx \
        /var/lib/nginx

# Add virtual env to the path.
ENV PATH="/workspace/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/tmp

USER 10001:10001

# Set the default command to run the script.
CMD ./run.sh

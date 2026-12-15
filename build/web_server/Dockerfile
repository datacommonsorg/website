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


# #### Stage 1: Install the Python requirements into a virtual env. ####
FROM python:3.11.14-slim AS python-venv

WORKDIR /workspace

# git is required to install the git+https requirement in
# server/requirements.txt.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

COPY server/requirements.txt /workspace/server/requirements.txt

# Create a virtual env, install the requirements into it, and remove the
# packaging tools, which are not used at runtime.
RUN python -m venv /workspace/venv
ENV PATH="/workspace/venv/bin:$PATH"
# --no-cache-dir disables pip's cache under ~/.cache, which can be a few GB.
RUN pip3 install --no-cache-dir -r /workspace/server/requirements.txt \
    && python -m pip uninstall -y pip setuptools wheel


# #### Stage 2: Build the static assets. ####
FROM node:24.24.0-slim AS static-assets

WORKDIR /workspace

COPY packages/web-components/package.json /workspace/packages/web-components/package.json
COPY packages/web-components/package-lock.json /workspace/packages/web-components/package-lock.json
RUN npm --prefix /workspace/packages/web-components ci --omit=dev

COPY packages/client/package.json /workspace/packages/client/package.json
COPY packages/client/package-lock.json /workspace/packages/client/package-lock.json
RUN npm --prefix /workspace/packages/client ci

COPY static/package.json /workspace/static/package.json
COPY static/package-lock.json /workspace/static/package-lock.json
RUN npm --prefix /workspace/static ci --omit=dev

# NPM. The build writes the compiled assets to /workspace/server/dist.
COPY packages/. /workspace/packages/
COPY static/. /workspace/static/
WORKDIR /workspace/static
RUN npm run-script build


# #### Final stage: Runtime image. ####
FROM python:3.11.14-slim AS runtime

# Apply security updates to the OS packages of the base image.
RUN apt-get update && apt-get upgrade -y \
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

WORKDIR /workspace

# Python requirements. The virtual env precedes the system Python on PATH, so
# that python and gunicorn resolve to the interpreter that imports the
# requirements. tools/clearcache/run.sh runs python in this container.
COPY --from=python-venv /workspace/venv /workspace/venv
ENV PATH="/workspace/venv/bin:$PATH"

# Flask
COPY web_app.py /workspace/web_app.py
COPY server/. /workspace/server/
COPY shared/. /workspace/shared/

# Compiled static assets, which Flask serves from /workspace/server/dist.
COPY --from=static-assets /workspace/server/dist /workspace/server/dist

# Run as non-root user (UID/GID 10001). Keep /workspace read-only for non-root,
# with a writable /workspace/.cache for standalone runs without Redis.
ENV PYTHONDONTWRITEBYTECODE=1
RUN groupadd -g 10001 appuser && \
    useradd -u 10001 -g appuser -M -d /tmp -s /usr/sbin/nologin appuser && \
    find /workspace ! -type l \( -perm /022 -o ! -perm -444 -o \( -type d ! -perm -111 \) -o \( -perm /111 ! -perm -111 \) \) -exec chmod go-w,a+rX {} + && \
    mkdir -p /workspace/.cache && \
    chown 10001:10001 /workspace/.cache
USER 10001:10001

# Declared after the filesystem layers, which do not read it, so that a
# different value does not invalidate their build cache.
ARG ENV
ENV ENV=${ENV}

# 8 workers with 4 threads each allows the app to support up to 32 concurrent requests
# at a time.
CMD exec gunicorn --preload --timeout 1000 --bind :8080 -w 8 --threads 4 web_app:app

# Build yq from source with a patched Go toolchain to avoid Go stdlib/toolchain CVEs
FROM golang:1.27 AS yq-builder
ARG YQ_VERSION=v4.54.3
RUN CGO_ENABLED=0 go install "github.com/mikefarah/yq/v4@${YQ_VERSION}"

# Use the slim Google Cloud CLI image to minimize OS packages and CVEs
FROM gcr.io/google.com/cloudsdktool/google-cloud-cli:slim

# Apply OS security updates and install required GKE/CLI tools
RUN export DEBIAN_FRONTEND=noninteractive && \
    apt-get update && \
    apt-get upgrade -y && \
    apt-get install -y --no-install-recommends \
      curl \
      kubectl \
      google-cloud-cli-gke-gcloud-auth-plugin && \
    rm -rf /var/lib/apt/lists/*

COPY --from=yq-builder /go/bin/yq /usr/local/bin/yq

# Set the working directory
WORKDIR /workspace

# Copy only the scripts and config files needed by callers
COPY tools /workspace/tools
COPY scripts /workspace/scripts
COPY deploy/helm_charts/envs /workspace/deploy/helm_charts/envs
COPY gke/endpoints.yaml.tpl /workspace/gke/endpoints.yaml.tpl
COPY mixer/deploy/helm_charts/envs /workspace/mixer/deploy/helm_charts/envs
COPY mixer/esp/endpoints.yaml.tmpl /workspace/mixer/esp/endpoints.yaml.tmpl
COPY build/ci/cloudbuild.update_nl_goldens.yaml /workspace/build/ci/cloudbuild.update_nl_goldens.yaml

# Make all shell scripts executable.
# This is more robust than chmod-ing individual files.
RUN find /workspace/tools /workspace/scripts -type f -name "*.sh" -exec chmod +x {} +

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

# Copy everything from the current directory to /workspace in the container
COPY . /workspace

# Make all shell scripts executable.
# This is more robust than chmod-ing individual files.
RUN find /workspace/tools /workspace/scripts -type f -name "*.sh" -exec chmod +x {} + && \
    chmod +x /workspace/*.sh

# Use the slim Google Cloud CLI image to minimize OS packages and CVEs
FROM gcr.io/google.com/cloudsdktool/google-cloud-cli:slim

ARG YQ_VERSION=v4.54.3
ARG YQ_SHA256=129534601871538efe0ba4c5e62a34fb1d5f469bcb975c4fddeb467d82974973

# Apply OS security updates, install required GKE/CLI tools, and install yq
RUN export DEBIAN_FRONTEND=noninteractive && \
    apt-get update && \
    apt-get upgrade -y && \
    apt-get install -y --no-install-recommends \
      curl \
      kubectl \
      google-cloud-cli-gke-gcloud-auth-plugin && \
    rm -rf /var/lib/apt/lists/* && \
    curl -fsSL "https://github.com/mikefarah/yq/releases/download/${YQ_VERSION}/yq_linux_amd64" -o /usr/local/bin/yq && \
    echo "${YQ_SHA256}  /usr/local/bin/yq" | sha256sum -c - && \
    chmod +x /usr/local/bin/yq

# Set the working directory
WORKDIR /workspace

# Copy everything from the current directory to /workspace in the container
COPY . /workspace

# Make all shell scripts executable.
# This is more robust than chmod-ing individual files.
RUN find /workspace/tools /workspace/scripts -type f -name "*.sh" -exec chmod +x {} + && \
    chmod +x /workspace/*.sh

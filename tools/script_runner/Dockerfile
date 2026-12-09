# Use the slim Google Cloud CLI image to minimize OS packages and CVEs
FROM gcr.io/google.com/cloudsdktool/google-cloud-cli:slim

# Apply OS security updates, install required GKE/CLI tools, and install yq
RUN DEBIAN_FRONTEND=noninteractive apt-get update && \
    DEBIAN_FRONTEND=noninteractive apt-get upgrade -y && \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      curl \
      kubectl \
      google-cloud-cli-gke-gcloud-auth-plugin && \
    rm -rf /var/lib/apt/lists/* && \
    curl -fsSL https://github.com/mikefarah/yq/releases/latest/download/yq_linux_amd64 -o /usr/local/bin/yq && \
    chmod +x /usr/local/bin/yq

# Set the working directory
WORKDIR /workspace

# Copy everything from the current directory to /workspace in the container
COPY . /workspace

# Make all shell scripts executable.
# This is more robust than chmod-ing individual files.
RUN find /workspace/tools /workspace/scripts -type f -name "*.sh" -exec chmod +x {} + && \
    chmod +x /workspace/*.sh
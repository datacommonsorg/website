# Docker Image with all deps for website, NL, and mixer servers plus
# webdriver tests

## Description

This container includes:
- Debian 13 (trixie), with curl from trixie-backports
- Python 3.11.18
- Golang 1.26.12
- Go plugins:
  - protoc-gen-go 1.30.0
  - protoc-gen-go-grpc 1.3.0
  - golangci-lint 2.15.0 (built from source with the Golang version above)
- Protoc 3.21.12
- GCloud SDK 595.0.0
- Command line tools:
  - git
  - curl
  - yq
  - kubectl
- *Envoy 1.31.0
- *Node 24.24.0 (the `node` binary only, without npm)
- *Chrome stable + compatible ChromeDriver

The `mixer-only` versions of the image exclude the starred deps,
which are used by tests or servers other than mixer.

The image is optimized for versatility, not size. It should be used for running
Cloud Build steps but not as the base for any released images.

## How to update the Docker image

To generate the Docker image and push it to GCS:

1. Change the version date in cloudbuild.yaml
2. Run (from this directory):

```bash
gcloud config set project datcom-ci
gcloud builds submit . --config=cloudbuild.yaml
```

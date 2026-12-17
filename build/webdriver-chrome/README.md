# Webdriver-chrome Docker Image

## Description

This is a Docker image based on `python:3.11-slim-trixie` (Debian 13) with:

- Google Chrome and matching ChromeDriver (for webdriver and standalone sanity tests)
- `uv` (for CI test environments)
- `google-cloud-cli` (`gcloud`), `tzdata`, and Noto/CJK/Indic fonts

## How to update the Docker image manually

Run from the repository root:

```bash
gcloud builds submit \
  --project=datcom-ci \
  --config=build/webdriver-chrome/cloudbuild.yaml \
  .
```

The build runs a smoke test (Python `venv`, `uv`, Chrome/ChromeDriver, `gcloud`, `TZ`) before pushing both a dated/SHA tag and `:latest`. Pass `--substitutions=_TAG=2026-12-17` to override the version tag.

## Scheduled / automated rebuilds in `datcom-ci`

Follow the same pattern used by `periodic-build-and-deploy-statvar-metadata-generator`:

1. **Autopush on changes to `build/webdriver-chrome/` on `master`:**

```bash
gcloud builds triggers create github \
  --project=datcom-ci \
  --name="webdriver-chrome-push-on-merge" \
  --description="Build, smoke-test, and push webdriver-chrome on changes to build/webdriver-chrome/ on master" \
  --repo-owner="datacommonsorg" \
  --repo-name="website" \
  --branch-pattern="^master$" \
  --included-files="build/webdriver-chrome/**" \
  --build-config="build/webdriver-chrome/cloudbuild.yaml"
```

2. **Weekly scheduled rebuild (Pub/Sub trigger + Cloud Scheduler):**

```bash
gcloud pubsub topics create trigger-webdriver-chrome-build --project=datcom-ci

gcloud builds triggers create pubsub \
  --project=datcom-ci \
  --name="periodic-build-webdriver-chrome" \
  --description="Weekly scheduled rebuild and smoke test of webdriver-chrome:latest" \
  --topic="projects/datcom-ci/topics/trigger-webdriver-chrome-build" \
  --repo="https://github.com/datacommonsorg/website" \
  --repo-type="GITHUB" \
  --branch="master" \
  --build-config="build/webdriver-chrome/cloudbuild.yaml"

gcloud scheduler jobs create pubsub weekly-webdriver-chrome-rebuild \
  --project=datcom-ci \
  --location=us-central1 \
  --schedule="0 6 * * 1" \
  --time-zone="America/Los_Angeles" \
  --topic="projects/datcom-ci/topics/trigger-webdriver-chrome-build" \
  --message-body="{}"
```

# TODO: Copy tools/nl/embeddings/input/base/sheets_svs.csv into the container to support running this script against NL stat vars in GCP.

# Stage 1: Install Python dependencies into an isolated virtual environment.
FROM python:3.12-slim-trixie AS builder

WORKDIR /app
COPY requirements.txt .

RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt \
    && /opt/venv/bin/python -m pip uninstall -y pip

# Stage 2: Minimal runtime image on Debian 13 (trixie).
FROM python:3.12-slim-trixie AS runtime

# Pick up Debian security fixes not yet in the base image.
RUN apt-get update && apt-get upgrade -y \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Strip system pip and bundled wheels so vendored packages are not left at runtime.
RUN python3 -m pip uninstall -y pip \
    && ensurepip_dir="$(python3 -c 'import ensurepip, os; print(os.path.dirname(ensurepip.__file__))')" \
    && rm -rf "${ensurepip_dir}/_bundled"

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1

# Copy only Python source files (avoid shipping tests, docs, or local .env files).
COPY *.py ./

# Run as an unprivileged user. It owns /app (not the code in it) because
# compact mode writes a temporary file to the working directory.
RUN useradd --no-log-init --create-home --uid 10001 app && chown app /app
USER 10001

# Cloud Run Jobs do not need to listen on a port or expose one.
ENTRYPOINT ["python"]
CMD ["generate_nl_metadata.py", "--useGCS", "--useBigQuery", "--maxStatVars=10000"]
# TODO: Copy tools/nl/embeddings/input/base/sheets_svs.csv into the container to support running this script against NL stat vars in GCP.

# Use the official Python 3.12 image as a base
FROM python:3.12-slim-bookworm

# Pick up Debian security fixes not yet in the base image
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*

# Set the working directory in the container
WORKDIR /app

# Copy the requirements file into the container
COPY requirements.txt .

# Install the Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy your application code into the container
# This copies everything from your local directory into /app in the container
COPY . .

# Run as an unprivileged user. It owns /app (not the code in it) because
# compact mode writes a temporary file to the working directory.
RUN useradd --no-log-init --create-home --uid 10001 app && chown app /app
USER 10001

# Cloud Run Jobs do not need to listen on a port or expose one.
# They simply run the specified command to completion.
# So, no ENV PORT or EXPOSE needed.

# Define the ENTRYPOINT as the Python interpreter
# This ensures 'python' is always the executable that runs so that container arguments can be appended correctly on execution
ENTRYPOINT ["python"]

# Define the command to run your application
# This is the command that gets executed when the job starts
CMD ["generate_nl_metadata.py", "--useGCS", "--useBigQuery", "--maxStatVars=10000"]
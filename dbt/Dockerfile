FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# The example profile uses method: oauth, which is Application Default
# Credentials. On Cloud Run that is the job's service account, so the same
# profile works locally (your gcloud login) and in the job.
RUN cp profiles.yml.example profiles.yml
ENV DBT_PROFILES_DIR=/app

# No args: build + source freshness. Args go straight to dbt (see run.sh).
RUN chmod +x run.sh
ENTRYPOINT ["/app/run.sh"]

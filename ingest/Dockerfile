FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py .

# Cloud Run job args (e.g. --start/--end for backfills) are appended to this.
ENTRYPOINT ["python", "main.py"]

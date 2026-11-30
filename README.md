# EIA BigQuery pipeline

Hourly US electricity demand from the EIA API, landed in GCS, loaded into BigQuery, joined with NOAA weather, modeled in dbt and forecast with BigQuery ML.

The full plan is in the Grid Demand Pipeline Plan doc. Design choices are in [DECISIONS.md](DECISIONS.md).

## Layout

| Path | What it is | Built in phase |
| --- | --- | --- |
| `terraform/` | Bucket, BigQuery datasets, service account, secret, image registry, budget alert | 1 |
| `ingest/` | Cloud Run job that pulls an EIA time window and writes NDJSON to GCS | 2 |
| `dbt/` | Staging and mart models, tests, region-to-station seed | 4, 6 |

## Status

- [x] Phase 1 scaffold: Terraform written, not yet applied
- [x] Phase 2: EIA fetch with paging and retries, Cloud Run job + Scheduler in Terraform (not yet run against the live API)
- [ ] Phase 3: GCS to `raw.eia_demand` load
- [ ] Phase 4: dbt staging + MERGE mart
- [ ] Phase 5: backfill 2019 to now
- [ ] Phase 6: NOAA join
- [ ] Phase 7: forecast + dashboard

## Setup

Prerequisites: a GCP project with billing, the `gcloud` CLI, Terraform 1.6+, Python 3.12+, and a free [EIA API key](https://www.eia.gov/opendata/register.php).

```bash
gcloud auth application-default login
```

```bash
cd terraform && cp terraform.tfvars.example terraform.tfvars
```

Fill in `terraform.tfvars`, then:

```bash
terraform init && terraform plan
```

```bash
terraform apply
```

Add the EIA key to Secret Manager. Terraform creates the secret but not its value, so the key never lands in state:

```bash
printf '%s' "$EIA_API_KEY" | gcloud secrets versions add eia-api-key --data-file=-
```

## Deploy the ingest job

Build and push the image (tag each build; don't reuse tags):

```bash
gcloud builds submit ingest --tag us-central1-docker.pkg.dev/$GOOGLE_CLOUD_PROJECT/grid-pipeline/ingest:v1
```

Set `ingest_image` in `terraform.tfvars` to that URI, then `terraform apply`. This creates the Cloud Run job, a scheduler service account and the hourly trigger (minute 15, UTC).

Run one small window by hand before trusting the schedule:

```bash
gcloud run jobs execute eia-ingest --region us-central1 --wait --args="--start=2024-01-01T00,--end=2024-01-01T06"
```

Then check the file landed:

```bash
gcloud storage ls -l gs://$GOOGLE_CLOUD_PROJECT-grid-raw/raw/eia/dt=2024-01-01/
```

## Local development

```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -r ingest/requirements.txt pytest ruff
```

```bash
pytest && ruff check .
```

Check what a run would do without calling anything:

```bash
python ingest/main.py --dry-run
```

```bash
python ingest/main.py --start 2024-01-01T00 --end 2024-02-01T00 --dry-run
```

## Teardown

```bash
cd terraform && terraform destroy
```

The bucket has versioning on, so `destroy` fails if it holds files. Empty it first with `gcloud storage rm -r gs://<bucket>/**` if you really want it gone.

# Grid demand pipeline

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
- [ ] Phase 2: EIA fetch (`ingest/main.py: fetch_eia`), Cloud Run job + Scheduler in Terraform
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

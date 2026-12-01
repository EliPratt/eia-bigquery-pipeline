# EIA BigQuery pipeline

Hourly US electricity demand from the EIA API, landed in GCS, loaded into BigQuery, joined with NOAA weather, modeled in dbt and forecast with BigQuery ML.

The full plan is in the Grid Demand Pipeline Plan doc.

## Layout

| Path | What it is | Built in phase |
| --- | --- | --- |
| `terraform/` | Bucket, BigQuery datasets, service account, secret, image registry, budget alert; ingest job + scheduler; `raw.eia_demand` table; dbt job + scheduler; job failure alert | 1, 2, 3, 4 |
| `terraform/schemas/` | Table schemas, shared by Terraform and checked by the ingest tests | 3 |
| `ingest/` | Cloud Run job that pulls an EIA time window, writes NDJSON to GCS and loads it into `raw.eia_demand` | 2, 3 |
| `dbt/` | Staging view, incremental `marts.fct_hourly_demand`, tests, `ref.eia_regions` and region-to-station seeds | 4, 6 |

## Status

- [x] Phase 1: Terraform applied
- [x] Phase 2: EIA fetch with paging and retries, Cloud Run job + hourly Scheduler, live since 2026-12-01
- [x] Phase 3: GCS to `raw.eia_demand` load, replace-by-file so reruns don't double rows
- [x] Phase 4: dbt staging view + incremental MERGE mart, run hourly by the `dbt-build` Cloud Run job (minute 45, UTC)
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

And that it loaded. Expect one row per region × type × hour, with every row pointing at that file:

```bash
bq query --use_legacy_sql=false 'SELECT COUNT(*) AS n_rows, COUNT(DISTINCT respondent) AS regions, MIN(period) AS first_hour, MAX(period) AS last_hour, ANY_VALUE(_source_uri) AS file FROM raw.eia_demand WHERE _window_start = "2024-01-01 00:00:00 UTC"'
```

Run the same execute command again: `n_rows` should not change. That confirms a rerun replaces the file's rows instead of adding to them.

If the load fails on an unknown field, EIA's response has a column the schema doesn't. Add it to `terraform/schemas/eia_demand.json`, `terraform apply`, and rerun.

## Run dbt

```bash
cd dbt && cp profiles.yml.example profiles.yml
```

```bash
GOOGLE_CLOUD_PROJECT=eia-grid-pipeline dbt build --profiles-dir .
```

`dbt build` loads the seeds, rebuilds `staging.stg_eia_demand`, MERGEs the last 3 days of ingest windows into `marts.fct_hourly_demand` and runs the tests. Running it twice in a row changes nothing.

The mart only re-reads recent windows. Two cases need more:

- dbt missed more than a day of runs: `dbt build --profiles-dir . --vars '{lookback_days: 30}'`
- A backfill or a manual rerun of an old window: `dbt build --profiles-dir . --full-refresh -s fct_hourly_demand`

`fct_hourly_demand` holds balancing authorities, regions and `US48` side by side. Join `ref.eia_regions` and filter on `region_type` before summing, or you double-count.

`ref.eia_regions` comes from the BAs and Regions sheets of EIA's [EIA930_Reference_Tables.xlsx](https://www.eia.gov/electricity/930-content/EIA930_Reference_Tables.xlsx). If a new region code shows up, the `relationships` tests fail; add the code from that file.

## Deploy the dbt job

The hourly run happens in the `dbt-build` Cloud Run job, 30 minutes after ingest. The image bakes in the dbt project, so any model change needs a new image. Build and push it (new tag each time):

```bash
gcloud builds submit dbt --tag us-central1-docker.pkg.dev/$GOOGLE_CLOUD_PROJECT/grid-pipeline/dbt:v1
```

Set `dbt_image` in `terraform.tfvars` to that URI, then `terraform apply`. The job runs as the pipeline service account; the profile's `oauth` method picks it up, so there is no key file.

With no args, the job runs `dbt build` and then `dbt source freshness` (see `dbt/run.sh`). It fails if either does, so a stalled ingest (`raw.eia_demand` more than 12 hours old) fails the job too.

Run it by hand:

```bash
gcloud run jobs execute dbt-build --region us-central1 --wait
```

Any args go straight to dbt instead, with no freshness check, so the catch-up and full-refresh runs above work too:

```bash
gcloud run jobs execute dbt-build --region us-central1 --wait --args="build,--full-refresh,-s,fct_hourly_demand"
```

## Alerts

Set `alert_email` in `terraform.tfvars` and `terraform apply`. Any failed execution of `eia-ingest` or `dbt-build` (after its one retry) emails that address. There's one incident per job, and it closes itself after an hour with no failures.

A single failed ingest usually needs nothing: the next run re-pulls 48 hours. Two or more in a row, or a dbt freshness error, means ingest is stuck.

## Local development

```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -r ingest/requirements.txt -r dbt/requirements.txt pytest ruff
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

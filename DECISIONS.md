# Decisions

Design choices for this pipeline and why they were made. Add an entry when you make a call that someone would otherwise have to guess at.

## Contents

1. [Batch, hourly](#1-batch-hourly)
2. [Land raw JSON in GCS first](#2-land-raw-json-in-gcs-first)
3. [MERGE on (region, period_utc)](#3-merge-on-region-period_utc)
4. [Re-pull the last 48 hours every run](#4-re-pull-the-last-48-hours-every-run)
5. [Cloud Run job for ingestion](#5-cloud-run-job-for-ingestion)
6. [dbt Core over Dataform](#6-dbt-core-over-dataform)
7. [BigQuery ML ARIMA_PLUS for forecasting](#7-bigquery-ml-arima_plus-for-forecasting)
8. [Required partition filters on stored tables](#8-required-partition-filters-on-stored-tables)

---

## 1. Batch, hourly

Decision: Batch ingestion on an hourly schedule
Why: EIA publishes hourly. Streaming would add Pub/Sub, more moving parts and more cost without making the data any fresher.
Trade-off: Data in BigQuery is up to about an hour behind EIA.
Alternatives considered: Pub/Sub with a BigQuery subscription.

## 2. Land raw JSON in GCS first

Decision: The ingest job writes API responses to GCS; BigQuery loads from there
Why: Any table can be rebuilt from the files without calling the API again, and backfills can be replayed.
Trade-off: Extra storage and one more hop.
Alternatives considered: Write straight from the job into BigQuery.

## 3. MERGE on (region, period_utc)

Decision: The demand mart is an incremental dbt model that MERGEs on region and hour
Why: EIA revises recent hours. Appending would double-count revised values.
Trade-off: MERGE scans the target partitions, which costs more than a plain INSERT.
Alternatives considered: Append-only table plus a dedupe view (cheaper writes, more expensive reads).

## 4. Re-pull the last 48 hours every run

Decision: Each hourly run requests the trailing 48 hours, not just the newest hour
Why: Picks up EIA revisions and heals short outages without a separate job.
Trade-off: About 48x more API rows than strictly new data.
Alternatives considered: A daily revision sweep as its own job.

## 5. Cloud Run job for ingestion

Decision: Ingestion runs as a Cloud Run job triggered by Cloud Scheduler
Why: Runs a container for long enough to handle backfills, and costs nothing when idle.
Trade-off: No built-in DAG view or cross-step retries.
Alternatives considered: Cloud Composer (expensive to keep running), Cloud Functions (short timeouts).

## 6. dbt Core over Dataform

Decision: Transformations in dbt Core
Why: More widely used and portable off GCP.
Trade-off: One more tool to run and host (Cloud Run or CI).
Alternatives considered: Dataform, BigQuery scheduled queries.
Status: Tentative. Revisit before phase 4.

## 7. BigQuery ML ARIMA_PLUS for forecasting

Decision: Forecast demand with a BigQuery ML ARIMA_PLUS model per region
Why: Forecasting stays in SQL next to the data, and the model handles seasonality and holidays.
Trade-off: Less control than a Python model.
Alternatives considered: Vertex AI, Prophet in a notebook.

## 8. Required partition filters on stored tables

Decision: Every stored table is date-partitioned with `require_partition_filter = true`
Why: An unfiltered query fails instead of quietly scanning all history and running up the bill.
Trade-off: Ad hoc queries always need a date filter, which is occasionally annoying.
Alternatives considered: Rely on budget alerts alone.

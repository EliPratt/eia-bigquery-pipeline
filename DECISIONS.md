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
9. [Keep the API key out of every error message](#9-keep-the-api-key-out-of-every-error-message)
10. [Offset paging with a full sort order](#10-offset-paging-with-a-full-sort-order)
11. [Load to BigQuery inside the ingest job](#11-load-to-bigquery-inside-the-ingest-job)
12. [Keep every pull in raw, replaced per file](#12-keep-every-pull-in-raw-replaced-per-file)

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

## 9. Keep the API key out of every error message

Decision: `fetch_eia` raises its own `EiaError` with the status code and offset only, re-raised `from None`; the retry adapter uses `raise_on_status=False`
Why: EIA takes the key in the query string. `requests` and urllib3 put the full URL in their error messages, and a chained traceback would print it again. Cloud Run sends all of that to Cloud Logging.
Trade-off: Errors carry less detail. To debug, reproduce the request by hand.
Alternatives considered: Scrubbing the key out of messages with a regex (easy to miss a path).

## 10. Offset paging with a full sort order

Decision: Page with `offset`/`length` (5,000 rows max per request) and sort by `period`, `respondent`, `type`
Why: Offset paging is only safe when every row has a fixed position. Without a total order, rows can shift between requests and get skipped or repeated.
Trade-off: Sorting may make EIA's queries slightly slower. If EIA publishes new rows mid-paging, a page boundary can still shift; the 48-hour re-pull and the MERGE downstream absorb that.
Alternatives considered: One request per region (no paging, but about 60x the requests per run).

## 11. Load to BigQuery inside the ingest job

Decision: The ingest job loads its own GCS file into `raw.eia_demand` right after writing it
Why: One process and one log per run. If the load fails, the job fails and Cloud Run retries the whole thing.
Trade-off: Ingest and load can't be scaled or retried separately, and the job needs BigQuery permissions as well as GCS.
Alternatives considered: GCS event to Eventarc to a separate loader (two more services to run for one file an hour); BigQuery Data Transfer Service from GCS (no code, but harder to point at one specific file).

## 12. Keep every pull in raw, replaced per file

Decision: `raw.eia_demand` keeps every row from every pull. A rerun of the same window deletes that file's rows (matched on `_window_start` and `_source_uri`) and loads them again. Partitioned by `_window_start`, columns stored as strings.
Why: The hourly 48-hour re-pull means each hour lands about 48 times. Keeping all of them gives a history of EIA's revisions for free, and staging picks the latest. Partitioning by window start puts every row of a file in one partition, so the delete reads one day of data, not the whole table. Strings keep raw exactly as EIA sent it, so a bad value fails in staging instead of rejecting the load.
Trade-off: Raw is about 48x the size of the clean data (still small). Delete then load isn't atomic: if the load fails, that file's rows are missing until the retry. GCS still has the file, so nothing is lost.
Alternatives considered: Append-only with no delete (reruns and backfills would double rows); load to a temp table and MERGE (atomic, but more code and a second table); partition expiration to cap size (not needed yet).


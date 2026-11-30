# Phase 3: the raw landing table the ingest job loads into.
# Every pull is kept (about 48 copies of each hour), which doubles as a history
# of EIA's revisions. Staging keeps the latest copy. See DECISIONS.md #12.

resource "google_bigquery_table" "eia_demand" {
  dataset_id  = google_bigquery_dataset.layers["raw"].dataset_id
  table_id    = "eia_demand"
  description = "EIA hourly region data as pulled, one row per pull. Loaded by the ingest job."

  # Rebuildable from the GCS files, so teardown shouldn't be blocked.
  deletion_protection = false

  schema = file("${path.module}/schemas/eia_demand.json")

  time_partitioning {
    type  = "DAY"
    field = "_window_start"
  }
  require_partition_filter = true

  clustering = ["respondent", "type"]
}

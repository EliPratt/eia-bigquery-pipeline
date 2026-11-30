locals {
  apis = [
    "bigquery.googleapis.com",
    "storage.googleapis.com",
    "run.googleapis.com",
    "cloudscheduler.googleapis.com",
    "secretmanager.googleapis.com",
    "artifactregistry.googleapis.com",
    "billingbudgets.googleapis.com",
  ]

  datasets = {
    raw     = "Data as loaded from GCS. Append only."
    staging = "dbt staging views: typed, deduplicated, local time added."
    marts   = "dbt marts and BigQuery ML outputs. What the dashboard reads."
    ref     = "Reference data loaded by dbt seeds."
  }
}

data "google_project" "this" {}

resource "google_project_service" "apis" {
  for_each           = toset(local.apis)
  service            = each.value
  disable_on_destroy = false
}

# --- Raw landing zone ------------------------------------------------------

resource "google_storage_bucket" "raw" {
  name                        = "${var.project_id}-grid-raw"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  # Raw files are the source of truth for rebuilds; keep old object versions.
  versioning {
    enabled = true
  }

  lifecycle_rule {
    condition {
      age = var.raw_retention_days
    }
    action {
      type          = "SetStorageClass"
      storage_class = "COLDLINE"
    }
  }

  depends_on = [google_project_service.apis]
}

# --- BigQuery ---------------------------------------------------------------

resource "google_bigquery_dataset" "layers" {
  for_each    = local.datasets
  dataset_id  = each.key
  description = each.value
  location    = var.bq_location

  depends_on = [google_project_service.apis]
}

# --- Identity -------------------------------------------------------------

resource "google_service_account" "pipeline" {
  account_id   = "grid-pipeline"
  display_name = "Grid demand pipeline (ingest + dbt)"
}

resource "google_storage_bucket_iam_member" "pipeline_raw_writer" {
  bucket = google_storage_bucket.raw.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.pipeline.email}"
}

resource "google_project_iam_member" "pipeline_bq_jobs" {
  project = var.project_id
  role    = "roles/bigquery.jobUser"
  member  = "serviceAccount:${google_service_account.pipeline.email}"
}

resource "google_bigquery_dataset_iam_member" "pipeline_bq_editor" {
  for_each   = google_bigquery_dataset.layers
  dataset_id = each.value.dataset_id
  role       = "roles/bigquery.dataEditor"
  member     = "serviceAccount:${google_service_account.pipeline.email}"
}

# --- Secrets --------------------------------------------------------------
# Terraform creates the secret but never its value, so the key stays out of
# state. Add it once with:
#   printf '%s' "$EIA_API_KEY" | gcloud secrets versions add eia-api-key --data-file=-

resource "google_secret_manager_secret" "eia_api_key" {
  secret_id = "eia-api-key"

  replication {
    auto {}
  }

  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_iam_member" "pipeline_reads_key" {
  secret_id = google_secret_manager_secret.eia_api_key.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.pipeline.email}"
}

# --- Container registry (images pushed in phase 2) ------------------------

resource "google_artifact_registry_repository" "images" {
  repository_id = "grid-pipeline"
  location      = var.region
  format        = "DOCKER"

  depends_on = [google_project_service.apis]
}

# --- Cost guardrail -------------------------------------------------------

resource "google_billing_budget" "monthly" {
  billing_account = var.billing_account_id
  display_name    = "grid-demand-pipeline monthly"

  budget_filter {
    projects = ["projects/${data.google_project.this.number}"]
  }

  amount {
    specified_amount {
      currency_code = "USD"
      units         = tostring(var.budget_amount_usd)
    }
  }

  threshold_rules {
    threshold_percent = 0.5
  }
  threshold_rules {
    threshold_percent = 0.9
  }
  threshold_rules {
    threshold_percent = 1.0
  }

  depends_on = [google_project_service.apis]
}

# Phase 2 adds: google_cloud_run_v2_job (ingest) and google_cloud_scheduler_job.

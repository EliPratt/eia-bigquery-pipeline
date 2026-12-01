# Phase 2: the ingest job and its hourly trigger.
# Created only once ingest_image is set, so phase 1 can be applied before any
# image exists. Build and push the image first (see README), then set it.

locals {
  ingest_enabled = var.ingest_image != ""
}

resource "google_cloud_run_v2_job" "ingest" {
  count               = local.ingest_enabled ? 1 : 0
  name                = "eia-ingest"
  location            = var.region
  deletion_protection = false

  template {
    task_count = 1

    template {
      service_account = google_service_account.pipeline.email
      timeout         = "3600s" # backfill chunks can take a while at 5,000 rows per page
      max_retries     = 1

      containers {
        image = var.ingest_image

        env {
          name  = "RAW_BUCKET"
          value = google_storage_bucket.raw.name
        }

        env {
          name = "EIA_API_KEY"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.eia_api_key.secret_id
              version = "latest"
            }
          }
        }

        resources {
          limits = {
            cpu    = "1"
            memory = "2Gi" # a monthly backfill window peaks near 500 MB in memory
          }
        }
      }
    }
  }

  depends_on = [google_secret_manager_secret_iam_member.pipeline_reads_key]
}

# Scheduler runs as its own identity that can only start the pipeline's jobs
# (this one and dbt-build in dbt.tf).
resource "google_service_account" "scheduler" {
  account_id   = "grid-scheduler"
  display_name = "Triggers the pipeline's Cloud Run jobs"
}

resource "google_cloud_run_v2_job_iam_member" "scheduler_runs_ingest" {
  count    = local.ingest_enabled ? 1 : 0
  name     = google_cloud_run_v2_job.ingest[0].name
  location = var.region
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.scheduler.email}"
}

resource "google_cloud_scheduler_job" "ingest_hourly" {
  count     = local.ingest_enabled ? 1 : 0
  name      = "eia-ingest-hourly"
  region    = var.region
  schedule  = var.ingest_schedule
  time_zone = "Etc/UTC"

  retry_config {
    retry_count = 1
  }

  # No args: the job pulls the trailing 48 hours.
  http_target {
    http_method = "POST"
    uri         = "https://run.googleapis.com/v2/projects/${var.project_id}/locations/${var.region}/jobs/${google_cloud_run_v2_job.ingest[0].name}:run"

    oauth_token {
      service_account_email = google_service_account.scheduler.email
      scope                 = "https://www.googleapis.com/auth/cloud-platform"
    }
  }

  depends_on = [google_cloud_run_v2_job_iam_member.scheduler_runs_ingest]
}

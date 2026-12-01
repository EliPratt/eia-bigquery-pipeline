# Phase 4: the dbt job and its hourly trigger.
# Created only once dbt_image is set, same as the ingest job.
#
# It runs on its own schedule, 30 minutes after ingest, with no direct link
# between the two. The mart re-reads 3 days of ingest windows each run, so a
# slow or failed ingest is picked up by the next dbt run.

locals {
  dbt_enabled = var.dbt_image != ""
}

resource "google_cloud_run_v2_job" "dbt" {
  count               = local.dbt_enabled ? 1 : 0
  name                = "dbt-build"
  location            = var.region
  deletion_protection = false

  template {
    task_count = 1

    template {
      # Same identity as ingest: already has jobUser and dataEditor on every dataset.
      service_account = google_service_account.pipeline.email
      timeout         = "1800s" # an hourly build takes under a minute; a --full-refresh more
      max_retries     = 1       # dbt build is idempotent, so a retry is safe

      containers {
        image = var.dbt_image

        env {
          name  = "GOOGLE_CLOUD_PROJECT"
          value = var.project_id
        }

        resources {
          limits = {
            cpu    = "1"
            memory = "1Gi"
          }
        }
      }
    }
  }
}

resource "google_cloud_run_v2_job_iam_member" "scheduler_runs_dbt" {
  count    = local.dbt_enabled ? 1 : 0
  name     = google_cloud_run_v2_job.dbt[0].name
  location = var.region
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.scheduler.email}"
}

resource "google_cloud_scheduler_job" "dbt_hourly" {
  count     = local.dbt_enabled ? 1 : 0
  name      = "dbt-build-hourly"
  region    = var.region
  schedule  = var.dbt_schedule
  time_zone = "Etc/UTC"

  retry_config {
    retry_count = 1
  }

  # No args: the image's default command, dbt build.
  http_target {
    http_method = "POST"
    uri         = "https://run.googleapis.com/v2/projects/${var.project_id}/locations/${var.region}/jobs/${google_cloud_run_v2_job.dbt[0].name}:run"

    oauth_token {
      service_account_email = google_service_account.scheduler.email
      scope                 = "https://www.googleapis.com/auth/cloud-platform"
    }
  }

  depends_on = [google_cloud_run_v2_job_iam_member.scheduler_runs_dbt]
}

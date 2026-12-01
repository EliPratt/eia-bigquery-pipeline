# Email when a pipeline job fails.
#
# Covers both Cloud Run jobs. A failed execution means the job's one retry
# also failed. dbt-build also fails when raw.eia_demand is more than 12 hours
# stale (dbt source freshness), so a stalled ingest alerts here too.
#
# One incident per job; it closes itself once an hour passes with no failures.
# A single failed ingest heals on the next run (it re-pulls 48h), so expect
# the odd alert that needs no action.

resource "google_monitoring_notification_channel" "email" {
  count        = var.alert_email != "" ? 1 : 0
  display_name = "Pipeline alerts"
  type         = "email"

  labels = {
    email_address = var.alert_email
  }

  depends_on = [google_project_service.apis]
}

resource "google_monitoring_alert_policy" "job_failed" {
  count        = var.alert_email != "" ? 1 : 0
  display_name = "Pipeline job failed"
  combiner     = "OR"

  conditions {
    display_name = "Cloud Run job execution failed"

    condition_threshold {
      filter          = "resource.type = \"cloud_run_job\" AND metric.type = \"run.googleapis.com/job/completed_execution_count\" AND metric.labels.result = \"failed\""
      comparison      = "COMPARISON_GT"
      threshold_value = 0
      duration        = "0s"

      aggregations {
        alignment_period     = "3600s"
        per_series_aligner   = "ALIGN_DELTA"
        cross_series_reducer = "REDUCE_SUM"
        group_by_fields      = ["resource.label.job_name"]
      }

      trigger {
        count = 1
      }
    }
  }

  documentation {
    mime_type = "text/markdown"
    content   = <<-EOT
      A pipeline Cloud Run job failed, after its retry.

      - **eia-ingest**: check the execution logs. An EIA outage heals on the next run. For longer gaps, run a backfill window (README, "Deploy the ingest job").
      - **dbt-build**: the logs say whether `dbt build` or `dbt source freshness` failed. A freshness error means ingest has loaded nothing for 12 hours, so look at eia-ingest first.

      `gcloud run jobs executions list --job <job> --region ${var.region}`
    EOT
  }

  alert_strategy {
    auto_close = "3600s"
  }

  notification_channels = [google_monitoring_notification_channel.email[0].id]
}

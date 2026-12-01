variable "project_id" {
  description = "GCP project ID to deploy into."
  type        = string
}

variable "region" {
  description = "Region for Cloud Run, Scheduler and the GCS bucket."
  type        = string
  default     = "us-central1"
}

variable "bq_location" {
  description = "BigQuery dataset location. Must be US to join bigquery-public-data.ghcn_d."
  type        = string
  default     = "US"
}

variable "billing_account_id" {
  description = "Billing account ID (XXXXXX-XXXXXX-XXXXXX) for the budget alert."
  type        = string
}

variable "budget_amount_usd" {
  description = "Monthly budget that triggers alert emails at 50%, 90% and 100%."
  type        = number
  default     = 10
}

variable "ingest_image" {
  description = "Full image URI for the ingest job. Leave empty until the image is pushed."
  type        = string
  default     = ""
}

variable "ingest_schedule" {
  description = "Cron (UTC) for the ingest job. Minute 15 gives EIA time to publish the hour."
  type        = string
  default     = "15 * * * *"
}

variable "dbt_image" {
  description = "Full image URI for the dbt job. Leave empty until the image is pushed."
  type        = string
  default     = ""
}

variable "dbt_schedule" {
  description = "Cron (UTC) for the dbt job. Minute 45 gives the minute-15 ingest time to load."
  type        = string
  default     = "45 * * * *"
}

variable "alert_email" {
  description = "Email for pipeline job failure alerts. Leave empty to skip the alert."
  type        = string
  default     = ""
}

variable "raw_retention_days" {
  description = "Days before raw files move to Coldline storage."
  type        = number
  default     = 90
}

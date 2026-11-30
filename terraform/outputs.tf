output "raw_bucket" {
  value = google_storage_bucket.raw.name
}

output "pipeline_service_account" {
  value = google_service_account.pipeline.email
}

output "image_repo" {
  value = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.images.repository_id}"
}

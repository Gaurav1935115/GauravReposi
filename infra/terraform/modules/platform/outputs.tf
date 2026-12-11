output "api_url" {
  value = google_cloud_run_v2_service.api.uri
}

output "web_url" {
  value = google_cloud_run_v2_service.web.uri
}

output "runtime_service_account" {
  value       = google_service_account.runtime.email
  description = "Grant this roles/secretmanager.secretAccessor on any external_secret_ids in their own project."
}

output "artifact_registry" {
  value = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.mos.repository_id}"
}

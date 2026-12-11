# Runtime identities. No JSON keys anywhere: Cloud Run runs as these accounts.

resource "google_service_account" "runtime" {
  project      = var.project_id
  account_id   = "mos-runtime"
  display_name = "Marketing OS API / worker / migrations"
}

resource "google_service_account" "web" {
  project      = var.project_id
  account_id   = "mos-web"
  display_name = "Marketing OS web front end (no data access)"
}

resource "google_project_iam_member" "runtime" {
  for_each = toset([
    "roles/cloudsql.client",
    "roles/bigquery.jobUser",
    "roles/bigquery.dataEditor", # raw_* datasets written by connectors
    "roles/logging.logWriter",
  ])
  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.runtime.email}"
}

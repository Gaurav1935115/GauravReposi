# App secrets live in Secret Manager; Cloud Run injects them as env vars at start-up.
# Generated values are also held in Terraform state, which is in a private, versioned GCS bucket.

resource "random_password" "session" {
  length  = 64
  special = false
}

resource "random_password" "pii" {
  length  = 64
  special = false
}

locals {
  db_url = format(
    "postgresql+asyncpg://%s:%s@/%s?host=/cloudsql/%s",
    google_sql_user.mos.name,
    random_password.db.result,
    google_sql_database.mos.name,
    google_sql_database_instance.mos.connection_name,
  )
  app_secrets = {
    "mos-database-url"   = local.db_url
    "mos-session-secret" = random_password.session.result
    "mos-pii-hash-key"   = random_password.pii.result
  }
}

resource "google_secret_manager_secret" "app" {
  for_each  = local.app_secrets
  project   = var.project_id
  secret_id = each.key
  labels    = local.labels
  replication {
    auto {}
  }
  depends_on = [google_project_service.enabled]
}

resource "google_secret_manager_secret_version" "app" {
  for_each    = local.app_secrets
  secret      = google_secret_manager_secret.app[each.key].id
  secret_data = each.value
}

resource "google_secret_manager_secret_iam_member" "runtime" {
  for_each  = local.app_secrets
  project   = var.project_id
  secret_id = google_secret_manager_secret.app[each.key].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.runtime.email}"
}

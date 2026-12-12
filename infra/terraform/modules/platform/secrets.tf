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

# "Connect with Google" for Search Console (a workaround for Google refusing new service accounts as
# Search Console users). The OAuth client secret of the sign-in client is added by hand
# (README: Search Console via Google sign-in); the app adds one version per connected Google account
# to gsc_tokens, holding that account's read-only refresh token. Neither value is in Terraform state.
resource "google_secret_manager_secret" "oauth_client" {
  project   = var.project_id
  secret_id = "mos-google-oauth-client-secret"
  labels    = local.labels
  replication {
    auto {}
  }
  depends_on = [google_project_service.enabled]
}

resource "google_secret_manager_secret" "gsc_tokens" {
  project   = var.project_id
  secret_id = "mos-gsc-oauth-tokens"
  labels    = local.labels
  replication {
    auto {}
  }
  depends_on = [google_project_service.enabled]
}

resource "google_secret_manager_secret_iam_member" "oauth_client_runtime" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.oauth_client.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.runtime.email}"
}

resource "google_secret_manager_secret_iam_member" "gsc_tokens_runtime" {
  for_each  = toset(["roles/secretmanager.secretAccessor", "roles/secretmanager.secretVersionAdder"])
  project   = var.project_id
  secret_id = google_secret_manager_secret.gsc_tokens.secret_id
  role      = each.value
  member    = "serviceAccount:${google_service_account.runtime.email}"
}

# Claude API key for the AI gateway (Action Centre explanations). Created empty; the key is added by
# hand as a new version (README: AI provider key). Its value never enters Terraform state.
resource "google_secret_manager_secret" "anthropic_api_key" {
  project   = var.project_id
  secret_id = "mos-anthropic-api-key"
  labels    = local.labels
  replication {
    auto {}
  }
  # The staging secret was created by hand (see envs/staging import). Replication can't change in
  # place, so a different setting there must never make Terraform replace the secret and its key.
  lifecycle {
    ignore_changes  = [replication]
    prevent_destroy = true
  }
  depends_on = [google_project_service.enabled]
}

resource "google_secret_manager_secret_iam_member" "anthropic_api_key_runtime" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.anthropic_api_key.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.runtime.email}"
}

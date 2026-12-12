locals {
  api_name = "mos-api"
  web_name = "mos-web"

  plain_env = {
    MOS_ENV                  = var.env
    MOS_GCP_PROJECT          = var.project_id
    MOS_BIGQUERY_LOCATION    = var.bigquery_location
    MOS_SINK                 = "bigquery"
    MOS_OIDC_CLIENT_ID       = var.oidc_client_id
    MOS_OIDC_ALLOWED_DOMAINS = jsonencode(var.allowed_domains)
    MOS_REDIS_URL            = "redis://${google_redis_instance.mos.host}:${google_redis_instance.mos.port}/0"

    # References only (no values): the OAuth client secret is added by hand; refresh tokens by the app.
    MOS_GOOGLE_OAUTH_CLIENT_SECRET_REF = "gsm:${google_secret_manager_secret.oauth_client.id}/versions/latest"
    MOS_GSC_TOKEN_SECRET               = google_secret_manager_secret.gsc_tokens.id
    MOS_ANTHROPIC_API_KEY_REF          = "gsm:${google_secret_manager_secret.anthropic_api_key.id}/versions/latest"
  }
  secret_env = {
    MOS_DATABASE_URL   = "mos-database-url"
    MOS_SESSION_SECRET = "mos-session-secret"
    MOS_PII_HASH_KEY   = "mos-pii-hash-key"
  }
}

resource "google_cloud_run_v2_service" "api" {
  project             = var.project_id
  name                = local.api_name
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL" # Shopify webhooks and the web proxy call it
  deletion_protection = var.deletion_protection
  labels              = local.labels

  template {
    service_account = google_service_account.runtime.email
    scaling {
      min_instance_count = 0
      max_instance_count = 3
    }
    vpc_access {
      egress = "PRIVATE_RANGES_ONLY"
      network_interfaces {
        network    = google_compute_network.mos.id
        subnetwork = google_compute_subnetwork.run.id
      }
    }
    volumes {
      name = "cloudsql"
      cloud_sql_instance {
        instances = [google_sql_database_instance.mos.connection_name]
      }
    }
    containers {
      image = var.api_image
      ports {
        container_port = 8000
      }
      resources {
        limits = { cpu = "1", memory = "1Gi" }
      }
      dynamic "env" {
        for_each = local.plain_env
        content {
          name  = env.key
          value = env.value
        }
      }
      env {
        name  = "MOS_BOOTSTRAP_OWNER_EMAIL"
        value = var.bootstrap_owner_email
      }
      dynamic "env" {
        for_each = local.secret_env
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.app[env.value].secret_id
              version = "latest"
            }
          }
        }
      }
      volume_mounts {
        name       = "cloudsql"
        mount_path = "/cloudsql"
      }
      startup_probe {
        http_get {
          path = "/healthz"
        }
      }
    }
  }

  depends_on = [google_secret_manager_secret_iam_member.runtime, google_secret_manager_secret_version.app]
}

resource "google_cloud_run_v2_service_iam_member" "api_public" {
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.api.name
  role     = "roles/run.invoker"
  member   = "allUsers" # app-level auth (sessions, CSRF, HMAC webhooks) protects every route
}

resource "google_cloud_run_v2_service" "web" {
  project             = var.project_id
  name                = local.web_name
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = var.deletion_protection
  labels              = local.labels

  template {
    service_account = google_service_account.web.email
    scaling {
      min_instance_count = 0
      max_instance_count = 3
    }
    containers {
      image = var.web_image
      ports {
        container_port = 3000
      }
      resources {
        limits = { cpu = "1", memory = "512Mi" }
      }
    }
  }
}

resource "google_cloud_run_v2_service_iam_member" "web_public" {
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.web.name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# Celery worker with embedded beat (one instance, so the schedule runs once).
resource "google_cloud_run_v2_worker_pool" "worker" {
  project             = var.project_id
  name                = "mos-worker"
  location            = var.region
  deletion_protection = var.deletion_protection
  labels              = local.labels

  scaling {
    scaling_mode          = "MANUAL"
    manual_instance_count = 1
  }

  template {
    service_account = google_service_account.runtime.email
    vpc_access {
      egress = "PRIVATE_RANGES_ONLY"
      network_interfaces {
        network    = google_compute_network.mos.id
        subnetwork = google_compute_subnetwork.run.id
      }
    }
    volumes {
      name = "cloudsql"
      cloud_sql_instance {
        instances = [google_sql_database_instance.mos.connection_name]
      }
    }
    containers {
      image   = var.api_image
      command = ["celery"]
      args = [
        "-A", "mos.worker.celery_app", "worker", "-B",
        "--schedule", "/tmp/celerybeat-schedule", "--concurrency", "2", "--loglevel", "INFO",
      ]
      resources {
        limits = { cpu = "1", memory = "1Gi" }
      }
      dynamic "env" {
        for_each = local.plain_env
        content {
          name  = env.key
          value = env.value
        }
      }
      dynamic "env" {
        for_each = local.secret_env
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.app[env.value].secret_id
              version = "latest"
            }
          }
        }
      }
      volume_mounts {
        name       = "cloudsql"
        mount_path = "/cloudsql"
      }
    }
  }

  instance_splits {
    type    = "INSTANCE_SPLIT_ALLOCATION_TYPE_LATEST"
    percent = 100
  }

  depends_on = [google_secret_manager_secret_iam_member.runtime, google_secret_manager_secret_version.app]
}

# Run after every deploy: `gcloud run jobs execute mos-migrate --wait`.
resource "google_cloud_run_v2_job" "migrate" {
  project             = var.project_id
  name                = "mos-migrate"
  location            = var.region
  deletion_protection = var.deletion_protection
  labels              = local.labels

  template {
    task_count = 1
    template {
      service_account = google_service_account.runtime.email
      max_retries     = 0
      volumes {
        name = "cloudsql"
        cloud_sql_instance {
          instances = [google_sql_database_instance.mos.connection_name]
        }
      }
      containers {
        image   = var.api_image
        command = ["alembic"]
        args    = ["upgrade", "head"]
        env {
          name  = "MOS_ENV"
          value = var.env
        }
        env {
          name = "MOS_DATABASE_URL"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.app["mos-database-url"].secret_id
              version = "latest"
            }
          }
        }
        volume_mounts {
          name       = "cloudsql"
          mount_path = "/cloudsql"
        }
      }
    }
  }

  depends_on = [google_secret_manager_secret_iam_member.runtime, google_secret_manager_secret_version.app]
}

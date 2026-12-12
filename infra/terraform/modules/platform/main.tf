locals {
  services = [
    "run.googleapis.com",
    "artifactregistry.googleapis.com",
    "sqladmin.googleapis.com",
    "redis.googleapis.com",
    "secretmanager.googleapis.com",
    "bigquery.googleapis.com",
    "compute.googleapis.com",
    "iam.googleapis.com",
    "cloudscheduler.googleapis.com",
    "searchconsole.googleapis.com", # quota project for "Connect with Google" Search Console reads
  ]
  labels = { app = "marketing-os", env = var.env }
}

resource "google_project_service" "enabled" {
  for_each           = toset(local.services)
  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

resource "google_artifact_registry_repository" "mos" {
  project       = var.project_id
  location      = var.region
  repository_id = "mos"
  format        = "DOCKER"
  description   = "Marketing OS container images"
  labels        = local.labels

  cleanup_policies {
    id     = "keep-recent"
    action = "KEEP"
    most_recent_versions {
      keep_count = 20
    }
  }
  cleanup_policies {
    id     = "delete-old"
    action = "DELETE"
    condition {
      older_than = "2592000s" # 30 days
    }
  }

  depends_on = [google_project_service.enabled]
}

# ---- Network: private path from Cloud Run (Direct VPC egress) to Redis ---------------------------
resource "google_compute_network" "mos" {
  project                 = var.project_id
  name                    = "mos"
  auto_create_subnetworks = false
  depends_on              = [google_project_service.enabled]
}

resource "google_compute_subnetwork" "run" {
  project                  = var.project_id
  name                     = "mos-run-${var.region}"
  region                   = var.region
  network                  = google_compute_network.mos.id
  ip_cidr_range            = "10.10.0.0/24"
  private_ip_google_access = true
}

# ---- Postgres (app state: users, roles, connections, sync runs, audit) ----------------------------
resource "random_password" "db" {
  length  = 32
  special = false
}

resource "google_sql_database_instance" "mos" {
  project             = var.project_id
  name                = "mos-${var.env}"
  region              = var.region
  database_version    = "POSTGRES_16"
  deletion_protection = var.deletion_protection

  settings {
    tier              = var.db_tier
    edition           = "ENTERPRISE"
    availability_type = "ZONAL"
    disk_autoresize   = true
    disk_size         = 10
    user_labels       = local.labels

    backup_configuration {
      enabled                        = true
      point_in_time_recovery_enabled = true
      start_time                     = "20:30" # 02:00 IST
    }

    # Public IP with no authorised networks: only the Cloud SQL connector (IAM-checked) can reach it.
    ip_configuration {
      ipv4_enabled = true
      ssl_mode     = "ENCRYPTED_ONLY"
    }
  }

  depends_on = [google_project_service.enabled]
}

resource "google_sql_database" "mos" {
  project  = var.project_id
  instance = google_sql_database_instance.mos.name
  name     = "mos"
}

resource "google_sql_user" "mos" {
  project  = var.project_id
  instance = google_sql_database_instance.mos.name
  name     = "mos"
  password = random_password.db.result
}

# ---- Redis (Celery broker + cache) --------------------------------------------------------------
resource "google_redis_instance" "mos" {
  project            = var.project_id
  name               = "mos-${var.env}"
  region             = var.region
  tier               = "BASIC"
  memory_size_gb     = var.redis_memory_gb
  redis_version      = "REDIS_7_2"
  authorized_network = google_compute_network.mos.id
  labels             = local.labels
  depends_on         = [google_project_service.enabled]
}

# ---- BigQuery raw layer (one dataset per source; dbt builds staging/marts on top) ------------------
resource "google_bigquery_dataset" "raw" {
  for_each    = toset(var.raw_sources)
  project     = var.project_id
  dataset_id  = "raw_${each.value}"
  location    = var.bigquery_location
  description = "Raw ${each.value} rows as loaded by the connector (JSON payload, partitioned by ingest time)."
  labels      = merge(local.labels, { layer = "raw" })
  depends_on  = [google_project_service.enabled]
}

# Created up front (same schema the sink uses) so dbt's sources exist before a connector's first sync; a
# missing source table would fail every `dbt build`.
locals {
  raw_tables = toset([
    "fx.ecb_rates", "search_console.site_daily", "search_console.page_query_daily", "dataforseo.serp_rank_daily",
  ])
}

moved {
  from = google_bigquery_table.fx_ecb_rates
  to   = google_bigquery_table.raw_table["fx.ecb_rates"]
}

resource "google_bigquery_table" "raw_table" {
  for_each            = local.raw_tables
  project             = var.project_id
  dataset_id          = google_bigquery_dataset.raw[split(".", each.value)[0]].dataset_id
  table_id            = split(".", each.value)[1]
  deletion_protection = var.deletion_protection
  labels              = merge(local.labels, { layer = "raw" })

  time_partitioning {
    type  = "DAY"
    field = "_ingested_at"
  }

  schema = jsonencode([
    { name = "_brand", type = "STRING", mode = "REQUIRED" },
    { name = "_sync_run_id", type = "STRING", mode = "REQUIRED" },
    { name = "_ingested_at", type = "TIMESTAMP", mode = "REQUIRED" },
    { name = "id", type = "STRING", mode = "NULLABLE" },
    { name = "updated_at", type = "TIMESTAMP", mode = "NULLABLE" },
    { name = "payload", type = "JSON", mode = "NULLABLE" },
  ])
}

# Warehouse transforms: `dbt build` (models + tests) as a Cloud Run job, run hourly by Cloud Scheduler.
# Reads raw_* in this project and the GA4 / Google Ads exports in the source project (cross-project
# dataViewer grant, applied by hand: see infra/terraform/README.md), writes mos_stg / mos_marts here.

resource "google_cloud_run_v2_job" "dbt" {
  project             = var.project_id
  name                = "mos-dbt"
  location            = var.region
  deletion_protection = var.deletion_protection
  labels              = local.labels

  template {
    task_count = 1
    template {
      service_account = google_service_account.runtime.email
      max_retries     = 1
      timeout         = "1800s"
      containers {
        image = var.dbt_image
        args  = ["build"]
        env {
          name  = "MOS_BQ_PROJECT"
          value = var.project_id
        }
        resources {
          limits = { cpu = "1", memory = "1Gi" }
        }
      }
    }
  }

  depends_on = [google_project_service.enabled]
}

resource "google_service_account" "scheduler" {
  project      = var.project_id
  account_id   = "mos-scheduler"
  display_name = "Marketing OS Cloud Scheduler (starts jobs only)"
}

resource "google_cloud_run_v2_job_iam_member" "dbt_scheduler" {
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_job.dbt.name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.scheduler.email}"
}

resource "google_cloud_scheduler_job" "dbt" {
  project     = var.project_id
  name        = "mos-dbt"
  region      = var.region
  schedule    = var.dbt_schedule
  time_zone   = "Asia/Kolkata"
  description = "Run dbt build (warehouse models and tests)."

  http_target {
    http_method = "POST"
    uri         = "https://run.googleapis.com/v2/projects/${var.project_id}/locations/${var.region}/jobs/${google_cloud_run_v2_job.dbt.name}:run"
    oauth_token {
      service_account_email = google_service_account.scheduler.email
    }
  }

  retry_config {
    retry_count = 0
  }

  depends_on = [google_cloud_run_v2_job_iam_member.dbt_scheduler, google_project_service.enabled]
}

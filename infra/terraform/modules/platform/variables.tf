variable "project_id" {
  type        = string
  description = "GCP project the platform runs in."
}

variable "env" {
  type        = string
  description = "staging or prod. Sets MOS_ENV (dev login is disabled in both)."
  validation {
    condition     = contains(["staging", "prod"], var.env)
    error_message = "env must be staging or prod."
  }
}

variable "region" {
  type        = string
  default     = "asia-south1"
  description = "Region for Cloud Run, Cloud SQL and Redis."
}

variable "bigquery_location" {
  type        = string
  default     = "US"
  description = "Must match the GA4 / Google Ads export datasets so dbt can join them (they are in US)."
}

variable "api_image" {
  type        = string
  description = "Full image reference for apps/api (API, worker and migration job)."
}

variable "web_image" {
  type        = string
  description = "Full image reference for apps/web."
}

variable "dbt_image" {
  type        = string
  description = "Full image reference for warehouse/dbt (the mos-dbt job)."
}

variable "dbt_schedule" {
  type        = string
  description = "Cron (Asia/Kolkata) for the mos-dbt job."
  default     = "20 * * * *"
}

variable "oidc_client_id" {
  type        = string
  default     = ""
  description = "Google OAuth web client ID for Workspace sign-in. Empty = sign-in unavailable."
}

variable "allowed_domains" {
  type        = list(string)
  default     = ["matrix.in", "etravelsim.com"]
  description = "Google Workspace domains allowed to sign in."
}

variable "bootstrap_owner_email" {
  type        = string
  default     = ""
  sensitive   = true
  description = "First sign-in by this address becomes owner. Passed from a GitHub Actions variable, not committed."
}

variable "db_tier" {
  type    = string
  default = "db-f1-micro"
}

variable "redis_memory_gb" {
  type    = number
  default = 1
}

variable "deletion_protection" {
  type        = bool
  default     = true
  description = "Protects Cloud SQL and Cloud Run from terraform destroy."
}

variable "raw_sources" {
  type        = list(string)
  default     = ["shopify", "fx", "search_console", "dataforseo"]
  description = "Connector sources that get a raw_<source> BigQuery dataset."
}

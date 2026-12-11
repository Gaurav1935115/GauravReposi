variable "project_id" {
  type    = string
  default = "marketing-os-staging-517405"
}

variable "region" {
  type    = string
  default = "asia-south1"
}

variable "api_image" {
  type = string
}

variable "web_image" {
  type = string
}

variable "oidc_client_id" {
  type    = string
  default = ""
}

variable "bootstrap_owner_email" {
  type      = string
  default   = ""
  sensitive = true
}

variable "dbt_image" {
  type = string
}

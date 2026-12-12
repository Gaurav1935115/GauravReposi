# Staging: marketing-os-staging-517405. Applied by .github/workflows/deploy-staging.yml through
# Workload Identity Federation (service account github-deployer, no JSON keys).

terraform {
  backend "gcs" {
    bucket = "marketing-os-staging-517405-tfstate"
    prefix = "staging"
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

module "platform" {
  source                = "../../modules/platform"
  project_id            = var.project_id
  env                   = "staging"
  region                = var.region
  api_image             = var.api_image
  web_image             = var.web_image
  dbt_image             = var.dbt_image
  oidc_client_id        = var.oidc_client_id
  bootstrap_owner_email = var.bootstrap_owner_email
  # Staging can be torn down and rebuilt; production keeps protection on.
  deletion_protection = false
}

# The Shopify app client secret lives in the production project (visa-xo3lly). The staging runtime
# reads it there; grant once in visa-xo3lly (see infra/terraform/README.md):
#   gcloud secrets add-iam-policy-binding shopify-app-client-secret --project=visa-xo3lly \
#     --member=serviceAccount:<runtime_service_account> --role=roles/secretmanager.secretAccessor

# The Claude key secret was created by hand before Terraform's first apply of it (12 Dec 2026);
# adopt it instead of failing with "already exists". Its versions (the key) stay outside Terraform.
import {
  to = module.platform.google_secret_manager_secret.anthropic_api_key
  id = "projects/${var.project_id}/secrets/mos-anthropic-api-key"
}

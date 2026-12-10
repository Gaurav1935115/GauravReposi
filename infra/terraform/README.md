# Infrastructure (Google Cloud)
Terraform modules arrive once the staging/prod GCP projects exist (credential C2). Planned resources:
Cloud Run (web, api), worker runtime (Cloud Run worker pool or MIG), Cloud SQL Postgres 16 (private IP, PITR),
Memorystore Redis, Secret Manager, Artifact Registry, BigQuery datasets, Cloud Scheduler watchdog,
HTTPS LB + Cloud Armor, Workload Identity Federation for GitHub Actions deploys (no JSON keys).

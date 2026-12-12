# Infrastructure (Google Cloud)

```
modules/platform   Cloud Run (api, web), worker pool (Celery + beat), migration job, Cloud SQL Postgres 16,
                   Memorystore Redis, VPC for Direct VPC egress, Secret Manager app secrets, Artifact Registry,
                   runtime service accounts, mos-dbt job + hourly Cloud Scheduler trigger
envs/staging       marketing-os-staging-517405, state in gs://marketing-os-staging-517405-tfstate
```

Production (`visa-xo3lly`) gets an `envs/prod` once staging has run cleanly.

## How deploys work
`.github/workflows/deploy-staging.yml` runs on every push to `main` (and on demand) **only when the repository
variable `STAGING_DEPLOY_ENABLED` is `true`**. It authenticates through Workload Identity Federation (pool `github`,
provider `github-repo`, limited to this repository) as `github-deployer@marketing-os-staging-517405`, then:

1. applies the API enablement and Artifact Registry repo,
2. builds and pushes `api` and `web` images tagged with the commit SHA,
3. runs `terraform apply`,
4. runs the `mos-migrate` Cloud Run job (`alembic upgrade head`),
5. checks `/ready` on the API, `/login` on the web app, and that the web app's `/api` proxy reaches the API.
   (Cloud Run's front end answers `/healthz` itself with a 404, so public checks use `/health` and `/ready`.)

Repository variables (Settings → Secrets and variables → Actions → Variables; none are secrets):

| Variable | Purpose |
|---|---|
| `STAGING_DEPLOY_ENABLED` | `true` turns deploys on |
| `BOOTSTRAP_OWNER_EMAIL` | first sign-in by this address becomes owner |
| `OIDC_CLIENT_ID` | Google Workspace OAuth web client ID (empty: sign-in unavailable) |

## One-time bootstrap (done 2026-12-11)
Project created with billing; `github-deployer` service account, WIF pool/provider and the state bucket were created
from Cloud Shell. The deployer holds admin roles **in the staging project only**.

## Cross-project secret: Shopify app client secret
The Shopify Dev Dashboard app's client secret is stored once, in `visa-xo3lly`. After the first staging deploy, let the
staging runtime read it (run in Cloud Shell as a visa-xo3lly owner):

```bash
gcloud secrets add-iam-policy-binding shopify-app-client-secret --project=visa-xo3lly \
  --member=serviceAccount:mos-runtime@marketing-os-staging-517405.iam.gserviceaccount.com \
  --role=roles/secretmanager.secretAccessor
```

Connections then use `secret_ref = gsm:projects/visa-xo3lly/secrets/shopify-app-client-secret/versions/latest`.

DataForSEO (keyword rankings) reads its API login and password the same way:

```bash
for s in dataforseo-login dataforseo-password; do
  gcloud secrets add-iam-policy-binding "$s" --project=visa-xo3lly \
    --member=serviceAccount:mos-runtime@marketing-os-staging-517405.iam.gserviceaccount.com \
    --role=roles/secretmanager.secretAccessor
done
```

The connection uses `login_ref = gsm:projects/visa-xo3lly/secrets/dataforseo-login/versions/latest` and
`secret_ref = gsm:projects/visa-xo3lly/secrets/dataforseo-password/versions/latest`.

## Search Console via Google sign-in ("Connect with Google")

Google currently refuses to add new service accounts (mos-runtime) as Search Console users, so a brand
manager connects with their own Google account instead (read-only). One-time setup, in the staging project:

1. **OAuth client redirect URI.** Google Cloud console › APIs & Services › Credentials › the web client
   used for sign-in (`211682635194-0oo1…`) › Authorised redirect URIs › add
   `https://mos-web-nr6w6wljhq-el.a.run.app/integrations/google/callback` › Save.
2. **Client secret.** On the same client, copy the client secret, then in Cloud Shell:
   ```sh
   printf '%s' 'PASTE-CLIENT-SECRET' | gcloud secrets versions add mos-google-oauth-client-secret \
     --project=marketing-os-staging-517405 --data-file=-
   ```
   (`printf`, not `echo`, so no newline is stored.) Terraform creates the secret empty and gives the
   runtime account read access; the value never goes into Terraform state or the repo.
3. **Consent screen scope.** APIs & Services › OAuth consent screen › Data access › add
   `https://www.googleapis.com/auth/webmasters.readonly`. With an *Internal* app no Google review is needed.

Then in the app: Integrations › Connect a Search Console property › choose the brand, enter the property
(`sc-domain:etravelsim.com`) › **Connect with Google**. Refresh tokens are stored as versions of
`mos-gsc-oauth-tokens` (the runtime account may add and read versions). Revoke at
https://myaccount.google.com/permissions.

## AI provider key (Claude)
The AI gateway (Action Centre explanations) reads a Claude API key from the secret `mos-anthropic-api-key`
in this project; Terraform creates it empty and gives `mos-runtime` read access. To turn AI on:
1. In the Claude Console (console.anthropic.com), set a monthly spend limit and create an API key.
2. Secret Manager > `mos-anthropic-api-key` > New version > paste the key. Never paste it in chat, code or tickets.

The app reads it within 5 minutes; until a version exists AI features stay off and nothing else changes.
Each daily Action Centre run is also capped in the app (`MOS_AI_RUN_BUDGET_USD`, default US$1).
To rotate, add a new version and disable the old one.

## Warehouse transforms (dbt)
`warehouse/dbt` is built into the `dbt` image and runs as the `mos-dbt` Cloud Run job (`dbt build`: models, then
tests), started hourly at :20 (Asia/Kolkata) by the `mos-dbt` Cloud Scheduler job. It writes `mos_stg` and
`mos_marts` in this project.

The GA4 exports and the Google Ads transfer live in `visa-xo3lly`, so the runtime account needs read access to
those three datasets. Run once in the BigQuery console of `visa-xo3lly` as an owner:

```sql
GRANT `roles/bigquery.dataViewer` ON SCHEMA `visa-xo3lly.google_ads_data`
  TO "serviceAccount:mos-runtime@marketing-os-staging-517405.iam.gserviceaccount.com";
GRANT `roles/bigquery.dataViewer` ON SCHEMA `visa-xo3lly.analytics_337393386`
  TO "serviceAccount:mos-runtime@marketing-os-staging-517405.iam.gserviceaccount.com";
GRANT `roles/bigquery.dataViewer` ON SCHEMA `visa-xo3lly.analytics_322453884`
  TO "serviceAccount:mos-runtime@marketing-os-staging-517405.iam.gserviceaccount.com";
```

Run it by hand: `gcloud run jobs execute mos-dbt --region asia-south1 --project marketing-os-staging-517405 --wait`.

## Rough monthly cost (staging, asia-south1, list prices, idle most of the day)
Memorystore BASIC 1 GB is the largest item, then the always-on worker instance (1 vCPU, 1 GiB) and Cloud SQL
`db-f1-micro`; API and web scale to zero. Expect roughly USD 80–120/month; check the billing report after the first week.

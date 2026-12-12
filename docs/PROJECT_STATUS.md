# Project Status

_Last updated: 2026-12-12 13:30 IST_

## Current phase
**Phase 1 — Sprint 5 (Action Centre, rankings, Search Console)**. 12 Dec: keyword rankings page (/seo), DataForSEO redirect-link fix, sync progress bars, and Search Console via Connect with Google (D14) are merged; ETravelSim's Search Console is connected and loading 16 months. Connect with Google is now the default for Google sources (D15). SEO page has a Search Console tab (trend, queries, pages, opportunities, countries, devices). Action Centre: five deterministic rules (ROAS drop, tracking discrepancy, low-CTR queries, wasted search terms, products with views but no sales), approve/reject/assign/comment workflow, and optional evidence-only AI explanations. Sprints 3–4 (warehouse, FX, Executive Dashboard, Search Console) are merged.

Earlier: **Phase 1 — Sprint 2 (integration hub + Shopify)** merged to `main` on 2026-12-11, with Sprint 1 (sign-in, sessions, RBAC admin) and the Next.js 16 fix. Shopify Dev Dashboard (client-credentials) auth merged. Staging infrastructure (Terraform + deploy workflow) in review; deploys stay off until `STAGING_DEPLOY_ENABLED` is set.

## Done
- 12 Dec: Knowledge Base v1 (product facts from Shopify, approved brand entries with history).
- 12 Dec: Content Studio v1 (AI brief and draft from approved sources, deterministic fact and SEO checks, human approval; no auto-publishing).
- 12 Dec: AI Visibility, part 1: AI referral traffic from GA4 (ChatGPT, Gemini, Perplexity and others).
- 12 Dec: Backlink Intelligence v1 (weekly profiles vs competitors, new/lost linking sites, anchors, link gap; D19). Outreach CRM not built.
- 12 Dec: all tables paged at 50 rows (export keeps every row).
- 12 Dec: Opportunities v1 (organic growth queue from Search Console, competitor keywords, AI answers and link gaps; estimated visits labelled; Create brief into Content Studio; D22). Paid sources (Ads search terms, Merchant Center) later.
- 12 Dec: Creative Studio v1 (Google Ads ad library with per-asset ratings; responsive search ad copy written from approved sources, checked, approved and exported for Google Ads Editor; D23). Meta copy, images and pushing ads through the approval engine later.
- 12 Dec: Competitor Intelligence v1 (search competitors via DataForSEO Labs: footprints, keyword gap, outranked keywords, weekly changes; D20). Up to 10 markets per brand (26 available, each in its own language), switched with a Market dropdown; each market has its own competitors and topic words, and can be checked in several languages where DataForSEO allows (D21). Price watch not built.
- 12 Dec: icons before every sidebar menu item and sub-tab (lucide-react).
- 12 Dec: AI Visibility, part 2: prompt tracking (AI answers tab, weekly + Run now via DataForSEO LLM Responses, per-brand monthly budget, D18).
- 12 Dec: light/dark theme switcher, loading spinners on all data pages, SEO chart tooltip with previous period.
- Environment inspected (see API_INTEGRATIONS.md §1).
- Documentation set drafted.

## Blockers / needed from Gaurav
- Search Console (2026-12-12): ETravelSim connected with Google sign-in; connect Matrix (`sc-domain:matrix.in`) the same way. Bulk export into `visa-xo3lly.searchconsole_*` was set up 11 Dec; no tables yet.
- Merchant Center: transfer live for both accounts (ETravelSim 492245114, Matrix 744548012); feed health and Shopping performance shown under Performance Marketing (12 Dec).
- Google Ads: Performance Marketing > Google Ads tab (read-only) for both accounts from the Ads BigQuery transfer: KPIs vs previous period, trend, campaigns, search terms and wasted spend (12 Dec). Matrix transfer only has data from 4 Dec, so its comparison shows once a full earlier period is loaded.
- Shopify history import (12 Dec): the Import history button (Integrations) already runs month-by-month bulk exports. Shopify staging models are now incremental so a full-history import keeps hourly dbt cost flat. Needs Gaurav: enable bulk queries in the Shopify Dev Dashboard, then Import history on both Shopify connections.
- Order reconciliation (12 Dec): Conversion Intelligence page matches Shopify orders to GA4 purchases by order id and compares Google Ads conversions with GA4 paid purchases, per sales channel and GA4 channel. New models stg_ga4__purchases and order_reconciliation_daily are built by the hourly dbt job after merge. The numeric Shopify app sources are each brand's mobile app (labelled "Mobile app").
- Website Analytics (GA4): new page from the GA4 export for both brands (12 Dec): KPIs vs previous period, trend, funnel, channels, sources, campaigns, landing pages, devices, countries. Its model `stg_ga4__sessions` is built by the hourly dbt job after merge (first build reads all export history, about 8 GB once).
- Matrix Google Ads (976-155-2799): transfer created 2026-12-11 (first day loaded 2026-12-10).
0. Sprint 3 warehouse: grant the staging runtime read access to the GA4 and Google Ads datasets in `visa-xo3lly` (three `GRANT` statements in infra/terraform/README.md §Warehouse transforms). Until then `mos-dbt` fails on those sources. Shopify Dev Dashboard app: **Enable bulk queries** (Settings → Access requests) for history import.
1. Shopify: app installed on both stores and client secret stored in visa-xo3lly Secret Manager (2026-12-11). After the first staging deploy, grant `mos-runtime@marketing-os-staging-517405.iam.gserviceaccount.com` access to that secret (infra/terraform/README.md). Until then the connector is tested only on synthetic fixtures.
2. Staging deploy: set GitHub repository variables `STAGING_DEPLOY_ENABLED=true` and `BOOTSTRAP_OWNER_EMAIL`, and create the Google Workspace OAuth web client (`OIDC_CLIENT_ID`) so people can sign in.
3. Credentials checklist C1–C10 (API_INTEGRATIONS.md §4).
4. Confirm assumptions A1–A5 (PRODUCT_REQUIREMENTS.md §8).

## Phase 0 scaffold (2026-12-10)
Verified in the build container: 40 backend tests pass (RBAC matrix and cross-brand isolation, action gate, redaction,
AI gateway retry/fallback/budget, connector mock labelling, append-only audit log, seeded brands), ruff + mypy strict clean,
Alembic upgrade/downgrade round-trip, API /healthz /readyz and kill-switch endpoint respond, Celery worker runs the
heartbeat task via Redis; web app type-checks, lints, tests (2) and builds.
**Not verified:** Docker image builds and `docker compose up` (no Docker daemon in the build container) — CI will run them.

## Module status
| Module | Status |
|---|---|
| Monorepo scaffold, CI | Done, on `main` |
| Sign-in, sessions, RBAC, admin, kill switch | Built and tested (58 backend tests, incl. API tests on real Postgres). Google sign-in verified only against a stub issuer until the Workspace OAuth client exists |
| Action gate | Logic + tests done; no executors exist yet |
| AI gateway | Core + tests done; Claude adapter added 12 Dec. Explanations start once Gaurav adds a key version to `mos-anthropic-api-key` (staging) |
| Keyword rankings | DataForSEO daily rank checks (56 ETravelSim keywords live in staging since 12 Dec); SEO Intelligence page shows position, change, history, ranking page and competitors |
| Action Centre | Five rules, daily task 07:45 IST, API and page built and tested on Postgres. Decisions are records only; no executor changes anything external |
| Integration hub | Built: connections, sync runs, errors, API usage, data-quality checks, 15-min scheduler, manual refresh, history import, Integrations page |
| Shopify connector | Built and tested on synthetic fixtures whose shape was validated against the live ETravelSim schema; **not yet run against a live store** (needs app token). Lands rows in BigQuery `raw_shopify` (sink unverified until GCP project exists) |
| Web | Login, brand switcher, admin page, empty dashboard showing "unavailable". shadcn/ui not yet added (registry host blocked in build environment) |
| Everything else | Not started |

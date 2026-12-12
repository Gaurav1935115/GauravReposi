# Architecture

Version 0.1 · 2026-12-10 · Status: **Approved** — D1–D8 approved by Gaurav on 2026-12-10

## 1. Principles
1. **Source of truth is explicit.** Shopify (and later accounting) owns revenue, refunds, tax and orders. Ad platforms own spend and *platform-claimed* conversions. These are never merged into one number without a labelled attribution method.
2. **Warehouse for analytics, Postgres for operations.** Raw and modelled marketing data lives in BigQuery. Users, permissions, recommendations, approvals, workflows, audit logs, knowledge base and integration state live in Postgres.
3. **Deterministic core, AI at the edges.** Metrics and rules are SQL/Python. AI produces structured, schema-validated outputs (classifications, explanations, drafts, recommendations) that a deterministic layer scores and routes.
4. **Every external write is an Action.** Actions have an owner, risk class, approval chain, financial limit, dry-run, execution log, rollback plan and measurement plan.
5. **Boring, hosted, observable.** Managed services, idempotent jobs, retries with backoff, everything traceable.

## 2. System context
```
                ┌───────────────────────── Users (CEO, marketers, editors, admin) ─────────────────────────┐
                │                                  Next.js web app                                          │
                └──────────────────────────────────────┬────────────────────────────────────────────────────┘
                                                       │ HTTPS (session cookie, CSRF)
                                         ┌─────────────▼──────────────┐
                                         │  FastAPI  (REST + SSE)     │── AuthN: Google Workspace OIDC
                                         │  RBAC · brand scoping      │── AuthZ: roles × brands × automation level
                                         └──┬─────────┬─────────┬─────┘
                       ┌────────────────────┘         │         └───────────────────┐
              ┌────────▼────────┐          ┌──────────▼─────────┐        ┌──────────▼──────────┐
              │ Postgres        │          │ Redis              │        │ BigQuery            │
              │ (Cloud SQL)     │          │ queue · cache ·    │        │ raw_* → stg → marts │
              │ ops + audit +   │          │ rate-limit tokens  │        │ (dbt)               │
              │ pgvector KB     │          └──────────┬─────────┘        └──────────▲──────────┘
              └────────▲────────┘                     │                           │
                       │                   ┌──────────▼─────────┐                 │
                       └───────────────────│ Celery workers     │─────────────────┘
                                           │ + beat scheduler   │
                                           │ connectors · dbt · │
                                           │ agents · actions   │
                                           └──┬──────────────┬──┘
                                              │              │
                          ┌───────────────────▼──┐     ┌─────▼──────────────────┐
                          │ Integration hub      │     │ AI gateway              │
                          │ Shopify, Google Ads, │     │ Anthropic · OpenAI ·    │
                          │ GA4, GSC, Merchant,  │     │ Gemini · others         │
                          │ DataForSEO, Meta ... │     │ budgets · cache · evals │
                          └──────────────────────┘     └─────────────────────────┘
```

## 3. Components
| Component | Tech | Responsibility |
|---|---|---|
| Web | Next.js 16 (App Router), React, TypeScript, Tailwind, shadcn/ui, TanStack Query, ECharts/Recharts | Dashboards, Action Centre, integrations UI, assistant. No secrets; talks only to API. |
| API | FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic | Auth, RBAC, brand scoping, metric API, actions, approvals, audit |
| Workers | Celery 5 + Redis broker, Celery beat (single instance, DB-backed schedule) | Syncs, dbt runs, agent tasks, action execution, notifications |
| Integration hub | `mos.connectors` | One connector per source: OAuth/credentials, quotas, backfill, incremental, validation, cost metering |
| Warehouse | BigQuery + dbt Core | raw → staging → intermediate → marts; metric definitions; reconciliation tests |
| AI gateway | Thin in-house interface over provider SDKs (optionally LiteLLM as adapter) | Model routing per task tier, structured output + Pydantic validation, retries, caching, per-agent/brand budgets, prompt-injection guards, usage ledger |
| Knowledge base | Postgres tables + pgvector | Versioned brand/product facts with approval status; RAG retrieval with source citations |
| Notifications | In-app, email (SES/Gmail API/SendGrid), later WhatsApp/Telegram | Dedup, grouping, severity |
| Observability | OpenTelemetry → Cloud Logging/Trace, Sentry, uptime checks | Errors, job health, data freshness SLAs |

## 4. Data flow and metric layer
1. **Raw landing**: connectors write append-only JSON/rows to `raw_<source>` BigQuery datasets with `_ingested_at`, `_sync_run_id`, `_brand_id`. Where Google offers native exports (GA4 → BigQuery, Search Console bulk export → BigQuery, Google Ads Data Transfer), we use them instead of API pulls — cheaper, complete and not quota-bound.
2. **Staging (dbt)**: typed, deduplicated, currency-normalised.
3. **Marts**: `fct_orders`, `fct_order_lines`, `fct_refunds`, `fct_ad_spend_daily`, `fct_platform_conversions`, `fct_sessions`, `fct_search_queries`, `dim_product`, `dim_destination`, `dim_customer` (pseudonymised), `dim_campaign`, `dim_date`, `dim_fx_rate`.
4. **Metric registry** (code, versioned): each metric has a SQL definition, owner, grain, allowed dimensions and a unit test. The API serves metrics only from the registry; the assistant can only call registry metrics, so every number carries source, period and filters.
5. **Freshness**: each mart row set records `max_source_timestamp`; UI shows live / cached (age) / estimated / unavailable badges.

### Attribution
- **Business revenue** = Shopify net revenue (orders − refunds − discounts, tax-exclusive by default, configurable).
- **Platform-attributed revenue** = what Google/Meta report; stored separately, never summed across platforms.
- **Blended ROAS / MER** = business revenue ÷ total spend (no double counting).
- **Order-level channel** = Shopify `customerJourneySummary` + UTM/landing-site + GA4 transaction join; method is configurable (last non-direct click default) and stored on the order row with `attribution_model_version`.

## 5. Agent architecture
Agents are **typed jobs**, not free-running chat loops.
- Each agent = `inputs schema → deterministic data pull → LLM step(s) with structured output → validator → Recommendation[]`.
- The **orchestrator** is a scheduler + dependency graph (Celery chains/chords) with: per-agent permissions (which tools/connectors), per-run token and cost caps, max depth = 1 (agents cannot spawn agents), dedup key per (agent, brand, entity, period).
- Every recommendation is written to the Action Centre with evidence, impact estimate, confidence, risk, required approval and measurement plan.
- Execution is a separate, non-AI path: an approved Action runs a deterministic executor for that action type.

## 6. Automation levels and safety
| Level | Meaning | Default for |
|---|---|---|
| L1 Observe | Read and analyse only | All new integrations |
| L2 Recommend | Drafts and recommendations | All agents in Phases 1–4 |
| L3 Approve-to-execute | Executes after authorised approval | Every external write (default) |
| L4 Controlled autonomy | Pre-approved low-risk rules within limits | Opt-in per rule (e.g., add negative keyword with spend < ₹X) |
Kill switch: a single Postgres flag checked by the executor before every external call, plus a Redis fast-path; toggled from Admin and via CLI.

## 7. Environments and deployment
- **dev** (docker-compose locally), **staging** and **prod** on Google Cloud, separate projects.
- Cloud Run services for web and API; Celery workers on Cloud Run worker pools or a small Compute Engine managed instance group (decided at Sprint 1 by load test); Cloud SQL Postgres 16 with PITR; Memorystore Redis; Secret Manager; Artifact Registry; Cloud Scheduler as a watchdog for beat.
- Terraform for infra; GitHub Actions for CI/CD; migrations run as a gated deploy step.
- **As built for staging (2026-12-11, `infra/terraform`)**: project `marketing-os-staging-517405`, region `asia-south1`
  (BigQuery stays in `US` to sit with the GA4 and Google Ads exports). Cloud Run `mos-api` and `mos-web`; Celery runs on a
  Cloud Run **worker pool** (`mos-worker`, one instance with embedded beat, so the schedule fires once); Cloud SQL
  Postgres 16 (PITR) reached through the Cloud SQL connector, public IP with no authorised networks instead of private IP
  (avoids a peering range in staging; revisit for prod); Memorystore Redis (BASIC) over Direct VPC egress; app secrets in
  Secret Manager; deploys through Workload Identity Federation limited to this repository (no JSON keys).
  The Cloud Scheduler beat watchdog is not built yet.

## 8. Decisions (approved 2026-12-10)
| # | Decision | Recommendation | Alternatives considered |
|---|---|---|---|
| D1 | Cloud | **Google Cloud** (BigQuery, GA4 export, Search Console export and Google Ads transfer are native; one IAM) | AWS + BigQuery cross-cloud (more egress & IAM complexity) |
| D2 | Ingestion approach | **Native connectors + Google native exports to BigQuery.** Windsor.ai (already connected) used only as a temporary bridge for prototyping and cross-checks | Windsor.ai / Fivetran / Airbyte as the long-term ELT (faster start, recurring cost, less control over quotas and history) |
| D3 | Repo shape | **Monorepo** (web + api + workers + dbt + infra) on GitHub | Separate repos |
| D4 | Background jobs | **Celery + Redis** for Phases 1–4; reassess Temporal for long-running approval workflows in Phase 5 | Temporal from day one (more robust, more ops); Cloud Tasks only |
| D5 | Authentication | **Google Workspace SSO (OIDC)** with app-side RBAC; optional email+TOTP for external users | Auth0/Clerk (extra vendor, cost) |
| D6 | AI gateway | **In-house thin gateway** with provider adapters, Pydantic schemas, usage ledger; Anthropic Claude as default model family, OpenAI and Gemini adapters from Phase 1 | LiteLLM proxy as a separate service; single-provider |
| D7 | Brand model | **One deployment, multi-tenant by `brand_id`** with row-level filters + per-brand BigQuery datasets | Separate deployment per brand |
| D9 | Celery runtime (2026-12-11) | **Cloud Run worker pool**, 1 instance, beat embedded | Compute Engine MIG; Cloud Run service with a dummy HTTP port |
| D10 | Warehouse transforms (2026-12-11) | **dbt as a Cloud Run job, hourly Cloud Scheduler trigger**; each environment reads the Google exports in `visa-xo3lly` through a dataset-level `dataViewer` grant and writes its own `mos_stg` / `mos_marts` | dbt run from the Celery worker; Dataform; copying exports into each project |
| D11 | Currency conversion (2026-12-11) | Convert order money to the brand base currency at the **ECB euro reference rate of the order date** (carried forward ≤7 days over weekends/holidays); an order without a rate is counted and flagged (`revenue_complete`), never summed in unconverted or converted with an assumed rate | Summing mixed currencies; static rates; a paid FX API |
| D12 | Search Console history (2026-12-11) | **Search Analytics API connector** (runtime service account as a Restricted user; no secret) loads 16 months and keeps the last days fresh; the native **bulk export** is enabled too and used for complete query data once it has accrued | Bulk export only (no history before setup); Windsor.ai |
| D13 | DataForSEO spend (2026-12-12) | **Rank tracking via live SERP calls with a per-connection monthly budget** (default US$50). Before each call the connector checks recorded month-to-date cost (DataForSEO's own `cost` field) plus the call's estimate; it stops and raises a `budget_stopped` data-quality warning rather than overspend. One check per keyword per day, depth 20 | Standard (queued) mode at ~⅓ the price, adopted later if keyword counts grow; no cap (spend creep) |
| D14 | Search Console access (2026-12-12) | **"Connect with Google": a brand manager's own Google sign-in with read-only `webmasters.readonly`**, because Google refuses to add new service accounts as Search Console users ("email not found"). Refresh token stored as a Secret Manager version (`mos-gsc-oauth-tokens`); the connection holds only its reference; state signed and bound to the user; property access checked before anything is stored. Service-account access stays available | Impersonate the project's Compute Engine default account (has Editor on production: far too broad); wait for Google's fix (blocks 16 months of history) |
| D15 | Google sign-in as the default (2026-12-12, Gaurav) | **"Connect with Google" is the default way to connect every Google source the app reads through an API** (Search Console now; any future GA4 Data API, Google Ads API, Merchant API or Business Profile connector reuses the same start/finish flow with its own read-only scope). Service accounts stay a secondary option. Sources that arrive as BigQuery exports (GA4, Google Ads transfer, Merchant Center transfer) need no sign-in. A revoked or expired grant fails the sync with a clear message and the card offers "Reconnect Google". Recommended: connect with a shared marketing account, not a personal one; keep the OAuth consent screen **Internal** (an External app in Testing status has refresh tokens that expire after 7 days). Any write scope stays behind `actions.execute()` and Level 3 | Service accounts first (blocked by Google's "email not found" bug for Search Console; per-property sharing is manual); third-party connectors such as Windsor.ai |
| D16 | Knowledge Base v1 (2026-12-12) | **Product facts are read live from Shopify** (`mos_stg.stg_shopify__product_variants`); data, validity and calls are parsed from variant titles by unit-tested Python and anything not stated stays empty. **Entries** (guidelines, policies, claims, glossary, competitors, learnings) live in Postgres (`kb_entries`, append-only `kb_entry_versions`), per brand, edited with `content.edit`, approved with `content.approve`; any edit returns an entry to draft. Only approved entries may feed AI. Keyword search for now; embeddings (pgvector) when Content Studio needs retrieval | A copied `product_facts` table (stale between syncs); facts typed in by hand (drift from the store); embeddings now (no consumer yet) |
| D17 | Content Studio v1 (2026-12-12) | **Brief → draft → checks → human approval, no publishing.** Articles live in Postgres (`content_pieces`, append-only `content_piece_versions`). Generation runs in the Celery worker through `ai_gateway` (brief: low effort; draft: 14k output tokens, medium effort; US$1 cap each). Context = approved KB entries + product facts whose destination matches the keyword + related Search Console queries wrapped as untrusted; stored as `sources`. **Fact checks are deterministic** (GB/MB, days, prices, percentages, 'unlimited' against the sources) and block approval; SEO checks only warn. Approval marks ready to publish by hand (copy HTML / .md) | Publish to Shopify now (needs write_content and the approval engine; later, Level 3); LLM self-review of facts (not deterministic); generating in the API request (minutes-long, times out) |
| D18 | AI Visibility prompt tracking (2026-12-12) | **DataForSEO LLM Responses (live), web search on, one country per brand, weekly + Run now.** Prompts, settings, runs and answers in Postgres (`ai_prompts`, `ai_visibility_settings`, `ai_answer_runs`, `ai_answers`). Mentions, position and citations are read **deterministically** (name/domain matching, unit-tested), never by an LLM; answer text is untrusted and only shown as plain text. Per-brand monthly budget checked before each call against recorded DataForSEO cost. Labelled as API answers, which can differ from the consumer apps | Scraping the consumer ChatGPT UI (fragile, against terms); LLM Mentions database (aggregate, not our prompts; later option); an LLM judging mentions (not deterministic) |
| D19 | Backlink Intelligence v1 (2026-12-12) | **DataForSEO Backlinks API (live), weekly + Run now, snapshots in Postgres.** Per check: `summary` for brand + up to 8 competitors, own `referring_domains` (live top 1,000 by rank; lost 200), `anchors` (200), `domain_intersection` per competitor with the brand excluded (500 each), merged in code into the link gap, then `bulk_ranks` / `bulk_spam_score` for gap sites. Prospect order and spam flag (score >= 30) are deterministic. Per-brand monthly budget checked before each call. Read-only: no outreach | One multi-target intersection (returns only sites linking to all targets); BigQuery tables (small weekly volume, app-owned state); AI scoring of prospects (not deterministic); outreach CRM (later, drafts only with approval) |
| D20 | Competitor Intelligence v1 (2026-12-12) | **Search competitors from DataForSEO Labs (Google, live), weekly Mon 09:30 IST + Run now, snapshots in Postgres.** Per check in one market (a brand tracks up to 10 of 26 markets, one run each, in the market's own Labs language; ETravelSim US, Matrix India by default): `domain_rank_overview` for brand + up to 8 competitors (keywords, position buckets, estimated visits and traffic value), `competitors_domain` for suggested competitors, and per competitor two `domain_intersection` calls (300 keywords each, filtered server-side to topic words): the gap (competitor top 10, brand not ranking) and outranked keywords. Branded keywords dropped in code. Changes are computed against the previous check in the same market. Per-brand monthly budget (default US$10, about US$0.75 a check) checked before each call. Labs figures are labelled as estimates | Price and plan watch by reading competitor pages (later option; fragile, per-site parsers, terms); Merchant Center price benchmarks (empty for eSIM products, checked 12 Dec); Google Ads auction insights (not in the BigQuery transfer); AI summary of changes (deterministic list first) |
| D21 | Per-market competitor settings (2026-12-12) | **A tracked entry is a market in one search language (key "Germany" for the default language, "Switzerland|fr" otherwise); competitors and topic words are stored per brand, market and language (`competitor_markets`, unique brand + market + language), and runs are filtered by market and language. A market can be tracked in several languages at once. The brand-level row keeps only the entry list, monthly budget and weekly flag.** Languages offered per market are the ones DataForSEO Labs accepted in live checks (default first; extra: Canada fr, Switzerland fr/it, India hi, UAE ar). A market with no saved row uses the brand's default competitors and topic words in its default language (not stored until saved). A removed market keeps its row so re-adding restores it. Each run records its language, so each entry has its own history | One brand-wide list for all markets (Gaurav: competitors and keywords differ by market and language); copying a new market's settings from the first market (defaults are clearer); free-text language codes (Labs rejects unsupported pairs with 40501) |
| D22 | Opportunities v1 (2026-12-12) | **A deterministic opportunity queue in Postgres (`opportunities`, unique brand + kind + market + key), rebuilt daily (10:30 IST) and on demand from stored data only: Search Console query rows (warehouse), the latest finished competitor check per tracked entry, AI answers check and backlink check.** Status survives rebuilds (open, snoozed, dismissed, done; missing from a source that was read successfully = resolved). Extra visits are an explicit estimate: monthly demand × (assumed CTR at a target position − today's), with the CTR curve shown on the page; AI and link opportunities carry no visit estimate. Create brief reuses Content Studio's article creation. Gaurav chose organic sources first | Mixing paid sources in v1 (later); AI-scored prioritisation (deterministic first); scoring all kinds on one invented scale (priority per kind's own evidence instead) |
| D23 | Creative Studio v1 (2026-12-12) | **Search ads first: an ad library read from the Google Ads Data Transfer (new dbt views `stg_google_ads__ads`, newest snapshot of each responsive search ad with Google's per-asset performance label, and `stg_google_ads__ad_daily`), and responsive search ad copy sets in Postgres (`ad_copy_sets`, `ad_copy_versions`).** The AI (gateway only, US$1 cap per generation) writes 20 headline and 6 description candidates from approved Knowledge Base entries, Shopify product facts and the account's own Best/Good/Low assets (as untrusted data); deterministic code keeps the first 15 and 4 within Google's limits. Checks block approval on Google's hard limits, duplicates, "!" in headlines, repeated punctuation and any number not in the sources (Content Studio's fact check). Approved copy is exported as a Google Ads Editor file (new paused ad); nothing writes to Google Ads. Asset "spend" is the spend of the ads carrying it, labelled as such, since Google exports no per-asset cost. Gaurav chose search ad copy first | Writing to Google Ads through the API (later, through `actions.execute()` at Level 3); Meta ad copy (no Meta account connected); image generation (needs an image provider) |
| D8 | Dashboard data path | **API reads BigQuery marts with a Postgres/Redis result cache** (BI Engine optional) | Copy marts into Postgres; embed Looker Studio |

## 9. Known constraints that shape the design
- ETravelSim has ~959k orders: historical import must use Shopify **bulk operations**; incremental via webhooks + a 15-minute reconciling poll.
- GA4 standard property: Data API 200k tokens/day and daily BigQuery export capped at 1M events/day (streaming export uncapped) — prefer the BigQuery export.
- Content API for Shopping is sunset (Aug 18 2026); Merchant Center must use the **Merchant API**.
- AI answer engines: only API-generated answers or licensed third-party data (e.g., DataForSEO LLM Scraper/LLM Mentions) are automatable; consumer UI observations are labelled and may need a manual workflow.

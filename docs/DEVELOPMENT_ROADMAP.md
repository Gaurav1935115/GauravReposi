# Development Roadmap

Version 0.1 · 2026-12-10. Durations are estimates for one AI-assisted developer working with a human reviewer; they depend on credential turnaround (Google Ads access level, Meta App Review, Shopify apps).

## Phases
| Phase | Scope | Est. duration | Exit demo |
|---|---|---|---|
| **0. Setup** | Repo, GCP projects, credentials, GA4 & GSC BigQuery exports switched on | 1 week (mostly waiting on access) | CI green on empty scaffold; exports flowing |
| **1. Foundation & intelligence** | Auth, multi-brand, integration hub, Shopify, GA4, BigQuery, Google Ads, GSC, DataForSEO, executive dashboard, Action Centre with rule-based recommendations | 10–12 weeks | CEO dashboard on real data for both brands; first recommendations approved in-app |
| **2. Organic growth** | SEO intelligence, opportunity queue, content research → brief → draft → audit, multilingual localisation, Shopify article drafts (approval-gated), Merchant API, Bing WMT, knowledge base v1 | 8–10 weeks | Brief→draft→approved Shopify draft for 3 languages |
| **3. Marketing intelligence** | Performance marketing agent (Google Ads, Meta, Microsoft), competitor monitoring + daily change report, backlink intelligence + outreach CRM (drafts only), AI visibility tracking | 8–10 weeks | Daily competitor report; weekly AI-visibility report; ads recommendations with impact estimates |
| **4. Customer & creative** | Segmentation, lifecycle flows (email/WhatsApp/Telegram), consent & suppression, cross-sell, creative studio + library, CRO agent | 8–10 weeks | Abandoned-cart + pre-travel flows live in staging with consent checks |
| **5. Controlled automation** | Visual workflow builder, L3 execution across channels, L4 low-risk rules, orchestration, continuous learning loop | 8–10 weeks | ROAS-drop workflow end-to-end with approval, execution and impact measurement |

Phase 0 tasks can start the day decisions are approved; Google Ads Basic access, Meta App Review and GA4/GSC export history are long-lead items — request them in Week 1 even though Meta is Phase 3.

## Phase 1 implementation plan (2-week sprints)

### Sprint 0 — Setup (week 0–1)
- Create monorepo scaffold: `apps/web`, `apps/api`, `apps/worker`, `packages/connectors`, `packages/ai_gateway`, `warehouse/dbt`, `infra/`.
- docker-compose: Postgres 16 + pgvector, Redis 7, api, worker, beat, web, BigQuery emulator not used (use a dev dataset).
- GitHub Actions: lint, type-check, tests, build images; Terraform plan for staging.
- Enable GA4 → BigQuery (daily + streaming) and GSC bulk export for both brands (history accumulates only from this date).
- Apply for Google Ads API Basic access.
**Done when** CI is green, `make dev` boots the stack, staging project exists.

### Sprint 1 — Identity, tenancy, audit (weeks 2–3)
- Postgres schema for orgs, brands, users, roles, permissions, user_brand_roles, audit_log, system_flags (Alembic).
- Google Workspace OIDC login; session cookies (HttpOnly, SameSite=Lax), CSRF; RBAC dependency in FastAPI; brand-scoped repository layer.
- Web shell: navigation (all 18 sections, non-Phase-1 ones marked "coming in Phase N"), brand switcher, date-range picker with all comparison presets, notifications bell.
- Tests: permission matrix tests; cross-brand isolation tests.

### Sprint 2 — Integration hub + Shopify (weeks 4–5)
- `BaseConnector`, `integration_connections`, `sync_runs`, `sync_errors`, `api_usage`, Secret Manager wrapper, retry/backoff, cost-aware rate limiter (Shopify points bucket).
- Shopify connector: bulk-operation backfill (orders, line items, refunds, products/variants, customers-hashed, markets), webhooks (orders/create, orders/updated, refunds/create, products/update) with HMAC verification, 15-min reconciling poll.
- Integrations UI: cards with status, last sync, frequency, usage, errors, manual refresh, history import progress.
- dbt staging + `fct_orders`, `fct_order_lines`, `fct_refunds`, `dim_product` (destination parsing from product data), `dim_customer`.
- Reconciliation test vs Shopify Analytics (ShopifyQL) for sample days.

### Sprint 3 — Google sources (weeks 6–7)
- Google Ads connector (GAQL reports: campaign/ad group/keyword/search term/geo/device daily; conversions by action); evaluate BigQuery Data Transfer for Ads as the bulk path.
- GA4: dbt models over native export; Data API fallback for pre-export history (aggregated).
- GSC: dbt models over bulk export; API fallback for the 16-month history backfill.
- FX: daily rates table and conversion macro.
- Data-quality checks: row counts, freshness, duplicate keys, Ads-vs-Shopify conversion discrepancy.

### Sprint 4 — Metrics + executive dashboard (weeks 8–9)
- Metric registry (code) + `metric_daily` materialisation; metric API with period comparison and dimension filters; Redis cache keyed by (brand, metric, range, filters, data version).
- Dashboard: KPI tiles with deltas, trend charts, channel mix (incl. AI-referred via GA4 referrer rules), drill-down tables, data-status badges and source tooltips; consolidated vs per-brand views; CSV/Excel export.
- Budget table (monthly plan per brand/channel) for utilisation.

### Sprint 5 — DataForSEO + Action Centre (weeks 10–11)
- DataForSEO connector: tracked keyword set per brand/market, ranked keywords, competitor domains — with a monthly budget cap and per-call cost logging.
- Action Centre: recommendations, actions, approval policies, approvals, statuses, audit trail, owner assignment, comments.
- Five deterministic recommendation rules (see PRD §9.5) + AI gateway v1 used only to write the plain-language explanation from the evidence (schema-validated, cost-logged).
- Kill switch UI (no executors exist yet, but the gate is enforced and tested).

### Sprint 6 — Hardening and release (week 12)
- Security review (OWASP ASVS L2 checklist), dependency scan, secrets scan, backup/restore drill, load test.
- Docs: admin guide, user guide, runbooks; PROJECT_STATUS updated.
- Production deploy behind SSO; demo to stakeholders.

### Phase 1 risks
| Risk | Mitigation |
|---|---|
| Google Ads access level stuck at Explorer (2,880 ops/day) | Use Google Ads BigQuery Data Transfer for reporting; API only for gaps |
| GA4 export history begins only when enabled | Turn it on in Sprint 0; Data API aggregates for prior history |
| Matrix Shopify/GA4/GSC access delayed | Build and validate on ETravelSim first; Matrix onboarding is configuration, not code |
| Large Shopify backfill (959k orders) | Bulk operations, resumable by date window, idempotent upserts |
| Scope creep from later phases | Navigation stubs only; change requests go to the roadmap |

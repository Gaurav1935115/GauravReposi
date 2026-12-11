# Project Status

_Last updated: 2026-12-11 08:30 IST_

## Current phase
**Phase 1 — Sprint 2 (integration hub + Shopify)** merged to `main` on 2026-12-11, with Sprint 1 (sign-in, sessions, RBAC admin) and the Next.js 16 fix. Shopify Dev Dashboard (client-credentials) auth in review.

## Done
- Environment inspected (see API_INTEGRATIONS.md §1).
- Documentation set drafted.

## Blockers / needed from Gaurav
1. Shopify Dev Dashboard app (read-only: read_orders, read_all_orders, read_products; Level 1 protected customer data) installed on ETravelSim and Matrix; client secret stored in Secret Manager (app created 2026-12-11; install + secret pending), plus Matrix's myshopify domain. Until then the Shopify connector is tested only on synthetic fixtures.
2. Credentials checklist C1–C10 (API_INTEGRATIONS.md §4).
3. Confirm assumptions A1–A5 (PRODUCT_REQUIREMENTS.md §8).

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
| AI gateway | Core + tests done; provider adapters not started |
| Integration hub | Built: connections, sync runs, errors, API usage, data-quality checks, 15-min scheduler, manual refresh, history import, Integrations page |
| Shopify connector | Built and tested on synthetic fixtures whose shape was validated against the live ETravelSim schema; **not yet run against a live store** (needs app token). Lands rows in BigQuery `raw_shopify` (sink unverified until GCP project exists) |
| Web | Login, brand switcher, admin page, empty dashboard showing "unavailable". shadcn/ui not yet added (registry host blocked in build environment) |
| Everything else | Not started |

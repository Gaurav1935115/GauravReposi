# Project Status

_Last updated: 2026-12-10 (IST)_

## Current phase
**Phase 0 — setup.** Architecture D1–D8 approved 2026-12-10. Scaffold built and tested; stored in project files until a GitHub repo is added.

## Done
- Environment inspected (see API_INTEGRATIONS.md §1).
- Documentation set drafted.

## Blockers / needed from Gaurav
1. GitHub repository for the code (none linked yet).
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
| Monorepo scaffold, CI | Done (unpushed — waiting for GitHub repo) |
| Tenancy/RBAC schema, audit log, kill switch | Schema + tests done; SSO login not started (Sprint 1) |
| Action gate | Logic + tests done; no executors exist yet |
| AI gateway | Core + tests done; provider adapters not started |
| Connectors | Contract only; no live connector yet |
| Web | Shell (navigation, brand/period selectors, empty dashboard showing "unavailable") |
| Everything else | Not started |

# Marketing OS — AI Marketing Intelligence & Automation Platform

Status: **Phase 0 — setup** (architecture approved 2026-12-10).

A multi-brand marketing operating system for **Matrix (matrix.in)** and **ETravelSim (etravelsim.com)**, built to add more brands later without redesign. It runs one loop:

`Collect → Analyse → Identify opportunity → Recommend → Approve → Execute → Measure → Learn`

## Documentation map
| Doc | Purpose |
|---|---|
| [docs/PRODUCT_REQUIREMENTS.md](docs/PRODUCT_REQUIREMENTS.md) | What we are building, for whom, and acceptance criteria |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System design, stack, decisions awaiting approval |
| [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) | Postgres operational schema + BigQuery warehouse layers |
| [docs/API_INTEGRATIONS.md](docs/API_INTEGRATIONS.md) | Integration feasibility matrix: access, quotas, costs, risks |
| [docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md) | Five phases + detailed Phase 1 sprint plan |
| [docs/SECURITY.md](docs/SECURITY.md) | Threat model, controls, privacy (GDPR / India DPDP) |
| [docs/TESTING.md](docs/TESTING.md) | Test strategy and definition of done |
| [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md) | Live status, blockers, credentials checklist |
| [CHANGELOG.md](CHANGELOG.md) | Change history |
| [CLAUDE.md](CLAUDE.md) | Rules for AI coding agents working in this repo |

## Repository layout
```
apps/web/                 Next.js 15 + React 19 + TypeScript + Tailwind 4 (shadcn/ui added in Sprint 1)
apps/api/src/mos/         FastAPI app, Celery worker, and shared backend package
  api/                    HTTP routes
  auth/rbac.py            Role/permission matrix, brand-scoped checks
  actions/gate.py         The only path to external writes (levels, limits, approvals, kill switch)
  connectors/base.py      Contract every integration implements
  ai_gateway/gateway.py   Provider-independent LLM gateway (budgets, schema validation, fallback, cache)
  security/redaction.py   Log/payload redaction
  worker/                 Celery app + tasks
apps/api/alembic/         Database migrations
warehouse/dbt/            dbt project for BigQuery
infra/terraform/          Google Cloud infrastructure (pending GCP projects)
.github/workflows/ci.yml  Lint, types, tests, migrations round-trip, security scans, image builds
docs/                     Product and engineering documentation
```

## Quick start (local)
```
cp .env.example .env
make dev          # docker compose: postgres, redis, migrate, api :8000, worker, beat, web :3000
make test         # backend + frontend tests
make lint
```

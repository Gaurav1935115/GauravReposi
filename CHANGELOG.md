# Changelog
All notable changes. Format: Keep a Changelog; dates in IST.

## [Unreleased]
### Decided
- 2026-12-10 — Architecture decisions D1–D8 approved (GCP, native connectors + Google BigQuery exports, monorepo, Celery+Redis, Workspace SSO, in-house AI gateway, single multi-tenant deployment, BigQuery marts + cache).

### Changed
- 2026-12-10 — Web upgraded to Next.js 16.5 / eslint-config-next 16 to clear a high-severity PostCSS advisory bundled with Next 15 (CI `npm audit` gate). `next-env.d.ts` is now generated (`next typegen`) and git-ignored.

### Added
- 2026-12-10 — Phase 0 scaffold: FastAPI + Celery backend, initial migration (orgs, brands, users, roles, permissions, audit log, system flags; brands Matrix and ETravelSim seeded; kill switch on by default), RBAC, action gate, AI gateway core, connector contract, redaction, Next.js shell, docker-compose, Makefile, GitHub Actions CI, dbt and Terraform skeletons.
- 2026-12-10 — Planning documentation set: PRD, architecture, database schema, integration feasibility matrix, roadmap with Phase 1 plan, security, testing, project status.

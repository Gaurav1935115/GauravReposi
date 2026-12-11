# Changelog
All notable changes. Format: Keep a Changelog; dates in IST.

## [Unreleased]
### Decided
- 2026-12-10 — Architecture decisions D1–D8 approved (GCP, native connectors + Google BigQuery exports, monorepo, Celery+Redis, Workspace SSO, in-house AI gateway, single multi-tenant deployment, BigQuery marts + cache).

### Added (Sprint 1)
- Google Workspace sign-in: ID-token verification (signature via Google JWKS, issuer, audience, expiry, verified email, Workspace `hd` domain allow-list); invite-only users with a one-time bootstrap owner (`MOS_BOOTSTRAP_OWNER_EMAIL`); dev-only login (404 in staging/prod).
- Server-side sessions (hashed tokens, HttpOnly cookie, 12 h TTL) with CSRF double-submit check on every write.
- `GET /api/v1/me`, `GET /api/v1/brands` (only brands the user holds a role on), admin `GET/POST /api/v1/admin/users`, `PUT /api/v1/admin/users/{id}/brands/{brand}/roles` (no self-change, owner-only owner grants, can't grant permissions you lack, other brands 404), `GET/POST /api/v1/system/kill-switch` (owner only). All changes audited.
- Migration 0002: `sessions` table.
- Web: login page (Google button + dev login), session context, brand switcher and sign-out wired to the API, Administration page (users, per-brand roles, kill switch). `/api` is proxied through Next.js so cookies stay first-party.

### Changed
- 2026-12-10 — Web upgraded to Next.js 16.5 / eslint-config-next 16 to clear a high-severity PostCSS advisory bundled with Next 15 (CI `npm audit` gate). `next-env.d.ts` is now generated (`next typegen`) and git-ignored.

### Added
- 2026-12-10 — Phase 0 scaffold: FastAPI + Celery backend, initial migration (orgs, brands, users, roles, permissions, audit log, system flags; brands Matrix and ETravelSim seeded; kill switch on by default), RBAC, action gate, AI gateway core, connector contract, redaction, Next.js shell, docker-compose, Makefile, GitHub Actions CI, dbt and Terraform skeletons.
- 2026-12-10 — Planning documentation set: PRD, architecture, database schema, integration feasibility matrix, roadmap with Phase 1 plan, security, testing, project status.

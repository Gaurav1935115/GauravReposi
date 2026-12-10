# Security & Governance

Version 0.1 · 2026-12-10 · Proposed controls.

## 1. Threat model (top risks)
| Threat | Impact | Primary controls |
|---|---|---|
| Stolen platform credentials (Shopify, Ads, Meta) | Spend fraud, data theft | Secret Manager only; least-privilege scopes; per-env service accounts; rotation; no secrets in DB, logs, prompts or frontend |
| Prompt injection via web pages, emails, reviews, competitor sites | Agent takes unintended action or leaks data | Untrusted content wrapped as data; agents have tool allow-lists; no agent can execute writes — only the deterministic executor can, after approval; output schemas; injection test suite |
| Unauthorised external writes / runaway automation | Budget loss, brand damage | Automation levels (default L3), approval policies with financial limits, dual control for high-risk, idempotency keys, kill switch, daily spend-change caps |
| Cross-brand data leakage | Confidentiality | `brand_id` on every row, brand-scoped repositories, Postgres RLS on tenant tables, BigQuery datasets per brand with authorised views, isolation tests |
| Customer PII exposure | Legal (GDPR, DPDP Act 2023) | Data minimisation (hashed customer ids in Phase 1), field-level encryption for any PII from Phase 4, retention policies, access logging |
| Account takeover | Full access | SSO with Workspace MFA enforced; short sessions; admin actions re-auth |
| AI cost abuse | Financial | Per-agent/brand/org budgets, max depth 1, per-run caps, alerts at 50/80/100% |

## 2. Controls
- **Identity**: Google Workspace OIDC; RBAC per brand; service accounts per environment; no shared logins.
- **Secrets**: Google Secret Manager; DB stores references; OAuth refresh tokens encrypted with Cloud KMS; rotation runbook.
- **Encryption**: TLS 1.2+ everywhere; Cloud SQL and BigQuery encrypted at rest (Google-managed keys; CMEK optional).
- **Network**: Cloud Run ingress via HTTPS load balancer + Cloud Armor (rate limiting, WAF rules); Cloud SQL private IP; MySQL via private connectivity or SSH tunnel with read-only user.
- **App security**: Pydantic validation on every input, parameterised SQL only, CSP + secure headers, CSRF, SSRF guard on any URL fetcher (blocklist private ranges), dependency and container scanning in CI, secret scanning (gitleaks).
- **Logging & audit**: structured logs with redaction filter (tokens, emails, phone numbers); append-only `audit_log` for every login, permission change, approval, execution and kill-switch toggle; logs retained 400 days.
- **Backups & DR**: Cloud SQL automated backups + PITR (7 days, extend to 30 in prod); BigQuery time travel (7 days) + table snapshots weekly; quarterly restore drill; RPO 15 min, RTO 4 h (targets).
- **Environments**: dev / staging / prod in separate GCP projects; external writes in staging go to sandbox/test accounts only (Google Ads test accounts, Shopify development store, Meta sandbox ad account).

## 3. Privacy and marketing compliance (assessment to complete before Phase 4)
- **India — Digital Personal Data Protection Act 2023 and DPDP Rules 2025**: notice and consent, purpose limitation, data principal rights, breach notification, Significant Data Fiduciary obligations if designated. Rules phase in over 2025–2027 — **verify current commencement dates with counsel**.
- **GDPR / UK GDPR** for EU/UK customers: lawful basis (consent or legitimate interest for marketing), ePrivacy rules for email/SMS, DPAs with processors (Google, AI providers, ESPs), international transfer mechanisms.
- **Messaging**: WhatsApp opt-in and template policy; India TRAI commercial communication rules for SMS (DLT registration); CAN-SPAM for US email; unsubscribe within each message.
- **AI providers**: use API tiers with no training on our data; do not send customer PII to models; record which provider processed what.

This document is not legal advice; a qualified reviewer should sign off the privacy assessment.

# Testing Strategy

## Layers
| Layer | Tools | What |
|---|---|---|
| Unit | pytest, vitest | Metric calculations, FX conversion, attribution, rule engines, permission checks, schema validators |
| Contract | pytest + recorded fixtures (VCR-style, secrets scrubbed); Pydantic models of API responses | Each connector parses real recorded responses; schema drift fails CI |
| Integration | docker-compose Postgres/Redis; BigQuery dev dataset | Sync runs end-to-end, dbt build + dbt tests, API with real DB |
| Data reconciliation | dbt tests + Python | Daily net revenue vs Shopify Analytics (ShopifyQL) within 0.5%; spend vs platform UI exports; no duplicate order ids; FX coverage |
| Security | bandit, pip-audit, npm audit, gitleaks, ZAP baseline on staging | Plus prompt-injection corpus against every agent |
| Permission | pytest parametrised matrix | Every endpoint × role × brand; cross-brand access must 403 |
| Workflow / approval | pytest | State machine transitions; executor refuses without approval, over limit, or with kill switch on |
| Failure recovery | pytest with fault injection | 429/5xx/timeouts, partial batches, resume backfill from cursor, idempotent re-run |
| AI output validation | pytest + eval sets | Schema validity, factual grounding against KB, no invented product facts, cost per task |
| End-to-end | Playwright | Login, brand switch, dashboard load, drill-down, approve recommendation |

## Rules
- External writes are only tested against sandbox/test accounts; production write tests are forbidden.
- Mock connectors return `data_status="mock"`; e2e tests assert the MOCK badge is visible.
- **Definition of done** for any module: functionality working against real (or sandbox) data, tests green in CI, docs updated, acceptance criteria demonstrated, PROJECT_STATUS updated.

# Database Schema

Version 0.1 · 2026-12-10 · Proposed. Two stores: **Postgres** (operational, transactional, audit) and **BigQuery** (analytical). All tenant tables carry `brand_id`. Timestamps are `timestamptz` UTC; display in brand timezone (IST default).

## 1. Postgres — operational

### Tenancy and access
| Table | Key columns |
|---|---|
| `organizations` | id, name |
| `brands` | id, org_id, slug (`matrix`, `etravelsim`), name, primary_domain, base_currency, reporting_currency, timezone, locales[], active |
| `users` | id, org_id, email, name, sso_subject, status, last_login_at |
| `roles` | id, key (`owner`, `admin`, `executive`, `marketing_manager`, `specialist`, `editor`, `analyst`, `viewer`), description |
| `permissions` | id, key (e.g. `actions.approve.ads_budget`) |
| `role_permissions` | role_id, permission_id |
| `user_brand_roles` | user_id, brand_id, role_id — a user can be admin on one brand and viewer on another |
| `sessions` | token_hash (SHA-256 of cookie token, PK), user_id, csrf_token, created_at, expires_at, ip, user_agent |
| `api_tokens` | id, user_id, hashed_token, scopes[], expires_at |

### Integration hub
| Table | Key columns |
|---|---|
| `integrations` | id, key (`shopify`, `google_ads`, …), category, docs_url |
| `integration_connections` | id, brand_id, integration_id, external_account_id, display_name, status (`connected`,`degraded`,`error`,`disconnected`), automation_level (1–4), secret_ref (Secret Manager path — never the secret), scopes_granted[], sync_frequency_minutes, cursor jsonb, sync_lock_until (lease), backfill_completed_at, last_success_at, last_error_at, last_error_message, config jsonb |
| `sync_runs` | id, connection_id, kind (`backfill`,`incremental`,`manual`), window_start, window_end, status, rows_in, rows_valid, rows_rejected, started_at, finished_at, cursor jsonb |
| `sync_errors` | id, sync_run_id, error_class, message_redacted, payload_ref, retry_count, resolved_at |
| `api_usage` | id, connection_id, date, calls, units (points/ops/tokens), cost_amount, cost_currency |
| `data_quality_checks` | id, connection_id, sync_run_id, check_key, status, observed, expected, run_at |
| `webhook_events` | event_id (PK, idempotency), connection_id, topic, resource_id, received_at |

### Recommendations, actions, approvals (Action Centre)
> **Built so far (2026-12-11, migration 0004):** `recommendations` (brand_id, rule_key, dedupe_key UNIQUE per brand, title, summary, explanation, evidence jsonb, risk, priority, status `open|approved|rejected|done|expired`, period_start/end, owner_user_id, decided_by/at, decision_note, last_seen_at) and `recommendation_comments`. The `actions` / approval-policy tables below arrive with the first executor (Phase 5).
| Table | Key columns |
|---|---|
| `recommendations` | id, brand_id, agent_key, channel, entity_type, entity_ref, problem, evidence jsonb (metric refs + query ids), proposed_action jsonb, expected_impact jsonb (metric, low/mid/high, method), confidence (0–1 + label), priority, est_cost, risk_level, owner_user_id, approval_policy_id, success_criteria jsonb, status, dedup_key UNIQUE, created_at |
| `actions` | id, recommendation_id NULL, brand_id, action_type (e.g. `google_ads.add_negative_keyword`), payload jsonb, dry_run_result jsonb, financial_delta, status (`new`,`under_review`,`approved`,`rejected`,`scheduled`,`executing`,`completed`,`failed`,`rolled_back`,`impact_measured`), scheduled_for, executed_at, rollback_payload jsonb, idempotency_key UNIQUE |
| `approval_policies` | id, brand_id, action_type pattern, min_role, approvers_required, financial_limit, requires_dual_control bool |
| `approvals` | id, action_id, approver_user_id, decision, comment, decided_at |
| `action_executions` | id, action_id, attempt, request_redacted jsonb, response_redacted jsonb, status, error |
| `impact_measurements` | id, action_id, metric_key, baseline, observed, window, method (`pre_post`,`geo_holdout`,`ab`), confidence, measured_at |
| `automation_rules` | id, brand_id, action_type, conditions jsonb, limits jsonb, level (4), enabled, created_by |
| `system_flags` | key (`kill_switch`), value, changed_by, changed_at |

### Agents and AI
| Table | Key columns |
|---|---|
| `agents` | id, key, description, allowed_tools[], default_model_tier, monthly_budget, enabled |
| `agent_runs` | id, agent_id, brand_id, trigger, input_hash, status, started_at, finished_at, cost_usd, parent_run_id (depth ≤ 1) |
| `ai_calls` | id, agent_run_id, provider, model, task, prompt_hash, input_tokens, output_tokens, cached bool, cost_usd, latency_ms, schema_valid bool, retries, user_id |
| `ai_budgets` | id, scope (`org`,`brand`,`agent`), scope_id, month, limit_usd, spent_usd |
| `ai_cache` | key (hash of model+prompt+schema), response jsonb, expires_at |

### Knowledge base
| Table | Key columns |
|---|---|
| `kb_documents` | id, brand_id NULL (shared), type (`brand_guideline`,`product_fact`,`policy`,`claim`,`glossary`,`competitor`,`learning`), title, source (`shopify`,`internal_api`,`manual`,`web`), source_ref, trust (`approved`,`unverified`,`external_untrusted`), version, status, approved_by, last_verified_at |
| `kb_chunks` | id, document_id, chunk_text, embedding vector(1536), metadata jsonb |
| `product_facts` | id, brand_id, product_ref, destination, data_allowance, validity_days, fair_usage, networks[], price_amount, currency, source, verified_at — the only allowed source for product claims in generated content |

### Scheduling, notifications, audit
| Table | Key columns |
|---|---|
| `schedules` | id, brand_id, job_key, cron, timezone, enabled, last_run_at, next_run_at |
| `notifications` | id, user_id, brand_id, severity, group_key, title, body, link, read_at, channel, dedup_key |
| `audit_log` | id (bigserial), at, actor_type (`user`,`agent`,`system`), actor_id, brand_id, action, object_type, object_id, before jsonb, after jsonb, ip, request_id — append-only (no UPDATE/DELETE grant) |
| `consents` (Ph4) | customer_ref, channel, status, source, captured_at, lawful_basis |
| `suppression_list` (Ph4) | channel, address_hash, reason, added_at |

## 2. BigQuery — analytical
Datasets per environment: `raw_shopify`, `raw_google_ads`, `raw_ga4_<brand>` (native export), `raw_gsc_<brand>` (bulk export), `raw_dataforseo`, `raw_merchant`, `raw_fx`, `stg`, `int`, `marts`, `metrics`.

| Mart | Grain | Notes |
|---|---|---|
| `dim_brand`, `dim_date`, `dim_fx_rate` | brand / day / (day, from, to) | One FX source per run, recorded |
| `dim_product` | brand × variant | Destination, region, plan type (SIM/eSIM/recharge), data, validity |
| `dim_destination` | country/region | ISO codes, region grouping |
| `dim_customer` | brand × customer_hash | first_order_at, origin country, acquisition channel, language — **no names/emails** |
| `fct_orders` | order | gross, discounts, tax, shipping, net, refunds, currency, presentment currency, reporting-currency amounts, new_vs_returning, channel (with `attribution_model_version`), landing_site, utm_*, device*, country, destination(s) |
| `fct_order_lines` | order line | product, qty, price, discount, cost (when MySQL margin data available) |
| `fct_refunds` | refund | amount, date — refunds dated by refund date and by order date (both available) |
| `fct_ad_spend_daily` | brand × platform × campaign × day × geo × device | spend in source & reporting currency |
| `fct_platform_conversions_daily` | same | platform-claimed conversions & value — never summed across platforms |
| `fct_sessions_daily` | brand × day × source/medium × landing page × device × country | from GA4 export; AI referrer classification |
| `fct_search_console_daily` | brand × day × query × page × country × device | from GSC bulk export |
| `fct_keyword_rankings` | brand × keyword × location × date | DataForSEO; `data_status='third_party_estimate'` |
| `metric_daily` | brand × day × metric_key × dimension set | materialised registry metrics for fast dashboards |

### Metric definitions (v1, configurable)
- **Net revenue** = Σ(line price × qty) − discounts − refunds; tax and shipping excluded by default (toggles per brand).
- **Marketing spend** = Σ ad platform spend (reporting currency) + configured fixed costs (agency, tools).
- **MER** = net revenue ÷ marketing spend.
- **Platform ROAS** = platform conversion value ÷ that platform's spend (labelled "platform-reported").
- **Blended ROAS** = net revenue ÷ total paid spend.
- **CAC** = marketing spend ÷ customers with first order in period. **nCAC** = paid spend ÷ new customers.
- **Contribution margin** = net revenue − COGS (eSIM wholesale cost from internal MySQL) − payment fees − ad spend. Shown as *unavailable* until COGS is connected.
- **CLV** (v1, historical) = avg net revenue per customer over 12/24 months by cohort; predictive CLV later.
- **Repeat purchase rate** = customers with ≥2 orders in window ÷ customers in window.

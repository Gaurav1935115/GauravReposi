# Product Requirements

Version 0.1 · 2026-12-10 · Owner: Gaurav · Status: Draft for review

## 1. Problem
Matrix and ETravelSim sell travel SIMs/eSIMs across many countries, languages and currencies. Marketing data sits in Shopify, Google Ads, GA4, Search Console, Merchant Center, Bing and SEO tools with no single, reconciled view. Decisions (budget shifts, content to write, markets to enter, negatives to add) are manual and slow, and platform-reported ROAS overstates real business return.

## 2. Goal
A marketing operating system that, per brand and consolidated:
1. Shows true business performance (revenue, spend, MER, CAC, margin) reconciled to Shopify.
2. Continuously finds opportunities and problems and turns them into evidenced, prioritised recommendations.
3. Executes approved actions safely and measures their impact.

## 3. Users
| Persona | Needs |
|---|---|
| CEO / founder | One-screen truth: revenue, spend, MER, profit, what changed and why, what needs my approval |
| Marketing manager | Channel and campaign drill-down, recommendation queue, approvals within limits |
| SEO / content specialist | Keyword & page opportunities, content briefs, drafts, publishing workflow |
| Performance specialist | Search terms, negatives, budget pacing, anomalies |
| Admin | Integrations, users, roles, automation levels, AI budgets, kill switch |

## 4. Scope by module (summary — detail per phase in the roadmap)
| Module | Phase | MVP outcome |
|---|---|---|
| Auth, RBAC, multi-brand | 1 | SSO, roles per brand, brand switcher, audit log |
| Integration hub | 1 | Connect, status, sync history, errors, usage/cost, manual refresh, data-quality checks for Shopify, GA4, BigQuery, Google Ads, GSC, DataForSEO |
| Executive dashboard | 1 | KPIs in §5 with period comparisons and drill-downs, data-status badges |
| Action Centre | 1 | Recommendation lifecycle, approvals, audit; first rule-based recommendations |
| SEO intelligence & content | 2 | Opportunity queue, briefs, drafts, Shopify article drafts, audits, localisation |
| Performance, competitors, backlinks, AI visibility | 3 | Agents producing recommendations; competitor change report; AI visibility tracking |
| Customer & creative, CRO | 4 | Segments, lifecycle flows, creative library, CRO hypotheses |
| Controlled automation | 5 | Workflow builder, L3/L4 execution, orchestration |

## 5. Phase 1 KPIs (executive dashboard)
Total marketing spend · Shopify gross & net revenue · Refunds · MER · Platform ROAS (per platform) · Blended ROAS · CAC · New-customer CAC · Conversion rate (GA4) · AOV · Repeat purchase rate · Historical CLV · Revenue by channel group (organic, paid, AI-referred, direct, email, referral) · Budget utilisation vs plan · Simple forecast (seasonal naive + trend, labelled *forecast*). Gross profit & contribution margin show **unavailable** until COGS is connected.

Periods: today vs yesterday, last 7, last 30, MTD, previous month, QTD, YTD, same period last year, custom. Drill-downs: brand, country (billing), customer origin country, destination (from product), product, language (order locale), currency, channel, campaign, device, OS, new vs returning.

## 6. Non-functional requirements
- **Accuracy**: Shopify net revenue in the platform reconciles to Shopify Analytics within 0.5% for any closed day (differences explained: timezone, test orders, edits).
- **Freshness**: Shopify ≤ 15 min; Ads ≤ 3 h (intraday) and final next day; GA4 next day (streaming optional); GSC 2–3 days (source lag).
- **Performance**: dashboard p95 < 2 s for cached ranges, < 6 s for uncached custom ranges.
- **Availability**: 99.5% for web/API; background jobs retry and alert.
- **Security**: see SECURITY.md. No external write without approval in Phases 1–4.
- **Cost**: target infra < US$300/month in Phase 1 excluding AI and data vendors (**estimate**); AI and DataForSEO spend capped by configurable monthly budgets.
- **Usability**: executive views usable without training; every number has a tooltip with source, period, filters and freshness.

## 7. Out of scope for Phase 1
Content generation, publishing, customer messaging, any ad-account writes, Meta Ads (no account connected yet), competitor crawling, AI-visibility tracking.

## 8. Assumptions (to confirm)
A1. Matrix also runs on Shopify, as a separate store. A2. Reporting currency INR for Matrix and USD for ETravelSim, with consolidated view in a chosen currency (default INR? **confirm**). A3. Company uses Google Workspace for staff login. A4. Both brands' GA4 can be linked to one BigQuery project. A5. eSIM cost data exists in internal MySQL.

## 9. Acceptance criteria — Phase 1
1. Two brands configured; users see only brands they are granted (tested).
2. Shopify backfill of all historical orders completes for ETravelSim; daily totals reconcile per §6.
3. Google Ads, GA4, GSC and DataForSEO show connected status, last sync, usage and errors; manual refresh works; a broken credential surfaces as `error` within one sync cycle.
4. Dashboard shows all §5 KPIs with comparisons and drill-downs, with correct data-status badges; no estimated value appears without an *estimated* label.
5. At least five deterministic recommendation rules (e.g., wasted spend search terms, ROAS drop, high-impression low-CTR queries, products with traffic but no sales, tracking discrepancy Ads vs Shopify) produce Action Centre items with full evidence; approve/reject is audited.
6. Test suite (unit, integration with recorded fixtures, e2e smoke, permission tests, reconciliation tests) green in CI; staging deployed by CI.

# API Integrations — Feasibility Matrix

Researched 2026-12-10 from vendor documentation (links at bottom). Quotas and prices change; each connector re-reads headers/usage at runtime and this file is reviewed quarterly. Items marked **verify** were not confirmed from a primary source.

## 1. What is connected today (observed 2026-12-10)
| Source | Matrix | ETravelSim | How observed |
|---|---|---|---|
| Shopify Admin | **Not connected** | Connected (Shopify Plus, base USD, IST, ~959k orders, ~495 products, 11 locales, 17 markets) | Shopify connector |
| Google Ads | "Matrix (new)" 976-155-2799 (no BigQuery transfer yet) | 348-127-1595 (named "Matrix" but ETravelSim's, confirmed by Gaurav 2026-12-11; BigQuery transfer in `google_ads_data`) | Windsor.ai; Gaurav |
| GA4 | **Not connected** | Properties 285789014, 322453884 (+ Firebase app 456099408) | Windsor.ai |
| Search Console | Property to confirm; API connector available 2026-12-11 | sc-domain:etravelsim.com, shop.in., esim. subdomains; API connector available 2026-12-11 | Windsor.ai; platform connector (`search_console`) |
| Merchant Center | **Not connected** | 492245114 | Windsor.ai |
| Bing Webmaster | **Not connected** | etravelsim.com | Windsor.ai |
| Meta Ads | **Not connected** | **Not connected** | — |
| DataForSEO | Account connected (brand-agnostic) | | DataForSEO connector |
| BigQuery | Available, project id unknown | | BigQuery connector |
| Internal MySQL | Unknown | Unknown | Needs details |

## 2. Feasibility matrix
Legend — Feasibility: ✅ straightforward · 🟡 feasible with approvals/limits · 🔴 restricted / manual.

| # | Integration | Phase | Read | Write (gated) | Access & permissions needed | Quotas / limits | Cost | Feas. | Key risks |
|---|---|---|---|---|---|---|---|---|---|
| 1 | **Shopify Admin GraphQL** | 1 | Orders, refunds, line items, products, variants, collections, customers*, markets, locales, journey summary, articles | Article drafts (Ph2), metafields, product content | Dev Dashboard app installed on both stores (same organisation); client-credentials grant gives 24 h tokens, refreshed automatically; scopes `read_orders`, `read_all_orders` (history > 60 days), `read_products`, `read_customers`*, `read_content`/`write_content`, `read_markets`, `read_locales`, `read_reports`; protected customer data access for PII* | Plus: 1,000 pts/s restore, 20,000 bucket; max 1,000 pts per query; bulk operations exempt from cost limits | Free | ✅ | 959k-order backfill → bulk ops (API 2026-01+ allows 5 concurrent bulk queries per app per shop; result URLs expire after 7 days); `Order.landingSite` no longer exists, landing page comes from `customerJourneySummary`, which is null on very recent orders; Matrix store credentials missing |
| 2 | **Google Ads API** | 1 | Campaigns, ad groups, keywords, search terms, assets, geo/device, impression share, conversions, PMax (partial) | Budgets, bids, status, negatives (Ph3/5) | Google Cloud project with Ads API enabled; OAuth from a user with account access; access level **Basic** needed for production (Explorer = 2,880 ops/day prod) | Test 15k ops/day (test accts); Explorer 2,880/day prod; Basic 15k/day; Standard unlimited (manual audit ~10 business days). Google's page states developer tokens were sunset 9 Sep 2026 and access is now per Cloud project — **verify during setup** | Free | 🟡 | Access-level approval; PMax search-term data limited; also consider BigQuery Data Transfer for Google Ads for bulk history |
| 3 | **Google Analytics 4** | 1 | Sessions, sources, landing pages, events, ecommerce, AI referrers (chatgpt.com, perplexity.ai, etc.) | Audiences (later) | Viewer on properties; for BigQuery export: GA4 Editor + BigQuery link | Data API (standard): 200k tokens/property/day, 40k/hour, 14k/project/property/hour, 10 concurrent. BigQuery daily export capped at 1M events/day; streaming export uncapped | API free; BigQuery storage + query cost | ✅ | Confirm export is enabled for both brands; export has no history before link date → use Data API for backfill summaries |
| 4 | **BigQuery** | 1 | Warehouse | Warehouse | Service account with dataset-scoped roles | Standard quotas | On-demand ~US$6.25/TiB scanned (**verify region price**) + storage; control with partitioning/clustering and slot caps | ✅ | Runaway query cost → per-query byte caps, partitioned marts |
| 5 | **Google Search Console** | 1 | Queries, pages, countries, devices, search appearance; URL inspection; sitemaps | Sitemap submit | Owner/full user on property; or **bulk data export to BigQuery** (recommended) | Search Analytics: 1,200 QPM per site & per user, 40k QPM/project; URL Inspection: 2,000/day & 600/min per site | Free | ✅ | API row caps on large sites → bulk export removes them; 16-month history limit, start export now |
| 6 | **DataForSEO** | 1 | SERP, keyword volumes/difficulty, Labs (ranked keywords, competitors, gaps), backlinks, on-page/Lighthouse, LLM scraper, LLM mentions | — | API login/password (already connected) | Rate limits per endpoint (**verify**) | SERP: $0.0006 std / $0.0012 priority / $0.002 live per SERP; min top-up $50. LLM Scraper: $0.0012 std / $0.004 live per page. LLM Mentions: $0.10/task + $0.001/row | ✅ | Spend creep → monthly budget cap enforced by gateway |
| 7 | **Google Merchant Center (Merchant API)** | 1–2 | Product status, disapprovals, performance, price competitiveness | Product data fixes (later) | Merchant API (Content API sunset 18 Aug 2026, 410s since 1 Sep 2026) | Per-method quotas (**verify**) | Free | ✅ | Must build on Merchant API, not Content API |
| 8 | **Meta Marketing API** | 3 | Campaigns, ad sets, ads, creatives, insights, audiences | Budgets, status (gated) | Meta app + Business verification; `ads_read` / `ads_management`; **Ads Management Standard Access** via App Review | Dev tier: score cap 60, 300 BUC calls/h; Full: 9,000 score cap; ads_insights BUC 190k + 400×active ads per hour; ad-set budget changes ≤4/hour | Free | 🟡 | App Review timeline; no accounts connected yet |
| 9 | **Microsoft Advertising API** | 3 | Campaign performance | Budgets/bids (gated) | Developer token + Microsoft Entra app OAuth | Throttling per account (**verify**) | Free | 🟡 | Confirm the brands actually spend on Microsoft Ads |
| 10 | **Bing Webmaster Tools API** | 2 | Query stats, crawl issues, backlinks | URL submission (IndexNow) | API key from Bing WMT | Daily quota per site (**verify**) | Free | ✅ | — |
| 11 | **Google Trends / trends providers** | 2–3 | Relative interest | — | No official public Google Trends API for general use (**verify alpha status**) → DataForSEO Trends endpoints | Per provider | DataForSEO per task | 🟡 | Normalised index, not volume — labelled as such |
| 12 | **Email platform** (Klaviyo / Shopify Email / other — **which?**) | 4 | Lists, campaigns, flows, metrics | Draft campaigns/flows (gated) | API key per platform | Per vendor | Vendor plan | ✅ | Consent sync |
| 13 | **WhatsApp Business Platform** (Cloud API) | 4 | Delivery/read receipts | Template messages (gated, consent-only) | Meta Business verification, WABA, approved templates | Messaging tiers by quality rating | Per message; India: marketing ≈ ₹1.09, utility/auth ≈ ₹0.145 (secondary source; **verify on Meta rate card**) | 🟡 | Consent, template approval, cost per send |
| 14 | **Telegram Bot API** | 4 | Bot updates | Messages to opted-in users / internal alerts | Bot token | ~30 msg/s global, 1 msg/s per chat (**verify**) | Free | ✅ | Users must start the bot first |
| 15 | **Social publishing** (Instagram/Facebook Graph, LinkedIn, X) | 4 | Post insights | Scheduled posts (gated) | Per-platform app review | Per platform | X API paid tiers | 🟡 | App reviews; X cost |
| 16 | **CRM** (which?) | 4 | Contacts, deals, tickets | Notes/tasks | API key/OAuth | Per vendor | — | ✅ | Unknown system |
| 17 | **Internal MySQL** | 1–2 | eSIM inventory, activations, usage, cost/margin per plan | — | Read-only replica user over private network / Cloud SQL Auth Proxy / SSH tunnel | — | — | ✅ | Needed for contribution margin and data-exhaustion triggers; schema unknown |
| 18 | **Internal product/order APIs** | 2–4 | Plan specs, coverage, partner networks, activation status | — | API keys | — | — | ✅ | Source of truth for product claims |
| 19 | **AI answer engines** | 3 | Brand mentions, citations, recommendation order | — | Provider APIs (OpenAI, Anthropic, Gemini with search grounding, Perplexity Sonar) + DataForSEO LLM Scraper/Mentions | Per provider | Per token / per task | 🟡 | API answers ≠ consumer UI answers → labelled separately; consumer-UI checks via licensed data or a **manual observation workflow**; do not automate logins/scraping against provider terms |
| 20 | **Competitor sites** | 3 | Prices, plans, pages (snapshots) | — | Public pages; respect robots.txt and terms; prefer feeds/sitemaps | Polite crawl rate | Compute only | 🟡 | ToS per site; store snapshots with timestamp + URL |
| 21 | **FX rates** | 1 | Daily rates | — | Open Exchange Rates / ECB / Shopify presentment rates | — | Free–low | ✅ | Use one rate source per report, recorded |

\* Customer PII is not needed for Phase 1 dashboards. We store a hashed customer id and country; names/emails are excluded until Phase 4 lifecycle work and a lawful-basis review.

## 3. Standard connector contract
Every connector implements: `auth()`, `test_connection()`, `scopes_granted()`, `backfill(start, end)`, `incremental_sync(cursor)`, `validate(batch)` (row counts, nulls, currency, duplicate keys, reconciliation thresholds), `quota_state()`, `cost_estimate()`, plus standard tables: `integration_connections`, `sync_runs`, `sync_errors`, `api_usage`. Retries: exponential backoff with jitter, honour `Retry-After`/throttle headers, dead-letter after N attempts, manual re-run from UI.

## 4. Credentials and access checklist (Phase 1)
| # | Item | Who | Status |
|---|---|---|---|
| C1 | GitHub repository (private) added to this project | Gaurav | Needed |
| C2 | Google Cloud org/project(s) for staging + prod, billing account | Gaurav / IT | Needed |
| C3 | BigQuery project id where GA4 is (or will be) exported | Gaurav | Needed |
| C4 | Shopify Dev Dashboard app installed on **ETravelSim** and **Matrix** stores; client secret in Secret Manager | Store owner | App created 2026-12-11; install + secret pending |
| C5 | Google Ads API access (Cloud project with Basic access) + OAuth by a user with access to all brand accounts / MCC id; ETravelSim Ads account id | Gaurav | Needed |
| C6 | GA4 property ids for Matrix; enable GA4→BigQuery export (daily + streaming) for both brands | Gaurav | Needed |
| C7 | Search Console: verify matrix.in; add `mos-runtime@…` as a Restricted user on both properties; enable bulk data export to BigQuery for both (`searchconsole_<brand>` datasets in visa-xo3lly) | Gaurav | Needed |
| C8 | DataForSEO API credentials for server use | Gaurav | Stored as `dataforseo-login` / `dataforseo-password` in visa-xo3lly (2026-12-12); runtime needs secretAccessor |
| C9 | Google Workspace OIDC client for SSO | IT | Needed |
| C10 | AI provider API keys (Anthropic, OpenAI, Google) with monthly caps | Gaurav | Needed |
| C11 | Merchant Center id for Matrix | Gaurav | Later (Ph2) |
| C12 | Internal MySQL read-only replica details | Tech team | Later (Ph2), sooner if margin is wanted in Phase 1 |

## Sources
- Google Ads API access levels: https://developers.google.com/google-ads/api/docs/api-policy/access-levels
- Shopify GraphQL Admin rate limits: https://shopify.dev/docs/apps/build/apis/graphql-admin/rate-limits
- Meta Marketing API rate limiting: https://developers.facebook.com/docs/marketing-api/overview/rate-limiting
- Search Console usage limits: https://developers.google.com/webmaster-tools/limits
- GA4 Data API quotas: https://developers.google.com/analytics/devguides/reporting/data/v1/quotas
- GA4 BigQuery export: https://support.google.com/analytics/answer/9823238
- Content API sunset: https://developers.google.com/shopping-content/guides/sunset
- DataForSEO SERP pricing: https://dataforseo.com/apis/serp-api/serp-api-pricing
- DataForSEO LLM Scraper pricing: https://dataforseo.com/pricing/ai-optimization/llm-scraper
- DataForSEO LLM Mentions pricing: https://dataforseo.com/pricing/ai-optimization/llm-mentions
- WhatsApp India rates (secondary): https://m.aisensy.com/blog/whatsapp-api-new-pricing/ ; official: https://developers.facebook.com/docs/whatsapp/pricing

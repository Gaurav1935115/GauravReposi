# Changelog
All notable changes. Format: Keep a Changelog; dates in IST.

## [Unreleased]
### Changed (Competitor Intelligence: settings per market)
- Each market now has its own competitors, topic words and search language, since competitors and the words people search with differ by country. Settings is split into "This market" (the market picked in the dropdown) and "All markets" (which markets are checked, shared monthly budget, weekly on/off). Where DataForSEO Labs offers more than one language, a market can be checked in several at once, each as its own entry ("Switzerland (French)", "Switzerland (German)") with its own competitors, topic words, checks and history: Canada English/French, Switzerland German/French/Italian, India English/Hindi, UAE English/Arabic (checked live 12 Dec; Germany and Spain accept only their own language). Up to 10 entries per brand in all. A market with nothing saved starts with the brand's suggested competitors and English topic words. The header says which language the shown check used. `PUT /api/v1/competitors/markets` (market + language; integrations.manage, audited); `PUT /settings` now covers only markets, budget and weekly. Migration 0012 (`competitor_markets`, filled from each brand's current competitors and topic words for every tracked market; `competitor_runs.language_code`) (D21).
### Changed (Competitor Intelligence: several markets)
- Each brand can track up to 10 Google markets at once, chosen from 26 (Settings: market chips with "+ Add a market"). Each market is checked separately, in its own search language (e.g. German for Germany, Japanese for Japan; DataForSEO rejects English there), and keeps its own footprints, keyword lists, history and changes; a Market dropdown next to the brand name switches between them and shows when each was last checked. Markets removed from Settings keep their earlier checks ("not tracked"). Run now runs the market shown; "Run all markets" runs every tracked market. The weekly check runs all tracked markets; the monthly budget covers all of them. Migration 0011 (`competitor_settings.markets`, filled from the old single market).
### Added (Competitor Intelligence v1)
- Competitor Intelligence page (read-only; nothing contacts any site). A weekly check (Mondays 09:30 IST) or Run now (integrations.manage) with a progress bar pulls from DataForSEO Labs for one Google market per brand: each tracked competitor's and the brand's search footprint (keywords, top 3, page one, page two, estimated monthly visits and traffic value), the change since the previous check, suggested competitors (sites sharing the most keywords), the **keyword gap** (a competitor on page one, the brand not in the top 100) and **outranked** keywords (both rank, competitor higher), merged across competitors, limited to topic words and without branded keywords. "What changed" lists the big moves (visits ±5%, page-one keywords ±10, new gap and outranked keywords).
- Sub-tabs Overview, Keyword gap, Outranked, Suggested competitors, Settings (competitors, market, topic words, monthly budget, weekly on/off); every table sortable, searchable, exportable, 50 rows per page. Estimates are labelled as DataForSEO's.
- Spend capped per brand per month (default US$10, about US$0.75 per check with 8 competitors). `GET /api/v1/competitors`, `PUT /api/v1/competitors/settings`, `POST /api/v1/competitors/runs`; worker tasks `competitors_run`, `competitors_weekly`; migration 0010; every change audited (D20).
### Changed (icons on menus and tabs)
- Every sidebar menu item and every sub-tab now has an icon before its name (Lucide line icons, `lucide-react`), in light and dark mode; the active item's icon takes the highlight colour. Sub-tab icons come from one shared map (`components/TabIcon.tsx`), so the same tab key shows the same icon on every page.
### Added (Backlink Intelligence v1)
- Backlink Intelligence page (read-only; nothing contacts any site). A weekly check (Mondays 09:00 IST) or Run now (integrations.manage) with a progress bar pulls from DataForSEO's Backlinks API: the backlink profile of the brand and up to 8 competitors (rank, linking sites, backlinks, nofollow, broken, spam score, change since the last check, history), the brand's 1,000 strongest linking sites and the 200 most recently lost, new and lost sites in the last 30 days, the top 200 anchors, and the **link gap**: sites linking to a competitor but not to the brand, merged across competitors, with each site's own rank and spam score, link type (followed / mostly nofollow / mostly sponsored), best prospects first. Likely spam (score 30+) is flagged and hidden by default.
- Sub-tabs Overview, Link gap, Linking sites (all / new / lost), Anchors, Settings (competitors, monthly budget, weekly on/off); every table sortable, searchable, exportable, 50 rows per page.
- Spend capped per brand per month (default US$10, about US$0.50 per check with 8 competitors), checked before every call; a missing Backlinks API activation or rejected login stops the check with a clear message. `GET /api/v1/backlinks`, `PUT /api/v1/backlinks/settings`, `POST /api/v1/backlinks/runs`; worker tasks `backlinks_run`, `backlinks_weekly`; migration 0009; every change audited.
### Changed (tables show 50 rows at a time)
- Every sortable table now shows 50 rows per page with First / Previous / Next / Last and "1–50 of 1,281" (Knowledge Base product facts, Merchant Center products, issues and offers, Google Ads tables, Search Console, keyword rankings, website and AI traffic breakdowns, conversion, Action Centre evidence, Content Studio, AI answers). Sorting, searching or filtering goes back to page 1. Export CSV still downloads every matching row, not just the page. Replaces the old 300-row caps and "Show more".
### Added (AI Visibility: prompt tracking)
- AI answers tab: track up to 100 customer questions per brand and see what ChatGPT, Gemini and Perplexity (Claude optional) answer, through DataForSEO's LLM Responses API with web search on, asked from a chosen country. For each answer: is the brand named, at which position among the tracked brands, is its site cited, which competitors are named and cited. Per-assistant mention and citation rates, share of voice against competitors, the sites the assistants cite, a prompt × assistant grid (sortable, searchable, CSV export) and the full answer with its sources. Answers are external text: matched by name in code and shown as plain text, never sent to another model.
- Weekly check every Monday 08:30 IST plus Run now (people who manage integrations) with a live progress bar. Spend is capped per brand per month (default US$20, DataForSEO's own cost per answer); a run stops before an answer that would go over. One failed answer is recorded and the run carries on; a rejected login stops it.
- Prompt ideas from Search Console queries of 3+ words; pause/resume prompts; settings for assistants, country, other brand names, competitors and budget. `GET /api/v1/ai-visibility/answers`, `/answers/{id}`, `/prompt-ideas`; `POST /prompts`, `PATCH /prompts/{id}`, `PUT /settings`, `POST /runs`; worker tasks `ai_answers_run`, `ai_answers_weekly`; migration 0008. Every change audited.
### Added (AI Visibility: AI referral traffic)
- AI Visibility page, AI traffic tab: GA4 sessions referred by AI assistants (ChatGPT, Perplexity, Gemini, Copilot, Claude, Meta AI, DeepSeek, Grok, Mistral, You.com), with share of all sessions, purchases, conversion rate against the site average, GA4 revenue, a daily trend with the previous period dotted, sessions by assistant, and sortable, searchable, exportable breakdowns by assistant, landing page, country and device. `GET /api/v1/ai-visibility/traffic`; assistant patterns in `mos.metrics.ai_traffic` (same rules in SQL and Python, unit-tested). Figures are a floor: links opened without a source count as Direct in GA4.
- The website trend chart and breakdown table are now shared components (`WebTrend`, `WebBreakdown`).
### Added (Content Studio v1)
- Content Studio page: create an article from a target keyword (or pick an idea from Search Console queries at positions 4-20), the AI writes a brief, you review or edit it, then the AI writes the draft (meta title and description, slug, H1, Markdown body, FAQ). Writing runs in the worker with a live progress indicator; the page updates by itself.
- The AI sees only the brand's approved Knowledge Base entries, matching Shopify product facts and (as untrusted data) related Search Console queries; the Sources tab shows exactly what it was given.
- Deterministic checks on every draft: each data amount, validity, price and percentage must match a product fact or an approved entry (a mismatch blocks approval); "unlimited" needs a source; superlatives and guarantees are flagged; SEO suggestions for title/description length, keyword placement, headings, length, FAQ and slug.
- Edit the brief and draft by hand (checks rerun), approve (`content.approve`) or reject, reopen, full history. Approved articles download as Markdown or copy as HTML for the Shopify blog editor; nothing is published automatically. Every change audited. `/api/v1/content/*`, worker task `content_generate`, migration 0007, US$1 AI cap per generation (`CONTENT_BUDGET_USD`).
### Added (Knowledge Base v1)
- Knowledge Base page with a Product facts tab: every Shopify plan with destination, data, validity, calls, eSIM/physical, recharge and price, read from product and variant titles (never guessed; unreadable titles are flagged so they can be fixed in Shopify). Search, filters, sortable columns, CSV export. New dbt view `stg_shopify__product_variants`; `GET /api/v1/knowledge/products`.
- Brand entries (guidelines, policies, approved claims, glossary, competitors, learnings): draft → approve → archive/restore, version history, source links, search. Editing an approved entry needs re-approval. Every change audited. `GET/POST/PUT /api/v1/knowledge/entries`, `POST .../decision`, `GET .../versions`; migration 0006.
### Added (light / dark mode, loading indicators)
- Light / dark / system theme switcher in the top bar, remembered per browser and applied before the page paints (no white flash). Dark mode re-points Tailwind's colour variables, so every page, table and chart follows; chart lines use theme colours instead of fixed hex.
- Circular progress indicator while data loads on every data page (dashboard, Google Ads, Merchant Center, website, conversion, Search Console, rankings, Action Centre, integrations). Changing the period keeps the old figures dimmed with a "Loading the new period" spinner instead of leaving stale numbers looking current. Shared `useApi` hook.
### Changed (SEO chart)
- Search Console trend now shows values in a tooltip at the pointer, with the previous period as a dotted line (API adds `previous_daily`). Average position is drawn best-at-top and the comparison says "better" or "worse".
### Fixed (Action Centre rules on BigQuery)
- The Action Centre run failed on real BigQuery with "Aggregations of aggregations are not allowed": the low-CTR-queries and wasted-search-terms queries used column names that BigQuery resolved to their own SELECT aliases. Columns are now table-qualified (checked against staging); `top_page` ignores null pages.
- A failed run now shows a short reason for Google API errors (e.g. the BigQuery message) under Run now.
### Changed (Action Centre run feedback)
- The line under Run now says what happened: counts, "No rule found anything to flag" when nothing qualified, whether AI explanations were written, off (no key) or failed and why (error class only), and the error class when a run fails.
- An AI provider error (bad key, network, refusal) no longer fails the whole rules run; items are saved without an explanation. The Claude key is trimmed of stray whitespace.
### Fixed
- Staging deploy failed after PR 37 because `mos-anthropic-api-key` had already been created by hand; Terraform now adopts the existing secret (import block) and never replaces it (replication ignored, prevent_destroy).
### Added (Claude for the AI gateway)
- Action Centre **Run now** button (people who can approve): runs the rules immediately instead of waiting for 07:45 IST, one run at a time, with a live status line and the list reloading when it finishes. Re-runs also add an AI explanation to open items that don't have one yet. `POST/GET /api/v1/actions/run`, audited.
- Sidebar highlights the page you are on (blue bar and background, `aria-current="page"`).
- Claude adapter for the AI gateway (`mos.ai_gateway.anthropic_adapter`, Anthropic SDK, structured JSON output, server-side refusal fallback) and `build_gateway()`; the daily Action Centre run now writes evidence-only explanations when a key is configured. Model `claude-opus-5-5` (setting `MOS_AI_MODEL`), US$1 cap per run (`MOS_AI_RUN_BUDGET_USD`), cost logged per call.
- Terraform: empty secret `mos-anthropic-api-key` with runtime read access; the API key is added by hand (infra/terraform/README.md). Without a key, AI stays off.
### Changed (Shopify history import readiness)
- `stg_shopify__orders` is now an incremental table (merge by brand and order, partitioned by order month): each hourly dbt run reads only raw partitions ingested since the last run, so importing the full order history (~960k ETravelSim orders since Dec 2020) doesn't make every run rescan all payloads. An older copy of an order never overwrites a newer one.
- Line items are kept as a compact `line_items` column on the orders table; `stg_shopify__order_lines` is now a view over it and no longer reads raw payloads (same rows and units, checked on staging data).
### Added (Order reconciliation)
- **Conversion Intelligence** page is now live (phase 1), per brand: Shopify orders vs GA4 purchases vs Google Ads conversions, 7, 28 or 90 days. Sub-tabs: Overview, Shopify sales channels, GA4 channels.
  - GA4 purchases are matched to Shopify orders by order id (GA4 transaction_id = Shopify order id), so "tracked" means GA4 recorded that exact order. Tiles: orders, revenue, GA4 purchases, GA4 revenue, share tracked, orders GA4 missed, GA4 purchases not in Shopify, Ads conversions and value, Ads conversions per GA4 paid purchase.
  - Three-line daily chart (orders or revenue) with a pointer tooltip; "Online store tracking" and "Sales GA4 cannot see" cards; sales-channel and GA4-channel tables with sort, search and Export CSV.
  - Ads totals are shown only when Ads data covers every day of the period; the period ends on the newest day Shopify, GA4 and (if within 3 days) Ads have all loaded. Previous-period comparison only when Shopify history covers it.
- dbt models `stg_ga4__purchases` (one row per GA4 transaction) and mart `order_reconciliation_daily` (matched / shopify_only / ga4_only per day, sales channel and GA4 channel).
- `GET /api/v1/reconciliation?days=&brand_id=`; arithmetic in `mos.metrics.reconciliation` (unit-tested). Read-only.
### Added (Website analytics)
- New **Website Analytics** page (sidebar, after Performance Marketing), per brand, from the GA4 BigQuery export. Sub-tabs: Overview, Channels, Source / medium, Campaigns, Landing pages, Devices, Countries.
  - Overview: sessions, users, new users, engagement rate, average engagement time, purchases, conversion rate, GA4 revenue and revenue per session against the previous period; daily chart (sessions, users, purchases, revenue) with the previous period dotted and a tooltip at the pointer; shopping funnel (viewed product, added to cart, began checkout, purchased) with the previous period marked; top channels and landing pages.
  - Breakdown tabs: sortable columns, search box, Export CSV; landing pages link to the live page.
- dbt model `stg_ga4__sessions` (one row per session per day, incremental, partitioned by date): channel, source / medium, campaign, landing page, device, country, engagement, funnel flags, purchases and GA4 revenue in the brand currency (ETravelSim: GA4's USD conversion; Matrix: INR purchases only, no FX guess).
- `GET /api/v1/website-analytics?days=&brand_id=`; arithmetic in `mos.metrics.website` (unit-tested). Read-only.
### Added (Merchant Center)
- Brand switcher moved from the top bar to tabs under "Marketing OS" in the sidebar (All / Matrix / ETravelSim); the global period filter was removed from the top bar (each page has its own period; the Executive Dashboard now has its own period selector).
- Export CSV button at the top right of every data table (Google Ads, Merchant Center, Search Console, keyword rankings, Action Centre evidence): exports the filtered, sorted rows in the browser, UTF-8 with BOM for Excel, formula-like text neutralised. Wide tables now scroll inside their box instead of widening the page.
- Google Ads tab: chart tooltip follows the pointer and shows this period (solid line) against the previous period (dotted line) with the day's change; new Ad groups and Keywords views (match type, quality score, CTR, CPC, CPA, ROAS, ROAS before) from new dbt models stg_google_ads__ad_group_daily / stg_google_ads__keyword_daily; search boxes on Campaigns, Ad groups and Keywords.
- Performance Marketing > Google Ads tab (read-only, from the Ads BigQuery transfer): spend, clicks, CPC, conversions, CPA, conversion value and Ads-reported ROAS against the previous period (compared only when that period is fully loaded); daily trend; sortable campaign table with ROAS before/after; search terms with spend and no conversions flagged as wasted spend. API `GET /api/v1/google-ads`.
- Every data table (Search Console, keyword rankings, Merchant Center, Action Centre evidence) now has sortable column headers with ▲/▼ arrows (first click natural order, second flips, third clears).
- Performance Marketing is now live with a Merchant Center tab, per brand. Its sub-tabs:
  - Overview: products, share fully approved, disapproved or limited, pending, issues to fix, a status bar, and Shopping clicks, impressions and CTR against the previous period with a daily trend.
  - Issues: grouped, with what stops products showing listed first and Google help links.
  - Products with issues: filter by issue, status or text.
  - Top products: by Shopping clicks.
- dbt staging models over the Merchant Center BigQuery Data Transfer in `visa-xo3lly.merchant_center`:
  - `stg_merchant_center__products`: the newest snapshot, with a derived status of approved, limited, disapproved, pending or not listed.
  - `stg_merchant_center__product_issues`.
  - `stg_merchant_center__product_performance_daily`.
  - Accounts are mapped to brands in `merchant_center_accounts` (492245114 = ETravelSim, 744548012 = Matrix). An account without tables is skipped.
- `GET /api/v1/merchant-center?days=&brand_id=`; arithmetic in `mos.metrics.merchant_center` (unit-tested).
- Read-only. Nothing is changed in Merchant Center; fixes are made in Shopify or Merchant Center.
### Added (Search Console on the SEO page)
- SEO Intelligence now has two tabs, Search Console (new) and Keyword rankings. Search Console has sub-tabs (Overview, Opportunities, Top queries, Top pages, Countries & devices) and shows, per brand: clicks, impressions, click-through rate and average position against the previous period of the same length; a daily trend for one measure at a time with hover values; opportunities (queries at average positions 4–20 with enough impressions); top queries and top pages with clicks, change, CTR, position and positions moved; countries and devices. 7, 28, 90 or 180 days.
- The period ends on the newest *complete* Search Console day (one fetched after the day ended in Pacific time), so a partly loaded latest day never looks like a drop.
- `GET /api/v1/search-console?days=&brand_id=`; arithmetic in `mos.metrics.search_console` (unit-tested). Totals come from `brand_daily`; query and page tables come from Google's top rows and are labelled as such.
- Warehouse: new mart `mos_marts.search_page_query_daily` (partitioned by date, clustered by brand and query) so the page and the Action Centre's low-CTR rule no longer re-parse the raw JSON (about 600 MB per read before).
### Changed (Connect with Google as the default)
- The Search Console form now leads with Connect with Google; adding a property with the service account moved under "Other ways to connect". Each Search Console card has a "Reconnect Google" button (highlighted when the connection is in error), which signs in again and replaces the stored token, for example after access was revoked or to switch to a shared account. Decision D15: future Google API connectors use the same sign-in.
- Search Console syncs report progress as days loaded ("96 of 486 days loaded"); the first sync loads about 16 months, one day at a time.
### Added (Search Console: Connect with Google)
- Search Console can be connected with a brand manager's own Google sign-in (read-only `webmasters.readonly`), because Google refuses to add new service accounts as Search Console users ("email not found"). The refresh token is stored in Secret Manager (`mos-gsc-oauth-tokens`), never in the database; the property must be readable by that account before anything is saved; connecting again replaces the token. The connection card shows which Google account it uses. Decision D14.
- `POST /api/v1/integrations/google/start` and `/finish`; web callback page `/integrations/google/callback`.
- Terraform: enables the Search Console API in staging, creates `mos-google-oauth-client-secret` (value added by hand) and `mos-gsc-oauth-tokens`, passes their references to the API and worker.
### Fixed (rank tracking: Google redirect links)
- Google now links search results through `google.com/goto` redirects, which DataForSEO's live mode leaves unresolved unless asked, so the first check (12 Dec) saw only "google.com" and recorded every keyword as not ranking. Checks now ask DataForSEO to resolve them (`resolve_goto_urls`, no extra charge, slower), run 8 at a time to stay fast, and a check that still has unresolved links where the domain wasn't found is rejected as "ranking unknown" instead of being stored as not ranking. The warehouse model drops the 12 Dec checks affected.
### Added (keyword rankings page)
- SEO Intelligence page (`/seo`, now in the sidebar): per brand, each tracked keyword's latest Google position, change since the previous check (up, down, new in results, dropped out), best position, position history, the ranking page and the top five competing domains. Summary tiles (top 3, top 10, not ranking, moved), filters by position, movement and country, sorting and search. Data status (live, cached, unavailable) and source shown; nothing is filled in for keywords not in the checked results.
- `GET /api/v1/rankings?days=&brand_id=` reads `mos_stg.stg_dataforseo__serp_rank_daily`; movement and summary are computed in `mos.metrics.rankings` (unit-tested).
### Added (sync progress)
- Integrations page: a running sync shows a progress bar on its card ("12 of 56 keywords checked" for rank tracking; a moving bar for connectors that don't report counts) and the page refreshes every 5 s while it runs. Refresh now and Import history are disabled while a sync is queued or running, and the API refuses a second one with 409.
- `sync_runs.progress_done` / `progress_total` (migration 0005); connectors report progress through `BaseConnector.report_progress`. Sync history shows a running run as RUNNING (it showed DEGRADED).
### Fixed (rotated secrets)
- Secret Manager values are cached for 5 minutes instead of for the life of the process, so a rotated secret (for example a corrected DataForSEO password) is picked up without a redeploy.
### Fixed (DataForSEO sign-in)
- DataForSEO login and password are trimmed before use: secrets created with `echo` end in a newline, which made DataForSEO reject them.
- A failed connection test now says what to check for each integration (it always gave the Shopify hint about tokens and app scopes).
### Fixed (keyword form)
- Keyword lines accept country names as well as codes ("Germany", "UK", "USA" → DE, GB, US), and searches default to the country's main language (German for Germany, Japanese for Japan) instead of always English. An optional fourth column sets the language. Bad lines are summarised in one message instead of one error per line. A pasted header row ("keyword | country | device") is skipped.
- Integrations page: a form's result or error shows under that form only (it appeared under all three add-forms).
### Added (Sprint 5, part 3: DataForSEO rank tracking)
- `dataforseo` connector: once a day, each tracked keyword's Google organic position for the brand's domain (first 20 results, desktop or mobile, 16 countries), the ranking URL and the top ten organic domains. "Not in the top 20" is stored as a null rank, never guessed. Past rankings can't be fetched, so tracking starts on the day it's connected.
- Monthly budget per connection (default US$50): calls stop before the month's recorded DataForSEO cost would pass it, with a `budget_stopped` data-quality warning. `api_usage.cost_usd` now records real provider cost.
- Integrations API: create a DataForSEO connection (domain, login and password secret references, keywords, budget); `PUT /api/v1/integrations/{id}/keywords` replaces keywords and budget (audited).
- Integrations page: "Track keyword rankings" form, tracked-keyword editor and 30-day spend against budget.
- dbt `stg_dataforseo__serp_rank_daily`; Terraform pre-creates `raw_dataforseo.serp_rank_daily`.
### Fixed (staging deploy)
- Staging deploys failed from PR 17 on (they never reached the build step): the first, targeted `terraform apply` left out the BigQuery tables named in the FX `moved` block, which Terraform refuses. The targeted apply now includes them. Staging was still running the PR 16 build.
### Added (Sprint 5, part 2: more rules and AI explanations)
- Rule **wasted search terms**: Google Ads search terms over the last 30 days (to two days ago) with at least 10 clicks, at least ₹3,000 / US$40 cost and zero conversions, skipping terms already excluded; top 20 by cost, medium risk.
- Rule **products with views but no sales**: GA4 product views (at least 300 in 14 days) with no Shopify orders in the same window; top 15, low risk.
- dbt `stg_google_ads__search_term_daily` (every account's search query report), `stg_ga4__item_views_daily` (product id taken from the `shopify_<CC>_<product>_<variant>` item id), `stg_shopify__order_lines` (latest version of each order, test and cancelled orders excluded) and the `product_daily` mart.
- AI explanations (`mos.recommendations.explain`): new Action Centre items can get a 2–4 sentence explanation written through the AI gateway from the item's own evidence, passed as untrusted data and checked against a schema. Any explanation that quotes a number not in the evidence is thrown away. Failures, budget limits or no configured provider leave the explanation empty; the deterministic summary always stands alone. The daily task does not pass a gateway yet, because no provider adapter is configured.
- Action Centre page renders list evidence (search terms, products) as tables.
### Added (Sprint 5, part 1: Action Centre)
- `recommendations` and `recommendation_comments` tables (Alembic 0004).
- Deterministic rules (`mos.recommendations.rules`): **ROAS drop** (≥20% week on week, both weeks fully covered, minimum weekly spend), **tracking discrepancy** (Ads conversions = 0 on ≥2 days with spend and orders; or Ads conversions > 110% of Shopify orders), **low-CTR queries** (Search Console, page one, ≥1,000 impressions, CTR < 1%). Periods with missing days are skipped, never estimated. Evidence stores the numbers, thresholds, sources and load times.
- Daily Celery task at 07:45 IST runs the rules for every active brand. Re-runs update open items, never touch decided ones, and expire open items not seen for 7 days. Creations are audited.
- `/api/v1/actions`: list by brand and status, approve / reject / mark done / reopen (low and medium risk need `actions.approve.standard`, high risk `actions.approve.high_risk`; the owner may mark done), assign owner, comments. Every change is audited; brands a user can't see return 404.
- Action Centre page: status tabs, risk badges, evidence tables with sources, decisions with notes, assign to me, comments. Approving records a decision only; nothing external changes.
### Fixed (history import)
- Import history now starts at midnight in the brand's reporting timezone (IST), not midnight UTC. A 1 November start left out orders from 00:00–05:30 IST on 1 November (107 ETravelSim orders).
### Added (Search Console)
- `search_console` connector (Search Analytics API) in the integration hub. It reads with the runtime service account, which the property owner adds as a Restricted user, so no secret is stored. The first sync loads 16 months; later syncs (twice a day) re-read the last 3 days. Streams: `site_daily` (date x country x device totals) and `page_query_daily` (top 5,000 page x query pairs per day by clicks), written to `raw_search_console`.
- dbt `stg_search_console__site_daily` and `stg_search_console__page_query_daily` keep only the newest sync per brand and day; `brand_daily` gains `search_clicks`, `search_impressions`, `search_position` (impression-weighted) and `search_fetched_at`.
- Executive Dashboard: Google Search clicks, impressions, click-through rate and average position per brand. A lower position counts as an improvement.
- Integrations page: "Connect a Search Console property" form.
- Terraform pre-creates the `raw_search_console` tables (the FX table moved into the same `raw_table` resource with a `moved` block, so it is not recreated).
### Added (Sprint 4, part 1: Executive Dashboard)
- `GET /api/v1/dashboard/summary?period=last_7|last_30|mtd|prev_month[&brand_id=]`: per-brand KPIs from `mos_marts.brand_daily` (net revenue, orders, AOV, new-customer orders, Google Ads spend, ROAS, sessions, conversion rate) with previous-period change, days covered, source, last load time and `data_status` (live / cached / unavailable). Periods end yesterday. Ratios are computed from summed numerators and denominators. Brands are never added together (different currencies). Parameterised BigQuery query with a 5-minute in-process cache and a 1 GB billing cap. Without a warehouse every KPI is `unavailable`.
- Executive Dashboard page shows those KPIs per brand with change, status badge, partial-coverage marker, a source/freshness tooltip and a daily table.
### Fixed
- Dashboard % change is shown only when the previous period has at least as many days of data as the current one. Comparing a fully loaded week with a barely loaded one gave changes like +22,726%. The API returns `previous_days_covered`, and the tile tooltip says why no change is shown.
- Google Ads spend was attributed to Matrix because the account is named "Matrix". Gaurav confirmed 348-127-1595 is **ETravelSim's** account and Matrix's is "Matrix (new)" 976-155-2799. Brand now comes from a customer-id mapping (`google_ads_accounts`); accounts are picked up automatically once their BigQuery Data Transfer tables exist. Ad spend and conversion value are converted from the account currency (INR) to the brand base currency at the ECB rate.
### Added (Sprint 3, part 2: FX)
- ECB euro reference rates: worker task `fx_refresh` (hourly at :05; first run loads from 2020-01-01, later runs re-read 7 days) writes `raw_fx.ecb_rates`; dbt `stg_fx__ecb_rates` and `fx_daily` (every day and currency, carried forward over weekends/holidays for at most 7 days).
- `brand_daily` converts orders whose Shopify money is not the brand's base currency (some ETravelSim orders are EUR, GBP, ZAR, ...) at the order date's ECB rate. Orders without a usable rate are counted in `orders_unconverted` and left out of revenue (`revenue_complete = false`).
### Added (Sprint 3, part 1)
- dbt warehouse models (`warehouse/dbt`): `stg_shopify__orders` (latest version of each order), `stg_google_ads__campaign_daily` (Matrix, from the Google Ads BigQuery transfer), `stg_ga4__sessions_daily` (both brands, native export, incremental with a 3-day lookback, by default channel group) and the `brand_daily` mart (orders, revenue, refunds, ad spend/clicks/conversions, sessions, ROAS, per-source freshness). Tests: unique keys, one order per brand, one Ads partition per day, no ROAS across currencies.
- `mos-dbt` Cloud Run job (`dbt build`) started hourly by Cloud Scheduler; `dbt` image built by the deploy workflow; CI runs `dbt parse --warn-error` and builds the image.

### Fixed
- BigQuery sink stored each raw row's payload as a JSON-encoded *string* inside the JSON column. New rows store the object; staging models decode the older rows.
- Integrations: adding a Shopify store no longer clears the form on an error, shows the result next to the form, defaults to the brand picked in the header, and says which brand to switch to when the new connection is filtered out of view.
- Integrations page: an open sync-history table was fetched once and never refreshed, so it kept showing old failed runs after a successful sync. Open tables now reload with the page data, which refreshes every 30 s while the tab is visible.
- BigQuery `raw_shopify` dataset is created by Terraform (location US), and the BigQuery sink creates a missing `raw_<source>` dataset before loading. The first live sync fetched 500 valid orders and then failed with "dataset not found".
- Shopify order queries no longer select `customer { id }` unless the app holds the `read_customers` scope (detected at sync time; config `customer_ids` overrides), because Shopify rejects the whole query without it. Without the scope `customer_hash` is empty and repeat-customer/LTV metrics are unavailable.
- Shopify: a new connection's first incremental sync looks back 3 days instead of paging the whole store through the regular API (≈96k calls for ETravelSim's ~959k orders). Incremental runs also never reach back more than 30 days, even with an old cursor. History comes from the bulk "Import history" backfill.
- Staging deploy tags images per workflow run. Re-running a deploy for the same commit reused the tag, so Terraform saw no change and the web app kept the build without the Google sign-in client ID.
- API answers `/health` and `/ready` as well as `/healthz` / `/readyz`: Cloud Run's front end reserves `/healthz`, which failed the first staging smoke test (infrastructure and migrations had applied cleanly).

### Added
- Staging infrastructure (`infra/terraform`, project `marketing-os-staging-517405`): Cloud Run API and web, Celery on a Cloud Run worker pool, Cloud SQL Postgres 16 with PITR, Memorystore Redis, Secret Manager app secrets, Artifact Registry with cleanup, runtime service accounts. `deploy-staging` workflow (keyless WIF auth, build + push, `terraform apply`, migration job, smoke test), off until `STAGING_DEPLOY_ENABLED=true`. CI now checks `terraform fmt` and `validate`.
- Shopify Dev Dashboard app auth: a connection can carry the app's client ID; the platform exchanges client ID + secret (from Secret Manager) for a 24-hour Admin API token via the client-credentials grant, caches it, refreshes it 15 minutes before expiry and once on a 401. Webhooks for these connections are verified with the client secret. Legacy long-lived tokens still work.

### Added (Sprint 2)
- Integration hub: `integration_connections`, `sync_runs`, `sync_errors`, `api_usage`, `data_quality_checks`, `webhook_events` (migration 0003). Lease-based lock so only one sync per connection runs at a time; per-batch checkpoints.
- Shopify connector (Admin GraphQL 2026-10): bulk-operation history import month by month (resumable), incremental sync of orders and products by `updated_at` with overlap, cost-aware throttling (reads `extensions.cost`), retries on THROTTLED/429/5xx. Rows are PII-free: country codes only, customer ids HMAC-pseudonymised, emails stripped from landing URLs.
- Shopify webhooks with HMAC verification, shop-domain check and idempotency; a webhook triggers an incremental sync rather than trusting the payload.
- Secret references (`gsm:` Secret Manager, `env:` dev only); raw tokens are refused by the API.
- BigQuery raw sink (batch load jobs, partitioned by ingest time) and an in-memory sink for dev/tests.
- Integrations API and page: status, live/cached/unavailable, last success/error, 30-day API usage, data-quality results, sync history, test connection, refresh now, import history, add Shopify connection.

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

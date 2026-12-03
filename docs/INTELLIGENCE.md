# SEOForge intelligence toolkit

Python 3.12+; runtime scripts use standard library only. Run from an explicitly authorized local environment. All examples below are fictional. Keep outputs private and never commit account data, tokens, customer identifiers, query exports, screenshots or private reports.

## Scope and evidence

The crawler accepts an exact approved origin, 1–100 pages, 1–10 seconds between requests, and at most five same-origin sitemap documents. It reads public HTTPS source HTML with no cookies, credential login, form interaction or automatic external redirects. A loopback-only fixture option supports tests. It rejects common private route patterns and query URLs, checks public addresses, and conservatively stops on unsupported robots rules. This is not a hardened hosted crawler, network sandbox or full robots implementation. Use only on owner-authorized sites in a controlled local environment; review custom private paths manually. A partial crawl, source HTML, sitemap entry or valid JSON-LD does not prove rendering, indexing, full coverage or rich result eligibility.

```sh
python scripts/seo_crawl.py https://example.test/ --approved-origin https://example.test --limit 30 > private-snapshot.json
python scripts/seo_intelligence.py links private-snapshot.json
python scripts/seo_intelligence.py compare before.json after.json required-urls.json
python scripts/seo_intelligence.py report after.json
````

Use a JSON array of exact approved public URLs for required-urls. Compare snapshots of the same origin collected at comparable points. The comparator returns 0 pass, 1 blocker, 2 review/not verified; incomplete scope is never a full-site certificate. Page and sitemap evidence is limited to recorded observations.

## Google evidence

Prefer supplied exports or a supported authorized connector. Optional Google adapter uses the official Search Analytics query and GA4 Data API runReport read-only reporting endpoints (HTTP POST is used to query, not change configuration). Provide a short-lived OAuth token through the private process environment `SEOFORGE_GOOGLE_ACCESS_TOKEN`, scoped to the authorized property and the relevant read-only scope, outside repository and logs. No token acquisition or refresh service is bundled. Do not paste secrets into chat. One page per call, bounded row limit and explicit offset; no automatic retries or billing. Only run after separate property/access and cost approval. Mock tests validate request construction, not live permissions or provider compatibility.

```sh
python scripts/google_reports.py gsc sc-domain:example.test 2026-01-01 2026-01-31 --approve-provider-read > private-gsc.json
python scripts/seo_intelligence.py keywords private-gsc.json
python scripts/google_reports.py ga4 123 2026-01-01 2026-01-31 --approve-provider-read > private-ga4.json
python scripts/seo_observations.py analytics private-ga4.json
````

GSC query/page rows are limited, not property totals or actual live rank; overlapping segments must not be summed. GA4 uses organic search landing-page sessions, engaged sessions and key events; key events are not independently verified conversions. The current adapter does not implement URL Inspection, full pagination, live SERP, AI-specific metrics or Business Profile access. Use official exports for those, and respect provider availability.

## Offline observations and engineering

Use `python scripts/seo_observations.py ai|local|performance|analytics input.json` (choose one mode). AI observations require engine, query, collection date, source, status and citation URL for cited results. Local comparison requires approved_business and listings with source/date; compare name/address/phone/website without assuming a formatting difference is an error. Performance measurements specify metric, kind (field/lab), unit, value, source/date and percentile for field evidence. Use p75 for Core Web Vitals decisions; no ranking claims. See sample fixtures in tests.

Use `python scripts/seo_intelligence.py handoff handoff.json` with repository, revision, environment, finding_id, target, evidence, expected, verification, mode (check/fix) and affected_paths. This produces a review record, not a code change or authorization. Share only approved redacted evidence with DevFlowForge. Confirm architecture connections, regression tests, approval and rollback separately.

## Monitoring and reporting

```sh
python scripts/seo_monitor.py monitoring-config.json before.json after.json private-report-2026-12-04
````

Config: `{"mode":"review-only","origin":"https://example.test","required_urls":["https://example.test/"]}`. Provide already collected snapshots. The runner writes a new restricted directory and report JSON/Markdown. No active schedule, email, network or publication. To enable scheduling later, use a separately approved private runner/CI workflow with explicit site and data access, retention, budget and frequency (daily technical checks, weekly search data, monthly review). Never send real provider data to public GitHub artifacts. Keep schedules disabled until approved; do not enable scheduled calls based on plugin installation alone.

## Official references

- https://developers.google.com/webmaster-tools/v1/searchanalytics/query
- https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/properties/runReport
- https://developers.google.com/search/docs/appearance/ai-features
- https://developers.google.com/search/docs/crawling-indexing/robots/intro
- https://web.dev/articles/vitals
- https://github.com/vishaalzala/DevFlowForge

Reference external tools only as optional integrations. No third-party source copied. Verify current APIs, permissions and search guidance at use time.

---
name: seo-regression-testing
description: "Use when checking SEO regressions before or after website changes, migrations, template updates, canonical or robots changes, and release approval."
---

# SEO Regression Testing

Define required public URLs and comparable snapshots from the same logical origin. Use `../../scripts/seo_intelligence.py compare` with the explicit required URL list; read `../../docs/INTELLIGENCE.md`. New noindex or required public pages becoming unavailable and private-route sitemap candidates block release; canonical, title or schema changes require review. Missing observations are Not verified. Compare rendered output separately where supported, and check redirect mapping, intentional migration decisions and measured performance budgets. A passing declared subset does not prove complete SEO coverage. Never deploy or merge based solely on an automated report.

## Output

Return scope, dated evidence, observed versus suspected findings, proposed changes, exact verification status and remaining limitations. Do not invent access, metrics or test results. Preserve client privacy and require authorization for external actions.

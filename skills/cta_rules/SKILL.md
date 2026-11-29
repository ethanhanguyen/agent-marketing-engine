---
name: cta_rules
description: CTA construction rules for all generated content. Injected into writing agents. Configured per company.
---

# CTA rules (generic — configured per company)

- The only CTA in any asset is the company's **primary offer**, defined by the
  active company pack and settings: URL = `AF_CTA_BASE_URL` + optional segment
  query; label = `AF_CTA_LABEL`.
- The CTA URL is always built with the `custom:cta_link_builder` tool — never
  typed by hand. Segment slugs come from the active pack's segments.md.
- Assets aimed at "all" audiences use the bare CTA URL.
- Never imply the offer costs money, requires a call first, or has a waiting
  list unless the active pack's profile.md says so.
- One CTA per asset. Never two competing asks in the same asset unless the
  calendar item explicitly says so.

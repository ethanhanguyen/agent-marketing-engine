# agent-marketing-engine

An agentic **marketing engine** for any business — the full loop:
**market intelligence → strategy → human approval → weekly content calendar →
production with review → dry-run-first publishing → performance analytics →
next cycle.**

Built on the [agent-foundation](https://github.com/ethanhanguyen/agent-foundation)
CrewAI scaffold: multi-agent crews, event-driven flows, typed contracts, MCP
integrations, observability, and an admin console with human approval gates.

**The engine contains zero company-specific data.** Every business onboards
through a *company pack* — a small set of markdown files that lives outside the
repo (gitignored) and feeds every crew. The repo ships a fictional
`company_template/` so you can run end-to-end immediately.

## How onboarding works

```
flows/intake_flow.py  (once per business)
  website URL or pasted text
    → company_intake_crew reads the site (Playwright MCP + http tool)
    → PackDraft (validated Pydantic): profile, segments, proof points, voice
    → ◆ GATE-0: you verify every figure in the admin console before anything
      downstream sees it
    → pack written to data/companies/<slug>/ (gitignored, private)
```

Set `AF_COMPANY_SLUG=<slug>` and the entire engine runs that business.

## The pipeline (after onboarding)

```
FLOW A: build_flow.py (quarterly, human-paced)
  market_intel_crew ──► MarketBrief ──► strategy_crew ──► StrategyDoc
                                              └──► ◆ GATE-1: human approval (admin console)
                                                     approved ──► stored as "strategy:latest"

FLOW B: engine_flow.py (weekly cron; single-asset mode via calendar_filter)
  planner agent ──► ContentCalendar
        ──► production crew per item (copywriter → seo_optimizer → repurposer → editor)
        ──► review router: pass │ regenerate (≤ AF_MAX_REGENERATIONS, verdict-as-context)
        │                    │ fail ≥ cap ──► flagged for human, recorded
        ──► ◆ GATE-2: publish approval (skipped when AF_AUTO_PUBLISH=true)
        ──► publish (AF_PUBLISH_DRY_RUN=true by default — receipts only)
        ──► analyst agent ──► PerformanceReport ──► feeds the next calendar
```

Every arrow is a validated Pydantic contract (`src/foundation/state.py`):
`MarketBrief → StrategyDoc → ContentCalendar → ContentAsset →
DistributionReceipt → PerformanceReport`. Bad data fails the run at its
boundary — never three stages later.

## Company packs

| File | What it holds | Who writes it |
|---|---|---|
| `profile.md` | who the business is, positioning, primary offer, trust signals, honesty rules | intake crew → human edit |
| `segments.md` | audience segments (slug table) + per-segment figures | intake crew → human edit |
| `proof_points.md` | **the only figures content may cite** + forbidden phrasings | intake crew → human edit |
| `skills/brand_voice/SKILL.md` | voice rules, injected into every writing agent | intake crew → human edit |

Packs live under `AF_COMPANIES_DIR` (default `./data/companies`, gitignored).
Swapping businesses = one env var. The tracked `company_template/` is a
fictional example ("Acme Window Washing") used by the offline tests and as a
copy-me scaffold.

## Why this shape

- **Autonomy inside crews, determinism in flows** — agents decide *how* to do
  a stage; Python decides what happens next, when to retry, when to ask a human.
- **Cadence split** — strategy is quarterly and human-approved; the content
  engine is weekly and automated. Two flows, no re-running strategy to publish.
- **Cheapest primitive that works** — intel/strategy/production are crews
  (judgment); planning and analytics are single structured-output agents;
  publishing is deterministic tool calls. Cost routing via `AF_MODEL_FAST` /
  `AF_MODEL_STRONG`.
- **Humans gate money & reputation only** — pack facts (GATE-0), strategy
  (GATE-1), publishing (GATE-2). Everything else is bounded automation with
  full audit trails.

## Layout

| Path | Purpose |
| --- | --- |
| `src/foundation/` | Foundation: settings, LLM factory (+ tiers), state contracts, company packs, events, validation, CLI |
| `crews/company_intake_crew/` | Site reader (Playwright MCP) + pack analyst → PackDraft |
| `crews/market_intel_crew/` | Researcher (Serper), competitor analyst, voice miner, ICP synthesizer |
| `crews/strategy_crew/` | Strategist, messaging architect, brand guardian (honesty enforcement) |
| `crews/production_crew/` | Copywriter, SEO optimizer, repurposer, QA editor (verdict JSON) |
| `flows/intake_flow.py` | Flow C — business input → pack → GATE-0 |
| `flows/build_flow.py` | Flow A — intel → strategy → GATE-1 |
| `flows/engine_flow.py` | Flow B — plan → produce → review → publish → report |
| `flows/helpers.py` | Contract parsing (+1 LLM repair pass), gate notifications, pack→crew inputs |
| `skills/` | Generic channel procedures: CTA rules, SMB playbook, SEO, LinkedIn, email |
| `company_template/` | Fictional example pack (tracked) — copy-me for new businesses |
| `data/companies/` | Real packs (gitignored, private) |
| `tools/` | `custom:store` (durable KV), `custom:cta_link_builder`, publish tools (`slack_notify`, `linkedin_post`, `email_send`), `custom:http_request` |
| `mcp/servers.jsonc` | MCP catalog — playwright enabled; linkedin/Buffer/Resend/Slack gated on keys |
| `admin/` | Runs, failures, approval queue, kill-switch |
| `tests/` | 60+ offline tests — no LLM/network in CI |

## Quick start

```bash
uv sync
cp .env.example .env          # set LLM key (gateway block) — Serper optional
uv run foundation validate    # fail-fast wiring check
uv run pytest                 # offline tests

# Zero-config smoke run (fictional template pack):
uv run foundation run-crew crews/production_crew/crew.jsonc \
  --inputs '{"asset_title":"demo","asset_type":"pillar_post","channel":"blog",
             "segment":"all","keyword":"window cleaning","company_profile":"x",
             "voice_rules":"y","proof_points":"z","cta_label":"Quote",
             "cta_base_url":"https://example.com/quote"}'

# Onboard a real business (once):
uv run foundation run-flow flows/intake_flow.py \
  --inputs '{"website_url": "https://yourcompany.com", "company_slug": "yourco"}'
uv run foundation serve-admin   # approve GATE-0 at http://127.0.0.1:8600
# then in .env: AF_COMPANY_SLUG=yourco + AF_CTA_* + AF_OFFER_DESCRIPTION

# Quarterly: build & approve the strategy (blocks at GATE-1)
uv run foundation run-flow flows/build_flow.py

# Weekly: run the content engine (dry-run receipts by default)
uv run foundation run-flow flows/engine_flow.py

# One asset only:
uv run foundation run-flow flows/engine_flow.py \
       --inputs '{"calendar_filter": "invoice"}'
```

Cron the engine weekly, e.g. `0 9 * * 1 cd /path && uv run foundation run-flow
flows/engine_flow.py >> data/engine.log 2>&1`.

## Publishing go-live checklist

1. Watch a few dry-run cycles — receipts in admin + `data/foundation.db`.
2. Set channel creds (`LINKEDIN_ACCESS_TOKEN` + `LINKEDIN_AUTHOR_URN`,
   `RESEND_API_KEY`, `AF_EMAIL_FROM`; recipients via store key
   `email:recipients`).
3. Flip `AF_PUBLISH_DRY_RUN=false` — GATE-2 now asks you every run.
4. After sustained trust: `AF_AUTO_PUBLISH=true` (gate auto-approves; the
   approval queue keeps a record).

## Guardrails that matter

- **Dry-run by default.** Nothing leaves the building until you flip two flags.
- **Honesty enforcement.** The brand guardian + QA editor reject any claim not
  in the active pack's proof points; figures are always ranges, never promises.
- **Bounded regeneration.** Failing assets retry with the verdict as context,
  max `AF_MAX_REGENERATIONS`, then escalate to a human — never loop, never ship.
- **Nothing silent.** Structured JSON logs with run IDs; tool failures, gate
  decisions, review verdicts and receipts all land in SQLite + the admin console;
  OTel tracing with one env var.

## Docs

| Doc | Read it when... |
| --- | --- |
| [docs/SCENARIOS.md](docs/SCENARIOS.md) | mapping a problem to a scaffold |
| [docs/CONFIGURATION.md](docs/CONFIGURATION.md) | looking up any `AF_*` setting |
| [docs/PATTERNS.md](docs/PATTERNS.md) | choosing between crews, flows, bare LLM calls |
| [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md) | first install → first verified run |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | module + data-flow picture |
| [docs/MONITORING.md](docs/MONITORING.md) | deploying with observability + admin console |
| [docs/DEBUGGING.md](docs/DEBUGGING.md) | a run misbehaved and you need to see or replay it |
| [AGENTS.md](AGENTS.md) | you're an AI builder working in this repo |

## Development

```bash
uv run pytest
uv run ruff check src tools admin tests flows
uv run mypy src
uv run foundation validate
```

## License

MIT.

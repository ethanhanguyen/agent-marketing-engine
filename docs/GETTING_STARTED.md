# Getting started

From clone to first verified run.

## 0. Prerequisites

- Python **3.10–3.13**
- [uv](https://docs.astral.sh/uv/) (`curl -LsSf https://astral.sh/uv/install.sh | sh`)
- An API key for at least one LLM provider (see the provider matrix in the README)

## 1. Install

```bash
uv sync
cp .env.example .env
```

Edit `.env` and pick one provider block (OpenAI, OpenRouter, Vercel AI
Gateway, or a local endpoint). Example for Vercel AI Gateway:

```
AF_LLM_MODEL=openai/anthropic/claude-sonnet-4
AF_LLM_BASE_URL=https://ai-gateway.vercel.sh/v1
AI_GATEWAY_API_KEY=your-key
```

## 2. Validate your wiring

```bash
uv run foundation validate
```

Checks, in order: required env keys, provider key presence, every crew config
parses, every tool reference resolves, tool registry coverage (no dead tools,
no missing tools), MCP server health, writable data directory. It exits
non-zero with a logged problem list — fix what it names before going further.

## 3. Onboard a business (once per company)

```bash
uv run foundation run-flow flows/intake_flow.py \
  --inputs '{"website_url": "https://yourcompany.com", "company_slug": "yourco"}'
```

The intake crew reads the site and drafts a company pack (profile, segments,
proof points, brand voice). Approve it in the admin console — until then,
nothing downstream touches it. Then set in `.env`:

```
AF_COMPANY_SLUG=yourco
AF_CTA_BASE_URL=https://yourcompany.com/offer
AF_CTA_LABEL=Your CTA Label
AF_OFFER_DESCRIPTION=One paragraph on the primary offer.
```

(No site handy? Skip this — the fictional `company_template/` pack runs the
engine with zero setup.)

## 4. Goals (owner-owned)

Write your marketing targets into `data/companies/<slug>/goals.md` — one row
per goal: Goal | KPI | Target | Measurement. The analyst scores every cycle
against these and the steer router steers the next calendar from the verdict.
See `company_template/goals.md` for the format.

## 5. Strategy (quarterly)

```bash
uv run foundation run-flow flows/build_flow.py
```

Market intel → strategy → human approval gate (approve in the admin console).

## 6. The weekly engine

```bash
uv run foundation run-flow flows/engine_flow.py
```

Planning, production with bounded review, dry-run publishing, goal scoring,
and steering: a `needs_adjustment` verdict steers the next calendar; strategy
refresh stays a human decision (re-run build flow, approve GATE-1).

## 7. Observability (optional but recommended)

```bash
docker compose up -d jaeger
# in .env: AF_OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318/v1/traces
uv run foundation run-flow flows/engine_flow.py
open http://localhost:16686     # full span tree of your run
```

## 8. Admin console

```bash
uv run foundation serve-admin   # http://127.0.0.1:8600
```

Runs history, tool-failure feed, approval queue (GATE-0 pack, GATE-1 strategy,
GATE-2 publish), kill-switch for running jobs.

## 9. Build your own

1. Read [PATTERNS.md](PATTERNS.md) for the decision tree.
2. Find your situation in [SCENARIOS.md](SCENARIOS.md) and copy the mapped
   scaffold (rows 17–23 are the marketing pipeline itself).
3. Follow the hard rules in [../AGENTS.md](../AGENTS.md).
4. `uv run foundation validate && uv run pytest` before declaring done.

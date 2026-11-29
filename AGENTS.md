# AGENTS.md — rules for AI builders working in this repo

This is a **generic marketing engine** built on the agent-foundation scaffold.
It markets **any business** via *company packs* — small markdown fact files
that live **outside the repo** (gitignored under `AF_COMPANIES_DIR`). The repo
itself must contain zero company-specific content; the fictional
`company_template/` pack is the only tracked example.

Read `docs/PATTERNS.md` for architecture, `docs/SCENARIOS.md` to pick a
scaffold, `company_template/` to see what a pack looks like.

## The pipeline (what exists, what talks to what)

```
intake_flow:  business site/text → company_intake_crew → PackDraft → GATE-0 (human) → pack files
build_flow:   market_intel_crew → MarketBrief → strategy_crew → StrategyDoc → GATE-1 (human)
engine_flow:  planner agent → ContentCalendar → production_crew per item
              → review router (bounded regen) → GATE-2 → publish tools → receipts
              → analyst agent → PerformanceReport → (feeds next calendar)
```

Stage boundaries are Pydantic contracts in `src/foundation/state.py`. If you
change a contract, change its producer and consumer in the same commit.

## Decision tree (what primitive to use)

| Need | Use |
| --- | --- |
| One-shot transform, no agency | `build_llm().call(...)` — no agent |
| Judgment step with structured output | `Agent.kickoff(prompt, response_format=Model)` (planner, analyst) |
| Multi-role work that benefits from roles iterating | Crew (`crews/<name>/crew.jsonc` + `agents/*.jsonc`) |
| Deterministic external action (publishing) | Flow step calling a tool directly — never an agent |
| External systems | MCP from `mcp/servers.jsonc`, or an app-specific tool only when the logic is ours |

**`custom:<name>` in JSON crews resolves to `<crew_dir>/tools/<name>.py`** —
CrewAI's loader executes that file directly and never consults the central
registry. Keep implementations in the repo-root `tools/` (single source of
truth, registered + coverage-checked) and add a thin crew-local adapter that
re-exports the class, e.g. `crews/production_crew/tools/cta_link_builder.py`
containing only `from tools.marketing import CtaLinkBuilderTool`.

**Skills are directories** (`skills/<name>/SKILL.md`, front-matter + body).
Agents point at the search path `"skills"` (relative to repo root — kickoffs
run from repo root). Company-pack skills are attached post-load by
`foundation.company.wire_company_pack(crew)` — never hardcode pack paths in
crew configs.

## Hard rules

1. **No magic numbers or hardcoded values.** Every tunable lives in
   `src/foundation/settings.py` (`AF_*` env) and `.env.example` mirrors it 1:1
   (enforced by `tests/test_docs_sync.py`). Adding a setting means updating both
   plus a row in `docs/CONFIGURATION.md`.
2. **No company data in the repo.** `tests/test_marketing.py` fails if any
   tracked file contains company markers. Facts flow in only via the active
   pack (`foundation/company.py`) — every crew gets `{company_profile}`,
   `{proof_points}`, `{voice_rules}` placeholders from `flows/helpers.company_inputs()`.
3. **Validate data at every boundary.** Crew outputs are parsed via
   `flows/helpers.parse_contract` into contract models — one repair pass, then
   fail loudly. Tool inputs get `args_schema`; outputs are Pydantic models.
4. **No silent failures.** Tools return `ToolFailure`, never error strings.
   Every produce/publish failure is logged AND recorded as an event. Review
   verdicts are stored. A skipped action gets a receipt with the reason.
5. **No dead, unwired, or duplicated code.** Tools register in
   `tools/registry.py` and are referenced by a config or marked `internal=True`
   (flow-used). `foundation validate` enforces coverage. Publishing tools
   (`tools/publish.py`) are flow-facing — keep them internal.
6. **Logging is structured and correlated.** Every stage start/end, every item,
   every verdict, every receipt logs with `run_id` + stage context — never
   `print()`.
7. **Marketing honesty is a code-level rule.** Figures come only from the
   active pack's `proof_points.md`, phrased as typical ranges. CTAs are built
   only via `custom:cta_link_builder` — never typed by hand. The brand guardian
   and QA editor exist to enforce this; do not weaken their tasks.
8. **Goals are owner-owned.** `goals.md` targets are business decisions, never
   agent inventions: intake may draft, humans decide. The analyst scores
   against them; the steer router branches on the verdict; strategy refresh
   (re-running build flow) stays a human action.
9. **Tests are offline.** No LLM/network in CI. Crews are validated by config
   parsing; flows by import; tools against unset-config paths + mocks.
10. **Dry-run stays the default.** `AF_PUBLISH_DRY_RUN=true` until the operator
   deliberately flips it; `AF_AUTO_PUBLISH` stays `false` until sustained trust.
11. **Intake never overwrites.** An existing company pack blocks intake — new
    slug or deliberate manual deletion.

## Workflow

1. `uv sync` after touching dependencies.
2. `uv run foundation validate` before any kickoff.
3. `uv run pytest` before declaring done.
4. New content type or channel? Add the skill directory first, wire it into the
   relevant agent jsonc, extend the review verdict reasons — in that order.
5. New crew? Copy `crews/_template_crew/`, wire into a flow, add a SCENARIOS row.
6. Secrets only in `.env` (never committed), referenced by name in configs.

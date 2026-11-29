# Scenarios — pattern → scaffold mapping

Each row: the real-world situation, the pattern to use, and the exact file to
copy. A builder picks a row, copies the scaffold, edits — no design from
scratch. Rows 1–16 are foundation primitives; rows 17+ are this repo's
marketing pipeline, built from those primitives.

| # | Scenario | Pattern | Copy from | Key mechanism |
|---|----------|---------|-----------|---------------|
| 1 | Simple Q&A / one-shot transform | bare LLM call | `flows/_template_flow.py::summarize` | `build_llm().call()`, no agent |
| 2 | Research → report | Crew, sequential | `crews/_template_crew/` | task `context` chaining |
| 3 | Pipeline with business logic | Flow + crew | `flows/build_flow.py` | `@start/@listen`, `load_crew` |
| 4 | Long-running / resumable job | Flow + `@persist` | `flows/_template_flow.py` | SQLite snapshots, `restore_from_state_id` |
| 5 | Approval / review gate | HITL + routing | `flows/build_flow.py::gate` + `flows/helpers.py::notify_gate` | `@router` on decision, `request_approval` |
| 6 | Fan-out / fan-in (parallel steps) | multiple `@start()` + `and_` | docs/PATTERNS.md | parallel starts, `@listen(and_(...))` join |
| 7 | Scheduled / recurring job | Flow entrypoint + external cron | `flows/engine_flow.py` | stateless kickoff, persisted state |
| 8 | Webhook / event-triggered | programmatic kickoff | `foundation.cli.cmd_run_flow` | `flow.kickoff(inputs=...)` from a route |
| 9 | External SaaS actions | MCP server | `mcp/servers.jsonc` | `mcps=[...]`, config-only |
| 10 | Domain expertise / procedures | Skill | `skills/brand_voice.md` | `skills=[...]` prompt injection |
| 11 | Company knowledge / facts | Knowledge | `company_template/profile.md` | pack facts via task placeholders (`{company_profile}`) |
| 12 | Flaky external API | `ToolFailure` + retries | `tools/template.py` | retryable flag, `tool_failure_policy` |
| 13 | Agent stuck in loops | repeated-call guard | settings `AF_AGENT_MAX_ITER` | auto-stop + recorded failure |
| 14 | Cost control | model routing per step | `flows/engine_flow.py::plan` | `build_llm(tier="fast"|"strong")` |
| 15 | Machine-readable output | typed outputs | `foundation/state.py` + `flows/helpers.py::parse_contract` | `response_format`, Pydantic tool results |
| 16 | Batch over many inputs | per-item loop with isolation | `flows/engine_flow.py::produce` | per-item try/except, recorded failures |
| 17 | Staged multi-crew pipeline with contracts | 3 crews + agent steps in 2 flows | `flows/build_flow.py`, `flows/engine_flow.py` | every boundary a Pydantic contract |
| 18 | Bounded regeneration with verdict-as-context | review router, max-N retries | `flows/engine_flow.py::_produce_item` | verdict feeds the retry prompt; escalate at cap |
| 19 | Dry-run-first publishing | receipts for every action | `flows/engine_flow.py::publish` | `AF_PUBLISH_DRY_RUN`, `DistributionReceipt` |
| 20 | Durable scratch state for flows | generic store tool | `tools/store.py` | namespaced keys, `store_set/get/list` |
| 21 | Honest-claims marketing content | brand guardrail + proof sheet | `crews/strategy_crew/agents/brand_guardian.jsonc` + pack `proof_points.md` | forbidden-phrasings enforcement |
| 22 | Onboard a new business | intake crew + pack + HITL gate | `flows/intake_flow.py` | site/text → PackDraft → GATE-0 → `data/companies/<slug>/` |
| 23 | Goal-driven cycle steering | owner goals → analyst scoring → steer router | `flows/engine_flow.py::route_cycle` + pack `goals.md` | `needs_adjustment` steers the next calendar; strategy refresh stays human-owned |

## Adding a new scenario

1. Find the closest row; copy its scaffold.
2. Follow AGENTS.md hard rules (settings, validation, logging, registry).
3. Add a row here pointing at your new example so the next builder finds it.

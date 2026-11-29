# Configuration

Every setting is an environment variable prefixed `AF_` (or a line in `.env`),
declared once in `src/foundation/settings.py`. This table is kept in sync with
that file by `tests/test_docs_sync.py` — if you add a setting, add a row.

## All settings

| Setting | Type | Default | Purpose |
| --- | --- | --- | --- |
| `AF_APP_NAME` | str | `"agent-marketing-speedai"` | Display name in logs/traces metadata |
| `AF_ENVIRONMENT` | str | `development` | `development` / `staging` / `production` |
| `AF_DATA_DIR` | Path | `./data` | Root for runtime artifacts (cancel flags) |
| `AF_LOG_LEVEL` | str | `INFO` | `DEBUG` / `INFO` / `WARNING` / `ERROR` |
| `AF_LOG_JSON` | bool | `false` | `true` → JSON lines on stdout for cloud log drains |
| `AF_DATABASE_PATH` | Path | `./data/foundation.db` | SQLite store for runs, failures, approvals |
| `AF_LLM_MODEL` | str | `openai/gpt-4o-mini` | LiteLLM-style model string |
| `AF_LLM_TEMPERATURE` | float | `0.7` | Default sampling temperature |
| `AF_LLM_BASE_URL` | str \| null | — | OpenAI-compatible gateway endpoint (Vercel AI Gateway, LiteLLM proxy, Ollama, vLLM) |
| `AF_LLM_API_KEY` | str \| null | — | Explicit key override; else provider env var is used |
| `AF_AGENT_MAX_ITER` | int | `10` | Max tool-use iterations per agent |
| `AF_HTTP_TIMEOUT_SECONDS` | float | `30.0` | Timeout for all outbound HTTP |
| `AF_RETRY_ATTEMPTS` | int | `3` | Retry attempts for transport errors and 429/5xx |
| `AF_RETRY_BACKOFF_SECONDS` | float | `1.0` | Base backoff (linear: attempt × value) |
| `AF_OTEL_EXPORTER_OTLP_ENDPOINT` | str \| null | — | OTLP/HTTP trace endpoint; unset = tracing off |
| `AF_OTEL_SERVICE_NAME` | str | `agent-marketing-speedai` | `service.name` resource attribute |
| `AF_CREWAI_TRACING_ENABLED` | bool | `false` | CrewAI's built-in trace buffer |
| `AF_CREWAI_TRACE_MAX_SPANS` | int | `1000` | CrewAI trace buffer span cap |
| `AF_CREWAI_TRACE_MAX_BYTES` | int | `8388608` | CrewAI trace buffer byte cap (8 MiB) |
| `AF_APPROVAL_POLL_INTERVAL_SECONDS` | float | `2.0` | Poll rate while waiting on an admin decision |
| `AF_APPROVAL_TIMEOUT_SECONDS` | float | `3600.0` | Give up on approvals after this long |
| `AF_ADMIN_HOST` | str | `127.0.0.1` | Admin API bind address |
| `AF_ADMIN_PORT` | int | `8600` | Admin API port |
| `AF_REQUIRED_ENV_KEYS` | list | `[]` | JSON list of env vars that must exist before kickoff |
| `AF_MODEL_FAST` | str | `""` | Cost tier for volume steps (research, planning, repurposing, analytics); empty → `AF_LLM_MODEL` |
| `AF_MODEL_STRONG` | str | `""` | Cost tier for judgment steps (strategy, copywriting); empty → `AF_LLM_MODEL` |
| `AF_COMPANY_NAME` | str | `""` | Display name (optional — the active pack is the source of truth) |
| `AF_WEBSITE_URL` | str | `""` | Active company's site (optional; the pack covers it) |
| `AF_COMPANY_SLUG` | str | `""` | Active company pack under `AF_COMPANIES_DIR`; empty → `_template_company` |
| `AF_COMPANIES_DIR` | Path | `./data/companies` | Root of gitignored per-business company packs |
| `AF_CTA_BASE_URL` | str | `""` | Primary-offer CTA URL built by `custom:cta_link_builder` |
| `AF_CTA_LABEL` | str | `""` | CTA label used in copy |
| `AF_OFFER_DESCRIPTION` | str | `""` | One-paragraph description of the primary offer |
| `AF_MAX_REGENERATIONS` | int | `2` | Review-router retry budget per calendar item |
| `AF_REPURPOSE_COUNT` | int | `6` | Derivatives produced per pillar asset |
| `AF_MAX_ASSETS_PER_RUN` | int | `10` | Fan-out cap per engine run |
| `AF_AUTO_PUBLISH` | bool | `false` | GATE-2 auto-approve; enable only after trust is earned |
| `AF_PUBLISH_DRY_RUN` | bool | `true` | Log receipts, send nothing |
| `AF_ANALYTICS_SOURCE` | str | `csv` | `csv` or `postgres` — where the analyst reads metrics |
| `AF_SLACK_WEBHOOK_URL` | str | `""` | Optional Slack ping when an approval gate opens |
| `AF_LINKEDIN_API_URL` | str | LinkedIn UGC endpoint | Endpoint used by `custom:linkedin_post` |
| `AF_RESEND_API_URL` | str | Resend send endpoint | Endpoint used by `custom:email_send` |
| `AF_EMAIL_FROM` | str | `""` | Verified sender address for engine email sends |

## Provider key variables (not `AF_`-prefixed)

Read directly by provider SDKs / the validator:

| Variable | Used when |
| --- | --- |
| `OPENAI_API_KEY` | `AF_LLM_MODEL=openai/...` |
| `ANTHROPIC_API_KEY` | `AF_LLM_MODEL=anthropic/...` |
| `OPENROUTER_API_KEY` | `AF_LLM_MODEL=openrouter/...` |
| `AI_GATEWAY_API_KEY` | `AF_LLM_BASE_URL` set (gateway mode) and model not `openrouter/` |
| `SERPER_API_KEY` | a crew config uses `SerperDevTool` |
| `LINKEDIN_ACCESS_TOKEN` | engine LinkedIn publishing (`custom:linkedin_post`) |
| `LINKEDIN_AUTHOR_URN` | engine LinkedIn publishing — company page URN |
| `RESEND_API_KEY` | engine email sending (`custom:email_send`) |

Precedence: `AF_LLM_API_KEY` > provider env var.

## Rules

1. Adding a setting means: `settings.py` field + a row here + `.env.example`
   line (when user-facing). `tests/test_docs_sync.py` enforces the table.
2. Never hardcode a value that belongs here — import `get_settings()` instead.
3. Never commit `.env`.

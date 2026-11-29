"""Flow B — engine: plan → produce → review router → publish gate → receipts → report.

Weekly cron entrypoint. Single-asset mode: pass calendar_filter (substring of a
calendar title) to produce and publish just that item.

Requires an approved strategy in the store (run flows/build_flow.py first).
Publishing honors AF_PUBLISH_DRY_RUN (default: receipts only, nothing sent)
and AF_AUTO_PUBLISH (GATE-2 auto-approve, only after trust is earned).

Run:   uv run foundation run-flow flows/engine_flow.py
Cron:  schedule `foundation run-flow flows/engine_flow.py` via cron/launchd.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import structlog
from crewai import Agent
from crewai.flow.flow import Flow, listen, router, start
from crewai.flow.persistence import persist

from flows.helpers import notify_gate, parse_contract
from foundation.company import CompanyPackError
from foundation.control import ensure_not_cancelled
from foundation.llm import build_llm
from foundation.state import (
    AssetCore,
    CalendarItem,
    ContentAsset,
    ContentCalendar,
    DistributionReceipt,
    EngineFlowState,
    PerformanceReport,
    ProductionPackage,
)
from tools.store import store_get, store_set

log = structlog.get_logger(__name__)


def _structured(result: object, model: type):
    """Unwrap Agent.kickoff(response_format=...) — CrewAI >= 1.15 returns a
    LiteAgentOutput wrapper; older versions returned the parsed model directly."""
    pydantic = getattr(result, "pydantic", None)
    if isinstance(pydantic, model):
        return pydantic
    if isinstance(result, model):
        return result
    raw = getattr(result, "raw", None)
    return model.model_validate_json(str(raw if raw is not None else result))


_PRODUCTION_CREW_PATH = Path(__file__).parent.parent / "crews" / "production_crew" / "crew.jsonc"
_STRATEGY_KEY = "strategy:latest"
_METRICS_KEY_PREFIX = "metrics:"
_REPORT_KEY_PREFIX = "report:"
_RECEIPTS_KEY_PREFIX = "receipts:"


def _cycle_now() -> str:
    return datetime.now(timezone.utc).strftime("%G-W%V")


def dry_run_receipt(asset: ContentAsset) -> DistributionReceipt | None:
    """Receipt for a dry-run action, or None when publishing is live.

    Module-level so tests exercise the dry-run default without a Flow instance.
    """
    from foundation.settings import get_settings

    if not get_settings().publish_dry_run:
        return None
    return DistributionReceipt(
        asset_title=asset.calendar_title,
        channel=asset.channel,
        target="n/a",
        status="dry_run",
        detail="AF_PUBLISH_DRY_RUN=true — nothing sent",
    )


@persist()
class EngineFlow(Flow[EngineFlowState]):
    # -- S3: planning (single agent, cheapest tier that does the job) ---------
    @start()
    def plan(self) -> str:
        ensure_not_cancelled(self.state.id)
        strategy_json = store_get(_STRATEGY_KEY)
        if not strategy_json:
            log.error("engine_no_strategy", hint="Run flows/build_flow.py and approve GATE-1 first")
            raise RuntimeError("No approved strategy found in store — run build_flow first")
        self.state.cycle = self.state.cycle or _cycle_now()
        planner = Agent(
            role="Content Planner",
            goal="Turn the approved strategy into a weekly content calendar.",
            backstory=(
                "You plan practical, segment-matched content for the company's "
                "audience. Every item has a real keyword and the primary-offer CTA."
            ),
            llm=build_llm(tier="fast"),
            verbose=True,
        )
        from flows.helpers import company_inputs

        company = company_inputs()
        steer_note = ""
        if self.state.report is not None and self.state.report.cycle_verdict == "needs_adjustment":
            steer_note = (
                "\n\nSTEERING: last cycle was off-track. The performance report and "
                "its ranked experiments follow — weight the calendar toward them.\n"
                f"{self.state.report.model_dump_json()[:4000]}"
            )
        prompt = (
            f"Approved strategy:\n{strategy_json}\n\n"
            f"Company profile:\n{company['company_profile'][:2500]}\n\n"
            f"Owner's marketing goals (prioritize items that serve these):\n"
            f"{company['goals_markdown'][:2000]}\n\n"
            f"Plan the content calendar for cycle {self.state.cycle} for "
            f"{company['company']}. "
            f"Produce 4-6 items across channels blog/linkedin/email, one pillar post, "
            "each item targeting a segment from the strategy and a keyword with "
            "search demand. cta_path is the path portion of the company's CTA URL "
            "plus '?segment=<slug>' for segment-specific items."
            f"{steer_note}"
        )
        result = planner.kickoff(prompt, response_format=ContentCalendar)
        calendar = _structured(result, ContentCalendar)
        self.state.calendar = calendar
        log.info(
            "engine_planned",
            cycle=self.state.cycle,
            items=len(calendar.items),
            steered=self.state.report is not None
            and self.state.report.cycle_verdict == "needs_adjustment",
        )
        store_set(f"calendar:{self.state.cycle}", calendar.model_dump_json())
        return calendar.model_dump_json()

    # -- S4: production (per-item loop, isolated failures, bounded regen) ------
    @listen(plan)
    def produce(self, calendar_json: str) -> str:
        ensure_not_cancelled(self.state.id)
        from crewai.project import load_crew

        from foundation.settings import get_settings

        settings = get_settings()
        calendar = self.state.calendar or ContentCalendar.model_validate_json(calendar_json)
        items = [
            item
            for item in calendar.items
            if not self.state.calendar_filter
            or self.state.calendar_filter.lower() in item.title.lower()
            or self.state.calendar_filter.lower() in item.channel.lower()
        ]
        if self.state.calendar_filter and not items:
            log.error("engine_filter_no_match", filter=self.state.calendar_filter)
            raise ValueError(f"calendar_filter '{self.state.calendar_filter}' matched no items")
        items = items[: settings.max_assets_per_run]
        crew, defaults = load_crew(_PRODUCTION_CREW_PATH)
        from foundation.company import wire_company_pack

        wire_company_pack(crew, tier="strong")
        log.info("engine_produce_start", items=len(items), cycle=self.state.cycle)

        for item in items:
            ensure_not_cancelled(self.state.id)
            try:
                self._produce_item(item, crew, defaults)
            except Exception as error:  # noqa: BLE001 — one item failing must not kill the batch
                log.error(
                    "engine_item_failed", title=item.title, channel=item.channel, error=str(error)
                )
                from foundation.events import get_recorder

                get_recorder().record_event(
                    self.state.id,
                    "production_item_failed",
                    {"title": item.title, "channel": item.channel, "error": str(error)[:500]},
                )
        log.info("engine_produce_done", assets=len(self.state.assets))
        return f"produced {len(self.state.assets)} assets"

    def _produce_item(self, item: CalendarItem, crew: object, defaults: dict) -> None:
        """Kick off the production crew for one item; route the verdict; regen bounded."""
        from flows.helpers import company_inputs
        from foundation.settings import get_settings

        inputs = {
            **defaults,
            **company_inputs(),
            "asset_title": item.title,
            "asset_type": item.asset_type,
            "channel": item.channel,
            "segment": item.segment,
            "keyword": item.keyword,
            "repurpose_count": get_settings().repurpose_count,
        }
        for attempt in range(get_settings().max_regenerations + 1):
            ensure_not_cancelled(self.state.id)
            result = crew.kickoff(inputs=inputs)  # type: ignore[attr-defined]
            raw = str(getattr(result, "raw", result))
            package = parse_contract(
                raw, ProductionPackage, stage="production", run_id=self.state.id
            )
            if package.passed:
                pillar = self._to_asset(package.pillar, item, regen=attempt)
                derivatives = [
                    self._to_asset(core, item, regen=attempt) for core in package.derivatives
                ]
                self.state.assets.extend([pillar, *derivatives])
                log.info(
                    "engine_item_passed",
                    title=item.title,
                    derivatives=len(derivatives),
                    attempts=attempt + 1,
                )
                return
            log.warning(
                "engine_item_review_failed",
                title=item.title,
                attempt=attempt + 1,
                reasons=package.reasons,
            )
            # verdict-as-context: the next attempt sees exactly what failed
            inputs = {
                **inputs,
                "previous_review_rejections": "; ".join(package.reasons),
            }
        from foundation.events import get_recorder

        get_recorder().record_event(
            self.state.id,
            "production_item_escalated",
            {"title": item.title, "reasons": package.reasons[:5]},  # type: ignore[possibly-undefined]
        )
        log.error("engine_item_escalated", title=item.title, hint="flagged for human review")

    @staticmethod
    def _to_asset(core: AssetCore, item: CalendarItem, *, regen: int) -> ContentAsset:
        from foundation.settings import get_settings

        cta = core.cta_url
        if not cta:
            base = get_settings().cta_base_url.rstrip("/")
            if not base:
                raise CompanyPackError(
                    "Asset has no CTA and AF_CTA_BASE_URL is unset — cannot ship a "
                    "content asset without its primary-offer link"
                )
            cta = base
        return ContentAsset(
            calendar_title=item.title,
            asset_type=item.asset_type,
            channel=core.channel or item.channel,
            segment=core.segment or item.segment,
            body=core.body,
            cta_url=cta,
            meta_title=core.meta_title,
            meta_description=core.meta_description,
            regen_count=regen,
        )

    # -- GATE-2 + S5: publish (deterministic; receipts for every action) -------
    @listen(produce)
    def publish(self, produced: str) -> str:
        ensure_not_cancelled(self.state.id)
        from foundation.events import get_recorder
        from foundation.settings import get_settings

        settings = get_settings()
        recorder = get_recorder()
        assets = [a for a in self.state.assets if not a.published]
        log.info("engine_publish_start", assets=len(assets), dry_run=settings.publish_dry_run)

        if not settings.publish_dry_run and not settings.auto_publish:
            approval_id = recorder.request_approval(
                self.state.id, f"Approve publishing {len(assets)} assets for cycle {self.state.cycle}?"
            )
            notify_gate(self.state.id, "publish approval", approval_id)
            decision = recorder.wait_for_approval(approval_id)
            if decision != "approved":
                recorder.record_event(
                    self.state.id, "publish_rejected", {"decision": decision}
                )
                log.warning("engine_publish_not_approved", decision=decision)
                return "publish not approved"

        for asset in assets:
            receipt = self._publish_asset(asset)
            self.state.receipts.append(receipt)
            log.info(
                "engine_receipt",
                title=asset.calendar_title,
                channel=receipt.channel,
                status=receipt.status,
            )
        store_set(
            f"{_RECEIPTS_KEY_PREFIX}{self.state.cycle}",
            f"[{','.join(r.model_dump_json() for r in self.state.receipts)}]",
        )
        log.info("engine_publish_done", receipts=len(self.state.receipts))
        return f"{len(self.state.receipts)} receipts"

    def _publish_asset(self, asset: ContentAsset) -> DistributionReceipt:
        dry = dry_run_receipt(asset)
        if dry is not None:
            return dry
        if asset.channel == "linkedin":
            return self._post_linkedin(asset)
        if asset.channel == "email":
            return self._send_email(asset)
        return DistributionReceipt(
            asset_title=asset.calendar_title,
            channel=asset.channel,
            target="n/a",
            status="skipped",
            detail=f"channel '{asset.channel}' has no wired publisher; asset left in store",
        )

    def _post_linkedin(self, asset: ContentAsset) -> DistributionReceipt:
        from tools.registry import get_tool

        try:
            result = get_tool("linkedin_post").run(asset.body[:2900])
            delivered = bool(getattr(result, "delivered", False))
            return DistributionReceipt(
                asset_title=asset.calendar_title,
                channel="linkedin",
                target=str(getattr(result, "detail", "")),
                status="published" if delivered else "failed",
                detail=str(result)[:300],
            )
        except Exception as error:  # noqa: BLE001 — receipt records the failure, run continues
            log.error("publish_tool_failed", tool="linkedin_post", error=str(error))
            return DistributionReceipt(
                asset_title=asset.calendar_title,
                channel="linkedin",
                target="n/a",
                status="failed",
                detail=str(error)[:300],
            )

    def _send_email(self, asset: ContentAsset) -> DistributionReceipt:
        from tools.registry import get_tool

        recipients_raw = store_get("email:recipients") or ""
        recipients = [r.strip() for r in recipients_raw.split(",") if r.strip()]
        if not recipients:
            log.warning("engine_email_no_recipients", title=asset.calendar_title)
            return DistributionReceipt(
                asset_title=asset.calendar_title,
                channel="email",
                target="n/a",
                status="skipped",
                detail="store key 'email:recipients' not set — add a comma-separated list",
            )
        tool = get_tool("email_send")
        results: list[str] = []
        delivered_count = 0
        for recipient in recipients:
            try:
                result = tool.run(
                    {
                        "to": recipient,
                        "subject": (asset.meta_title or asset.calendar_title)[:200],
                        "text": asset.body[:19000],
                    }
                )
                delivered = bool(getattr(result, "delivered", False))
                delivered_count += int(delivered)
                results.append(f"{recipient}:{'ok' if delivered else 'failed'}")
            except Exception as error:  # noqa: BLE001 — one bad address never stops the rest
                log.error("publish_tool_failed", tool="email_send", to=recipient, error=str(error))
                results.append(f"{recipient}:error")
        all_delivered = delivered_count == len(recipients)
        return DistributionReceipt(
            asset_title=asset.calendar_title,
            channel="email",
            target=f"{delivered_count}/{len(recipients)}",
            status="published" if all_delivered else ("failed" if delivered_count == 0 else "partial"),
            detail="; ".join(results)[:300],
        )

    # -- S6: analytics ---------------------------------------------------------
    @listen(publish)
    def report(self, published: str) -> str:
        ensure_not_cancelled(self.state.id)
        from flows.helpers import company_inputs
        from foundation.events import get_recorder

        company = company_inputs()
        goals_block = (
            company["goals_markdown"]
            or "(the pack declares no goals — report KPIs without goal scoring)"
        )
        metrics = store_get(f"{_METRICS_KEY_PREFIX}{self.state.cycle}") or ""
        receipts_summary = "\n".join(
            f"- {r.channel}: {r.status} ({r.detail})" for r in self.state.receipts
        ) or "no receipts this cycle"
        analyst = Agent(
            role="Performance Analyst",
            goal=(
                "Score the cycle against the owner's goals and produce an honest "
                "report with ranked experiments."
            ),
            backstory=(
                "You report what the numbers actually show, never inflate. You "
                "score each goal's actual against its target as on_track, "
                "off_track, or no_data, and set cycle_verdict to on_track when "
                "scored goals are met, needs_adjustment when any scored goal "
                "misses, insufficient_data when nothing was measurable. You "
                "propose experiments that are cheap to run next cycle."
            ),
            llm=build_llm(tier="fast"),
            verbose=True,
        )
        prompt = (
            f"Cycle: {self.state.cycle}. Company: {company['company']}.\n"
            f"Analytics source: {company['cta_base_url'] and 'configured'} / "
            f"receipts below.\n"
            f"Owner's goals (score each one):\n{goals_block[:2500]}\n\n"
            f"Metrics input (may be empty):\n{metrics[:4000]}\n\n"
            f"Distribution receipts:\n{receipts_summary[:4000]}\n\n"
            "Write the performance report: period summary, KPIs you can actually "
            "support from the inputs (mark unavailable ones as 'no data'), a "
            "goal_statuses entry per owner goal (actual '' and status no_data when "
            "unmeasurable), an overall cycle_verdict, and 2-4 ranked experiments "
            "for the next cycle."
        )
        performance = _structured(analyst.kickoff(prompt, response_format=PerformanceReport), PerformanceReport)
        self.state.report = performance
        store_set(f"{_REPORT_KEY_PREFIX}{self.state.cycle}", performance.model_dump_json())
        get_recorder().record_event(
            self.state.id,
            "cycle_reported",
            {
                "cycle": self.state.cycle,
                "experiments": len(performance.experiments),
                "cycle_verdict": performance.cycle_verdict,
                "goals_scored": sum(
                    1 for g in performance.goal_statuses if g.status != "no_data"
                ),
            },
        )
        log.info(
            "engine_reported",
            cycle=self.state.cycle,
            cycle_verdict=performance.cycle_verdict,
            experiments=len(performance.experiments),
        )
        return performance.model_dump_json()

    @router(report)
    def route_cycle(self) -> Literal["on_track", "needs_adjustment", "insufficient_data"]:
        verdict = self.state.report.cycle_verdict if self.state.report else "insufficient_data"
        log.info("engine_steering", verdict=verdict, cycle=self.state.cycle)
        if verdict == "needs_adjustment":
            from foundation.events import get_recorder

            get_recorder().record_event(
                self.state.id,
                "cycle_steering",
                {
                    "cycle": self.state.cycle,
                    "action": "next planner prompt carries the report + experiments",
                },
            )
        if verdict == "insufficient_data":
            from foundation.events import get_recorder

            get_recorder().record_event(
                self.state.id,
                "cycle_steering",
                {
                    "cycle": self.state.cycle,
                    "action": "fix measurement — wire the store key 'metrics:<cycle>' "
                    "or AF_ANALYTICS_SOURCE before trusting engine output",
                },
            )
        return verdict

    @listen("on_track")
    def finish_on_track(self) -> str:
        return self._finish("on track")

    @listen("needs_adjustment")
    def finish_needs_adjustment(self) -> str:
        return self._finish("needs adjustment — next cycle's calendar will be steered")

    @listen("insufficient_data")
    def finish_insufficient_data(self) -> str:
        return self._finish("insufficient data — fix measurement inputs")

    def _finish(self, note: str) -> str:
        ensure_not_cancelled(self.state.id)
        log.info("engine_finished", cycle=self.state.cycle, verdict=note)

        if self.state.report is not None and self.state.report.cycle_verdict == "needs_adjustment":
            log.warning(
                "engine_strategy_refresh_recommended",
                cycle=self.state.cycle,
                hint="Strategy changes are human-owned: review the report, then "
                "re-run flows/build_flow.py and approve GATE-1",
            )
        return f"cycle {self.state.cycle} complete ({note}): {len(self.state.receipts)} receipts"


def kickoff(cycle: str = "", calendar_filter: str = "") -> str:
    flow = EngineFlow()
    return str(flow.kickoff(inputs={"cycle": cycle, "calendar_filter": calendar_filter}))


if __name__ == "__main__":
    print(kickoff())
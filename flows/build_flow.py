"""Flow A — build: market intel → strategy → human approval (GATE-1).

Quarterly, human-paced. The approved StrategyDoc is stored under
"strategy:latest" and consumed by engine_flow. Nothing publishes from here.

Run: uv run foundation run-flow flows/build_flow.py
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import structlog
from crewai.flow.flow import Flow, listen, router, start
from crewai.flow.persistence import persist

from flows.helpers import notify_gate, parse_contract
from foundation.control import ensure_not_cancelled
from foundation.state import BuildFlowState, MarketBrief, StrategyDoc

log = structlog.get_logger(__name__)

_INTEL_CREW = Path(__file__).parent.parent / "crews" / "market_intel_crew" / "crew.jsonc"
_STRATEGY_CREW = Path(__file__).parent.parent / "crews" / "strategy_crew" / "crew.jsonc"
_STRATEGY_KEY = "strategy:latest"


@persist()
class BuildFlow(Flow[BuildFlowState]):
    @start()
    def prepare(self) -> dict[str, str]:
        from foundation.settings import get_settings

        settings = get_settings()
        ensure_not_cancelled(self.state.id)
        self.state.company = self.state.company or settings.company_name
        log.info("build_flow_prepare", company=self.state.company)
        return {"company": self.state.company, "website_url": settings.website_url}

    @listen(prepare)
    def run_intel(self, inputs: dict[str, str]) -> str:
        ensure_not_cancelled(self.state.id)
        from crewai.project import load_crew

        from flows.helpers import company_inputs
        from foundation.llm import wire_crew_llm

        crew, defaults = load_crew(_INTEL_CREW)
        wire_crew_llm(crew, tier="fast")
        result = crew.kickoff(inputs={**defaults, **company_inputs(), **inputs})
        raw = str(getattr(result, "raw", result))
        brief = parse_contract(raw, MarketBrief, stage="intel", run_id=self.state.id)
        self.state.brief = brief
        log.info(
            "build_flow_intel_done",
            competitors=len(brief.competitors),
            pain_points=len(brief.pain_points),
            keywords=len(brief.keyword_opportunities),
        )
        return brief.model_dump_json()

    @listen(run_intel)
    def run_strategy(self, brief_json: str) -> str:
        ensure_not_cancelled(self.state.id)
        from crewai.project import load_crew

        from flows.helpers import company_inputs

        crew, defaults = load_crew(_STRATEGY_CREW)
        from foundation.company import wire_company_pack

        wire_company_pack(crew, tier="strong")
        result = crew.kickoff(
            inputs={**defaults, **company_inputs(), "market_brief": brief_json}
        )
        raw = str(getattr(result, "raw", result))
        strategy = parse_contract(raw, StrategyDoc, stage="strategy", run_id=self.state.id)
        self.state.strategy = strategy
        log.info(
            "build_flow_strategy_done",
            pillars=len(strategy.messaging_pillars),
            channels=len(strategy.channel_mix),
        )
        return strategy.model_dump_json()

    @router(run_strategy)
    def gate(self) -> Literal["store_approved", "end_unapproved"]:
        """GATE-1: strategy is human-owned. Always passes through the queue."""
        from foundation.events import get_recorder

        ensure_not_cancelled(self.state.id)
        recorder = get_recorder()
        self.state.approval_id = recorder.request_approval(
            self.state.id,
            f"Approve marketing strategy for {self.state.company}? "
            f"{len(self.state.strategy.messaging_pillars if self.state.strategy else [])} pillars.",
        )
        notify_gate(self.state.id, "strategy approval", self.state.approval_id)
        decision = recorder.wait_for_approval(self.state.approval_id)
        if decision == "approved" and self.state.strategy is not None:
            self.state.strategy.approved = True
            self.state.strategy.approval_id = self.state.approval_id
            self.state.approved = True
            log.info("build_flow_gate_approved", approval_id=self.state.approval_id)
            return "store_approved"
        recorder.record_event(
            self.state.id,
            "strategy_rejected",
            {"decision": decision, "approval_id": self.state.approval_id},
        )
        log.warning("build_flow_gate_not_approved", decision=decision)
        return "end_unapproved"  # rejected or timeout — strategy stays unapproved

    @listen("store_approved")
    def store_strategy(self) -> str:
        from tools.store import store_set

        ensure_not_cancelled(self.state.id)
        payload = self.state.strategy.model_dump_json() if self.state.strategy else ""
        store_set(_STRATEGY_KEY, payload)
        log.info("build_flow_strategy_stored", key=_STRATEGY_KEY, chars=len(payload))
        return payload

    @listen("end_unapproved")
    def end_not_approved(self) -> str:
        log.info("build_flow_ended_unapproved", run_id=self.state.id)
        return "strategy not approved — nothing stored"


def kickoff(company: str = "") -> str:
    flow = BuildFlow()
    return str(flow.kickoff(inputs={"company": company}))


if __name__ == "__main__":
    print(kickoff())
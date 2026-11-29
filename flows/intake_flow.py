"""Flow C — intake: business site/text → company pack draft → human approval (GATE-0).

Onboarding for any business: one run produces a validated pack under
AF_COMPANIES_DIR/<slug>; a human approves the facts before anything downstream
uses them. Never overwrites an existing pack.

Run: uv run foundation run-flow flows/intake_flow.py \
       --inputs '{"website_url": "https://example.com", "company_slug": "example"}'
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

import structlog
from crewai.flow.flow import Flow, listen, router, start
from crewai.flow.persistence import persist

from flows.helpers import notify_gate, parse_contract
from foundation.company import CompanyPackError, pack_root
from foundation.control import ensure_not_cancelled
from foundation.state import IntakeFlowState, PackDraft

log = structlog.get_logger(__name__)

_INTAKE_CREW = Path(__file__).parent.parent / "crews" / "company_intake_crew" / "crew.jsonc"


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug:
        raise ValueError(f"Cannot derive a company slug from '{name}'")
    return slug


@persist()
class IntakeFlow(Flow[IntakeFlowState]):
    @start()
    def prepare(self) -> dict[str, str]:
        ensure_not_cancelled(self.state.id)
        if not self.state.website_url and not self.state.source_text:
            log.error("intake_no_source", hint="Provide website_url or source_text")
            raise ValueError("Intake needs website_url or source_text")
        slug = self.state.company_slug or _slugify(self.state.company_name or "")
        if not slug:
            log.error("intake_no_slug", hint="Provide company_slug or company_name")
            raise ValueError("Intake needs company_slug or company_name to name the pack")
        target = pack_root(slug)
        if target.exists() and any(target.iterdir()):
            log.error("intake_pack_exists", slug=slug, path=str(target))
            raise CompanyPackError(
                f"Pack '{slug}' already exists at {target} — intake never overwrites; "
                "choose a new slug or delete the old pack deliberately"
            )
        self.state.company_slug = slug
        log.info("intake_prepare", slug=slug, url=self.state.website_url)
        return {"website_url": self.state.website_url, "source_text": self.state.source_text}

    @listen(prepare)
    def draft_pack(self, inputs: dict[str, str]) -> str:
        ensure_not_cancelled(self.state.id)
        from crewai.project import load_crew

        from foundation.llm import wire_crew_llm

        crew, defaults = load_crew(_INTAKE_CREW)
        wire_crew_llm(crew, tier="fast")
        result = crew.kickoff(inputs={**defaults, **inputs})
        raw = str(getattr(result, "raw", result))
        draft = parse_contract(raw, PackDraft, stage="intake", run_id=self.state.id)
        self.state.draft = draft
        log.info(
            "intake_drafted",
            company=draft.company_name,
            cta_label=draft.cta_label,
            profile_chars=len(draft.profile_markdown),
        )
        return draft.model_dump_json()

    @router(draft_pack)
    def gate(self) -> Literal["write_pack", "end_unapproved"]:
        """GATE-0: a human blesses the facts before they enter the pipeline."""
        from foundation.events import get_recorder

        ensure_not_cancelled(self.state.id)
        recorder = get_recorder()
        draft = self.state.draft
        if draft is None:
            raise RuntimeError("Intake state has no draft — flow order violated")
        self.state.approval_id = recorder.request_approval(
            self.state.id,
            f"Approve company pack draft for '{draft.company_name}' (slug "
            f"'{self.state.company_slug}')? Verify every figure before approving.",
        )
        notify_gate(self.state.id, "company pack approval", self.state.approval_id)
        decision = recorder.wait_for_approval(self.state.approval_id)
        if decision == "approved":
            log.info("intake_gate_approved", approval_id=self.state.approval_id)
            return "write_pack"
        recorder.record_event(
            self.state.id, "intake_rejected", {"decision": decision}
        )
        log.warning("intake_gate_not_approved", decision=decision)
        return "end_unapproved"

    @listen("write_pack")
    def write_pack(self) -> str:

        draft = self.state.draft
        if draft is None:
            raise RuntimeError("Intake state has no draft — flow order violated")
        root = pack_root(self.state.company_slug)
        (root / "skills").mkdir(parents=True, exist_ok=True)
        files = {
            "profile.md": draft.profile_markdown,
            "segments.md": draft.segments_markdown,
            "proof_points.md": draft.proof_points_markdown,
            "skills/brand_voice/SKILL.md": draft.brand_voice_markdown,
        }
        for relative, content in files.items():
            path = root / relative
            path.write_text(content)
            log.info("intake_pack_file_written", slug=self.state.company_slug,
                     file=relative, chars=len(content))
        # Validate the written pack immediately — a pack that cannot load never
        # counts as onboarded.
        from foundation.company import load_company_pack

        pack = load_company_pack(self.state.company_slug)
        log.info(
            "intake_pack_validated",
            slug=self.state.company_slug,
            segments=len(pack.segments),
        )
        return f"pack '{self.state.company_slug}' onboarded: set AF_COMPANY_SLUG={self.state.company_slug}"

    @listen("end_unapproved")
    def end_not_approved(self) -> str:
        log.info("intake_ended_unapproved", run_id=self.state.id)
        return "pack draft rejected — nothing written"


def kickoff(website_url: str = "", source_text: str = "", company_slug: str = "",
            company_name: str = "") -> str:
    flow = IntakeFlow()
    return str(flow.kickoff(inputs={
        "website_url": website_url,
        "source_text": source_text,
        "company_slug": company_slug,
        "company_name": company_name,
    }))


if __name__ == "__main__":
    print(kickoff())
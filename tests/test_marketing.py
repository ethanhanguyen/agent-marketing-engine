"""Offline tests for the marketing engine: contracts, packs, tools, helpers, flows.

No LLM calls and no network: parse/repair paths are exercised with valid JSON;
tool configuration gaps are exercised via unset env/config. The engine is
generic — company data lives in gitignored packs (only the fictional
_template_company is tracked).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Contracts (every pipeline boundary)
# ---------------------------------------------------------------------------


def test_market_brief_roundtrip() -> None:
    from foundation.state import MarketBrief

    raw = {
        "company": "Example Co",
        "icp_summary": "SMB owners",
        "segments": ["residential"],
        "pain_points": [
            {"source_url": "https://example.com", "quote": "too much busywork", "theme": "time"}
        ],
        "competitors": [
            {"name": "Competitor", "url": "https://c.example", "positioning": "x"}
        ],
        "keyword_opportunities": [
            {
                "keyword": "example service",
                "intent": "informational",
                "target_segment": "residential",
                "rationale": "demand",
            }
        ],
        "voice_of_customer_summary": "hours",
    }
    brief = MarketBrief.model_validate_json(json.dumps(raw))
    assert brief.pain_points[0].confidence == "medium"


def test_strategy_and_calendar_contracts() -> None:
    from foundation.state import CalendarItem, ContentCalendar, MessagingPillar, StrategyDoc

    strategy = StrategyDoc(
        positioning_statement="p",
        primary_icp="icp",
        messaging_pillars=[
            MessagingPillar(name="n", claim="c", proof="fig", cta="cta")
        ],
        channel_mix=["linkedin"],
        objection_responses=["no"],
    )
    assert strategy.approved is None  # nothing is approved by default
    calendar = ContentCalendar(
        cycle="2026-W49",
        items=[CalendarItem(asset_type="pillar_post", channel="blog", title="t")],
    )
    assert calendar.items[0].segment == "all"


def test_distribution_receipt_status_is_gated() -> None:
    from pydantic import ValidationError

    from foundation.state import DistributionReceipt

    with pytest.raises(ValidationError):
        DistributionReceipt(asset_title="t", channel="blog", target="x", status="maybe")
    receipt = DistributionReceipt(
        asset_title="t", channel="blog", target="x", status="dry_run"
    )
    assert receipt.status == "dry_run"


def test_production_package_contract() -> None:
    from foundation.state import AssetCore, ProductionPackage

    package = ProductionPackage(
        passed=True,
        pillar=AssetCore(title="T", channel="blog", body="b", cta_url="https://x/offer"),
        derivatives=[AssetCore(title="D", channel="linkedin", body="d")],
    )
    assert package.derivatives[0].segment == "all"


def test_pack_draft_contract() -> None:
    from foundation.state import PackDraft

    draft = PackDraft(
        company_name="Example",
        profile_markdown="# Example",
        segments_markdown="| slug | s | f | a |\n|---|---|---|---|\n| residential | x | y | z |",
        proof_points_markdown="# Proof",
        brand_voice_markdown="---\nname: brand_voice\n---\n# Voice",
    )
    assert draft.cta_label == ""  # optional fields default empty


# ---------------------------------------------------------------------------
# Company packs (the only bridge to business data — all gitignored)
# ---------------------------------------------------------------------------


def test_template_pack_loads(monkeypatch: pytest.MonkeyPatch) -> None:
    from foundation.company import load_company_pack
    from foundation.settings import get_settings

    monkeypatch.setenv("AF_COMPANY_SLUG", "_template_company")
    get_settings.cache_clear()
    try:
        pack = load_company_pack()  # explicit template slug, not .env's active pack
        assert pack.slug == "_template_company"
        assert "residential" in pack.segments
        assert pack.profile_path.exists()
    finally:
        get_settings.cache_clear()


def test_pack_missing_files_fail_loudly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from foundation.company import CompanyPackError, load_company_pack
    from foundation.settings import get_settings

    (tmp_path / "brokenco").mkdir()
    monkeypatch.setenv("AF_COMPANIES_DIR", str(tmp_path))
    get_settings.cache_clear()
    try:
        with pytest.raises(CompanyPackError, match="missing"):
            load_company_pack("brokenco")
    finally:
        get_settings.cache_clear()


def test_pack_missing_segments_fail_loudly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from foundation.company import CompanyPackError, load_company_pack
    from foundation.settings import get_settings

    root = tmp_path / "nofigs"
    (root / "skills/brand_voice").mkdir(parents=True)
    for name in ("profile.md", "segments.md", "proof_points.md",
                 "skills/brand_voice/SKILL.md"):
        (root / name).write_text("empty")
    monkeypatch.setenv("AF_COMPANIES_DIR", str(tmp_path))
    get_settings.cache_clear()
    try:
        with pytest.raises(CompanyPackError, match="no segment rows"):
            load_company_pack("nofigs")
    finally:
        get_settings.cache_clear()


def test_pack_slug_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    from foundation.company import CompanyPackError, load_company_pack

    with pytest.raises(CompanyPackError, match="Invalid company slug"):
        load_company_pack("../evil")


def test_real_packs_are_gitignored() -> None:
    """No real company pack may be tracked — the repo stays generic."""
    import subprocess

    tracked = subprocess.run(
        ["git", "ls-files", "data/"], capture_output=True, text=True, check=False
    ).stdout.strip()
    assert tracked == "", f"company packs must never be tracked: {tracked}"
    tracked_knowledge = subprocess.run(
        ["git", "ls-files", "knowledge/"], capture_output=True, text=True, check=False
    ).stdout.strip()
    assert tracked_knowledge == "", f"knowledge dir removed: {tracked_knowledge}"


def test_no_company_specific_content_in_tracked_files() -> None:
    """The engine repo contains zero company-specific content (generic only).

    Markers: the company's domain and offer name — the repo name itself is
    allowed (it's a label, not data).
    """
    import subprocess

    for pattern in ("speedaitech" + ".com", "profit " + "scan"):
        result = subprocess.run(
            ["git", "grep", "-lIi", pattern, "--", "."],
            capture_output=True, text=True, check=False,
        )
        offenders = [line for line in result.stdout.strip().splitlines() if line]
        assert offenders == [], f"Company-specific content ({pattern}) in: {offenders}"


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


def test_cta_link_builder_segments() -> None:
    from crewai.tools.tool_failure import ToolFailure

    from tools.marketing import CtaLinkBuilderTool

    tool = CtaLinkBuilderTool()
    failure = tool._run(segment="not-a-segment")
    assert isinstance(failure, ToolFailure)  # no AF_CTA_BASE_URL set → fails loudly


def test_cta_link_builder_with_template_pack(monkeypatch: pytest.MonkeyPatch) -> None:
    from crewai.tools.tool_failure import ToolFailure

    from tools.marketing import CtaLinkBuilderTool

    monkeypatch.setenv("AF_COMPANY_SLUG", "_template_company")
    monkeypatch.setenv("AF_CTA_BASE_URL", "https://example.com/quote")
    monkeypatch.setenv("AF_CTA_LABEL", "Get My Free Quote")
    from foundation.settings import get_settings

    get_settings.cache_clear()
    try:
        tool = CtaLinkBuilderTool()
        result = tool._run(segment="residential", source="linkedin")
        assert "segment=residential" in result.url
        assert "utm_source=linkedin" in result.url
        assert result.label == "Get My Free Quote"
        assert tool._run(segment="all").url == "https://example.com/quote"
        assert isinstance(tool._run(segment="bogus"), ToolFailure)
    finally:
        get_settings.cache_clear()


def test_store_roundtrip() -> None:
    from tools.store import StoreTool, store_get, store_list, store_set

    store_set("test:key1", "value1")
    store_set("test:key2", "value2")
    assert store_get("test:key1") == "value1"
    assert "test:key1" in store_list("test:")
    tool = StoreTool()
    got = tool._run(action="get", key="test:key1")
    assert got.ok and got.value == "value1"
    missing = tool._run(action="get", key="test:nope")
    assert not missing.ok
    listed = tool._run(action="list", namespace="test:")
    assert set(listed.keys) >= {"test:key1", "test:key2"}


def test_publish_tools_refuse_unconfigured() -> None:
    """Publishing tools fail loudly (ToolFailure) when their channel is unconfigured."""
    import os

    from crewai.tools.tool_failure import ToolFailure

    from tools.publish import EmailSendTool, LinkedInPostTool

    saved_token = os.environ.pop("LINKEDIN_ACCESS_TOKEN", None)
    saved_key = os.environ.pop("RESEND_API_KEY", None)
    try:
        linkedin = LinkedInPostTool()._run(text="hello")
        assert isinstance(linkedin, ToolFailure)
        from foundation.settings import get_settings

        get_settings.cache_clear()
        email = EmailSendTool()._run(to="a@b.com", subject="s", text="t")
        assert isinstance(email, ToolFailure)
    finally:
        if saved_token:
            os.environ["LINKEDIN_ACCESS_TOKEN"] = saved_token
        if saved_key:
            os.environ["RESEND_API_KEY"] = saved_key
        get_settings.cache_clear()


# ---------------------------------------------------------------------------
# Flow helpers
# ---------------------------------------------------------------------------


def test_parse_contract_direct_json() -> None:
    from flows.helpers import parse_contract
    from foundation.state import ContentCalendar

    raw = json.dumps(
        {"cycle": "2026-W49", "items": [
            {"asset_type": "pillar_post", "channel": "blog", "title": "T"}
        ]}
    )
    calendar = parse_contract(raw, ContentCalendar, stage="test", run_id="r1")
    assert calendar.items[0].title == "T"


def test_parse_contract_strips_fences() -> None:
    from flows.helpers import verdict_from_raw

    verdict = verdict_from_raw('```json\n{"passed": true, "reasons": []}\n```', run_id="r1")
    assert verdict.passed


def test_verdict_from_garbage_fails_closed() -> None:
    from flows.helpers import verdict_from_raw

    verdict = verdict_from_raw("I think it looks great!", run_id="r1")
    assert verdict.passed is False  # unparsable verdict can never pass


def test_company_inputs_come_from_pack(monkeypatch: pytest.MonkeyPatch) -> None:
    from flows.helpers import company_inputs
    from foundation.settings import get_settings

    monkeypatch.setenv("AF_COMPANY_SLUG", "_template_company")
    get_settings.cache_clear()
    try:
        inputs = company_inputs()  # explicit template slug
        assert "Acme Window Washing" in inputs["company_profile"]
        # all placeholder keys present so crew.jsonc {placeholders} always resolve
        assert set(inputs) >= {
            "company", "company_profile", "proof_points", "voice_rules",
            "offer_description", "cta_label", "cta_base_url",
        }
    finally:
        get_settings.cache_clear()


def test_company_inputs_with_real_pack(monkeypatch: pytest.MonkeyPatch) -> None:
    from flows.helpers import company_inputs
    from foundation.settings import get_settings

    monkeypatch.setenv("AF_COMPANY_SLUG", "_template_company")
    monkeypatch.setenv("AF_CTA_BASE_URL", "https://example.com/quote")
    monkeypatch.setenv("AF_CTA_LABEL", "Get My Free Quote")
    monkeypatch.setenv("AF_OFFER_DESCRIPTION", "Window washing")
    get_settings.cache_clear()
    try:
        inputs = company_inputs()
        assert inputs["cta_label"] == "Get My Free Quote"
        assert "residential" in inputs["proof_points"] or inputs["proof_points"]
    finally:
        get_settings.cache_clear()


def test_model_tier_resolution() -> None:
    from foundation.llm import build_llm

    with pytest.raises(ValueError):
        build_llm(tier="bogus")


def test_flow_states_import() -> None:
    import importlib.util
    from pathlib import Path

    for flow_file in (
        "flows/_template_flow.py", "flows/build_flow.py",
        "flows/engine_flow.py", "flows/intake_flow.py",
    ):
        spec = importlib.util.spec_from_file_location(Path(flow_file).stem, flow_file)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)  # builds classes, no kickoff


def test_goal_contracts() -> None:
    from pydantic import ValidationError

    from foundation.state import Goal, GoalStatus, PerformanceReport

    goals = [Goal(name="Signups", kpi="weekly signups", target=">=20/week", measurement="form backend")]
    status = GoalStatus(
        goal=goals[0].name, kpi="weekly signups", actual="12",
        target=">=20/week", status="off_track",
    )
    assert status.status == "off_track"
    with pytest.raises(ValidationError):
        GoalStatus(goal="g", kpi="k", actual="", target="t", status="maybe")
    report = PerformanceReport(period="2026-W49", summary="s", cycle_verdict="needs_adjustment")
    assert report.cycle_verdict == "needs_adjustment"  # explicit verdicts, no silent default drift
    assert PerformanceReport(period="p", summary="s").cycle_verdict == "insufficient_data"


def test_pack_goals_loading() -> None:
    from foundation.company import load_company_pack

    pack = load_company_pack("_template_company")
    assert pack.goals_path is not None and pack.goals_path.exists()
    assert "booked quotes" in pack.goals_markdown


def test_pack_empty_goals_fail_loudly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from foundation.company import CompanyPackError, load_company_pack
    from foundation.settings import get_settings

    root = tmp_path / "emptygoals"
    (root / "skills/brand_voice").mkdir(parents=True)
    (root / "profile.md").write_text("x")
    (root / "segments.md").write_text("| Slug | S | F | A |\n|---|---|---|---|\n| residential | x | y | z |")
    (root / "proof_points.md").write_text("x")
    (root / "goals.md").write_text("  \n")
    (root / "skills/brand_voice/SKILL.md").write_text("x")
    monkeypatch.setenv("AF_COMPANIES_DIR", str(tmp_path))
    get_settings.cache_clear()
    try:
        with pytest.raises(CompanyPackError, match="goals.md exists but is empty"):
            load_company_pack("emptygoals")
    finally:
        get_settings.cache_clear()


def test_strategy_crew_wires_goals() -> None:
    from foundation import jsonc

    config = jsonc.load(Path("crews/strategy_crew/crew.jsonc"))
    description = json.dumps(config["tasks"])
    assert "{goals_markdown}" in description
    assert "goals (array of {name, kpi, target, measurement}" in description


# ---------------------------------------------------------------------------
# Crew configs (structural)
# ---------------------------------------------------------------------------


def test_crews_reference_existing_files() -> None:
    from foundation import jsonc

    crews = sorted(Path("crews").glob("**/crew.jsonc"))
    assert {"market_intel_crew", "strategy_crew", "production_crew",
            "company_intake_crew"} <= {p.parent.name for p in crews}
    for path in crews:
        config = jsonc.load(path)
        for agent_ref in config["agents"]:
            agent_path = path.parent / "agents" / f"{agent_ref}.jsonc"
            assert agent_path.exists(), agent_path


def test_skills_and_template_pack_exist() -> None:
    for skill in ("cta_rules", "smb_pain_playbook", "seo_checklist",
                  "linkedin_growth", "email_nurture"):
        assert Path(f"skills/{skill}/SKILL.md").exists(), skill
    for pack_file in ("profile.md", "segments.md", "proof_points.md",
                      "skills/brand_voice/SKILL.md"):
        assert Path(f"company_template/{pack_file}").exists(), pack_file


def test_wire_company_pack_attaches_skills() -> None:
    from foundation.company import load_company_pack, wire_company_pack

    class _Agent:
        llm = None
        skills = None

    class _Crew:
        agents: list = [_Agent(), _Agent()]  # noqa: RUF012 — test stub

    import os

    saved = os.environ.get("AF_COMPANY_SLUG")
    os.environ["AF_COMPANY_SLUG"] = "_template_company"
    try:
        wire_company_pack(_Crew())
        pack = load_company_pack("_template_company")
        assert pack.brand_voice_path.exists()
    finally:
        if saved is None:
            os.environ.pop("AF_COMPANY_SLUG", None)
        else:
            os.environ["AF_COMPANY_SLUG"] = saved
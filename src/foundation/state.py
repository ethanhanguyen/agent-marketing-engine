"""Shared Pydantic models: the data contracts flowing between crews, flows, and admin.

Every structured payload crossing a boundary is declared here so data flow is
explicit and validated — nothing arrives as an untyped string by accident.

Marketing pipeline contracts, in pipeline order:
  MarketBrief → StrategyDoc → ContentCalendar → ContentAsset[]
  → DistributionReceipt[] → PerformanceReport (feeds back into the calendar)
"""

from __future__ import annotations

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Objective-driven loop contracts (mirrors foundation reference models)
# ---------------------------------------------------------------------------


class Goal(BaseModel):
    """One business objective the loop is evaluated against. Owner-owned input."""

    name: str
    kpi: str                    # the measurable, e.g. "weekly signups"
    target: str                 # human-phrased target, e.g. ">=20/week"
    measurement: str            # where the number comes from


class GoalStatus(BaseModel):
    """One goal's actual-vs-target reading for a cycle."""

    goal: str
    kpi: str
    actual: str                 # "" when unmeasurable this cycle
    target: str
    status: str = Field(pattern="^(on_track|off_track|no_data)$")

# ---------------------------------------------------------------------------
# Stage 1 — Market intelligence
# ---------------------------------------------------------------------------


class PainPoint(BaseModel):
    """A customer pain expressed in the customer's own words, with source."""

    source_url: str
    quote: str = Field(min_length=1)
    theme: str
    confidence: str = Field(default="medium", pattern="^(high|medium|low)$")


class CompetitorEntry(BaseModel):
    name: str
    url: str
    positioning: str
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)


class KeywordOpportunity(BaseModel):
    keyword: str
    intent: str = Field(pattern="^(informational|commercial|transactional)$")
    target_segment: str
    rationale: str


class MarketBrief(BaseModel):
    """Output contract of market_intel_crew."""

    company: str
    icp_summary: str
    segments: list[str] = Field(default_factory=list)
    pain_points: list[PainPoint] = Field(default_factory=list)
    competitors: list[CompetitorEntry] = Field(default_factory=list)
    keyword_opportunities: list[KeywordOpportunity] = Field(default_factory=list)
    voice_of_customer_summary: str = ""


# ---------------------------------------------------------------------------
# Stage 2 — Strategy & positioning (human-approved before use)
# ---------------------------------------------------------------------------


class MessagingPillar(BaseModel):
    name: str
    claim: str
    proof: str          # must trace to knowledge/proof_points.md — no invented figures
    cta: str


class StrategyDoc(BaseModel):
    """Output contract of strategy_crew. Blocked at GATE-1 until approved."""

    positioning_statement: str
    primary_icp: str
    messaging_pillars: list[MessagingPillar] = Field(default_factory=list)
    channel_mix: list[str] = Field(default_factory=list)
    objection_responses: list[str] = Field(default_factory=list)
    goals: list[Goal] = Field(default_factory=list)
    approved: bool | None = None
    approval_id: str | None = None


# ---------------------------------------------------------------------------
# Stage 3 — Planning (single agent, structured output)
# ---------------------------------------------------------------------------


class CalendarItem(BaseModel):
    asset_type: str                  # pillar_post | linkedin_post | email | ...
    channel: str                     # blog | linkedin | email | x
    title: str
    keyword: str = ""
    segment: str = "all"             # matches knowledge/segments.md slugs, or "all"
    cta_path: str = "/scan"          # appended to AF_SCAN_BASE_URL
    priority: int = Field(default=3, ge=1, le=5)


class ContentCalendar(BaseModel):
    """Output contract of the planner step."""

    cycle: str                       # e.g. "2026-W49"
    items: list[CalendarItem] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Stage 4 — Production + review
# ---------------------------------------------------------------------------


class ReviewVerdict(BaseModel):
    """Output contract of the in-crew editor/QA check. Drives the router."""

    passed: bool
    reasons: list[str] = Field(default_factory=list)


class AssetCore(BaseModel):
    """The copy-only fields of a produced asset (crew output shape)."""

    title: str
    channel: str
    segment: str = "all"
    body: str
    meta_title: str = ""
    meta_description: str = ""
    cta_url: str = ""


class ProductionPackage(BaseModel):
    """Output contract of production_crew's final QA task: package + verdict."""

    passed: bool
    reasons: list[str] = Field(default_factory=list)
    pillar: AssetCore
    derivatives: list[AssetCore] = Field(default_factory=list)


class ContentAsset(BaseModel):
    """One production unit: a pillar or derivative, ready for review."""

    calendar_title: str
    asset_type: str
    channel: str
    segment: str = "all"
    body: str
    cta_url: str
    meta_title: str = ""
    meta_description: str = ""
    verdict: ReviewVerdict = Field(default_factory=lambda: ReviewVerdict(passed=False, reasons=["not reviewed"]))
    regen_count: int = 0
    approval_id: str | None = None
    published: bool = False


# ---------------------------------------------------------------------------
# Stage 5 — Distribution receipts
# ---------------------------------------------------------------------------


class DistributionReceipt(BaseModel):
    """One row per channel action (or per skipped action under dry-run)."""

    asset_title: str
    channel: str
    target: str                      # handle, list id, or "n/a" for dry-run
    status: str = Field(pattern="^(published|scheduled|skipped|failed|partial|dry_run)$")
    detail: str = ""


# ---------------------------------------------------------------------------
# Stage 6 — Analytics (feeds back into planning)
# ---------------------------------------------------------------------------


class Experiment(BaseModel):
    hypothesis: str
    metric: str
    expected_lift: str
    priority: int = Field(ge=1, le=5)


class PerformanceReport(BaseModel):
    """Output contract of the analyst step. Feeds the next calendar cycle."""

    period: str
    summary: str
    kpis: dict[str, str] = Field(default_factory=dict)
    goal_statuses: list[GoalStatus] = Field(default_factory=list)
    cycle_verdict: str = Field(
        default="insufficient_data",
        pattern="^(on_track|needs_adjustment|insufficient_data)$",
    )
    experiments: list[Experiment] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Flow states
# ---------------------------------------------------------------------------


class BuildFlowState(BaseModel):
    """State contract for flows/build_flow.py (intel → strategy → GATE-1)."""

    company: str = ""
    brief: MarketBrief | None = None
    strategy: StrategyDoc | None = None
    approval_id: str | None = None
    approved: bool | None = None


class EngineFlowState(BaseModel):
    """State contract for flows/engine_flow.py (plan → produce → review → publish → report)."""

    cycle: str = ""
    calendar_filter: str = ""        # empty = all items; else substring match on title/channel
    calendar: ContentCalendar | None = None
    assets: list[ContentAsset] = Field(default_factory=list)
    receipts: list[DistributionReceipt] = Field(default_factory=list)
    report: PerformanceReport | None = None


class IntakeFlowState(BaseModel):
    """State contract for flows/intake_flow.py (draft pack → GATE-0 → write)."""

    website_url: str = ""
    source_text: str = ""
    company_slug: str = ""
    company_name: str = ""
    draft: PackDraft | None = None
    approval_id: str | None = None


# ---------------------------------------------------------------------------
# Onboarding — company intake (creates a pack; human-approved before use)
# ---------------------------------------------------------------------------


class PackDraft(BaseModel):
    """Output contract of company_intake_crew — becomes the company pack files."""

    company_name: str
    website_url: str = ""
    cta_label: str = ""
    cta_path: str = ""
    offer_description: str = ""
    profile_markdown: str
    segments_markdown: str
    proof_points_markdown: str
    brand_voice_markdown: str


# ---------------------------------------------------------------------------
# Backwards-compatible foundation reference models (template tests rely on them)
# ---------------------------------------------------------------------------


class ResearchInput(BaseModel):
    """Input contract for research crews."""

    topic: str = Field(min_length=1)
    max_items: int = Field(default=5, ge=1, le=50)


class Finding(BaseModel):
    source_url: str
    claim: str
    confidence: str = Field(default="medium", pattern="^(high|medium|low)$")


class ResearchReport(BaseModel):
    """Output contract of the research crew (reference model for builders)."""

    title: str
    summary: str
    findings: list[Finding] = Field(default_factory=list)


class TemplateFlowState(BaseModel):
    """State contract for flows/_template_flow.py. Flow adds a unique `id` itself."""

    topic: str = ""
    summary: str = ""
    quality: str = "unknown"  # high | low — router reads this
    approved: bool | None = None


class PipelineState(BaseModel):
    """State contract for flows/pipeline.py (crew → LLM polish → persist)."""

    topic: str = ""
    crew_report: str = ""
    polished: str = ""
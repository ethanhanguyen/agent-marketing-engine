"""Company pack loading — the only bridge between the engine and business data.

A company pack is a directory (gitignored, under AF_COMPANIES_DIR) holding
everything the engine needs to market ONE business:

  <companies_dir>/<slug>/
    profile.md              — who the business is, positioning, offer details
    segments.md             — audience segments (table with slug column) + figures
    proof_points.md         — the only figures content may cite + forbidden phrasings
    skills/brand_voice.md   — voice rules (intake-drafted, human-edited)

Nothing company-specific lives in the engine repo; swapping businesses is a
config flip (AF_COMPANY_SLUG). Every load is validated and logged — a broken
pack stops the run at kickoff, never mid-content.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import structlog

from foundation.settings import get_settings

log = structlog.get_logger(__name__)

_REQUIRED_FILES = ("profile.md", "segments.md", "proof_points.md")
_GOALS_FILE = "goals.md"  # optional: owner-owned targets; validated when present
_REQUIRED_PACK_SKILLS = ("skills/brand_voice/SKILL.md",)

_SEGMENT_ROW = re.compile(r"^\|\s*`?([a-z0-9-]+)`?\s*\|", re.MULTILINE)
_TEMPLATE_SLUG = "_template_company"
_TEMPLATE_DIR = Path("company_template")  # tracked fictional example pack


class CompanyPackError(RuntimeError):
    """Raised when the active company pack is missing or malformed."""


@dataclass(frozen=True)
class CompanyPack:
    """Validated view of one company pack. Paths only — content is read on demand."""

    slug: str
    root: Path
    profile_path: Path
    segments_path: Path
    proof_points_path: Path
    goals_path: Path | None     # None when the pack declares no goals
    skills_path: Path          # pack skills directory (CrewAI search path)
    brand_voice_path: Path
    segments: tuple[str, ...] = field(default=())

    def read(self, path: Path) -> str:
        try:
            return path.read_text()
        except OSError as error:
            raise CompanyPackError(f"Pack '{self.slug}': cannot read {path.name}: {error}") from error

    @property
    def profile(self) -> str:
        return self.read(self.profile_path)

    @property
    def proof_points(self) -> str:
        return self.read(self.proof_points_path)

    @property
    def brand_voice(self) -> str:
        return self.read(self.brand_voice_path)

    @property
    def goals_markdown(self) -> str:
        """Owner-owned targets. Empty string when the pack declares none."""
        if self.goals_path is None:
            return ""
        return self.read(self.goals_path)


def companies_root() -> Path:
    settings = get_settings()
    root = Path(settings.companies_dir)
    root.mkdir(parents=True, exist_ok=True)
    return root


def pack_root(slug: str) -> Path:
    if not re.fullmatch(r"[a-z0-9_-]+", slug):
        raise CompanyPackError(
            f"Invalid company slug '{slug}': lowercase letters, digits, hyphens only"
        )
    if slug == _TEMPLATE_SLUG:
        return _TEMPLATE_DIR  # the tracked fictional example — not in gitignored data/
    return companies_root() / slug


def parse_segments(markdown: str, *, slug: str) -> tuple[str, ...]:
    """Extract segment slugs from the segments.md table (first-column values).

    'all' is always allowed as the bare-CTA case; it need not appear in the file.
    """
    found = tuple(dict.fromkeys(_SEGMENT_ROW.findall(markdown)))
    if not found:
        raise CompanyPackError(
            f"Pack '{slug}': segments.md has no segment rows — add the slug table "
            "(first column = slugs like 'professional-services')"
        )
    log.debug("pack_segments_parsed", slug=slug, count=len(found))
    return found


def load_company_pack(slug: str | None = None) -> CompanyPack:
    """Load + validate the active company pack. Fails loudly; never half-loads."""
    settings = get_settings()
    active = slug or settings.company_slug or _TEMPLATE_SLUG
    root = pack_root(active)
    missing = [name for name in (*_REQUIRED_FILES, *_REQUIRED_PACK_SKILLS)
               if not (root / name).exists()]
    if missing:
        raise CompanyPackError(
            f"Company pack '{active}' is missing {missing} under {root}. "
            f"Run flows/intake_flow.py to create one, or copy "
            f"data/companies/{_TEMPLATE_SLUG} as a starting point."
        )
    segments = parse_segments((root / "segments.md").read_text(), slug=active)
    goals_path = root / _GOALS_FILE
    if goals_path.exists() and not goals_path.read_text().strip():
        raise CompanyPackError(
            f"Pack '{active}': {goals_path.name} exists but is empty — delete it or "
            "write the owner's goals (goal / KPI / target / measurement)"
        )
    pack = CompanyPack(
        slug=active,
        root=root,
        profile_path=root / "profile.md",
        segments_path=root / "segments.md",
        proof_points_path=root / "proof_points.md",
        goals_path=goals_path if goals_path.exists() else None,
        skills_path=root / "skills",
        brand_voice_path=root / "skills" / "brand_voice" / "SKILL.md",
        segments=segments,
    )
    log.info("company_pack_loaded", slug=active, segments=len(segments))
    return pack


def wire_company_pack(crew: object, tier: str | None = None) -> None:
    """Wire a loaded JSON crew to the active company: LLM + pack skills.

    Mirrors wire_crew_llm (same post-load pattern): every agent's LLM comes from
    central settings/tiers, and the pack's skills directory is attached as an
    additional CrewAI skill search path so company voice rules ride along.
    """
    from foundation.llm import wire_crew_llm

    wire_crew_llm(crew, tier=tier)
    pack = load_company_pack()
    from crewai.skills.loader import discover_skills

    pack_skills = discover_skills(pack.skills_path)
    if not pack_skills:
        log.warning("company_pack_no_skills_discovered", slug=pack.slug)
        return
    for agent in getattr(crew, "agents", None) or []:
        existing = list(getattr(agent, "skills", None) or [])
        agent.set_skills(resolved_crew_skills=[*existing, *pack_skills])
    log.info(
        "company_pack_wired",
        slug=pack.slug,
        skills=[s.name for s in pack_skills],
        agents=len(list(getattr(crew, "agents", None) or [])),
    )
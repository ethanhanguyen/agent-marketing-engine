"""CTA link builder — builds the active company's primary-offer URL.

Generic: the CTA base URL comes from settings (AF_CTA_BASE_URL); valid segment
slugs are parsed live from the active company pack's segments.md. No brand,
no frozen segment list — swapping businesses is a config flip.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

import structlog
from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from foundation.company import CompanyPackError, load_company_pack
from foundation.settings import get_settings
from tools.registry import register

log = structlog.get_logger(__name__)


class CtaLinkInput(BaseModel):
    """Input schema for CtaLinkBuilderTool."""

    segment: str = Field(
        default="all",
        description="Segment slug from the active company pack's segments.md, or 'all'.",
    )
    source: str = Field(
        default="", description="Optional attribution tag, e.g. 'linkedin', 'email-2'."
    )


class CtaLinkResult(BaseModel):
    """Typed output: the agent receives this as JSON."""

    url: str
    segment: str
    label: str


class CtaLinkBuilderTool(BaseTool):
    name: str = "cta_link_builder"
    description: str = (
        "Build the exact primary-offer CTA URL (and label) for an audience segment. "
        "Always use this instead of writing URLs by hand — wrong links never ship."
    )
    args_schema: type[BaseModel] = CtaLinkInput

    def _run(self, segment: str = "all", source: str = "") -> Any:
        settings = get_settings()
        segment = (segment or "all").strip().lower()
        try:
            pack = load_company_pack()
        except CompanyPackError as error:
            log.error("cta_link_pack_error", error=str(error))
            from crewai.tools.tool_failure import ToolFailure

            return ToolFailure(message=str(error), code="pack_unavailable")
        if segment != "all" and segment not in pack.segments:
            from crewai.tools.tool_failure import ToolFailure

            log.warning("cta_link_unknown_segment", segment=segment, slug=pack.slug)
            return ToolFailure(
                message=(
                    f"Unknown segment '{segment}' for pack '{pack.slug}'. "
                    f"Valid: {', '.join(pack.segments)} (or 'all')"
                ),
                code="unknown_segment",
            )
        base = settings.cta_base_url.rstrip("/")
        url = base if segment == "all" else f"{base}?{urlencode({'segment': segment})}"
        if source:
            url = f"{url}{'&' if '?' in url else '?'}{urlencode({'utm_source': source})}"
        label = settings.cta_label or "Learn more"
        log.info("cta_link_built", slug=pack.slug, segment=segment, source=source)
        return CtaLinkResult(url=url, segment=segment, label=label)


# Referenced by production-crew agents as "custom:cta_link_builder"
register("cta_link_builder", CtaLinkBuilderTool)
"""Shared flow helpers: contract parsing, approval gates, gate notifications.

Used by build_flow.py and engine_flow.py. Every helper logs with context and
fails loudly — no silent degradation.
"""

from __future__ import annotations

import json
import re
import urllib.request
from typing import TypeVar

import structlog
from pydantic import BaseModel, ValidationError

from foundation.llm import build_llm
from foundation.settings import get_settings
from foundation.state import ReviewVerdict

log = structlog.get_logger(__name__)

T = TypeVar("T", bound=BaseModel)

_JSON_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def _strip_fences(raw: str) -> str:
    return _JSON_FENCE.sub("", raw.strip()).strip()


def _extract_json_object(raw: str) -> str:
    """Best-effort: grab the outermost JSON object from mixed prose output."""
    text = _strip_fences(raw)
    start = text.find("{")
    if start == -1:
        return text
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    return text[start:]


def parse_contract(raw: str, model: type[T], *, stage: str, run_id: str) -> T:
    """Parse crew/agent output into a contract model.

    One cheap LLM repair pass when the raw text is not directly valid JSON
    (models occasionally wrap JSON in prose). A second failure fails the run
    loudly — never silently degraded data flowing downstream.
    """
    from foundation.events import get_recorder

    text = _extract_json_object(raw)
    try:
        return model.model_validate_json(text)
    except ValidationError:
        log.warning("contract_parse_retry", stage=stage, run_id=run_id, model=model.__name__)
    llm = build_llm(tier="fast", temperature=0.0)
    repaired = llm.call(
        "Convert this into a single valid JSON object that satisfies the JSON "
        "schema below. Keep every source URL and verbatim quote; reshape values "
        "into the required types (objects, arrays, enums) — do not drop fields. "
        "Return ONLY the JSON object, no commentary.\n\n"
        f"Schema name: {model.__name__}\n\n"
        f"JSON schema:\n{json.dumps(model.model_json_schema())[:4000]}\n\n"
        f"Raw content:\n{raw[:6000]}"
    )
    try:
        parsed = model.model_validate_json(_extract_json_object(str(repaired)))
    except ValidationError as error:
        get_recorder().record_event(
            run_id,
            "contract_parse_failed",
            {"stage": stage, "model": model.__name__, "error": str(error)[:500]},
        )
        log.error("contract_parse_failed", stage=stage, run_id=run_id, error=str(error))
        raise ValueError(
            f"Stage '{stage}' produced output that does not satisfy {model.__name__}: {error}"
        ) from error
    log.info("contract_parse_repaired", stage=stage, run_id=run_id, model=model.__name__)
    return parsed


def notify_gate(run_id: str, question: str, approval_id: str) -> None:
    """Optional Slack ping when an approval gate opens (AF_SLACK_WEBHOOK_URL)."""
    webhook = get_settings().slack_webhook_url
    if not webhook:
        return
    payload = json.dumps({"text": f"⏸ Approval needed ({approval_id}) run {run_id}: {question}"})
    request = urllib.request.Request(
        webhook, data=payload.encode(), headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            log.info("gate_slack_notified", run_id=run_id, approval_id=approval_id,
                     status=response.status)
    except Exception as error:  # noqa: BLE001 — notification failure never blocks the gate
        log.warning("gate_slack_notify_failed", run_id=run_id, error=str(error))


def verdict_from_raw(raw: str, *, run_id: str) -> ReviewVerdict:
    """Parse the editor's QA verdict; unparsable output counts as a failure."""
    try:
        return ReviewVerdict.model_validate_json(_extract_json_object(raw))
    except ValidationError as error:
        log.error("verdict_parse_failed", run_id=run_id, error=str(error))
        return ReviewVerdict(passed=False, reasons=[f"verdict unparsable: {error}"])


def company_inputs() -> dict[str, str]:
    """Crew-input placeholders sourced from the active company pack + settings.

    The pack is the source of truth for facts; settings carry the CTA. Every
    crew.jsonc {placeholder} in these dicts resolves — crews never see empty
    company context.
    """
    from foundation.company import load_company_pack
    from foundation.settings import get_settings

    pack = load_company_pack()
    settings = get_settings()
    inputs = {
        "company": settings.company_name or pack.slug,
        "company_profile": pack.profile,
        "proof_points": pack.proof_points,
        "voice_rules": pack.brand_voice,
        "goals_markdown": pack.goals_markdown,
        "offer_description": settings.offer_description,
        "cta_label": settings.cta_label,
        "cta_base_url": settings.cta_base_url,
    }
    log.info(
        "company_inputs_built",
        slug=pack.slug,
        profile_chars=len(inputs["company_profile"]),
        has_goals=bool(inputs["goals_markdown"]),
        cta=bool(settings.cta_base_url),
    )
    return inputs
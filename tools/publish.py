"""Publishing tools — deterministic channel delivery, every call leaves a receipt.

Flow steps call these programmatically (publishing needs no judgment); agents
may also reference them. Dry-run is enforced by the flow via AF_PUBLISH_DRY_RUN;
each tool additionally refuses when its channel is unconfigured, returning a
ToolFailure with the exact reason (never a silent skip).
"""

from __future__ import annotations

from typing import Any

import structlog
from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from foundation.io.http import HttpError
from foundation.io.http import request as http_request
from foundation.settings import get_settings
from tools.registry import register

log = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# Slack (internal notifications: gate announcements, publish summaries)
# ---------------------------------------------------------------------------


class SlackNotifyInput(BaseModel):
    message: str = Field(min_length=1, max_length=3000)


class SlackNotifyResult(BaseModel):
    delivered: bool
    detail: str = ""


class SlackNotifyTool(BaseTool):
    name: str = "slack_notify"
    description: str = "Post a notification message to the configured Slack webhook."
    args_schema: type[BaseModel] = SlackNotifyInput

    def _run(self, message: str) -> Any:
        import json as _json

        webhook = get_settings().slack_webhook_url
        if not webhook:
            log.warning("slack_not_configured")
            return SlackNotifyResult(delivered=False, detail="AF_SLACK_WEBHOOK_URL not set")
        try:
            response = http_request(webhook, "POST", json_body=_json.dumps({"text": message}))
            ok = response.status_code == 200
            log.info("slack_notify", status=response.status_code, delivered=ok)
            return SlackNotifyResult(
                delivered=ok,
                detail=f"slack HTTP {response.status_code}",
            )
        except HttpError as error:
            log.error("slack_notify_failed", error=str(error))
            return ToolFail(f"Slack webhook failed: {error}")


# ---------------------------------------------------------------------------
# LinkedIn (company page post via official UGC API)
# ---------------------------------------------------------------------------


class LinkedInPostInput(BaseModel):
    text: str = Field(min_length=1, max_length=3000, description="Post text (URL included).")


class LinkedInPostResult(BaseModel):
    delivered: bool
    post_id: str = ""
    detail: str = ""


class LinkedInPostTool(BaseTool):
    name: str = "linkedin_post"
    description: str = "Publish a text post to the configured LinkedIn company page."
    args_schema: type[BaseModel] = LinkedInPostInput

    def _run(self, text: str) -> Any:
        import os

        token = os.environ.get("LINKEDIN_ACCESS_TOKEN", "")
        if not token:
            log.warning("linkedin_not_configured")
            return ToolFail("LINKEDIN_ACCESS_TOKEN not set — cannot publish to LinkedIn")
        author = os.environ.get("LINKEDIN_AUTHOR_URN", "")
        if not author:
            log.warning("linkedin_author_missing")
            return ToolFail("LINKEDIN_AUTHOR_URN not set (company page urn, e.g. urn:li:organization:123)")
        settings = get_settings()
        payload = {
            "author": author,
            "specificContent": {
                "com.linkedin.ugc.ShareContent": {
                    "shareCommentary": {"text": text},
                    "shareMediaCategory": "NONE",
                }
            },
            "visibility": {"com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"},
        }
        import json as _json

        try:
            response = http_request(
                settings.linkedin_api_url,
                "POST",
                json_body=_json.dumps(payload),
                headers={"Authorization": f"Bearer {token}"},
            )
        except HttpError as error:
            log.error("linkedin_post_failed", error=str(error))
            return ToolFail(f"LinkedIn API failed: {error}")
        post_id = str(response.json().get("id", "")) if response.status_code in (200, 201) else ""
        log.info("linkedin_post", status=response.status_code, post_id=post_id)
        return LinkedInPostResult(
            delivered=response.status_code in (200, 201),
            post_id=post_id,
            detail=f"LinkedIn HTTP {response.status_code}",
        )


# ---------------------------------------------------------------------------
# Email (Resend-compatible send API)
# ---------------------------------------------------------------------------


class EmailSendInput(BaseModel):
    to: str = Field(min_length=3, description="Recipient address (single).")
    subject: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=20000)


class EmailSendResult(BaseModel):
    delivered: bool
    detail: str = ""


class EmailSendTool(BaseTool):
    name: str = "email_send"
    description: str = "Send one plain-text email via the configured Resend-compatible API."
    args_schema: type[BaseModel] = EmailSendInput

    def _run(self, to: str, subject: str, text: str) -> Any:
        import json as _json
        import os

        api_key = os.environ.get("RESEND_API_KEY", "")
        if not api_key:
            log.warning("email_not_configured")
            return ToolFail("RESEND_API_KEY not set — cannot send email")
        settings = get_settings()
        if not settings.email_from:
            log.warning("email_from_missing")
            return ToolFail("AF_EMAIL_FROM not set — cannot send email")
        payload = {"from": settings.email_from, "to": [to], "subject": subject, "text": text}
        try:
            response = http_request(
                settings.resend_api_url,
                "POST",
                json_body=_json.dumps(payload),
                headers={"Authorization": f"Bearer {api_key}"},
            )
        except HttpError as error:
            log.error("email_send_failed", to=to, error=str(error))
            return ToolFail(f"Email API failed: {error}")
        delivered = response.status_code in (200, 201)
        log.info("email_send", to=to, status=response.status_code, delivered=delivered)
        return EmailSendResult(delivered=delivered, detail=f"email HTTP {response.status_code}")


def ToolFail(message: str) -> Any:
    """Local alias so every failure path returns a real ToolFailure (never a string)."""
    from crewai.tools.tool_failure import ToolFailure

    return ToolFailure(message=message, code="publish_error")


register("slack_notify", SlackNotifyTool, internal=True)
register("linkedin_post", LinkedInPostTool, internal=True)
register("email_send", EmailSendTool, internal=True)
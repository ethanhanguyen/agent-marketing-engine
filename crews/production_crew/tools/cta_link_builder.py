"""Crew-local adapter: CrewAI's JSON loader resolves `custom:cta_link_builder`
to this file; the implementation's single source of truth is tools/marketing.py.
Keep this file thin — no logic here.
"""

from tools.marketing import CtaLinkBuilderTool  # noqa: F401 — loader scans for the class

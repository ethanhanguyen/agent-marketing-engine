"""Crew-local adapter: CrewAI's JSON loader resolves `custom:http_request` to
this file; the implementation's single source of truth is tools/template.py.
Keep this file thin — no logic here.
"""

from tools.template import HttpRequestTool  # noqa: F401 — loader scans for the class
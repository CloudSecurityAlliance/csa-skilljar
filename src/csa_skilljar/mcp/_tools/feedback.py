"""`report_a_problem` - the feedback path, and the answer to "how do I report this?".

Assembles version, platform and active policy into something filable. Contains no ids
and no credentials by design, so what actually happened stays the user's to describe.
"""
from __future__ import annotations

import platform
import sys

from mcp.server import MCPServer

from .._config import Settings
from .._environment import describe_environment
from .._schemas import ProblemReportOut
from ._base import READ, translate_errors

ISSUES_URL = "https://github.com/CloudSecurityAlliance/csa-skilljar/issues"


def register_feedback_tools(app: MCPServer, settings: Settings) -> None:

    @app.tool(annotations=READ)
    @translate_errors
    def report_a_problem(what_happened: str) -> ProblemReportOut:
        """Assemble a bug report about this server for the user to file.

        Call this when a tool is missing, a result contradicts its own description, or an
        error makes no sense - and when the user asks how to report something.

        Put what you actually observed in `what_happened`; that text is reproduced
        verbatim. The report carries the version, platform and active policy, and carries
        no Skilljar ids and no credential values, so the user can read it before filing.

        It also asks PyPI whether this version is the latest, and nothing else is sent. If
        `is_outdated` is true, give the user `upgrade_command` first: the problem may
        already be fixed.
        """
        if not what_happened.strip():
            raise ValueError(
                "what_happened is required - a report with no description is one nobody "
                "can act on. Say what you did, what you expected, and what happened.")
        creds = ["v2: set" if (settings.v2_client_id and settings.v2_client_secret) else "v2: unset",
                 "v1: set" if settings.v1_api_key else "v1: unset"]
        env = describe_environment(check_pypi=True)
        version = f"{env.server_version} ("
        if env.is_outdated:
            version += f"OUT OF DATE, PyPI has {env.latest_version})"
        elif env.latest_version is None:
            version += "could not check PyPI)"
        elif env.latest_version != env.server_version:
            version += f"PyPI has {env.latest_version})"
        else:
            version += "latest)"
        report = "\n".join([
            "## csa-skilljar problem report", "",
            f"- version: {version}",
            f"- installed with: {env.installed_via}",
            f"- python: {sys.version.split()[0]}",
            f"- platform: {platform.platform()}",
            f"- profile: {settings.profile}",
            f"- credentials configured: {', '.join(creds)}",
            "", "### What happened", "", what_happened.strip(), "",
            "_No Skilljar ids or credential values are included in this report._",
        ])
        out: ProblemReportOut = {
            "report": report, "where_to_file": ISSUES_URL,
            "installed_version": env.server_version, "upgrade_command": env.upgrade_command,
            "notes": env.notes}
        if env.latest_version is not None:
            out["latest_version"] = env.latest_version
        if env.is_outdated is not None:
            out["is_outdated"] = env.is_outdated
        return out

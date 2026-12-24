"""Which capability each TOOL needs.

`policy._GATES` is keyed by backend method, and six tools are named differently from the
method they call. Looking one of those up by its tool name found nothing, which read as
"needs no permission" (#64).
"""
from __future__ import annotations

from ..policy import _GATES, ALWAYS_CONTACTS, Policy
from ..v1backend import V1Backend
from ._config import CONTACT_VAR, ORANGE_VAR, PROFILE_VAR

# Tools whose name is not the name of the backend method they call.
METHOD_FOR_TOOL: dict[str, str] = {
    "bind_quiz_question_banks": "bind_banks",
    "bulk_enroll_students": "bulk_enroll",
    "list_quiz_question_bank_assignments": "list_bank_assignments",
    "preview_event_payload": "get_sample_event_payload",
    "unbind_quiz_question_banks": "unbind_banks",
    "update_quiz_question_banks": "update_bank_assignments",
}

# Tools that explain the server itself and call no gated method.
UNGATED_TOOLS: frozenset[str] = frozenset({
    "check_access", "demonstration_plan", "describe_capabilities", "report_a_problem",
})


def method_for(tool: str) -> str | None:
    """The backend method `tool` calls, or None for one that calls none.

    An unknown name is a KeyError, never None: None means "needs no permission".
    """
    if tool in UNGATED_TOOLS:
        return None
    method = METHOD_FOR_TOOL.get(tool, tool)
    if method not in _GATES:
        raise KeyError(f"no permission is declared for the tool `{tool}`")
    return method


def served_by_v1(tool: str) -> bool:
    """Whether `tool` needs the v1 key. Each capability has one owner (ADR-002)."""
    method = method_for(tool)
    return method is not None and hasattr(V1Backend, method)


def capability_for(tool: str) -> str | None:
    method = method_for(tool)
    return None if method is None else _GATES[method]


def all_gated_tools() -> list[str]:
    """Every tool that calls Skilljar, by the name a client sees."""
    renamed = {method: tool for tool, method in METHOD_FOR_TOOL.items()}
    return sorted(renamed.get(method, method) for method in _GATES)


def settings_needed(tool: str, policy: Policy) -> list[str]:
    """The settings that would have to change before `tool` could ever run. Empty if none.

    A tool that contacts people only when asked to is not included: it can still run.
    """
    method, capability = method_for(tool), capability_for(tool)
    if method is None:
        return []
    needed = []
    if not policy.allows(capability):
        needed.append(f"{PROFILE_VAR} with {capability}")
    if not policy.allows_orange(method):
        needed.append(f"{ORANGE_VAR} naming {method}")
    if method in ALWAYS_CONTACTS and not policy.may_contact_people:
        needed.append(f"{CONTACT_VAR}=true")
    return needed


def tools_not_shown(policy: Policy) -> dict[str, list[str]]:
    """Every tool this policy would always refuse, grouped by what it needs."""
    out: dict[str, list[str]] = {}
    for tool in all_gated_tools():
        if needed := settings_needed(tool, policy):
            out.setdefault(" and ".join(needed), []).append(tool)
    return out

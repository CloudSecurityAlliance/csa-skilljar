"""Which capability each TOOL needs.

`policy._GATES` is keyed by backend method, and six tools are named differently from the
method they call. Looking one of those up by its tool name found nothing, which read as
"needs no permission" (#64).
"""
from __future__ import annotations

from ..policy import _GATES
from ..v1backend import V1Backend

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

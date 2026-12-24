"""Every tool maps to a declared permission, whatever its name is (#64)."""
import pytest

from csa_skilljar import policy as P
from csa_skilljar.backend import FakeBackend
from csa_skilljar.client import SkilljarClient
from csa_skilljar.mcp import _gates
from csa_skilljar.mcp._config import Settings
from csa_skilljar.mcp.server import create_server


def server(profile="full"):
    policy = P.Policy.from_profile(profile)
    client = SkilljarClient(P.PolicyBackend(FakeBackend(), policy))
    return create_server(lambda: client, settings=Settings(profile=profile))


@pytest.fixture(scope="module")
def tools():
    return server()._tool_manager._tools


def test_every_tool_resolves_and_every_method_is_reached(tools):
    methods = {_gates.method_for(t) for t in tools} - {None}
    assert methods == set(P._GATES)
    assert len(methods) + len(_gates.UNGATED_TOOLS) == len(tools)


def test_the_exceptions_are_real_and_needed(tools):
    assert set(_gates.METHOD_FOR_TOOL) | _gates.UNGATED_TOOLS <= set(tools)
    assert not set(_gates.METHOD_FOR_TOOL) & set(P._GATES)


def test_an_unknown_tool_is_an_error_not_a_tool_that_needs_nothing():
    with pytest.raises(KeyError):
        _gates.capability_for("invented_next_month")


@pytest.mark.parametrize("tool, needs", [
    ("preview_event_payload", "events.read"),
    ("list_quiz_question_bank_assignments", "content.read"),
])
def test_the_demo_predicts_the_refusal_of_a_renamed_tool(tool, needs):
    """Both used to be looked up under the wrong name and predicted as allowed."""
    plan = server("admin")._tool_manager._tools["demonstration_plan"].fn(mode="read_only")
    assert tool in {s["tool"] for s in plan["steps"]}
    refused = {r["tool"]: r["needs"] for r in plan["will_be_refused"]}
    assert refused[tool] == needs


@pytest.mark.parametrize("env, refused_tool, needs, allowed_tool", [
    ({"CSA_SKILLJAR_V1_API_KEY": "k"}, "list_courses",
     "CSA_SKILLJAR_V2_CLIENT_ID and CSA_SKILLJAR_V2_CLIENT_SECRET", "list_labels"),
    ({"CSA_SKILLJAR_V2_CLIENT_ID": "i", "CSA_SKILLJAR_V2_CLIENT_SECRET": "s"},
     "list_labels", "CSA_SKILLJAR_V1_API_KEY", "list_courses"),
])
def test_the_demo_predicts_a_missing_credential(monkeypatch, env, refused_tool, needs, allowed_tool):
    from csa_skilljar.auth import V2Credentials
    from csa_skilljar.mcp._config import ClientProvider, settings_from_env
    monkeypatch.setattr(V2Credentials, "granted_scopes", lambda self: None)
    s = settings_from_env({**env, "CSA_SKILLJAR_PROFILE": "full"})
    plan = create_server(ClientProvider(s), settings=s)._tool_manager._tools[
        "demonstration_plan"].fn(mode="read_only")
    refused = {r["tool"]: r["needs"] for r in plan["will_be_refused"]}
    assert refused[refused_tool] == needs
    assert allowed_tool in {s["tool"] for s in plan["steps"]} and allowed_tool not in refused
    assert not {"check_access", "describe_capabilities"} & set(refused)

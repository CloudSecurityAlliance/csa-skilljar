"""An install lists only the tools it could ever run, and says what it left out (#57)."""
import pathlib
import re

import pytest

from csa_skilljar.mcp import cli
from csa_skilljar.mcp._config import Settings, policy_from_settings
from csa_skilljar.mcp._gates import UNGATED_TOOLS, settings_needed
from csa_skilljar.mcp.server import create_server
from csa_skilljar.policy import PROFILES


def tools(settings, *, hide=True):
    show = policy_from_settings(settings) if hide else None
    return create_server(lambda: None, settings=settings, show=show)._tool_manager._tools


EVERYTHING = set(tools(Settings(), hide=False))


@pytest.mark.parametrize("profile", sorted(PROFILES))
def test_shown_and_not_shown_together_are_every_tool(profile):
    s = Settings(profile=profile)
    shown = tools(s)
    missing = [t for group in shown["describe_capabilities"].fn()["tools_not_shown"].values()
               for t in group]
    assert len(missing) == len(set(missing))
    assert set(shown) | set(missing) == EVERYTHING and not set(shown) & set(missing)
    assert set(shown) >= UNGATED_TOOLS


def test_the_default_install_lists_no_tool_that_changes_anything():
    shown = tools(Settings())
    assert "list_courses" in shown
    assert not [n for n, t in shown.items() if not t.annotations.read_only_hint
                and n not in UNGATED_TOOLS]


def test_authoring_can_write_lessons_and_cannot_see_learners():
    shown = tools(Settings(profile="authoring"))
    assert "create_lessons" in shown
    assert "list_students" not in shown and "bulk_enroll_students" not in shown


def test_a_tool_that_may_run_without_contacting_people_stays():
    """It is refused only when asked to notify, so it is still useful."""
    shown = tools(Settings(profile="full"))
    assert "complete_enrollments" in shown and "send_password_reset" not in shown


def test_a_password_reset_needs_all_three_settings():
    grants = {"profile": "full", "may_contact_people": True,
              "orange_allowed": frozenset({"send_password_reset"})}
    assert "send_password_reset" in tools(Settings(**grants))
    for one in grants:
        fewer = {k: v for k, v in grants.items() if k != one}
        assert "send_password_reset" not in tools(Settings(**fewer)), one


def test_what_it_needs_is_named_in_full():
    policy = policy_from_settings(Settings())
    assert settings_needed("send_password_reset", policy) == [
        "CSA_SKILLJAR_PROFILE with people.destructive",
        "CSA_SKILLJAR_ORANGE naming send_password_reset",
        "CSA_SKILLJAR_ALLOW_CONTACTING_PEOPLE=true"]
    assert settings_needed("create_oauth_client", policy) == [
        "CSA_SKILLJAR_PROFILE with admin.credentials"]
    assert settings_needed("report_a_problem", policy) == []


def test_a_library_caller_sees_every_tool_unless_it_asks():
    everything = tools(Settings(), hide=False)
    assert "create_lessons" in everything
    assert everything["describe_capabilities"].fn()["tools_not_shown"] == {}


@pytest.mark.parametrize("profile, count", [("authoring", None), ("no-such-profile", "all")])
def test_the_command_hides_them_and_a_bad_profile_still_starts(monkeypatch, profile, count):
    seen = {}

    class App:
        def run(self, transport):
            seen["ran"] = transport

    def create(provider, *, settings, show):
        seen["show"] = show
        return App()
    monkeypatch.setattr(cli, "create_server", create)
    cli._run_server(Settings(profile=profile), None)
    assert seen["ran"] == "stdio"
    assert (seen["show"] is None) == (count == "all")


def test_the_capabilities_answer_survives_a_profile_that_does_not_exist():
    out = tools(Settings(profile="typo"), hide=False)["describe_capabilities"].fn()
    assert out["enabled"] == [] and out["tools_not_shown"] == {}
    assert "authoring" in out["how_to_change"]


def test_the_readme_gives_the_number_a_default_install_lists():
    readme = (pathlib.Path(__file__).resolve().parent.parent / "README.md").read_text(
        encoding="utf-8")
    assert re.findall(r"allow: (\d+) by default", readme) == [str(len(tools(Settings())))]

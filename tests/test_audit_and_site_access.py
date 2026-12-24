"""The audit log and a learner's site access (#156). Built from the API document; not run live."""
import httpx
import pytest
from mcp.server.mcpserver.exceptions import ToolError

import csa_skilljar.policy as P
from csa_skilljar.backend import FakeBackend, V2Backend
from csa_skilljar.client import SkilljarClient
from csa_skilljar.mcp._config import Settings
from csa_skilljar.mcp.server import create_server

EVENT = {"type": "audit-events", "id": "ae1", "attributes": {
    "channel": "mcp", "user": {"id": "u1", "username": "staff@example.org"},
    "client": {"id": None, "name": None}, "action": "update",
    "target": {"type": "course", "id": "t1", "display_name": "Zero Trust"},
    "field": "title", "old_value": "", "new_value": "Zero Trust",
    "request_id": None, "endpoint": None, "created_at": "2026-02-01T00:00:00Z"}}


def tools(backend, profile="full", contact=True):
    client = SkilljarClient(P.PolicyBackend(backend, P.Policy.from_profile(
        profile, may_contact_people=contact)))
    app = create_server(lambda: client, settings=Settings(profile=profile))
    return {n: t.fn for n, t in app._tool_manager._tools.items()}


@pytest.fixture
def sites():
    return tools(FakeBackend(
        students=[{"type": "students", "id": "s1", "attributes": {}}],
        domains=[{"type": "domains", "id": d, "attributes": {"name": d}} for d in ("d1", "d2")]))


def test_an_event_is_flat_and_leaves_out_what_is_unknown():
    out = tools(FakeBackend(audit_events=[EVENT]))["list_audit_events"]()
    assert out["events"] == [{
        "id": "ae1", "created_at": "2026-02-01T00:00:00Z", "action": "update",
        "channel": "mcp", "user_id": "u1", "username": "staff@example.org",
        "target_type": "course", "target_id": "t1", "target_name": "Zero Trust",
        "field": "title", "old_value": "", "new_value": "Zero Trust"}]
    assert out["has_more"] is False and "next_cursor" not in out


def test_an_event_with_no_user_or_client_still_reads():
    bare = {"id": "ae2", "attributes": {"action": "delete", "user": None}}
    assert tools(FakeBackend(audit_events=[bare]))["list_audit_events"]()["events"] == [
        {"id": "ae2", "action": "delete"}]


@pytest.mark.parametrize("profile", sorted(set(P.PROFILES) - {"admin", "full"}))
def test_only_admin_and_full_can_read_the_log(profile):
    with pytest.raises(ToolError, match="audit.read"):
        tools(FakeBackend(audit_events=[EVENT]), profile)["list_audit_events"]()


def test_site_access_ends_and_comes_back_on_the_same_membership(sites):
    first = sites["add_student_domains"](student_id="s1", domain_ids=["d1"])
    assert first["succeeded"] == 1
    assert sites["remove_student_domain"](student_id="s1", domain_id="d1")["domain_id"] == "d1"
    ended = sites["list_student_domains"](student_id="s1")["domains"]
    assert [(d["domain_id"], d["active"]) for d in ended] == [("d1", False)]
    assert sites["list_student_domains"](student_id="s1", filter_is_active=True)["domains"] == []
    again = sites["add_student_domains"](student_id="s1", domain_ids=["d1"])
    assert again["ids"] == first["ids"]
    now = sites["list_student_domains"](student_id="s1", filter_is_active=True)["domains"]
    assert now[0]["domain_id"] == "d1" and now[0]["expires_at"] is None


def test_each_site_succeeds_or_fails_on_its_own(sites):
    out = sites["add_student_domains"](student_id="s1", domain_ids=["d1", "nope", "d1"])
    assert out["succeeded"] == 1
    assert [f["code"] for f in out["failed"]] == ["not_found", "duplicate_in_batch"]


@pytest.mark.parametrize("ids", [[], [""], ["d1", " "]])
def test_a_missing_site_is_caught_before_sending(sites, ids):
    with pytest.raises(ToolError, match="list_domains"):
        sites["add_student_domains"](student_id="s1", domain_ids=ids)


def test_ending_access_that_never_existed_is_not_a_success(sites):
    with pytest.raises(ToolError, match="not found"):
        sites["remove_student_domain"](student_id="s1", domain_id="d2")


class Recorder:
    """Stands in for the network and keeps what was sent."""

    def __init__(self, status=200, body=None):
        self.sent, self.status, self.body = [], status, body

    def get(self, url, params, headers):
        self.sent.append(("GET", url, {k: v for k, v in params.items() if v is not None}))
        return httpx.Response(200, json={"data": [], "links": {"next": None}})

    def request(self, method, url, **kw):
        self.sent.append((method, url, kw.get("json")))
        return httpx.Response(self.status, json=self.body) if self.body else httpx.Response(self.status)


class Creds:
    def token(self):
        return "t"

    def granted_scopes(self):
        return None


def test_the_requests_match_the_api_document():
    http = Recorder()
    v2 = V2Backend(Creds(), http=http)
    v2.list_audit_events(channel="mcp", user_id="u", action="update", target_type="course",
                         request_id="r", created_since="A", created_until="B", cursor="c",
                         page_size=5)
    v2.list_student_domains(student_id="s1", is_active=False, page_size=5)
    assert http.sent[0][1].endswith("/v2/audit-events/")
    assert http.sent[0][2] == {
        "filter[channel]": "mcp", "filter[user.id]": "u", "filter[action]": "update",
        "filter[target_type]": "course", "filter[request_id]": "r",
        "filter[created_gte]": "A", "filter[created_lte]": "B",
        "page[cursor]": "c", "page[size]": "5"}
    assert http.sent[1][1].endswith("/v2/students/s1/relationships/domain-memberships/")
    assert http.sent[1][2] == {"filter[active]": "false", "page[size]": "5"}


def test_adding_and_ending_access_send_what_the_api_document_asks_for():
    http = Recorder(body={"data": [], "summary": {"total": 0, "succeeded": 0, "failed": 0}})
    V2Backend(Creds(), http=http).add_student_domains(student_id="s1", domain_ids=["d1"])
    assert http.sent[0][0] == "POST"
    assert http.sent[0][2] == {"data": [{"type": "domains", "id": "d1"}]}
    http = Recorder(status=204)
    out = V2Backend(Creds(), http=http).remove_student_domain(student_id="s1", domain_id="d1")
    assert http.sent[0][:2][0] == "DELETE"
    assert http.sent[0][1].endswith("/v2/students/s1/relationships/domain-memberships/d1")
    assert out["data"]["id"] == "d1"


def test_the_newest_change_comes_first_and_time_zones_are_understood():
    def event(name, when):
        return {"id": name, "attributes": {"action": "update", "created_at": when}}
    ask = tools(FakeBackend(audit_events=[
        event("old", "2026-02-01T00:00:00Z"), event("new", "2026-02-03T00:00:00Z"),
        event("mid", "2026-02-02T01:00:00+02:00")]))["list_audit_events"]
    assert [e["id"] for e in ask()["events"]] == ["new", "mid", "old"]
    # 01:00 at +02:00 is 23:00 the day before in UTC.
    assert [e["id"] for e in ask(filter_created_since="2026-02-01T12:00:00Z",
                                 filter_created_until="2026-02-01T23:30:00Z")["events"]] == ["mid"]


@pytest.mark.parametrize("since,until,why", [
    ("2026-01-01T00:00:00Z", "2026-06-01T00:00:00Z", "more than 90 days"),
    ("2020-01-01T00:00:00Z", None, "more than 90 days"),
    ("2026-06-01T00:00:00Z", "2026-01-01T00:00:00Z", "is after"),
    ("2026-01-01T00:00:00Z", "2026-04-01T00:00:30Z", "more than 90 days"),
    ("last week", None, "not a date"), (None, "2026-01-01T00:00:00", "no time zone")])
def test_a_range_skilljar_would_refuse_is_explained_first(since, until, why):
    ask = tools(FakeBackend(audit_events=[EVENT]))["list_audit_events"]
    with pytest.raises(ToolError, match=why):
        ask(filter_created_since=since, filter_created_until=until)


def test_exactly_ninety_days_and_an_end_alone_are_allowed():
    ask = tools(FakeBackend(audit_events=[EVENT]))["list_audit_events"]
    assert ask(filter_created_since="2026-01-01T00:00:00Z",
               filter_created_until="2026-04-01T00:00:00Z")["events"]
    assert ask(filter_created_until="2026-04-01T00:00:00Z")["events"]


def test_ending_access_twice_changes_nothing_the_second_time(sites):
    sites["add_student_domains"](student_id="s1", domain_ids=["d1"])
    sites["remove_student_domain"](student_id="s1", domain_id="d1")
    first = sites["list_student_domains"](student_id="s1")
    sites["remove_student_domain"](student_id="s1", domain_id="d1")
    assert sites["list_student_domains"](student_id="s1") == first


@pytest.mark.parametrize("empty", [None, ""])
def test_a_lesson_cannot_be_left_without_its_package(empty):
    with pytest.raises(ToolError, match="cannot be emptied"):
        tools(FakeBackend())["update_lessons"](lessons=[{"id": "l1", "web_package_id": empty}])


def test_a_package_field_on_another_kind_of_lesson_is_a_rejected_row():
    fake = FakeBackend(lessons=[
        {"type": "lessons", "id": "h", "attributes": {"type": "HTML"}},
        {"type": "lessons", "id": "w", "attributes": {"type": "WEB_PACKAGE"}}])
    out = tools(fake)["update_lessons"](lessons=[{"id": "h", "width_px": 5},
                                                 {"id": "w", "width_px": 5}])
    assert out["succeeded"] == 1
    assert out["failed"][0]["detail"] == "width_px is only for WEB_PACKAGE lessons"


def test_giving_access_needs_permission_to_contact_people():
    """Skilljar does not say whether it sends an email, so assume it does."""
    shut = tools(FakeBackend(students=[{"type": "students", "id": "s1", "attributes": {}}]),
                 contact=False)
    with pytest.raises(ToolError, match="ALLOW_CONTACTING_PEOPLE"):
        shut["add_student_domains"](student_id="s1", domain_ids=["d1"])

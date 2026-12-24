"""Every v2 tool, answered exactly as Skilljar's API document says it will be (#160).

The rest of the suite runs on `FakeBackend`, which we wrote, so a wrong idea of what Skilljar
answers was in the code and the fake alike and no test could see it. That is how rejected rows
were reported as successes, and how a password reset that worked was reported as an error.
Here the answers are generated from `specs/skilljar-v2-openapi.json` instead.
"""
import json
import pathlib
import re

import httpx
import pytest
from mcp.server.mcpserver.exceptions import ToolError

import csa_skilljar.policy as P
from csa_skilljar.backend import V2Backend
from csa_skilljar.client import SkilljarClient
from csa_skilljar.mcp._config import Settings
from csa_skilljar.mcp._gates import UNGATED_TOOLS, served_by_v1
from csa_skilljar.mcp.server import create_server
from csa_skilljar.v1backend import V1Backend, V1Credentials

from .test_protocol import EXERCISE

SPEC = json.loads((pathlib.Path(__file__).resolve().parent.parent / "specs"
                   / "skilljar-v2-openapi.json").read_text(encoding="utf-8"))
V2_TOOLS = sorted(t for t in EXERCISE if t not in UNGATED_TOOLS and not served_by_v1(t))

# Skilljar's document says only "an object" for these, so there is no field to compare. Both
# shapes they could take are tested below.
UNDESCRIBED = {"create_oauth_client", "get_oauth_client", "rotate_oauth_client_secret",
               "update_oauth_client", "list_oauth_clients"}
OPEN = {"source": {"pointer": "/data/1"}}      # objects the document leaves open, but explains


def example(schema, everything, name="value"):
    """An answer the schema allows: every field, or only the ones it says must be there."""
    if "$ref" in schema:
        return example(SPEC["components"]["schemas"][schema["$ref"].split("/")[-1]],
                       everything, name)
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    if "anyOf" in schema:
        if everything == "nulls" and {"type": "null"} in schema["anyOf"]:
            return None
        return example(schema["anyOf"][0], everything, name)
    kind = schema.get("type")
    if kind == "array":
        items = schema.get("items", {})
        return [example(s, everything, name) for s in items.get("anyOf", [items])]
    if kind == "object" or "properties" in schema:
        if "properties" not in schema:
            return OPEN.get(name, {})
        needed = schema.get("required", [])
        return {k: example(s, everything, k) for k, s in schema.get("properties", {}).items()
                if everything or k in needed}
    if schema.get("format") == "date-time":
        return "2026-01-01T00:00:00Z"
    return {"integer": 1, "number": 1.5, "boolean": True}.get(kind, f"the-{name}")


class Skilljar:
    """Answers from the API document, and notes which operation was asked for."""

    def __init__(self, everything):
        self.everything, self.asked = everything, []

    def _answer(self, method, url):
        path = url.removeprefix("https://api.skilljar.com")
        for template, operations in SPEC["paths"].items():
            pattern = re.sub(r"\{\w+\}", "[^/]+", template)
            if re.fullmatch(pattern, path) and method.lower() in operations:
                break
        else:
            raise AssertionError(f"{method} {path} is not in the API document")
        self.asked.append((method, template))
        answers = operations[method.lower()]["responses"]
        status = next(s for s in ("207", "200", "201", "202", "204") if s in answers)
        if "content" not in answers[status]:
            return httpx.Response(int(status))
        body = example(next(iter(answers[status]["content"].values()))["schema"], self.everything)
        if "summary" in body:
            rows = body["data"]
            for i, row in enumerate(rows):
                if "id" in row:
                    row["id"] = f"row-{i}"
            body["summary"] = {"total": len(rows), "succeeded": 1, "failed": len(rows) - 1}
        elif isinstance(body.get("data"), list):
            body["links"] = {"self": None, "next": None, "prev": None}
        return httpx.Response(int(status), json=body)

    def get(self, url, params=None, headers=None):
        return self._answer("GET", url)

    def request(self, method, url, **kw):
        return self._answer(method, url)

    def post(self, url, **kw):
        return self._answer("POST", url)


class Creds:
    def token(self):
        return "t"

    def granted_scopes(self):
        return None


APP = create_server(lambda: None, settings=Settings(profile="full"))


def call(name, skilljar):
    policy = P.Policy.from_profile("full", may_contact_people=True, orange_allowed=P.ORANGE_TOOLS)
    client = SkilljarClient(P.PolicyBackend(V2Backend(Creds(), http=skilljar), policy))
    app = create_server(lambda: client, settings=Settings(profile="full"))
    return app._tool_manager._tools[name].fn(**EXERCISE[name])


def run(name, everything):
    skilljar = Skilljar(everything)
    out = call(name, skilljar)
    # The check the server itself makes: a result that breaks its own promised format fails
    # the whole call, and the person sees "Error executing tool" and nothing else.
    APP._tool_manager._tools[name].fn_metadata.convert_result(out)
    assert skilljar.asked, f"{name} asked Skilljar nothing, so this proved nothing"
    return out


def blanks(value, where=""):
    if isinstance(value, dict):
        return [b for k, v in value.items() for b in blanks(v, f"{where}.{k}")]
    if isinstance(value, list):
        return [b for i, v in enumerate(value) for b in blanks(v, f"{where}[{i}]")]
    return [where] if value == "" or value is None else []


@pytest.mark.parametrize("name", sorted(set(V2_TOOLS) - UNDESCRIBED))
def test_a_full_answer_is_read_with_nothing_blank(name):
    """A blank is a field we asked for that the document does not have."""
    out = run(name, everything=True)
    assert blanks(out) == []
    if name.startswith("list_"):
        assert any(isinstance(v, list) and v for v in out.values()), f"{name} lost its rows"


@pytest.mark.parametrize("name", sorted(set(V2_TOOLS) - UNDESCRIBED))
def test_the_least_skilljar_may_answer_is_still_understood(name):
    run(name, everything=False)


@pytest.mark.parametrize("name", sorted(set(V2_TOOLS) - UNDESCRIBED))
def test_every_field_that_may_be_null_can_be(name):
    """An unfinished enrollment has no `completed_at`. It broke the whole list."""
    run(name, everything="nulls")


def test_a_null_that_means_something_reaches_the_person():
    """A certificate that never expires is not one whose expiry Skilljar left out."""
    out = run("get_certificate", everything="nulls")
    assert "expires_at" in out and out["expires_at"] is None


BATCH = sorted(t for t in V2_TOOLS if t not in UNDESCRIBED
               and {"succeeded", "failed"} <= set(run(t, True)))


def test_the_census_finds_the_bulk_tools():
    assert len(BATCH) >= 25


@pytest.mark.parametrize("everything", [True, False])
@pytest.mark.parametrize("name", BATCH)
def test_a_bulk_tool_reports_the_rejected_row(name, everything):
    out = run(name, everything)
    assert (out["total"], out["succeeded"], len(out["failed"])) == (2, 1, 1)
    ids = out.get("ids", out.get("student_ids"))
    assert len(ids) == 1 and ids[0], f"{name} lost the id of the row that worked"


def test_adding_people_to_a_group_answers_with_the_people():
    out = run("add_group_memberships", everything=True)
    assert out["student_ids"] == ["the-student_id"]


@pytest.mark.parametrize("wrap", [
    lambda c: {"data": {"id": "cl1", "client_secret": c.pop("client_secret"), "attributes": c}},
    lambda c: {"data": {"id": "cl1", "attributes": c}}, lambda c: {"data": {"id": "cl1", **c}},
    lambda c: {"id": "cl1", **c}], ids=["beside", "wrapped", "flat", "bare"])
@pytest.mark.parametrize("name", ["create_oauth_client", "rotate_oauth_client_secret"])
def test_a_secret_shown_once_is_never_lost_to_the_shape_of_the_answer(name, wrap):
    skilljar = Skilljar(True)
    skilljar._answer = lambda method, url: httpx.Response(200, json=wrap(
        {"name": "N", "client_secret": "one-time"}))
    out = call(name, skilljar)
    assert (out["id"], out["client_secret"]) == ("cl1", "one-time")
    assert "ONCE" in out["warning"]


@pytest.mark.parametrize("name", ["create_oauth_client", "rotate_oauth_client_secret"])
def test_a_missing_secret_is_said_not_hidden(name):
    out = run(name, everything=True)
    assert "client_secret" not in out
    assert "nobody has seen" in out["warning"]


class Refuses(Skilljar):
    def __init__(self, answer):
        super().__init__(True)
        self.answer = answer

    def _answer(self, method, url):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.mark.parametrize("answer", [
    httpx.ReadTimeout("slow"), httpx.Response(200, text="<html>"), httpx.Response(204),
    httpx.Response(504, text="gateway"), httpx.Response(200, json=None, text="null"),
    httpx.Response(503, headers={"Retry-After": "120"})],
    ids=["no answer", "unreadable", "empty where a result was due", "gateway timeout", "null",
         "unavailable"])
@pytest.mark.parametrize("name", ["create_courses", "register_oauth_client"])
def test_a_change_with_no_readable_answer_is_not_called_a_failure(name, answer):
    """Told it failed, somebody sends it again: a second set of courses, a second credential."""
    with pytest.raises(ToolError, match="Look before trying again") as caught:
        call(name, Refuses(answer))
    assert "rejected" not in str(caught.value)
    assert "then try again" not in str(caught.value)


@pytest.mark.parametrize("name", ["create_courses", "register_oauth_client"])
def test_a_change_that_never_left_says_so(name):
    with pytest.raises(ToolError, match="nothing was sent"):
        call(name, Refuses(httpx.ConnectError("refused")))


def test_a_refused_change_is_still_a_refusal():
    with pytest.raises(ToolError, match="HTTP 400"):
        call("create_courses", Refuses(httpx.Response(400, json={})))


# --- the older API -------------------------------------------------------------------------
#
# Its document never says which fields may be null, so assume any of them may be.

SPEC_V1 = json.loads((pathlib.Path(__file__).resolve().parent.parent / "specs"
                      / "skilljar-v1-openapi.json").read_text(encoding="utf-8"))
# These look for the record asked for, which a generated answer does not hold.
V1_TOOLS = sorted(t for t in EXERCISE if served_by_v1(t) and t != "get_learner_progress")


def v1_example(schema, name="value"):
    if "$ref" in schema:
        return v1_example(SPEC_V1["components"]["schemas"][schema["$ref"].split("/")[-1]], name)
    if "allOf" in schema:
        return v1_example(schema["allOf"][0], name)
    if schema.get("type") == "array":
        return [v1_example(schema["items"], name)]
    if "properties" in schema:
        return {k: v1_example(s, k) for k, s in schema["properties"].items()}
    return "the-id" if name == "id" else None


class SkilljarV1:
    def __init__(self):
        self.asked = []

    def get(self, url, **kw):
        path = url.removeprefix("https://api.skilljar.com")
        template = next(t for t, operations in SPEC_V1["paths"].items()
                        if "get" in operations
                        and re.fullmatch(re.sub(r"\{\w+\}", "[^/]+", t), path))
        self.asked.append(template)
        answer = SPEC_V1["paths"][template]["get"]["responses"]["200"]
        return httpx.Response(200, json=v1_example(
            next(iter(answer["content"].values()))["schema"]))


@pytest.mark.parametrize("name", V1_TOOLS)
def test_the_older_api_may_leave_every_field_empty(name):
    skilljar = SkilljarV1()
    client = V1Backend(V1Credentials("k"), http=skilljar)
    tool = create_server(lambda: client,
                         settings=Settings(profile="full"))._tool_manager._tools[name]
    tool.fn_metadata.convert_result(tool.fn(**EXERCISE[name]))
    assert skilljar.asked

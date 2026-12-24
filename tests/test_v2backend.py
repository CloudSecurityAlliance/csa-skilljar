import base64
import json
import time

import httpx
import pytest
import respx

from csa_skilljar import exceptions as exc
from csa_skilljar.auth import V2Credentials
from csa_skilljar.backend import V2Backend


def make_jwt(scope="courses:read"):
    def seg(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    return f"{seg({'alg': 'none'})}.{seg({'exp': time.time() + 3600, 'scope': scope})}.sig"


def creds(scope="courses:read"):
    respx.post("https://api.skilljar.com/v2/auth/token").mock(
        return_value=httpx.Response(200, json={"access_token": make_jwt(scope)}))
    return V2Credentials("id", "sk-live-DEADBEEF")


@respx.mock
def test_list_courses_sends_bearer_and_returns_the_envelope():
    route = respx.get("https://api.skilljar.com/v2/courses/").mock(
        return_value=httpx.Response(200, json={"data": [{"type": "courses", "id": "c1"}],
                                               "links": {"self": "/v2/courses/", "next": None}}))
    out = V2Backend(creds()).list_courses()
    assert out["data"][0]["id"] == "c1"
    assert route.calls[0].request.headers["Authorization"].startswith("Bearer ")


@respx.mock
def test_filters_and_pagination_map_to_query_params():
    route = respx.get("https://api.skilljar.com/v2/courses/").mock(
        return_value=httpx.Response(200, json={"data": [], "links": {"self": "/v2/courses/", "next": None}}))
    V2Backend(creds()).list_courses(title="zero", cursor="abc", page_size=50)
    q = route.calls[0].request.url.params
    assert q["filter[title]"] == "zero"
    assert q["page[cursor]"] == "abc"
    assert q["page[size]"] == "50"


@respx.mock
def test_omitted_params_are_not_sent_at_all():
    """Sending filter[title]= empty is not the same as omitting it."""
    route = respx.get("https://api.skilljar.com/v2/courses/").mock(
        return_value=httpx.Response(200, json={"data": [], "links": {"self": "/v2/courses/", "next": None}}))
    V2Backend(creds()).list_courses()
    assert str(route.calls[0].request.url.params) == ""


@respx.mock
def test_missing_scope_is_refused_locally_with_no_http_call():
    route = respx.get("https://api.skilljar.com/v2/courses/")
    with pytest.raises(exc.ScopeError):
        V2Backend(creds(scope="lessons:read")).list_courses()
    assert route.call_count == 0, "the pre-check must fire before any request"


@respx.mock
def test_404_becomes_not_found_error():
    respx.get("https://api.skilljar.com/v2/courses/").mock(return_value=httpx.Response(404, json={}))
    with pytest.raises(exc.NotFoundError):
        V2Backend(creds()).list_courses()


@respx.mock
def test_401_becomes_credentials_rejected():
    respx.get("https://api.skilljar.com/v2/courses/").mock(return_value=httpx.Response(401, json={}))
    with pytest.raises(exc.CredentialsRejected):
        V2Backend(creds()).list_courses()


@respx.mock
def test_500_becomes_api_error_carrying_the_status():
    respx.get("https://api.skilljar.com/v2/courses/").mock(return_value=httpx.Response(503, text="down"))
    with pytest.raises(exc.ApiError) as e:
        V2Backend(creds()).list_courses()
    assert e.value.status == 503


@respx.mock
def test_unreachable_host_is_an_api_error():
    respx.get("https://api.skilljar.com/v2/courses/").mock(side_effect=httpx.ConnectError("down"))
    with pytest.raises(exc.ApiError):
        V2Backend(creds()).list_courses()


# --- by-id paths and the scope template ------------------------------------------

@respx.mock
def test_get_course_hits_the_interpolated_path():
    route = respx.get("https://api.skilljar.com/v2/courses/abc123").mock(
        return_value=httpx.Response(200, json={"data": {"type": "courses", "id": "abc123"}}))
    out = V2Backend(creds()).get_course(course_id="abc123")
    assert out["data"]["id"] == "abc123"
    assert route.call_count == 1


@respx.mock
def test_a_by_id_read_still_enforces_the_scope_pre_check():
    """Scope lookup is by LITERAL spec path, so /v2/courses/abc123 never matches
    /v2/courses/{id}. Without passing the template, this control fails open silently -
    every by-id read would skip its scope check and nothing would say so."""
    route = respx.get("https://api.skilljar.com/v2/courses/abc123")
    with pytest.raises(exc.ScopeError) as e:
        V2Backend(creds(scope="lessons:read")).get_course(course_id="abc123")
    assert e.value.required == "courses:read"
    assert route.call_count == 0, "the pre-check must fire before any request"


@respx.mock
def test_an_unknown_by_id_template_is_a_loud_error():
    """The other half: if a template is passed but is not in the generated scope table,
    that is a bug in this package and must not be mistaken for 'needs no scope'."""
    b = V2Backend(creds())
    with pytest.raises(exc.ApiError) as e:
        b._get("/v2/coursez/abc", template="/v2/coursez/{id}")
    assert "not a known v2 operation" in str(e.value)


@respx.mock
def test_get_course_404_is_a_typed_not_found():
    respx.get("https://api.skilljar.com/v2/courses/nope").mock(
        return_value=httpx.Response(404, json={}))
    with pytest.raises(exc.NotFoundError):
        V2Backend(creds()).get_course(course_id="nope")


# --- the X-Confirm-Destructive header ----------------------------------------------

@respx.mock
def test_anonymize_sends_the_confirm_destructive_header():
    """Skilljar's own gate on the irreversible operation, distinct from OAuth scope."""
    route = respx.post("https://api.skilljar.com/v2/students/s1/anonymize/").mock(
        return_value=httpx.Response(200, json={"data": {"id": "s1"}}))
    V2Backend(creds(scope="students:anonymize")).anonymize_student(student_id="s1")
    assert route.calls[0].request.headers.get("X-Confirm-Destructive") == "true"


@respx.mock
def test_no_other_call_sends_the_confirm_destructive_header():
    """The named trap: sending it globally because threading it through one call is
    harder would silently disarm Skilljar's gate for every future destructive endpoint."""
    token = respx.post("https://api.skilljar.com/v2/auth/token").mock(
        return_value=httpx.Response(200, json={"access_token": make_jwt(
            "courses:write students:write students:deactivate")}))
    courses = respx.post("https://api.skilljar.com/v2/courses/").mock(
        return_value=httpx.Response(200, json={"data": [], "summary": {
            "total": 0, "succeeded": 0, "failed": 0}}))
    students = respx.patch("https://api.skilljar.com/v2/students/").mock(
        return_value=httpx.Response(200, json={"data": [], "summary": {
            "total": 0, "succeeded": 0, "failed": 0}}))
    deactivate = respx.delete("https://api.skilljar.com/v2/students/s1").mock(
        return_value=httpx.Response(200, json={"data": {"id": "s1"}}))
    b = V2Backend(V2Credentials("id", "sk-live-X"))
    b.create_courses(items=[])
    b.update_students(items=[])
    b.deactivate_student(student_id="s1")
    for route in (token, courses, students, deactivate):
        for call in route.calls:
            assert "X-Confirm-Destructive" not in call.request.headers, (
                f"the destructive-confirmation header leaked onto {call.request.url}")


@respx.mock
def test_every_v2_request_accepts_the_media_type_skilljar_documents():
    """The document says 406 to a caller whose Accept rules out application/vnd.api+json."""
    page = {"data": [], "links": {"self": "/v2/courses/", "next": None}}
    read = respx.get("https://api.skilljar.com/v2/courses/").mock(return_value=httpx.Response(200, json=page))
    write = respx.post("https://api.skilljar.com/v2/courses/").mock(
        return_value=httpx.Response(200, json={"data": []}))
    backend = V2Backend(creds("courses:read courses:write"))
    backend.list_courses()
    backend.create_courses(items=[{"title": "x"}])
    for route in (read, write):
        accept = [part.strip() for part in route.calls[0].request.headers["Accept"].split(",")]
        assert accept == ["application/vnd.api+json", "application/json"]      # no `;q=0`


@respx.mock
def test_a_token_that_lists_no_scopes_is_sent_and_skilljar_decides():
    """The local scope check can only refuse what the token says it lacks. A silent token is
    not one with no scopes, so the call goes out and Skilljar's own check applies (#68)."""
    route = respx.get("https://api.skilljar.com/v2/courses/").mock(
        return_value=httpx.Response(403))
    credentials = creds(scope=None)
    assert credentials.granted_scopes() is None
    with pytest.raises(exc.CredentialsRejected):
        V2Backend(credentials).list_courses()
    assert route.called

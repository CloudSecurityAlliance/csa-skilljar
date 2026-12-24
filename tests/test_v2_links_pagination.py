"""v2 pages with `links.next` and answers single deletes with 204 (#141).

Skilljar removed the top-level `has_more` / `next_cursor` pair. Every list tool reads that
pair, so all of them reported a truncated list as complete. These tests use the live
envelope shape: `data`, `links`, `meta`, and nothing else.
"""
import json
import pathlib

import httpx
import pytest
import respx

from csa_skilljar import exceptions as exc
from csa_skilljar.backend import V2Backend
from tests.test_v2backend import creds

BASE = "https://api.skilljar.com"
COURSES = f"{BASE}/v2/courses/"


def envelope(ids, nxt=None, **meta):
    return {"data": [{"type": "x", "id": i, "attributes": {}} for i in ids],
            "links": {"self": "/v2/x/", "next": nxt, "prev": None},
            "meta": {"page_size": 25, **meta}}


def backend(scope="courses:read"):
    return V2Backend(creds(scope))


@respx.mock
def test_links_next_becomes_has_more_and_a_decoded_cursor():
    respx.get(COURSES).mock(return_value=httpx.Response(200, json=envelope(
        ["a"], "/v2/courses/?page%5Bsize%5D=1&page%5Bcursor%5D=ab%2Bc%3D%3D")))
    out = backend().list_courses(page_size=1)
    assert out["has_more"] is True
    assert out["next_cursor"] == "ab+c=="


@respx.mock
def test_a_null_next_is_the_last_page():
    respx.get(COURSES).mock(return_value=httpx.Response(200, json=envelope(["a"])))
    out = backend().list_courses()
    assert out["has_more"] is False
    assert out["next_cursor"] is None


@respx.mock
@pytest.mark.parametrize("links", [
    None, {}, {"self": "/v2/courses/"}, {"next": "/v2/courses/?page%5Bsize%5D=1"},
    {"next": 7}, {"next": ""}, {"next": "http://["}])
def test_unreadable_paging_is_an_error_not_a_complete_list(links):
    body = envelope(["a"])
    body["links"] = links
    respx.get(COURSES).mock(return_value=httpx.Response(200, json=body))
    with pytest.raises(exc.ApiError, match="paging"):
        backend().list_courses()


@respx.mock
def test_a_leftover_has_more_cannot_override_links_next():
    body = envelope(["a"], "/v2/courses/?page%5Bcursor%5D=p2")
    body.update(has_more=False, next_cursor=None)
    respx.get(COURSES).mock(return_value=httpx.Response(200, json=body))
    assert backend().list_courses()["next_cursor"] == "p2"


@respx.mock
@pytest.mark.parametrize("data", [None, {}, "absent"])
def test_a_list_without_rows_is_an_error_not_an_empty_list(data):
    body = envelope([])
    body["data"] = data
    if data == "absent":
        del body["data"]
    respx.get(COURSES).mock(return_value=httpx.Response(200, json=body))
    with pytest.raises(exc.ApiError, match="no list of rows"):
        backend().list_courses()


def test_every_v2_list_path_ends_in_a_slash():
    """`_with_cursor` tells a list from a single resource by this, so pin it to the spec."""
    spec = json.loads((pathlib.Path(__file__).parent.parent / "specs"
                       / "skilljar-v2-openapi.json").read_text(encoding="utf-8"))
    paged = [p for p, item in spec["paths"].items() if "{" not in p.rsplit("/", 1)[-1]
             and "get" in item]
    assert paged and all(p.endswith("/") for p in paged)


@respx.mock
def test_a_single_resource_is_not_given_paging_fields():
    respx.get(f"{COURSES}c1").mock(return_value=httpx.Response(
        200, json={"data": {"type": "courses", "id": "c1"}, "links": {"self": "/x"}}))
    assert "has_more" not in backend().get_course(course_id="c1")


UNPAGED = [
    ("/v2/web-packages/", "web-packages:read", lambda b: b.list_web_packages()),
    ("/v2/clients/", "clients:read", lambda b: b.list_oauth_clients()),
    ("/v2/scopes/", "clients:read", lambda b: b.list_oauth_scopes()),
    ("/v2/quizzes/q1/question-banks/", "quizzes:read",
     lambda b: b.list_bank_assignments(quiz_id="q1")),
    ("/v2/analytics/courses/c1/ratings/", "analytics:read",
     lambda b: b.list_course_ratings(course_id="c1", student_id="s1")),
]


@respx.mock
@pytest.mark.parametrize("path,scope,call", UNPAGED, ids=[u[0] for u in UNPAGED])
def test_lists_whose_tools_offer_no_cursor_collect_every_page(path, scope, call):
    route = respx.get(f"{BASE}{path}").mock(side_effect=[
        httpx.Response(200, json=envelope(["a", "b"], f"{path}?page%5Bcursor%5D=n1",
                                          presets={"p": ["x"]})),
        httpx.Response(200, json=envelope(["c"]))])
    out = call(backend(scope))
    assert [r["id"] for r in out["data"]] == ["a", "b", "c"]
    assert out["meta"]["presets"] == {"p": ["x"]}, "first-page meta must survive"
    assert "has_more" not in out, "a complete list must not look like one page"
    assert route.calls[1].request.url.params["page[cursor]"] == "n1"
    if "ratings" in path:
        assert route.calls[1].request.url.params["filter[student.id]"] == "s1"


@respx.mock
def test_a_cursor_that_repeats_is_refused_rather_than_followed_forever():
    route = respx.get(f"{BASE}/v2/clients/").mock(return_value=httpx.Response(
        200, json=envelope(["a"], "/v2/clients/?page%5Bcursor%5D=same")))
    with pytest.raises(exc.ApiError, match="same page cursor"):
        backend("clients:read").list_oauth_clients()
    assert route.call_count == 2


@respx.mock
def test_a_longer_cursor_loop_is_refused_too():
    """p1 -> p2 -> p1: no page points at itself, so only the collected set sees it."""
    def page(cursor):
        return httpx.Response(200, json=envelope(
            ["a"], f"/v2/clients/?page%5Bcursor%5D={cursor}"))
    route = respx.get(f"{BASE}/v2/clients/").mock(
        side_effect=[page("p1"), page("p2"), page("p1")])
    with pytest.raises(exc.ApiError, match="same page cursor"):
        backend("clients:read").list_oauth_clients()
    assert route.call_count == 3


@respx.mock
def test_a_next_link_back_to_the_same_page_is_an_error():
    respx.get(COURSES).mock(return_value=httpx.Response(
        200, json=envelope(["a"], "/v2/courses/?page%5Bcursor%5D=p2")))
    with pytest.raises(exc.ApiError, match="same page cursor"):
        backend().list_courses(cursor="p2")


DELETES = [
    ("/v2/web-packages/x1", "web-packages:write",
     lambda b: b.delete_web_package(web_package_id="x1")),
    ("/v2/students/x1", "students:deactivate",
     lambda b: b.deactivate_student(student_id="x1")),
    ("/v2/published-courses/x1", "published-courses:write",
     lambda b: b.delete_published_course(published_course_id="x1")),
    ("/v2/clients/x1", "clients:write", lambda b: b.deactivate_oauth_client(client_id="x1")),
]


@respx.mock
@pytest.mark.parametrize("path,scope,call", DELETES, ids=[d[0] for d in DELETES])
def test_a_204_delete_is_a_success_that_names_the_resource(path, scope, call):
    respx.delete(f"{BASE}{path}").mock(return_value=httpx.Response(204))
    assert call(backend(scope))["data"]["id"] == "x1"


@respx.mock
def test_an_empty_200_is_still_an_error():
    respx.delete(f"{BASE}/v2/web-packages/x1").mock(return_value=httpx.Response(200))
    with pytest.raises(exc.ResultUnknownError, match="not JSON"):
        backend("web-packages:write").delete_web_package(web_package_id="x1")

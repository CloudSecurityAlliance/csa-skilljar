"""When Skilljar says "slow down", wait briefly and ask again (#70)."""
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest

from csa_skilljar import _http
from csa_skilljar import exceptions as exc
from csa_skilljar.backend import V2Backend
from csa_skilljar.v1backend import V1Backend, V1Credentials


class Creds:
    def token(self):
        return "t"

    def granted_scopes(self):
        return None


class Http:
    """Answers with each response in turn, then repeats the last one."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = 0

    def _next(self):
        self.calls += 1
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]

    def get(self, *a, **k):
        return self._next()

    def request(self, *a, **k):
        return self._next()


@pytest.fixture
def slept(monkeypatch):
    waits = []
    monkeypatch.setattr(_http, "_sleep", waits.append)
    return waits


OK = httpx.Response(200, json={"data": {"id": "c1"}})


def limited(after=None, status=429):
    return httpx.Response(status, headers={} if after is None else {"Retry-After": after})


def test_a_read_waits_as_long_as_skilljar_asks_then_succeeds(slept):
    http = Http(limited("3"), OK)
    assert V2Backend(Creds(), http=http).get_course(course_id="c1")["data"]["id"] == "c1"
    assert slept == [3.0]


def test_v1_reads_wait_too(slept):
    http = Http(limited("2"), httpx.Response(200, json=[]))
    V1Backend(V1Credentials("k"), http=http).list_labels()
    assert slept == [2.0]


@pytest.mark.parametrize("status", [429, 502, 503, 504])
def test_a_read_is_repeated_and_a_write_never_is(slept, status):
    """A bulk write may be partly carried out before it is cut off, so repeating it could
    create the first half twice."""
    reads = Http(limited(status=status), OK)
    V2Backend(Creds(), http=reads).get_course(course_id="c1")
    assert reads.calls == 2
    writes = Http(limited(status=status), OK)
    with pytest.raises(exc.ApiError if status == 429 else exc.ResultUnknownError):
        V2Backend(Creds(), http=writes).create_courses(items=[{"title": "x"}])
    assert writes.calls == 1


@pytest.mark.parametrize("status", [502, 503, 504])
def test_an_unavailable_service_says_when_to_come_back(slept, status):
    with pytest.raises(exc.ApiError, match=f"unavailable.*{status}.*120 seconds"):
        V2Backend(Creds(), http=Http(limited("120", status))).get_course(course_id="c1")


def test_with_no_time_an_unavailable_service_is_an_ordinary_error(slept):
    with pytest.raises(exc.ApiError, match="HTTP 503 for /v2/courses/{id}"):
        V2Backend(Creds(), http=Http(limited(status=503))).get_course(course_id="c1")


@pytest.mark.parametrize("status", [400, 404, 500])
def test_other_errors_are_not_retried(slept, status):
    http = Http(httpx.Response(status), OK)
    with pytest.raises(exc.SkilljarError):
        V2Backend(Creds(), http=http).get_course(course_id="c1")
    assert (http.calls, slept) == (1, [])


def test_it_gives_up_and_says_so(slept):
    http = Http(limited("4"))
    with pytest.raises(exc.ApiError, match="limiting requests.*4 seconds"):
        V2Backend(Creds(), http=http).get_course(course_id="c1")
    assert (http.calls, slept) == (3, [4.0, 4.0])


def test_a_long_wait_is_reported_not_sat_through(slept):
    http = Http(limited("3600"))
    with pytest.raises(exc.ApiError, match="3600 seconds"):
        V1Backend(V1Credentials("k"), http=http).list_labels()
    assert (http.calls, slept) == (1, [])


def test_with_no_time_given_the_waits_grow(slept):
    with pytest.raises(exc.ApiError, match="limiting requests") as e:
        V2Backend(Creds(), http=Http(limited())).get_course(course_id="c1")
    assert slept == [1.0, 2.0]
    assert "seconds" not in str(e.value)


@pytest.mark.parametrize("value", ["soon", "-5", "nan", "inf"])
def test_a_wait_we_cannot_read_counts_as_none_given(slept, value):
    V2Backend(Creds(), http=Http(limited(value), OK)).get_course(course_id="c1")
    assert slept == [1.0]


def test_the_wait_may_be_a_date():
    soon = datetime.now(UTC) + timedelta(seconds=10)
    assert 7 <= _http.retry_after(limited(format_datetime(soon, usegmt=True))) <= 10
    assert _http.retry_after(limited("Sun Nov  6 08:49:37 1994")) == 0.0     # no zone given
    past = datetime.now(UTC) - timedelta(seconds=10)
    assert _http.retry_after(limited(format_datetime(past, usegmt=True))) == 0.0


def test_a_list_that_never_ends_is_an_error_not_a_loop(slept):
    class Endless:
        n = 0

        def get(self, *a, **k):
            Endless.n += 1
            return httpx.Response(200, json={
                "data": [{"id": str(Endless.n)}],
                "links": {"next": f"https://x/?page%5Bcursor%5D={Endless.n}"}})
    with pytest.raises(exc.ApiError, match="more than 200 pages"):
        V2Backend(Creds(), http=Endless()).list_web_packages()
    assert Endless.n == 200


def test_a_whole_list_is_fetched_in_the_largest_pages(slept):
    asked = []

    class Two:
        def get(self, url, params, headers):
            asked.append(params)
            more = "https://x/?page%5Bcursor%5D=n" if len(asked) == 1 else None
            return httpx.Response(200, json={"data": [{"id": len(asked)}], "links": {"next": more}})
    assert len(V2Backend(Creds(), http=Two()).list_web_packages()["data"]) == 2
    assert asked == [{"page[size]": "100"}, {"page[size]": "100", "page[cursor]": "n"}]


def test_a_sign_up_call_reports_the_wait_too(slept):
    class Post:
        def post(self, *a, **k):
            return limited("120", 503)
    with pytest.raises(exc.ResultUnknownError, match="120 seconds"):
        V2Backend(Creds(), http=Post()).revoke_refresh_token(token="t")

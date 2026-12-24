"""An id can only ever be an id: it cannot change which endpoint a request reaches (#56).

httpx resolves `..` before sending, so an id of `x/../../users` reaches another endpoint on
the same host with our credential attached. On v1 that credential is the organization-wide
key, which has no scopes to limit the damage.
"""
import inspect
import json
import pathlib
import re

import httpx
import pytest

from csa_skilljar import _http, backend, v1backend
from csa_skilljar.backend import V2Backend
from csa_skilljar.v1backend import V1Backend, V1Credentials

HOSTILE = ["../users", "..", ".", "a/b", "a?x=1", "a#b", "a%2e%2e", "a%2Fb", "a\\b", "a b", "a\n",
           "", "é", "a;b", "a&b"]


class Creds:
    def token(self):
        return "t"

    def granted_scopes(self):
        return None


class NeverSend:
    """Fails the test if any request is built at all."""

    def get(self, *a, **k):
        raise AssertionError("a request was sent")

    def request(self, *a, **k):
        raise AssertionError("a request was sent")


def takes_an_id(cls, source):
    """Public methods that put an argument into a request path, read from the source."""
    found = {}
    for name, fn in inspect.getmembers(cls, inspect.isfunction):
        if name.startswith("_"):
            continue
        text = inspect.getsource(fn)
        used = set(re.findall(r'f"/v[12][^"]*"', text))
        names = {n for path in used for n in re.findall(r"{(\w+)}", path)}
        if names:
            found[name] = names
    return found


V2_METHODS = takes_an_id(V2Backend, backend)
V1_METHODS = takes_an_id(V1Backend, v1backend)


def test_the_census_found_the_methods():
    """Read the population: an empty census would pass every test below."""
    assert len(V2_METHODS) >= 28, sorted(V2_METHODS)
    assert set(V1_METHODS) == {
        "list_learner_progress", "get_asset", "get_purchase", "get_path", "list_path_items",
        "list_published_paths", "list_course_series", "list_learner_path_enrollments",
        "get_webhook", "get_sample_event_payload", "list_course_labels"}


def call(backend_obj, method, ids, value):
    fn = getattr(backend_obj, method)
    args = {}
    for name, p in inspect.signature(fn).parameters.items():
        if name in ids:
            args[name] = value
        elif p.default is inspect.Parameter.empty:
            args[name] = [] if "list" in str(p.annotation) else {} if "dict" in str(p.annotation) else "x"
    return fn(**args)


@pytest.mark.parametrize("value", HOSTILE)
def test_a_hostile_id_is_refused_before_any_request(value):
    v2 = V2Backend(Creds(), http=NeverSend())
    v1 = V1Backend(V1Credentials("k"), http=NeverSend())
    for obj, methods in ((v2, V2_METHODS), (v1, V1_METHODS)):
        for method, ids in methods.items():
            if method == "get_sample_event_payload" and value in (".", ".."):
                continue        # `sample-..` is an ordinary name, not a step up
            with pytest.raises(ValueError, match="not a Skilljar id"):
                call(obj, method, ids, value)
                pytest.fail(f"{method} accepted {value!r}")


def test_a_webhook_id_cannot_reach_the_example_payloads():
    with pytest.raises(ValueError, match="not a Skilljar id"):
        V1Backend(V1Credentials("k"), http=NeverSend()).get_webhook(webhook_id="sample-x")


def test_the_refusal_does_not_repeat_the_value():
    with pytest.raises(ValueError) as e:
        _http.check_path("/v2/courses/secret stuff", "/v2/courses/{id}")
    assert "secret" not in str(e.value) and "/v2/courses/{id}" in str(e.value)


@pytest.mark.parametrize("value", ["1abc9", "training.example.org", "a-b_c~d", "0.1"])
def test_ordinary_ids_and_hostnames_pass(value):
    _http.check_path(f"/v1/domains/{value}/course-series", "/v1/domains/{domain_name}/course-series")


def test_the_reset_link_domain_is_a_parameter_not_pasted_into_the_address():
    sent = {}

    class Http:
        def request(self, method, url, **k):
            sent.update(k, url=url)
            return httpx.Response(200, json={"data": {}})

    V2Backend(Creds(), http=Http()).send_password_reset(student_id="s1", domain="d&admin=1")
    assert sent["url"].endswith("/v2/students/s1/send-password-reset/")
    assert sent["params"] == {"domain": "d&admin=1"}


# --- the v1 list of known operations ---------------------------------------------------

def test_v1_refuses_an_address_it_does_not_know():
    from csa_skilljar import exceptions as exc
    with pytest.raises(exc.ApiError, match="not a known v1 operation"):
        V1Backend(V1Credentials("k"), http=NeverSend())._get("/v1/users/export")


def test_every_known_v1_operation_is_in_the_vendors_document():
    """The list is written by hand; the vendor's document is the second opinion."""
    root = pathlib.Path(__file__).resolve().parents[1]
    published = {p for p, ops in json.loads(
        (root / "specs/skilljar-v1-openapi.json").read_text())["paths"].items() if "get" in ops}
    def shape(p):
        return re.sub(r"{[^}]*}", "{}", p)
    samples = {p for p in published if p.startswith("/v1/webhooks/sample-")}
    assert samples
    shapes = {shape(p) for p in published} | {"/v1/webhooks/sample-{}"}
    unknown = {p for p in v1backend.KNOWN_READS if shape(p) not in shapes}
    assert not unknown

"""Exit-code contract for the drift checker.

It gates a scheduled CI job that files issues, so "an outage looks like a finding" is a
real failure mode: the first scheduled run failed on a single transient SSL handshake
timeout among 34 sequential probes and reported identically to real drift. An outage
that looks like a finding trains people to ignore findings.

Pure unit tests - `_get` is replaced, so nothing here touches the network.
"""
import importlib.util
import io
import json
import pathlib
import sys
import urllib.error

import pytest

SPEC = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "check_upstream.py"
_spec = importlib.util.spec_from_file_location("check_upstream", SPEC)
assert _spec and _spec.loader
cu = importlib.util.module_from_spec(_spec)
sys.modules["check_upstream"] = cu
_spec.loader.exec_module(cu)


def _snapshot_matching_responses():
    """Responses identical to the committed snapshots, so a clean run means no drift."""
    root = pathlib.Path(__file__).resolve().parent.parent
    az = (root / "analysis" / "live-authz-metadata.json").read_bytes()

    def fake_get(url: str):
        if "oauth-authorization-server" in url:
            return 200, az
        if url.endswith("/v2/courses/"):
            return 401, b""
        if "definitely-not-a-real-thing" in url:
            return 404, b""
        area = url.removeprefix(f"{cu.BASE}/v2/").rstrip("/")
        assert area in cu.RESERVED_AREAS, f"unexpected request: {url}"
        return 404, b""      # every reserved area still unbuilt
    return fake_get


@pytest.fixture(autouse=True)
def _grant_still_accepted(monkeypatch):
    """The grant probe calls urlopen itself, so without this the suite needs the network."""
    sent = []

    def urlopen(req, timeout):
        assert (req.full_url, req.get_method()) == (f"{cu.BASE}/v2/auth/token", "POST")
        assert b"client_credentials" in req.data
        sent.append(req)
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", None,
                                     io.BytesIO(b'{"error": "invalid_client"}'))
    monkeypatch.setattr(cu.urllib.request, "urlopen", urlopen)
    return sent


def test_the_probed_areas_are_the_advertised_ones_no_operation_uses():
    """A count can't see one name standing in for another: `audit` stayed after it shipped,
    and `path-enrollments` was missing."""
    root = pathlib.Path(__file__).resolve().parent.parent
    spec = json.loads((root / "specs" / "skilljar-v2-openapi.json").read_text())
    advertised = json.loads((root / "analysis" / "live-authz-metadata.json").read_text())["scopes_supported"]
    used = {s for item in spec["paths"].values() for op in item.values() if isinstance(op, dict)
            for s in op.get("x-required-scope", [])}
    assert set(cu.RESERVED_AREAS) == {s.split(":")[0] for s in advertised} - {s.split(":")[0] for s in used}


def test_clean_run_exits_zero(monkeypatch, capsys, _grant_still_accepted):
    asked = []
    respond = _snapshot_matching_responses()

    def fake_get(url: str):
        asked.append(url)
        return respond(url)

    monkeypatch.setattr(cu, "_get", fake_get)
    assert cu.main() == cu.EXIT_OK
    assert "no drift" in capsys.readouterr().out
    assert {f"{cu.BASE}/v2/{area}/" for area in cu.RESERVED_AREAS} <= set(asked), "every area is really probed"
    assert len(_grant_still_accepted) == 1, "and so is the sign-in grant"


def test_a_shipped_reserved_area_is_drift_not_an_outage(monkeypatch, capsys):
    base = _snapshot_matching_responses()

    def fake_get(url: str):
        if url.endswith("/v2/webhooks/"):
            return 401, b""          # it exists now
        return base(url)

    monkeypatch.setattr(cu, "_get", fake_get)
    assert cu.main() == cu.EXIT_DRIFT
    assert "webhooks" in capsys.readouterr().err


def test_an_outage_exits_two_not_one(monkeypatch, capsys):
    """The distinction that matters: exit 1 means Skilljar moved, exit 2 means we could
    not find out. The scheduled job files a drift issue only for exit 1."""
    def fake_get(url: str):
        raise cu.Unreachable(f"could not reach {url} after 3 attempts: timeout")

    monkeypatch.setattr(cu, "_get", fake_get)
    assert cu.main() == cu.EXIT_UNREACHABLE
    err = capsys.readouterr().err
    assert "UNREACHABLE" in err
    assert "not a finding" in err


def test_a_broken_probe_control_reports_its_own_results_meaningless(monkeypatch, capsys):
    base = _snapshot_matching_responses()

    def fake_get(url: str):
        if "definitely-not-a-real-thing" in url:
            return 401, b""          # control no longer discriminates
        return base(url)

    monkeypatch.setattr(cu, "_get", fake_get)
    assert cu.main() == cu.EXIT_DRIFT
    assert "meaningless" in capsys.readouterr().err


def test_get_retries_transient_failures_then_succeeds(monkeypatch):
    calls = {"n": 0}

    class Boom(Exception):
        pass

    def flaky(req, timeout=None):
        calls["n"] += 1
        if calls["n"] < 3:
            raise Boom("handshake timed out")
        raise AssertionError("should not reach a real request")

    monkeypatch.setattr(cu.time, "sleep", lambda *_: None)
    monkeypatch.setattr(cu.urllib.request, "urlopen", flaky)
    with pytest.raises(cu.Unreachable):
        cu._get("https://api.skilljar.com/v2/courses/")
    assert calls["n"] == cu.RETRIES, "must retry transient failures, not give up at one"


def test_one_dropped_connection_to_the_sign_in_endpoint_is_retried(monkeypatch, capsys):
    """2026-12-23: a single handshake timeout here failed a run whose other 30 probes were fine."""
    tries = []

    def urlopen(req, timeout):
        tries.append(req)
        if len(tries) == 1:
            raise urllib.error.URLError("handshake timed out")
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", None,
                                     io.BytesIO(b'{"error": "invalid_client"}'))

    monkeypatch.setattr(cu.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(cu.time, "sleep", lambda s: None)
    monkeypatch.setattr(cu, "_get", _snapshot_matching_responses())
    assert cu.main() == cu.EXIT_OK
    assert len(tries) == 2


def test_a_sign_in_endpoint_that_stays_down_is_an_outage(monkeypatch, capsys):
    def urlopen(req, timeout):
        raise urllib.error.URLError("handshake timed out")

    monkeypatch.setattr(cu.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(cu.time, "sleep", lambda s: None)
    monkeypatch.setattr(cu, "_get", _snapshot_matching_responses())
    assert cu.main() == cu.EXIT_UNREACHABLE


class _DropsWhileReading(io.BytesIO):
    def read(self, *a):
        raise TimeoutError("the read timed out")


def test_a_connection_dropped_while_reading_an_error_is_retried_not_drift(monkeypatch, capsys):
    """An uncaught exception exits 1, which the workflow reads as drift."""
    tries = []

    def urlopen(req, timeout):
        tries.append(req)
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", None, _DropsWhileReading())

    monkeypatch.setattr(cu.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(cu.time, "sleep", lambda s: None)
    monkeypatch.setattr(cu, "_get", _snapshot_matching_responses())
    assert cu.main() == cu.EXIT_UNREACHABLE
    assert len(tries) == cu.RETRIES

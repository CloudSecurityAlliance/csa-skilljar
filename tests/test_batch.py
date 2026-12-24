"""The batch envelope every bulk write answers with.

A partial failure must reach the caller per item. Collapsing it into one error, or counting a
rejected row as a success (#160), is the whole failure mode this shape exists to prevent.
"""
import json
import pathlib

import pytest

from csa_skilljar import exceptions as exc
from csa_skilljar.backend import FakeBackend, parse_batch

SPEC = json.loads((pathlib.Path(__file__).resolve().parent.parent / "specs"
                   / "skilljar-v2-openapi.json").read_text(encoding="utf-8"))
OK = {"status": "succeeded", "id": "c1"}
BAD = {"status": "failed", "error": {"code": "not_found", "detail": "no such course",
                                     "source": {"pointer": "/data/1/id"}}}


def envelope(*rows, total=None, succeeded=0, failed=0):
    return {"data": list(rows), "summary": {"total": len(rows) if total is None else total,
                                            "succeeded": succeeded, "failed": failed}}


def schema(node):
    return SPEC["components"]["schemas"][node["$ref"].split("/")[-1]] if "$ref" in node else node


def documented_rows():
    """status -> the row schemas, over every batch answer in Skilljar's API document."""
    found: dict[str, list[dict]] = {}
    for path in SPEC["paths"].values():
        for operation in path.values():
            for code, answer in operation["responses"].items():
                if code not in ("200", "207") or "content" not in answer:
                    continue
                props = schema(next(iter(answer["content"].values()))["schema"]).get("properties", {})
                if "summary" not in props:
                    continue
                for row in props["data"]["items"]["anyOf"]:
                    row = schema(row)
                    found.setdefault(row["properties"]["status"]["const"], []).append(row)
    return found


def test_every_documented_row_status_is_read_correctly():
    """The check that was missing: ours against Skilljar's, not ours against our own fake."""
    rows = documented_rows()
    assert set(rows) == {"succeeded", "deleted", "failed"}
    assert len(rows["failed"]) >= 100, "the census found too few batch answers to mean much"
    for status in rows:
        out = parse_batch(envelope({"status": status}, succeeded=status != "failed",
                                   failed=status == "failed"))
        assert bool(out["failed"]) == (status == "failed")


def test_a_rejected_row_carries_the_documented_fields():
    row = schema(documented_rows()["failed"][0]["properties"]["error"])
    assert {"code", "detail", "source"} == set(row["properties"])


def test_the_fake_answers_in_the_documented_shape():
    fake = FakeBackend(courses=[{"type": "courses", "id": "c1", "attributes": {"title": "T"}}])
    rows = fake.update_courses(items=[{"id": "c1", "title": "N"}, {"id": "no", "title": "N"}])["data"]
    assert [r["status"] for r in rows] == ["succeeded", "failed"]
    assert set(rows[1]) == {"status", "error"}
    assert set(rows[1]["error"]) == {"code", "detail", "source"}


def test_all_succeeded():
    out = parse_batch(envelope(OK, OK, succeeded=2))
    assert (out["total"], len(out["succeeded"]), out["failed"]) == (2, 2, [])


def test_partial_failure_keeps_both_sides():
    out = parse_batch(envelope(OK, BAD, succeeded=1, failed=1))
    assert out["succeeded"] == [OK]
    assert out["failed"] == [{"code": "not_found", "detail": "no such course",
                              "pointer": "/data/1/id"}]


@pytest.mark.parametrize("summary", [
    {"total": 5, "succeeded": 1, "failed": 1}, {"total": 1, "succeeded": 0, "failed": 1},
    {"total": 1}, {"total": "unknown", "succeeded": 1, "failed": 0}])
def test_the_summary_is_checked_not_trusted(summary):
    with pytest.raises(exc.ResultUnknownError, match="Look before trying again"):
        parse_batch({"data": [OK], "summary": summary})


def test_a_status_nobody_has_seen_is_never_reported_as_a_success():
    with pytest.raises(exc.ResultUnknownError):
        parse_batch(envelope({"status": "queued", "id": "c1"}, succeeded=1))


def test_an_unreadable_row_is_not_a_success():
    assert parse_batch(envelope(OK, None, succeeded=1, failed=1))["failed"][0]["code"] == "unknown"
    with pytest.raises(exc.ResultUnknownError):
        parse_batch(envelope(OK, None, succeeded=2))


def test_a_missing_summary_is_an_error_not_a_default():
    with pytest.raises(exc.ResultUnknownError, match="no summary"):
        parse_batch({"data": []})


@pytest.mark.parametrize("error", [None, {"code": "validation_error", "detail": None,
                                          "source": None}])
def test_a_rejected_row_with_no_reason_is_still_rejected(error):
    out = parse_batch(envelope({"status": "failed", "error": error}, failed=1))
    assert out["failed"] == [{"code": "validation_error" if error else "unknown",
                              "detail": "", "pointer": ""}]

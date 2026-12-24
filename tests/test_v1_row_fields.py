"""Only fields somebody chose reach the conversation, and the rest are named (#71)."""
import json
import pathlib

import pytest

from csa_skilljar.mcp._tools import _rows

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT / "specs/skilljar-v1-openapi.json").read_text())

DOCUMENTED = {
    "/v1/promo-codes": _rows.PROMO_CODE, "/v1/promo-code-pools": _rows.PROMO_CODE_POOL,
    "/v1/offers": _rows.OFFER, "/v1/training-credit-codes": _rows.CREDIT_CODE,
    "/v1/purchases/{purchase_id}": _rows.PURCHASE,
    "/v1/paths": _rows.PATH, "/v1/paths/{path_id}/path-items": _rows.PATH_ITEM,
    "/v1/domains/{domain_name}/published-paths": _rows.PUBLISHED_PATH,
    "/v1/domains/{domain_name}/course-series": _rows.COURSE_SERIES,
    "/v1/users/{user_id}/published-path-enrollments": _rows.PATH_ENROLLMENT,
    "/v1/labels": _rows.LABEL, "/v1/tags": _rows.TAG, "/v1/group-categories": _rows.GROUP_CATEGORY,
    "/v1/courses/{course_id}/labels": _rows.COURSE_LABEL,
    "/v1/ilt-instructors": _rows.INSTRUCTOR, "/v1/ilt-sessions": _rows.ILT_SESSION,
    "/v1/vilt-session-events": _rows.VILT_EVENT,
    "/v1/vilt-session-registrations": _rows.VILT_REGISTRATION,
}
LEFT_OUT = {"/v1/purchases/{purchase_id}": {"payment_processor_response_data"}}
UNDOCUMENTED = {"/v1/courses/{course_id}/labels": {"id", "name"}}      # the flat form


def resolve(schema):
    if "$ref" in schema:
        return resolve(SPEC["components"]["schemas"][schema["$ref"].split("/")[-1]])
    if "allOf" in schema:
        return resolve(schema["allOf"][0])
    if schema.get("type") == "array":
        return resolve(schema["items"])
    return schema


def leaves(node, at=""):
    """Dotted names of every plain field, for a vendor schema or one of our shapes."""
    if "properties" in node:
        node = {k: resolve(v) for k, v in node["properties"].items()}
    out = set()
    for name, inner in node.items():
        nested = isinstance(inner, dict) and ("properties" in inner or (inner and "type" not in inner
                                                                       and "enum" not in inner))
        out |= leaves(inner, f"{at}{name}.") if nested else {f"{at}{name}"}
    return out


@pytest.mark.parametrize("path", sorted(DOCUMENTED))
def test_every_documented_field_was_decided(path):
    body = SPEC["paths"][path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    schema = resolve(body)
    if "results" in schema.get("properties", {}):
        schema = resolve(schema["properties"]["results"])
    vendor = leaves(schema)
    assert vendor, "read nothing from the vendor's document"
    ours = leaves(DOCUMENTED[path])
    assert ours - UNDOCUMENTED.get(path, set()) == vendor - LEFT_OUT.get(path, set())


def test_a_field_nobody_chose_is_named_and_its_value_withheld():
    out = _rows.one({"id": "p1", "card_number": "4111", "user": {"id": "u1", "phone": "555"},
                     "payment_processor_response_data": "raw"}, _rows.PURCHASE)
    assert out == {"id": "p1", "user": {"id": "u1"}, "omitted_fields": [
        "card_number", "payment_processor_response_data", "user.phone"]}


def test_nothing_is_said_when_nothing_was_left_out():
    page = {"rows": [{"id": "l1", "name": "x"}], "total": None, "has_more": False}
    assert "omitted_fields" not in _rows.page_out(page, None, "n", _rows.LABEL)
    assert "omitted_fields" not in _rows.one({"id": "l1"}, _rows.LABEL)


def test_a_list_names_each_omission_once():
    page = {"rows": [{"id": 1, "x": 1}, {"id": 2, "x": 2}], "has_more": False}
    assert _rows.page_out(page, None, "n", _rows.LABEL)["omitted_fields"] == ["x"]


def test_an_object_where_a_plain_value_belongs_is_withheld():
    out = _rows.one({"id": {"secret": 1}, "tags": ["a", {"secret": 2}], "offer": None},
                    {**_rows.ILT_SESSION, "offer": _rows.PATH})
    assert out == {"id": None, "tags": ["a"], "offer": None, "omitted_fields": ["id", "tags"]}


def test_objects_inside_a_list_follow_the_shape():
    out = _rows.one({"items": [{"id": 1, "x": 2}]}, {"items": _rows.LABEL})
    assert out == {"items": [{"id": 1}], "omitted_fields": ["items.x"]}

"""Which fields of a v1 row reach the conversation (#71).

The v1 tools used to pass rows through whole, so a field Skilljar added to a purchase or a
registration would have landed in a transcript with nobody having decided that it should.
Now a field is returned only if it is named here, and anything left out is named in
`omitted_fields`: a missing field that nobody mentions looks like a field that is empty.
"""
from __future__ import annotations

from typing import Any

from .._schemas import CommerceListOut

# A shape maps a field to None (a plain value, or a list of them) or to a nested shape.
Shape = dict[str, Any]


def _fields(*names: str, **nested: Shape) -> Shape:
    return {**dict.fromkeys(names), **nested}


_PRICE = _fields("amount", "currency_code")
_OFFER = _fields("id", "registration_open", "registration_url", price=_PRICE)
_PERSON = _fields("id", "email", "first_name", "last_name", "full_name")
_LABEL = _fields("id", "name")

PROMO_CODE = _fields("id", "code", "use_count", "max_uses", "active", "promo_code_pool_id")
PROMO_CODE_POOL = _fields("id", "name", "active", "price_cents", "percent_off", "starts_at",
                          "expires_at", "expire_content")
OFFER = _fields("id", "course_series_id", "published_path_id", "published_course_id", "plan_id",
                "domain_name", "offer_type", "price_cents", "currency_code", "price_credits",
                "sku", "max_quantity", "active", "starts_at", "ends_at", "linked_to_plan")
CREDIT_CODE = _fields("id", "training_credit_code", "credits_used", "credits_total",
                      "expiration_date", "expire_content", "tracking_identifier")
# `payment_processor_response_data` is left out on purpose: it is whatever the card processor
# answered, which nobody has looked at and no question here needs.
PURCHASE = _fields(
    "id", "state", "status_msg", "purchased_at", "refunded_at", "refund_cents",
    "payment_processor", "order_id", "price_cents", "quantity", "offer_id", "offer_sku",
    "offer_description", "offer_price_cents", "promo_code", "promo_code_price_cents",
    "promo_code_percent_off", "promo_code_quantity", "tax_price_cents",
    "payment_processor_order_id", "currency_code", user=_PERSON)

PATH = _fields("id", "title", "promo_image_url", "short_description", "long_description_html",
               "header_html", "course_name_singular", "course_name_plural", "path_item_count")
PATH_ITEM = _fields("id", "slug", course=_fields("id", "title", "lesson_count",
                                                 "required_lesson_count"))
PUBLISHED_PATH = _fields("id", "slug", "path_url", "hidden", "strict_enforce_group_visibility",
                         "unique_progress_per_enrollment", "created_at", "modified_at",
                         path=PATH, offer=_OFFER)
COURSE_SERIES = _fields("id", "title", "visible_on_catalog", "series_url",
                        "published_course_count", offer=_OFFER)
PATH_ENROLLMENT = _fields(
    "published_path_id", "domain_name", "enrolled_at", "expires_at", "active", "enrollment_id",
    published_path=_fields("id", "title", "course_count"),
    published_path_progress=_fields("path_progress_id", "completed_course_count",
                                    "completed_required_course_count", "completed_at",
                                    "latest_activity"))

LABEL = _LABEL
TAG = _fields("id", "name", "slug")
GROUP_CATEGORY = _fields("id", "name")
# Skilljar documents the label nested under `label`; the flat form is accepted too.
COURSE_LABEL = _fields("id", "name", label=_LABEL)

INSTRUCTOR = _fields("email", "name", "providers")
ILT_SESSION = _fields("id", "instructor_email", "provider", "lesson", "multi_session_event",
                      "display_name", "starts_at", "ends_at", "timezone", "description",
                      "seats_total", "location", "post_registration_instructions", "event_link",
                      "tags")
VILT_EVENT = _fields(
    "id", "starts_at", "ends_at", "location", "timezone",
    event_location=_fields("name", "info_url", "is_active"),
    vilt_session=_fields("id", "display_name", "instructor_name", "seats_total",
                         "registration_count",
                         lesson=_fields("id", "title", course=_fields("id", "title"))))
VILT_REGISTRATION = _fields("id", "attended", vilt_session=_fields("id"), user=_PERSON)


def pick(value: Any, shape: Shape | None, omitted: set[str], at: str = "") -> Any:
    """`value` with only the fields in `shape`; the names of the rest go into `omitted`."""
    if isinstance(value, list):
        kept = [pick(v, shape, omitted, at) for v in value if shape or not isinstance(v, dict)]
        if len(kept) < len(value):
            omitted.add(at)
        return kept
    if not isinstance(value, dict):
        return value
    if shape is None:       # an object where a plain value is documented: nobody chose this
        omitted.add(at)
        return None
    out = {}
    for name, inner in value.items():
        where = f"{at}.{name}" if at else name
        if name in shape:
            out[name] = pick(inner, shape[name], omitted, where)
        else:
            omitted.add(where)
    return out


def one(row: Any, shape: Shape) -> dict[str, Any]:
    """A single record."""
    omitted: set[str] = set()
    out: dict[str, Any] = pick(row, shape, omitted)
    if omitted:
        out["omitted_fields"] = sorted(omitted)
    return out


def page_out(page: dict[str, Any], requested: int | None, note: str,
             shape: Shape) -> CommerceListOut:
    """One page of a v1 list."""
    omitted: set[str] = set()
    out: CommerceListOut = {"rows": pick(page["rows"], shape, omitted), "note": note}
    if omitted:
        out["omitted_fields"] = sorted(omitted)
    if page.get("total") is not None:
        out["total"] = page["total"]
    out["page"] = requested or 1
    out["has_more"] = bool(page.get("has_more"))
    if page.get("next_page") is not None:
        out["next_page"] = page["next_page"]
    return out

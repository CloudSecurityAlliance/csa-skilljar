"""The seam. `Backend` is the protocol; `PolicyBackend` wraps it; `V2Backend` is real.

Every method takes keyword-only arguments so `PolicyBackend` can wrap uniformly, and
returns the raw v2 JSON:API envelope - shaping belongs to the delivery layer, not here.
"""
from __future__ import annotations

import copy
from datetime import datetime
from typing import Any, Protocol, runtime_checkable
from urllib.parse import parse_qs, urlsplit

import httpx

from . import _http
from . import exceptions as exc
from .auth import V2Credentials
from .scopes import is_known_operation, scopes_for

Envelope = dict[str, Any]


def _with_cursor(body: Envelope, spec_path: str) -> Envelope:
    """Translate v2's `links.next` into the `has_more` / `next_cursor` pair (#141).

    Skilljar removed that pair from the top of every list envelope; `links.next` is now
    the only paging signal. Translating here keeps one contract for every list tool.

    Only the cursor is taken from the link. The next request is rebuilt from our own path
    and filters, so a link can never choose the host or widen a query.

    Paging we cannot read is an ERROR. Treating it as "no more pages" is the defect this
    replaces: a truncated list that says it is complete.
    """
    if not spec_path.endswith("/"):
        return body         # one resource: every v2 collection path ends in a slash
    if not isinstance(body.get("data"), list):
        raise exc.ApiError(f"Skilljar returned no list of rows for {spec_path}")
    links = body.get("links")
    if not isinstance(links, dict) or "next" not in links:
        raise exc.ApiError(
            f"Skilljar returned a list for {spec_path} with no paging link, so whether it "
            f"is complete is unknown")
    link = links["next"]
    if link is None:
        return {**body, "has_more": False, "next_cursor": None}
    try:
        cursors = (parse_qs(urlsplit(link).query).get("page[cursor]", [])
                   if isinstance(link, str) else [])
    except ValueError:      # urlsplit refuses some malformed links outright
        cursors = []
    if len(cursors) != 1:
        raise exc.ApiError(
            f"Skilljar returned a paging link for {spec_path} with no usable page cursor")
    return {**body, "has_more": True, "next_cursor": cursors[0]}


def parse_batch(envelope: Envelope) -> dict[str, Any]:
    """Split a 207 batch envelope into succeeded and failed items.

    v2 collection writes return per-item results rather than one status for the whole
    request. Preserving that split is the point: a caller told only "the batch failed"
    cannot tell which forty-nine rows landed.

    A rejected row is `{"status": "failed", "error": {"code", "detail", "source"}}`. This
    read `"status": "error"` until #160, so every rejected row was reported as a success.

    BOTH counts are CHECKED against Skilljar's summary, not trusted. Checking only the total
    is what let #160 through: a rejected row counted as a success still adds up. A mismatch
    means we are misreading the envelope, and a confidently wrong count is worse than raising.
    """
    summary = envelope.get("summary")
    if not isinstance(summary, dict):
        raise exc.ResultUnknownError(
            "Skilljar's answer to this batch carried no summary, so the result is UNKNOWN. The "
            "changes may have been made. Look before trying again.")
    total = summary.get("total")
    succeeded: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    for item in envelope.get("data") or []:
        item = item if isinstance(item, dict) else {"status": "unreadable"}
        # Named successes only, so a status we have never seen is not reported as one. The
        # document gives `status` a default, so a row may also leave it out.
        error = item.get("error") or {}
        if item.get("status", "failed" if error else "succeeded") in ("succeeded", "deleted"):
            # The id beside the status is optional; the one in the resource is not.
            succeeded.append({**item, "id": item.get("id") or
                              (item.get("result") or {}).get("id") or ""})
            continue
        failed.append({
            "code": error.get("code") or "unknown",
            "detail": error.get("detail") or "",
            "pointer": (error.get("source") or {}).get("pointer") or "",
            **({"id": item["id"]} if item.get("id") else {}),
        })
    counted = (len(succeeded) + len(failed), len(succeeded), len(failed))
    claimed = (total, summary.get("succeeded"), summary.get("failed"))
    if counted != claimed:
        raise exc.ResultUnknownError(
            "Skilljar's answer to this batch disagrees with itself, so the result is UNKNOWN: "
            f"its summary says total, succeeded, failed = {claimed}, and its rows say "
            f"{counted}. The changes may have been made. Look before trying again.")
    return {"succeeded": succeeded, "failed": failed, "total": total}


@runtime_checkable
class Backend(Protocol):
    def list_courses(self, *, title: str | None = None, cursor: str | None = None,
                     page_size: int | None = None) -> Envelope: ...

    def get_course(self, *, course_id: str) -> Envelope: ...

    def list_lessons(self, *, course_id: str | None = None, title: str | None = None,
                     lesson_type: str | None = None, updated_since: str | None = None,
                     cursor: str | None = None, page_size: int | None = None) -> Envelope: ...

    def get_lesson(self, *, lesson_id: str) -> Envelope: ...

    def create_courses(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def update_courses(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def create_lessons(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def update_lessons(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def list_quizzes(self, *, name: str | None = None, updated_since: str | None = None,
                     cursor: str | None = None, page_size: int | None = None) -> Envelope: ...

    def get_quiz(self, *, quiz_id: str) -> Envelope: ...

    def create_quizzes(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def update_quizzes(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def delete_quizzes(self, *, quiz_ids: list[str]) -> Envelope: ...

    def list_questions(self, *, quiz_id: str | None = None,
                       question_bank_id: str | None = None, cursor: str | None = None,
                       page_size: int | None = None) -> Envelope: ...

    def get_question(self, *, question_id: str) -> Envelope: ...

    def create_questions(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def update_questions(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def delete_questions(self, *, question_ids: list[str]) -> Envelope: ...

    def list_question_banks(self, *, name: str | None = None,
                            updated_since: str | None = None, cursor: str | None = None,
                            page_size: int | None = None) -> Envelope: ...

    def get_question_bank(self, *, bank_id: str) -> Envelope: ...

    def create_question_banks(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def update_question_banks(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def delete_question_banks(self, *, bank_ids: list[str]) -> Envelope: ...

    def list_bank_assignments(self, *, quiz_id: str) -> Envelope: ...

    def bind_banks(self, *, quiz_id: str, items: list[dict[str, Any]]) -> Envelope: ...

    def update_bank_assignments(self, *, quiz_id: str,
                                items: list[dict[str, Any]]) -> Envelope: ...

    def unbind_banks(self, *, quiz_id: str, items: list[dict[str, Any]]) -> Envelope: ...

    def list_enrollments(self, *, active: bool | None = None,
                         completed_gte: str | None = None, completed_lte: str | None = None,
                         enrolled_gte: str | None = None, enrolled_lte: str | None = None,
                         course_id: str | None = None, domains: str | None = None,
                         progress_status: str | None = None,
                         student_email: str | None = None, student_id: str | None = None,
                         include: str | None = None, cursor: str | None = None,
                         page_size: int | None = None) -> Envelope: ...

    def get_enrollment(self, *, enrollment_id: str,
                       include: str | None = None) -> Envelope: ...

    def update_enrollments(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def complete_enrollments(self, *, send_notifications: bool,
                             items: list[dict[str, Any]]) -> Envelope: ...

    def bulk_enroll(self, *, published_course_id: str, emails: list[str],
                    expires_at: str | None = None) -> Envelope: ...

    def list_certificates(self, *, course_id: str | None = None,
                          student_id: str | None = None, domains: str | None = None,
                          issued_gte: str | None = None, issued_lte: str | None = None,
                          status: str = "all", cursor: str | None = None,
                          page_size: int | None = None) -> Envelope: ...

    def get_certificate(self, *, certificate_id: str) -> Envelope: ...

    def get_course_analytics(self, *, course_id: str,
                             domains: str | None = None) -> Envelope: ...

    def list_course_ratings(self, *, course_id: str,
                            student_id: str | None = None) -> Envelope: ...

    def list_students(self, *, email: str | None = None, first_name: str | None = None,
                      last_name: str | None = None, is_inactive: bool | None = None,
                      cursor: str | None = None, page_size: int | None = None) -> Envelope: ...

    def get_student(self, *, student_id: str) -> Envelope: ...

    def create_students(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def update_students(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def anonymize_student(self, *, student_id: str) -> Envelope: ...

    def deactivate_student(self, *, student_id: str) -> Envelope: ...

    def set_student_password(self, *, student_id: str, password: str) -> Envelope: ...

    def send_password_reset(self, *, student_id: str, domain: str) -> Envelope: ...

    def list_student_domains(self, *, student_id: str, is_active: bool | None = None,
                             cursor: str | None = None,
                             page_size: int | None = None) -> Envelope: ...

    def add_student_domains(self, *, student_id: str,
                            domain_ids: list[str]) -> Envelope: ...

    def remove_student_domain(self, *, student_id: str, domain_id: str) -> Envelope: ...

    def list_audit_events(self, *, channel: str | None = None, user_id: str | None = None,
                          action: str | None = None, target_type: str | None = None,
                          request_id: str | None = None, created_since: str | None = None,
                          created_until: str | None = None, cursor: str | None = None,
                          page_size: int | None = None) -> Envelope: ...

    def list_groups(self, *, name: str | None = None, category_id: str | None = None,
                    cursor: str | None = None, page_size: int | None = None) -> Envelope: ...

    def get_group(self, *, group_id: str) -> Envelope: ...

    def create_groups(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def update_groups(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def delete_groups(self, *, group_ids: list[str]) -> Envelope: ...

    def add_group_memberships(self, *, group_id: str,
                              student_ids: list[str]) -> Envelope: ...

    def remove_group_memberships(self, *, group_id: str,
                                 student_ids: list[str]) -> Envelope: ...

    def list_signup_field_values(self, *, student_id: str | None = None,
                                 signup_field_id: str | None = None,
                                 domains: str | None = None, cursor: str | None = None,
                                 page_size: int | None = None) -> Envelope: ...

    def get_signup_field_value(self, *, signup_field_value_id: str) -> Envelope: ...

    def create_signup_field_values(self, *, student_id: str,
                                   items: list[dict[str, Any]]) -> Envelope: ...

    def update_signup_field_values(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def list_published_courses(self, *, course_id: str | None = None,
                               domain_id: str | None = None, live: bool | None = None,
                               include: str | None = None, cursor: str | None = None,
                               page_size: int | None = None) -> Envelope: ...

    def get_published_course(self, *, published_course_id: str) -> Envelope: ...

    def publish_courses(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def update_published_courses(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def delete_published_course(self, *, published_course_id: str) -> Envelope: ...

    def unpublish_published_course(self, *, published_course_id: str) -> Envelope: ...

    def republish_published_course(self, *, published_course_id: str) -> Envelope: ...

    def list_visibility_overrides(self, *, group_id: str, is_visible: bool | None = None,
                                  published_course_id: str | None = None,
                                  cursor: str | None = None,
                                  page_size: int | None = None) -> Envelope: ...

    def add_visibility_overrides(self, *, group_id: str,
                                 items: list[dict[str, Any]]) -> Envelope: ...

    def remove_visibility_overrides(self, *, group_id: str,
                                    items: list[dict[str, Any]]) -> Envelope: ...

    def list_domains(self, *, access: str | None = None, name: str | None = None,
                     include: str | None = None, cursor: str | None = None,
                     page_size: int | None = None) -> Envelope: ...

    def get_domain(self, *, domain_id: str) -> Envelope: ...

    def list_web_packages(self) -> Envelope: ...

    def get_web_package(self, *, web_package_id: str) -> Envelope: ...

    def create_web_packages(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def update_web_packages(self, *, items: list[dict[str, Any]]) -> Envelope: ...

    def delete_web_package(self, *, web_package_id: str) -> Envelope: ...

    def register_oauth_client(self, *, client_name: str,
                              redirect_uris: list[str] | None = None,
                              grant_types: list[str] | None = None,
                              scope: str | None = None,
                              token_endpoint_auth_method: str = "client_secret_post",
                              resource: str = "") -> Envelope: ...

    def list_oauth_clients(self) -> Envelope: ...

    def get_oauth_client(self, *, client_id: str) -> Envelope: ...

    def create_oauth_client(self, *, name: str, description: str | None = None,
                            scope_codenames: list[str] | None = None,
                            scope_preset: str | None = None,
                            ip_allowlist: list[str] | None = None) -> Envelope: ...

    def update_oauth_client(self, *, client_id: str,
                            changes: dict[str, Any]) -> Envelope: ...

    def deactivate_oauth_client(self, *, client_id: str) -> Envelope: ...

    def rotate_oauth_client_secret(self, *, client_id: str) -> Envelope: ...

    def list_oauth_scopes(self) -> Envelope: ...

    def revoke_refresh_token(self, *, token: str,
                             token_type_hint: str | None = None) -> Envelope: ...


class FakeBackend:
    """In-memory double. Powers the entire offline suite - no network, no credentials.

    Deliberately implements the *shape* of v2's cursor pagination, including the
    `has_more` / `next_cursor` pair, because code that only ever sees a single page
    is code that has never exercised paging.
    """

    def __init__(self, courses: list[dict[str, Any]] | None = None,
                 lessons: list[dict[str, Any]] | None = None,
                 quizzes: list[dict[str, Any]] | None = None,
                 questions: list[dict[str, Any]] | None = None,
                 question_banks: list[dict[str, Any]] | None = None,
                 enrollments: list[dict[str, Any]] | None = None,
                 certificates: list[dict[str, Any]] | None = None,
                 course_ratings: list[dict[str, Any]] | None = None,
                 students: list[dict[str, Any]] | None = None,
                 groups: list[dict[str, Any]] | None = None,
                 signup_field_values: list[dict[str, Any]] | None = None,
                 published_courses: list[dict[str, Any]] | None = None,
                 domains: list[dict[str, Any]] | None = None,
                 web_packages: list[dict[str, Any]] | None = None,
                 oauth_clients: list[dict[str, Any]] | None = None,
                 audit_events: list[dict[str, Any]] | None = None) -> None:
        # DEEP copy. `list(rows)` copies the list but shares every row dict, so an
        # update through the fake silently rewrites the caller's fixture - which it did:
        # a module-level ROWS constant was mutated to "Renamed" by one test and broke a
        # different one. A double that mutates its input is a trap, not a double.
        self._courses = copy.deepcopy(list(courses or []))
        self._audit_events = copy.deepcopy(list(audit_events or []))
        self._student_domains: dict[tuple[str, str], dict[str, Any]] = {}
        self._lessons = copy.deepcopy(list(lessons or []))
        self._quizzes = copy.deepcopy(list(quizzes or []))
        self._questions = copy.deepcopy(list(questions or []))
        self._banks = copy.deepcopy(list(question_banks or []))
        # (quiz_id, question_bank_id) -> assignment attributes. A join row keyed by a
        # natural key, not by an id of its own.
        self._assignments: dict[tuple[str, str], dict[str, Any]] = {}
        self._enrollments = copy.deepcopy(list(enrollments or []))
        self._certificates = copy.deepcopy(list(certificates or []))
        self._ratings = copy.deepcopy(list(course_ratings or []))
        self._students = copy.deepcopy(list(students or []))
        self._groups = copy.deepcopy(list(groups or []))
        # group_id -> ordered student ids. Membership is a to-many relationship with no
        # resource of its own, which is why it gets a side table rather than rows.
        self._memberships: dict[str, list[str]] = {}
        self._signup_values = copy.deepcopy(list(signup_field_values or []))
        self._published = copy.deepcopy(list(published_courses or []))
        self._domains = copy.deepcopy(list(domains or []))
        # (group_id, published_course_id, is_visible) -> row. The unique key really does
        # include is_visible, so an allow row and a block row for the same pair coexist.
        self._overrides: dict[tuple[str, str, bool], dict[str, Any]] = {}
        self._web_packages = copy.deepcopy(list(web_packages or []))
        # Lesson content_url values that reference a package in a LIVE course. Deleting
        # a referenced package is a 409, so the double needs somewhere to model it.
        self.live_package_refs: set[str] = set()
        self._clients = copy.deepcopy(list(oauth_clients or []))
        # Every refresh token this double has been asked to revoke. The endpoint answers
        # 200 either way, so a test needs somewhere to see what actually happened.
        self.revoked_tokens: list[str] = []

    def list_courses(self, *, title: str | None = None, cursor: str | None = None,
                     page_size: int | None = None) -> Envelope:
        rows = self._courses
        if title is not None:
            needle = title.lower()
            rows = [c for c in rows if needle in c.get("attributes", {}).get("title", "").lower()]
        return self._page(rows, cursor, page_size, "/v2/courses/")

    def _page(self, rows: list[dict[str, Any]], cursor: str | None,
              page_size: int | None, self_link: str) -> Envelope:
        """v2's cursor pagination shape, shared by every listing.

        The cursor is an integer index here and an opaque token upstream - which is
        exactly why `tests/integration/` has to prove real pagination separately.
        """
        start = int(cursor) if cursor else 0
        size = page_size or 25
        page = rows[start:start + size]
        nxt = start + size
        more = nxt < len(rows)
        return {"data": page, "meta": {"page_size": size},
                "links": {"self": self_link, "next": None, "prev": None},
                "has_more": more, "next_cursor": str(nxt) if more else None}

    def get_course(self, *, course_id: str) -> Envelope:
        for row in self._courses:
            if row.get("id") == course_id:
                return {"data": row}
        raise exc.NotFoundError(f"no course with id {course_id}")

    def list_lessons(self, *, course_id: str | None = None, title: str | None = None,
                     lesson_type: str | None = None, updated_since: str | None = None,
                     cursor: str | None = None, page_size: int | None = None) -> Envelope:
        rows = self._lessons
        if course_id is not None:
            rows = [x for x in rows if x.get("attributes", {}).get("course_id") == course_id]
        if title is not None:
            # EXACT match, case-insensitive - unlike course titles, which match partially.
            rows = [x for x in rows
                    if x.get("attributes", {}).get("title", "").lower() == title.lower()]
        if lesson_type is not None:
            rows = [x for x in rows if x.get("attributes", {}).get("type") == lesson_type]
        if updated_since is not None:
            rows = [x for x in rows
                    if x.get("attributes", {}).get("modified_at", "") >= updated_since]
        return self._page(rows, cursor, page_size, "/v2/lessons/")

    def get_lesson(self, *, lesson_id: str) -> Envelope:
        for row in self._lessons:
            if row.get("id") == lesson_id:
                return {"data": row}
        raise exc.NotFoundError(f"no lesson with id {lesson_id}")

    @staticmethod
    def _batch(rows: list[dict[str, Any]]) -> Envelope:
        """The envelope as Skilljar's API document describes it.

        The methods here write a short form (`created`, `bound`, `error` with its reason
        beside it). Sending that short form out is how the fake came to agree with a parser
        that misread every rejected row (#160).
        """
        data: list[dict[str, Any]] = []
        for row in rows:
            if row["status"] == "error":
                data.append({"status": "failed", "error": {
                    k: row[k] for k in ("code", "detail", "source") if k in row}})
            else:
                gone = row["status"] == "deleted"
                data.append({"status": "deleted", "id": row["id"]} if gone else
                            {"result": {"id": row["id"]}, **row, "status": "succeeded"})
        failed = sum(1 for d in data if d["status"] == "failed")
        return {"data": data, "summary": {"total": len(data),
                                          "succeeded": len(data) - failed, "failed": failed}}

    # Emails the fake will resolve to an organization membership. Anything else is a
    # per-item failure, matching the real service: created_by_email is resolved against
    # active OrganizationMemberships, and an unresolvable one fails that ROW rather than
    # the request - unlike a schema violation, which rejects everything.
    KNOWN_MEMBERS = frozenset({"author@example.org"})

    def create_courses(self, *, items: list[dict[str, Any]]) -> Envelope:
        data: list[dict[str, Any]] = []
        for i, attrs in enumerate(items):
            title = attrs.get("title", "")
            if not title or len(title) > 500:
                data.append({"status": "error", "code": "validation_error",
                             "detail": "title is required and must be 1..500 characters",
                             "source": {"pointer": f"/data/{i}/attributes/title"}})
                continue
            email = attrs.get("created_by_email")
            if email and email not in self.KNOWN_MEMBERS:
                data.append({"status": "error", "code": "not_found",
                             "detail": f"{email} is not an active member of this organization",
                             "source": {"pointer": f"/data/{i}/attributes/created_by_email"}})
                continue
            new_id = f"c{len(self._courses) + 1}"
            self._courses.append({"type": "courses", "id": new_id,
                                  "attributes": dict(attrs)})
            data.append({"status": "created", "id": new_id})
        return self._batch(data)

    def update_courses(self, *, items: list[dict[str, Any]]) -> Envelope:
        data: list[dict[str, Any]] = []
        for i, item in enumerate(items):
            cid = item.get("id")
            row = next((r for r in self._courses if r.get("id") == cid), None)
            if row is None:
                data.append({"status": "error", "code": "not_found",
                             "detail": f"no course with id {cid}",
                             "source": {"pointer": f"/data/{i}/id"}})
                continue
            # PARTIAL update: an omitted field is preserved, never cleared.
            row["attributes"].update({k: v for k, v in item.items() if k != "id"})
            data.append({"status": "updated", "id": cid})
        return self._batch(data)

    def create_lessons(self, *, items: list[dict[str, Any]]) -> Envelope:
        data: list[dict[str, Any]] = []
        for i, attrs in enumerate(items):
            if not attrs.get("course_id"):
                data.append({"status": "error", "code": "not_found",
                             "detail": "course_id is required",
                             "source": {"pointer": f"/data/{i}/attributes/course_id"}})
                continue
            new_id = f"l{len(self._lessons) + 1}"
            stored = dict(attrs)
            stored.setdefault("order", (max(
                (x.get("attributes", {}).get("order", 0) for x in self._lessons), default=0) + 10))
            self._lessons.append({"type": "lessons", "id": new_id, "attributes": stored})
            data.append({"status": "created", "id": new_id})
        return self._batch(data)

    def update_lessons(self, *, items: list[dict[str, Any]]) -> Envelope:
        data: list[dict[str, Any]] = []
        for i, item in enumerate(items):
            lid = item.get("id")
            row = next((r for r in self._lessons if r.get("id") == lid), None)
            if row is None:
                data.append({"status": "error", "code": "not_found",
                             "detail": f"no lesson with id {lid}",
                             "source": {"pointer": f"/data/{i}/id"}})
                continue
            wrong = sorted({"web_package_id", "width_px", "height_px"} & set(item))
            if wrong and row["attributes"].get("type") != "WEB_PACKAGE":
                data.append({"status": "error", "code": "validation_error",
                             "detail": f"{wrong[0]} is only for WEB_PACKAGE lessons",
                             "source": {"pointer": f"/data/{i}/attributes/{wrong[0]}"}})
                continue
            # content_items is a TRI-STATE: omitted leaves children alone, present
            # replaces them, present-and-empty deletes them all. The delivery layer
            # gates the destructive case behind an explicit flag; here it is applied
            # exactly as sent, because that is what the API does.
            row["attributes"].update({k: v for k, v in item.items() if k != "id"})
            data.append({"status": "updated", "id": lid})
        return self._batch(data)

    def list_quizzes(self, *, name: str | None = None, updated_since: str | None = None,
                     cursor: str | None = None, page_size: int | None = None) -> Envelope:
        rows = self._quizzes
        if name is not None:
            rows = [x for x in rows
                    if x.get("attributes", {}).get("name", "").lower() == name.lower()]
        if updated_since is not None:
            rows = [x for x in rows
                    if x.get("attributes", {}).get("modified_at", "") >= updated_since]
        return self._page(rows, cursor, page_size, "/v2/quizzes/")

    def get_quiz(self, *, quiz_id: str) -> Envelope:
        for row in self._quizzes:
            if row.get("id") == quiz_id:
                return {"data": row}
        raise exc.NotFoundError(f"no quiz with id {quiz_id}")

    def create_quizzes(self, *, items: list[dict[str, Any]]) -> Envelope:
        data: list[dict[str, Any]] = []
        for i, attrs in enumerate(items):
            if not attrs.get("name"):
                data.append({"status": "error", "code": "validation_error",
                             "detail": "name is required",
                             "source": {"pointer": f"/data/{i}/attributes/name"}})
                continue
            new_id = f"q{len(self._quizzes) + 1}"
            self._quizzes.append({"type": "quizzes", "id": new_id, "attributes": dict(attrs)})
            data.append({"status": "created", "id": new_id})
        return self._batch(data)

    def update_quizzes(self, *, items: list[dict[str, Any]]) -> Envelope:
        data: list[dict[str, Any]] = []
        for i, item in enumerate(items):
            qid = item.get("id")
            row = next((r for r in self._quizzes if r.get("id") == qid), None)
            if row is None:
                data.append({"status": "error", "code": "not_found",
                             "detail": f"no quiz with id {qid}",
                             "source": {"pointer": f"/data/{i}/id"}})
                continue
            row["attributes"].update({k: v for k, v in item.items() if k != "id"})
            data.append({"status": "updated", "id": qid})
        return self._batch(data)

    def delete_quizzes(self, *, quiz_ids: list[str]) -> Envelope:
        """Soft-delete. The quiz's OWN questions go with it; shared banks do not."""
        data: list[dict[str, Any]] = []
        for i, qid in enumerate(quiz_ids):
            row = next((r for r in self._quizzes if r.get("id") == qid), None)
            if row is None:
                data.append({"status": "error", "code": "not_found",
                             "detail": f"no quiz with id {qid}",
                             "source": {"pointer": f"/data/{i}/id"}})
                continue
            self._quizzes.remove(row)
            # A quiz owns only questions where question.quiz == quiz. Bank-owned
            # questions survive - that is the cascade rule from the captured registry.
            self._questions = [q for q in self._questions
                               if q.get("attributes", {}).get("quiz_id") != qid]
            data.append({"status": "deleted", "id": qid})
        return self._batch(data)

    def list_questions(self, *, quiz_id: str | None = None,
                       question_bank_id: str | None = None, cursor: str | None = None,
                       page_size: int | None = None) -> Envelope:
        rows = self._questions
        if quiz_id is not None:
            rows = [x for x in rows if x.get("attributes", {}).get("quiz_id") == quiz_id]
        if question_bank_id is not None:
            rows = [x for x in rows
                    if x.get("attributes", {}).get("question_bank_id") == question_bank_id]
        return self._page(rows, cursor, page_size, "/v2/questions/")

    def get_question(self, *, question_id: str) -> Envelope:
        for row in self._questions:
            if row.get("id") == question_id:
                return {"data": row}
        raise exc.NotFoundError(f"no question with id {question_id}")

    def create_questions(self, *, items: list[dict[str, Any]]) -> Envelope:
        data: list[dict[str, Any]] = []
        for i, attrs in enumerate(items):
            parent = attrs.get("quiz_id") or attrs.get("question_bank_id")
            if not parent:
                data.append({"status": "error", "code": "not_found",
                             "detail": "a question needs a quiz_id or a question_bank_id",
                             "source": {"pointer": f"/data/{i}"}})
                continue
            stored = dict(attrs)
            # The service assigns order and per-answer order; it never accepts them.
            stored["order"] = (max((q.get("attributes", {}).get("order", 0)
                                    for q in self._questions), default=0) + 10)
            answers = [dict(a) for a in stored.get("answers", [])]
            if stored.get("question_type") == "FILL_IN_THE_BLANK":
                # Quirk from the captured registry: `correct` is accepted for a uniform
                # wire shape and then FORCED True for this type regardless.
                for a in answers:
                    a["correct"] = True
            for idx, a in enumerate(answers):
                a["order"] = idx * 10
            stored["answers"] = answers
            new_id = f"qu{len(self._questions) + 1}"
            self._questions.append({"type": "questions", "id": new_id, "attributes": stored})
            data.append({"status": "created", "id": new_id})
        return self._batch(data)

    def update_questions(self, *, items: list[dict[str, Any]]) -> Envelope:
        data: list[dict[str, Any]] = []
        for i, item in enumerate(items):
            qid = item.get("id")
            row = next((r for r in self._questions if r.get("id") == qid), None)
            if row is None:
                data.append({"status": "error", "code": "not_found",
                             "detail": f"no question with id {qid}",
                             "source": {"pointer": f"/data/{i}/id"}})
                continue
            stored_type = row.get("attributes", {}).get("question_type")
            # Cross-state validation: a flag conflicting with the STORED type is a
            # PER-ITEM validation_error, not a document-level 422 - the schema cannot
            # see the stored type, so this can only happen here.
            if "case_sensitive" in item and stored_type != "FILL_IN_THE_BLANK":
                data.append({"status": "error", "code": "validation_error",
                             "detail": f"case_sensitive is only valid on FILL_IN_THE_BLANK "
                                       f"questions; this one is {stored_type}",
                             "source": {"pointer": f"/data/{i}/attributes/case_sensitive"}})
                continue
            row["attributes"].update({k: v for k, v in item.items() if k != "id"})
            data.append({"status": "updated", "id": qid})
        return self._batch(data)

    def delete_questions(self, *, question_ids: list[str]) -> Envelope:
        data: list[dict[str, Any]] = []
        for i, qid in enumerate(question_ids):
            row = next((r for r in self._questions if r.get("id") == qid), None)
            if row is None:
                data.append({"status": "error", "code": "not_found",
                             "detail": f"no question with id {qid}",
                             "source": {"pointer": f"/data/{i}/id"}})
                continue
            self._questions.remove(row)
            data.append({"status": "deleted", "id": qid})
        return self._batch(data)

    # --- question banks ------------------------------------------------------------

    def list_question_banks(self, *, name: str | None = None,
                            updated_since: str | None = None, cursor: str | None = None,
                            page_size: int | None = None) -> Envelope:
        rows = self._banks
        if name is not None:
            rows = [x for x in rows
                    if x.get("attributes", {}).get("name", "").lower() == name.lower()]
        if updated_since is not None:
            rows = [x for x in rows
                    if x.get("attributes", {}).get("modified_at", "") >= updated_since]
        return self._page(rows, cursor, page_size, "/v2/question-banks/")

    def get_question_bank(self, *, bank_id: str) -> Envelope:
        for row in self._banks:
            if row.get("id") == bank_id:
                return {"data": row}
        raise exc.NotFoundError(f"no question bank with id {bank_id}")

    def create_question_banks(self, *, items: list[dict[str, Any]]) -> Envelope:
        data: list[dict[str, Any]] = []
        for i, attrs in enumerate(items):
            if not attrs.get("name"):
                data.append({"status": "error", "code": "validation_error",
                             "detail": "name is required",
                             "source": {"pointer": f"/data/{i}/attributes/name"}})
                continue
            new_id = f"b{len(self._banks) + 1}"
            self._banks.append({"type": "question-banks", "id": new_id,
                                "attributes": dict(attrs)})
            data.append({"status": "created", "id": new_id})
        return self._batch(data)

    def update_question_banks(self, *, items: list[dict[str, Any]]) -> Envelope:
        data: list[dict[str, Any]] = []
        for i, item in enumerate(items):
            bid = item.get("id")
            row = next((r for r in self._banks if r.get("id") == bid), None)
            if row is None:
                data.append({"status": "error", "code": "not_found",
                             "detail": f"no question bank with id {bid}",
                             "source": {"pointer": f"/data/{i}/id"}})
                continue
            row["attributes"].update({k: v for k, v in item.items() if k != "id"})
            data.append({"status": "updated", "id": bid})
        return self._batch(data)

    def delete_question_banks(self, *, bank_ids: list[str]) -> Envelope:
        """Soft-deletes the bank's questions, HARD-removes its assignments, then the
        bank. Quizzes that referenced it stay alive - only their assignment rows go."""
        data: list[dict[str, Any]] = []
        for i, bid in enumerate(bank_ids):
            row = next((r for r in self._banks if r.get("id") == bid), None)
            if row is None:
                data.append({"status": "error", "code": "not_found",
                             "detail": f"no question bank with id {bid}",
                             "source": {"pointer": f"/data/{i}/id"}})
                continue
            self._banks.remove(row)
            self._questions = [q for q in self._questions
                               if q.get("attributes", {}).get("question_bank_id") != bid]
            self._assignments = {k: v for k, v in self._assignments.items() if k[1] != bid}
            data.append({"status": "deleted", "id": bid})
        return self._batch(data)

    # --- quiz <-> bank assignments ---------------------------------------------------

    def _require_quiz(self, quiz_id: str) -> None:
        """Resolved once up front: a bad quiz is a document-level 404, not per-item."""
        if not any(q.get("id") == quiz_id for q in self._quizzes):
            raise exc.NotFoundError(f"no quiz with id {quiz_id}")

    def list_bank_assignments(self, *, quiz_id: str) -> Envelope:
        self._require_quiz(quiz_id)
        rows: list[dict[str, Any]] = [
            {"type": "question-bank-assignments",
             "attributes": {"question_bank_id": bank, **attrs}}
            for (q, bank), attrs in self._assignments.items() if q == quiz_id]
        rows.sort(key=lambda r: int(r["attributes"].get("order", 0)))
        return {"data": rows}

    def bind_banks(self, *, quiz_id: str, items: list[dict[str, Any]]) -> Envelope:
        """update_or_create on the natural key.

        Re-binding is an IDEMPOTENT PARTIAL UPDATE: only supplied fields are written, an
        omitted field keeps its stored value, and an omitted `order` is NOT re-derived.
        A create-or-replace here silently reorders someone's exam.
        """
        self._require_quiz(quiz_id)
        data: list[dict[str, Any]] = []
        seen: set[str] = set()
        for i, attrs in enumerate(items):
            bank = str(attrs.get("question_bank_id"))
            if bank in seen:
                data.append({"status": "error", "code": "duplicate_in_batch",
                             "detail": f"{bank} appears earlier in this batch",
                             "source": {"pointer": f"/data/{i}/attributes/question_bank_id"}})
                continue
            seen.add(bank)
            if not any(b.get("id") == bank for b in self._banks):
                data.append({"status": "error", "code": "not_found",
                             "detail": f"no question bank with id {bank}",
                             "source": {"pointer": f"/data/{i}/attributes/question_bank_id"}})
                continue
            key = (quiz_id, bank)
            supplied = {k: v for k, v in attrs.items() if k != "question_bank_id"}
            if key in self._assignments:
                self._assignments[key].update(supplied)      # PARTIAL: merge, never replace
            else:
                existing = [a.get("order", 0) for (q, _), a in self._assignments.items()
                            if q == quiz_id]
                defaults = {"order": max(existing, default=0) + 10,
                            "randomize_questions": False, "limit_question_count": 0}
                self._assignments[key] = {**defaults, **supplied}
            data.append({"status": "bound", "id": f"qba-{bank}"})
        return self._batch(data)

    def update_bank_assignments(self, *, quiz_id: str,
                                items: list[dict[str, Any]]) -> Envelope:
        self._require_quiz(quiz_id)
        data: list[dict[str, Any]] = []
        seen: set[str] = set()
        for i, attrs in enumerate(items):
            bank = str(attrs.get("question_bank_id"))
            if bank in seen:
                data.append({"status": "error", "code": "duplicate_in_batch",
                             "detail": f"{bank} appears earlier in this batch",
                             "source": {"pointer": f"/data/{i}/attributes/question_bank_id"}})
                continue
            seen.add(bank)
            key = (quiz_id, bank)
            if key not in self._assignments:
                data.append({"status": "error", "code": "not_found",
                             "detail": f"{bank} is not assigned to this quiz",
                             "source": {"pointer": f"/data/{i}/attributes/question_bank_id"}})
                continue
            # An empty attribute set is a NO-OP SUCCESS, not an error.
            self._assignments[key].update(
                {k: v for k, v in attrs.items() if k != "question_bank_id"})
            data.append({"status": "updated", "id": f"qba-{bank}"})
        return self._batch(data)

    def unbind_banks(self, *, quiz_id: str, items: list[dict[str, Any]]) -> Envelope:
        """HARD delete - QuestionBankAssignment is not a soft-deletion model."""
        self._require_quiz(quiz_id)
        data: list[dict[str, Any]] = []
        for i, attrs in enumerate(items):
            bank = str(attrs.get("question_bank_id"))
            key = (quiz_id, bank)
            if key not in self._assignments:
                data.append({"status": "error", "code": "not_found",
                             "detail": f"{bank} is not assigned to this quiz",
                             "source": {"pointer": f"/data/{i}/attributes/question_bank_id"}})
                continue
            del self._assignments[key]
            data.append({"status": "deleted", "id": bank})
        return self._batch(data)

    # --- enrolment and reporting -----------------------------------------------------

    def list_enrollments(self, *, active: bool | None = None,
                         completed_gte: str | None = None, completed_lte: str | None = None,
                         enrolled_gte: str | None = None, enrolled_lte: str | None = None,
                         course_id: str | None = None, domains: str | None = None,
                         progress_status: str | None = None,
                         student_email: str | None = None, student_id: str | None = None,
                         include: str | None = None, cursor: str | None = None,
                         page_size: int | None = None) -> Envelope:
        rows = self._enrollments
        def attr(r: dict[str, Any], k: str) -> Any:
            return r.get("attributes", {}).get(k)
        if active is not None:
            rows = [r for r in rows if attr(r, "active") is active]
        if progress_status is not None:
            wanted = {s.strip() for s in progress_status.split(",")}
            rows = [r for r in rows if attr(r, "progress_status") in wanted]
        if domains is not None:
            wanted = {s.strip() for s in domains.split(",")}
            rows = [r for r in rows if attr(r, "domain_name") in wanted]
        for key, bound, op in (("completed_at", completed_gte, "ge"),
                               ("completed_at", completed_lte, "le"),
                               ("enrolled_at", enrolled_gte, "ge"),
                               ("enrolled_at", enrolled_lte, "le")):
            if bound is None:
                continue
            rows = [r for r in rows if attr(r, key) and
                    ((attr(r, key) >= bound) if op == "ge" else (attr(r, key) <= bound))]
        # The three identity filters, absent until #103. An enrolment row names its course
        # through `published_course_id`, so `course_id` matches EITHER - real Skilljar
        # accepts the course id and resolves it, and a fake that matched only one of the two
        # would fail a caller doing the correct thing.
        if course_id is not None:
            rows = [r for r in rows
                    if course_id in (attr(r, "course_id"), attr(r, "published_course_id"))]
        if student_id is not None:
            rows = [r for r in rows if attr(r, "student_id") == student_id]
        if student_email is not None:
            rows = [r for r in rows
                    if str(attr(r, "email") or "").lower() == student_email.lower()]
        return self._page(rows, cursor, page_size, "/v2/enrollments/")

    def get_enrollment(self, *, enrollment_id: str,
                       include: str | None = None) -> Envelope:
        for row in self._enrollments:
            if row.get("id") == enrollment_id:
                return {"data": row}
        raise exc.NotFoundError(f"no enrollment with id {enrollment_id}")

    def update_enrollments(self, *, items: list[dict[str, Any]]) -> Envelope:
        data: list[dict[str, Any]] = []
        for i, item in enumerate(items):
            eid = item.get("id")
            row = next((r for r in self._enrollments if r.get("id") == eid), None)
            if row is None:
                data.append({"status": "error", "code": "not_found",
                             "detail": f"no enrollment with id {eid}",
                             "source": {"pointer": f"/data/{i}/id"}})
                continue
            row["attributes"].update({k: v for k, v in item.items() if k != "id"})
            data.append({"status": "updated", "id": eid})
        return self._batch(data)

    def complete_enrollments(self, *, send_notifications: bool,
                             items: list[dict[str, Any]]) -> Envelope:
        data: list[dict[str, Any]] = []
        for i, item in enumerate(items):
            eid = item.get("id")
            row = next((r for r in self._enrollments if r.get("id") == eid), None)
            if row is None:
                data.append({"status": "error", "code": "not_found",
                             "detail": f"no enrollment with id {eid}",
                             "source": {"pointer": f"/data/{i}/id"}})
                continue
            row["attributes"].update({k: v for k, v in item.items() if k != "id"})
            data.append({"status": "updated", "id": eid,
                         "notified": bool(send_notifications)})
        return self._batch(data)

    def bulk_enroll(self, *, published_course_id: str, emails: list[str],
                    expires_at: str | None = None) -> Envelope:
        """Hybrid envelope: the course and expiry are shared, emails are per-row."""
        data: list[dict[str, Any]] = []
        seen: set[str] = set()
        for i, raw in enumerate(emails):
            email = str(raw).lower()          # normalised server-side
            if email in seen:
                data.append({"status": "error", "code": "duplicate_in_batch",
                             "detail": f"{email} appears earlier in this batch",
                             "source": {"pointer": f"/data/{i}/attributes/email"}})
                continue
            seen.add(email)
            new_id = f"e{len(self._enrollments) + 1}"
            attrs = {"active": True, "progress_status": "not_started", "email": email,
                     "published_course_id": published_course_id}
            if expires_at:
                attrs["expires_at"] = expires_at
            self._enrollments.append({"type": "enrollments", "id": new_id,
                                      "attributes": attrs})
            data.append({"status": "created", "id": new_id})
        return self._batch(data)

    def list_certificates(self, *, course_id: str | None = None,
                          student_id: str | None = None, domains: str | None = None,
                          issued_gte: str | None = None, issued_lte: str | None = None,
                          status: str = "all", cursor: str | None = None,
                          page_size: int | None = None) -> Envelope:
        rows = self._certificates
        def attr(r: dict[str, Any], k: str) -> Any:
            return r.get("attributes", {}).get(k)
        if status != "all":
            rows = [r for r in rows if attr(r, "status") == status]
        # `status` was the only one of six that did anything (#103), so every test asserting
        # a certificate filter narrowed the set was passing on an unfiltered table.
        if course_id is not None:
            rows = [r for r in rows
                    if course_id in (attr(r, "course_id"), attr(r, "published_course_id"))]
        if student_id is not None:
            rows = [r for r in rows if attr(r, "student_id") == student_id]
        if domains is not None:
            wanted = {d.strip() for d in domains.split(",")}
            rows = [r for r in rows if attr(r, "domain_name") in wanted]
        for bound, op in ((issued_gte, "ge"), (issued_lte, "le")):
            if bound is None:
                continue
            rows = [r for r in rows if attr(r, "issued_at") and
                    ((attr(r, "issued_at") >= bound) if op == "ge"
                     else (attr(r, "issued_at") <= bound))]
        return self._page(rows, cursor, page_size, "/v2/certificates/")

    def get_certificate(self, *, certificate_id: str) -> Envelope:
        for row in self._certificates:
            if row.get("id") == certificate_id:
                return {"data": row}
        raise exc.NotFoundError(f"no certificate with id {certificate_id}")

    def get_course_analytics(self, *, course_id: str,
                             domains: str | None = None) -> Envelope:
        """Counts the enrolments FOR THIS COURSE.

        It counted all of them, for every id including ones that exist nowhere, so it
        answered a question about a course that does not exist with a confident number
        (#103). Unknown course raises rather than returning a zeroed object: a plausible
        shape full of zeroes is the more dangerous of the two wrong answers, because it
        reads as a finding about a real course.
        """
        def attr(r: dict[str, Any], k: str) -> Any:
            return r.get("attributes", {}).get(k)
        if not any(c.get("id") == course_id for c in self._courses):
            raise exc.NotFoundError(f"no course with id {course_id}")
        mine = [r for r in self._enrollments
                if course_id in (attr(r, "course_id"), attr(r, "published_course_id"))]
        rated = [r for r in self._ratings if attr(r, "course_id") == course_id]
        scores = [attr(r, "rating") for r in rated if attr(r, "rating") is not None]
        return {"data": {"type": "course-analytics", "id": course_id,
                         "attributes": {
                             "enrollment_count": len(mine),
                             "average_rating": (sum(scores) / len(scores)) if scores
                             else None}}}

    def list_course_ratings(self, *, course_id: str,
                            student_id: str | None = None) -> Envelope:
        """Both arguments were ignored (#103): every course saw every rating."""
        def attr(r: dict[str, Any], k: str) -> Any:
            return r.get("attributes", {}).get(k)
        rows = [r for r in self._ratings if attr(r, "course_id") == course_id]
        if student_id is not None:
            rows = [r for r in rows if attr(r, "student_id") == student_id]
        return {"data": rows}

    # --- students --------------------------------------------------------------------

    def list_students(self, *, email: str | None = None, first_name: str | None = None,
                      last_name: str | None = None, is_inactive: bool | None = None,
                      cursor: str | None = None, page_size: int | None = None) -> Envelope:
        rows = self._students
        def attr(r: dict[str, Any], k: str) -> Any:
            return r.get("attributes", {}).get(k)
        if email is not None:
            rows = [r for r in rows if str(attr(r, "email") or "").lower() == email.lower()]
        if first_name is not None:
            rows = [r for r in rows if attr(r, "first_name") == first_name]
        if last_name is not None:
            rows = [r for r in rows if attr(r, "last_name") == last_name]
        if is_inactive is not None:
            rows = [r for r in rows if bool(attr(r, "is_inactive")) is is_inactive]
        return self._page(rows, cursor, page_size, "/v2/students/")

    def get_student(self, *, student_id: str) -> Envelope:
        for row in self._students:
            if row.get("id") == student_id:
                return {"data": row}
        raise exc.NotFoundError(f"no student with id {student_id}")

    def create_students(self, *, items: list[dict[str, Any]]) -> Envelope:
        data: list[dict[str, Any]] = []
        seen: set[str] = set()
        for i, attrs in enumerate(items):
            email = str(attrs.get("email", "")).lower()      # normalised on save
            if email in seen:
                data.append({"status": "error", "code": "duplicate_in_batch",
                             "detail": f"{email} appears earlier in this batch",
                             "source": {"pointer": f"/data/{i}/attributes/email"}})
                continue
            seen.add(email)
            new_id = f"s{len(self._students) + 1}"
            self._students.append({"type": "students", "id": new_id,
                                   "attributes": {**attrs, "email": email,
                                                  "is_inactive": False}})
            data.append({"status": "created", "id": new_id})
        return self._batch(data)

    def update_students(self, *, items: list[dict[str, Any]]) -> Envelope:
        data: list[dict[str, Any]] = []
        for i, item in enumerate(items):
            sid, email = item.get("id"), item.get("email")
            if sid:
                row = next((r for r in self._students if r.get("id") == sid), None)
            else:
                row = next((r for r in self._students
                            if str(r.get("attributes", {}).get("email", "")).lower()
                            == str(email).lower()), None)
            if row is None:
                data.append({"status": "error", "code": "not_found",
                             "detail": "no such student in this organization",
                             "source": {"pointer": f"/data/{i}"}})
                continue
            # With an id present, email is a CONFIRMATION, not a value to write.
            if sid and email is not None:
                stored = str(row.get("attributes", {}).get("email", "")).lower()
                if stored != str(email).lower():
                    data.append({"status": "error", "code": "validation_error",
                                 "detail": f"id {sid} is {stored}, not {email}",
                                 "source": {"pointer": f"/data/{i}/attributes/email"}})
                    continue
            row["attributes"].update(
                {k: v for k, v in item.items() if k not in ("id", "email")})
            data.append({"status": "updated", "id": row.get("id")})
        return self._batch(data)

    def anonymize_student(self, *, student_id: str) -> Envelope:
        row = self.get_student(student_id=student_id)["data"]
        row["attributes"] = {"email": f"anonymized-{student_id}@example.invalid",
                             "first_name": "", "last_name": "", "is_inactive": True,
                             "anonymized": True}
        return {"data": row}

    def deactivate_student(self, *, student_id: str) -> Envelope:
        row = self.get_student(student_id=student_id)["data"]
        row["attributes"]["is_inactive"] = True
        return {"data": {"type": "students", "id": student_id}}

    def set_student_password(self, *, student_id: str, password: str) -> Envelope:
        self.get_student(student_id=student_id)     # 404s for an unknown id
        return {"data": {"type": "password-sets", "id": student_id}}

    def send_password_reset(self, *, student_id: str, domain: str) -> Envelope:
        self.get_student(student_id=student_id)
        return {"data": {"type": "password-resets", "id": student_id,
                         "attributes": {"domain": domain}}}

    def list_student_domains(self, *, student_id: str, is_active: bool | None = None,
                             cursor: str | None = None,
                             page_size: int | None = None) -> Envelope:
        self.get_student(student_id=student_id)
        rows = [r for (s, _d), r in self._student_domains.items() if s == student_id
                and (is_active is None or r["attributes"]["active"] is is_active)]
        return self._page(rows, cursor, page_size,
                          f"/v2/students/{student_id}/relationships/domain-memberships/")

    def add_student_domains(self, *, student_id: str, domain_ids: list[str]) -> Envelope:
        self.get_student(student_id=student_id)
        known = {d.get("id") for d in self._domains}
        data: list[dict[str, Any]] = []
        seen: set[str] = set()
        for i, domain_id in enumerate(domain_ids):
            code = ("duplicate_in_batch" if domain_id in seen
                    else "not_found" if domain_id not in known else None)
            seen.add(domain_id)
            if code:
                data.append({"status": "error", "code": code, "detail": f"{domain_id}: {code}",
                             "source": {"pointer": f"/data/{i}/id"}})
                continue
            # Adding again switches an ended membership back on, on the same row.
            row = self._student_domains.setdefault((student_id, domain_id), {
                "type": "domain-memberships", "id": f"dm{len(self._student_domains) + 1}",
                "attributes": {"created_at": "2026-01-01T00:00:00Z",
                               "modified_at": "2026-01-01T00:00:00Z"},
                "relationships": {"domain": {"data": {"type": "domains", "id": domain_id}}}})
            row["attributes"] |= {"active": True, "expires_at": None}
            data.append({"status": "succeeded", "id": row["id"], "result": copy.deepcopy(row)})
        return self._batch(data)

    def remove_student_domain(self, *, student_id: str, domain_id: str) -> Envelope:
        row = self._student_domains.get((student_id, domain_id))
        if row is None:
            raise exc.NotFoundError(f"no membership of {domain_id} for student {student_id}")
        if row["attributes"]["active"]:
            row["attributes"] |= {"active": False, "expires_at": "2026-01-02T00:00:00Z",
                                  "modified_at": "2026-01-02T00:00:00Z"}
        return {"data": {"type": "domains", "id": domain_id}}

    def list_audit_events(self, *, channel: str | None = None, user_id: str | None = None,
                          action: str | None = None, target_type: str | None = None,
                          request_id: str | None = None, created_since: str | None = None,
                          created_until: str | None = None, cursor: str | None = None,
                          page_size: int | None = None) -> Envelope:
        def at(value: str) -> datetime:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))

        def keep(a: dict[str, Any]) -> bool:
            return all((channel is None or a.get("channel") == channel,
                        user_id is None or a["user"]["id"] == user_id,
                        action is None or a["action"] == action,
                        target_type is None or a["target"]["type"] == target_type,
                        request_id is None or a.get("request_id") == request_id,
                        created_since is None or at(a["created_at"]) >= at(created_since),
                        created_until is None or at(a["created_at"]) <= at(created_until)))
        # Newest first, like Skilljar. Its default of the last 90 days is not imitated: the
        # events here have fixed dates and would drop out of the tests one day.
        rows = sorted(self._audit_events, reverse=True,
                      key=lambda r: at(r["attributes"].get("created_at", "2000-01-01T00:00Z")))
        return self._page([r for r in rows if keep(r["attributes"])],
                          cursor, page_size, "/v2/audit-events/")

    # --- groups ----------------------------------------------------------------------

    def list_groups(self, *, name: str | None = None, category_id: str | None = None,
                    cursor: str | None = None, page_size: int | None = None) -> Envelope:
        rows = self._groups
        def attr(r: dict[str, Any], k: str) -> Any:
            return r.get("attributes", {}).get(k)
        if name is not None:
            needle = name.lower()                       # substring, case-INsensitive
            rows = [r for r in rows if needle in str(attr(r, "name") or "").lower()]
        if category_id is not None:
            # An unknown or cross-org category matches nothing. It is NOT an error.
            rows = [r for r in rows if attr(r, "category_id") == category_id]
        return self._page(rows, cursor, page_size, "/v2/groups/")

    def get_group(self, *, group_id: str) -> Envelope:
        for row in self._groups:
            if row.get("id") == group_id:
                return {"data": row}
        raise exc.NotFoundError(f"no group with id {group_id}")

    def create_groups(self, *, items: list[dict[str, Any]]) -> Envelope:
        data: list[dict[str, Any]] = []
        seen: set[str] = set()
        # Group names are unique within the org and CASE-SENSITIVE, so "Staff" and
        # "staff" are two different groups. Do not casefold this key.
        existing = {str(r.get("attributes", {}).get("name")) for r in self._groups}
        for i, attrs in enumerate(items):
            name = str(attrs.get("name", ""))
            if name in seen or name in existing:
                data.append({"status": "error", "code": "duplicate_in_batch",
                             "detail": f"group name {name!r} is already taken",
                             "source": {"pointer": f"/data/{i}/attributes/name"}})
                continue
            seen.add(name)
            new_id = f"g{len(self._groups) + 1}"
            self._groups.append({"type": "groups", "id": new_id,
                                 "attributes": {"rule_email_domains": [], **attrs}})
            data.append({"status": "created", "id": new_id})
        return self._batch(data)

    def update_groups(self, *, items: list[dict[str, Any]]) -> Envelope:
        data: list[dict[str, Any]] = []
        seen: set[str] = set()
        for i, attrs in enumerate(items):
            gid = str(attrs.get("id", ""))
            if gid in seen:
                data.append({"status": "error", "code": "duplicate_in_batch",
                             "detail": f"id {gid} appears earlier in this batch",
                             "source": {"pointer": f"/data/{i}/id"}})
                continue
            seen.add(gid)
            row = next((r for r in self._groups if r.get("id") == gid), None)
            if row is None:
                data.append({"status": "error", "code": "not_found",
                             "detail": f"no group with id {gid}",
                             "source": {"pointer": f"/data/{i}/id"}})
                continue
            # A plain dict merge, which is the whole point: an explicitly-null
            # category_id lands as None and CLEARS the assignment, while an absent key
            # leaves the stored value alone. Filtering falsy values here would silently
            # turn "uncategorise this group" into a no-op.
            row["attributes"].update({k: v for k, v in attrs.items() if k != "id"})
            data.append({"status": "updated", "id": gid})
        return self._batch(data)

    def delete_groups(self, *, group_ids: list[str]) -> Envelope:
        """HARD delete. StudentGroup is not a SoftDeletionModel; relations cascade."""
        data: list[dict[str, Any]] = []
        for i, gid in enumerate(group_ids):
            row = next((r for r in self._groups if r.get("id") == gid), None)
            if row is None:
                data.append({"status": "error", "code": "not_found",
                             "detail": f"no group with id {gid}",
                             "source": {"pointer": f"/data/{i}/id"}})
                continue
            self._groups.remove(row)
            self._memberships.pop(gid, None)      # cascades at the database
            data.append({"status": "deleted", "id": gid})
        return self._batch(data)

    def add_group_memberships(self, *, group_id: str,
                              student_ids: list[str]) -> Envelope:
        # The group lookup runs BEFORE the envelope is inspected, so a missing group is
        # 404 whatever the body says. Deliberate: it stops a caller probing for group
        # existence through the 400-vs-404 boundary.
        self.get_group(group_id=group_id)
        members = self._memberships.setdefault(group_id, [])
        data: list[dict[str, Any]] = []
        seen: set[str] = set()
        for i, sid in enumerate(student_ids):
            if sid in seen:
                data.append({"status": "error", "code": "duplicate_in_batch",
                             "detail": f"{sid} appears earlier in this batch",
                             "source": {"pointer": f"/data/{i}/id"}})
                continue
            seen.add(sid)
            # Idempotent: an existing member succeeds. There is no already_a_member code.
            if sid not in members:
                members.append(sid)
            # The row's id is the MEMBERSHIP's. The learner is in the attributes.
            data.append({"status": "created", "id": f"gm-{sid}", "result": {
                "id": f"gm-{sid}", "attributes": {"student_id": sid}}})
        return self._batch(data)

    def remove_group_memberships(self, *, group_id: str,
                                 student_ids: list[str]) -> Envelope:
        self.get_group(group_id=group_id)
        members = self._memberships.setdefault(group_id, [])
        data: list[dict[str, Any]] = []
        seen: set[str] = set()
        for i, sid in enumerate(student_ids):
            if sid in seen:
                data.append({"status": "error", "code": "duplicate_in_batch",
                             "detail": f"{sid} appears earlier in this batch",
                             "source": {"pointer": f"/data/{i}/id"}})
                continue
            seen.add(sid)
            # Idempotent: a non-member reports "deleted". There is no not_a_member
            # outcome on the wire, so a caller cannot use this to test membership.
            if sid in members:
                members.remove(sid)
            data.append({"status": "deleted", "id": sid})
        return self._batch(data)

    def group_members(self, group_id: str) -> list[str]:
        """Test-only accessor. Membership has no read endpoint in v2."""
        return list(self._memberships.get(group_id, []))

    # --- signup field values -----------------------------------------------------------

    def list_signup_field_values(self, *, student_id: str | None = None,
                                 signup_field_id: str | None = None,
                                 domains: str | None = None, cursor: str | None = None,
                                 page_size: int | None = None) -> Envelope:
        rows = self._signup_values
        def rel(r: dict[str, Any], k: str) -> Any:
            return r.get("relationships", {}).get(k, {}).get("data", {}).get("id")
        if student_id is not None:
            rows = [r for r in rows if rel(r, "student") == student_id]
        if signup_field_id is not None:
            rows = [r for r in rows if rel(r, "signup-field") == signup_field_id]
        if domains is not None:
            wanted = {d.strip() for d in domains.split(",") if d.strip()}
            rows = [r for r in rows
                    if str(r.get("attributes", {}).get("domain", "")) in wanted]
        return self._page(rows, cursor, page_size, "/v2/signup-field-values/")

    def get_signup_field_value(self, *, signup_field_value_id: str) -> Envelope:
        for row in self._signup_values:
            if row.get("id") == signup_field_value_id:
                return {"data": row}
        raise exc.NotFoundError(
            f"no signup field value with id {signup_field_value_id}")

    def create_signup_field_values(self, *, student_id: str,
                                   items: list[dict[str, Any]]) -> Envelope:
        """UPSERT, despite the name. Items are keyed by signup-FIELD id."""
        self.get_student(student_id=student_id)     # 404 for an unknown student
        def rel(r: dict[str, Any], k: str) -> Any:
            return r.get("relationships", {}).get(k, {}).get("data", {}).get("id")
        data: list[dict[str, Any]] = []
        for item in items:
            field_id = str(item.get("id", ""))
            value = item.get("value")
            existing = next((r for r in self._signup_values
                             if rel(r, "student") == student_id
                             and rel(r, "signup-field") == field_id), None)
            if existing is not None:
                existing["attributes"]["value"] = value
                data.append({"status": "updated", "id": existing.get("id", "")})
                continue
            new_id = f"sfv{len(self._signup_values) + 1}"
            self._signup_values.append({
                "type": "signup-field-values", "id": new_id,
                "attributes": {"label": field_id, "value": value},
                "relationships": {
                    "student": {"data": {"type": "students", "id": student_id}},
                    "signup-field": {"data": {"type": "signup-fields",
                                              "id": field_id}}}})
            data.append({"status": "created", "id": new_id})
        return self._batch(data)

    def update_signup_field_values(self, *, items: list[dict[str, Any]]) -> Envelope:
        """Items are keyed by signup-field-VALUE id - not the field id create uses."""
        data: list[dict[str, Any]] = []
        for i, item in enumerate(items):
            vid = str(item.get("id", ""))
            row = next((r for r in self._signup_values if r.get("id") == vid), None)
            if row is None:
                data.append({"status": "error", "code": "not_found",
                             "detail": f"no signup field value with id {vid}",
                             "source": {"pointer": f"/data/{i}/id"}})
                continue
            row["attributes"]["value"] = item.get("value")
            data.append({"status": "updated", "id": vid})
        return self._batch(data)

    # --- published courses, domains, visibility --------------------------------------

    def list_published_courses(self, *, course_id: str | None = None,
                               domain_id: str | None = None, live: bool | None = None,
                               include: str | None = None, cursor: str | None = None,
                               page_size: int | None = None) -> Envelope:
        rows = self._published
        def rel(r: dict[str, Any], k: str) -> Any:
            return r.get("relationships", {}).get(k, {}).get("data", {}).get("id")
        if course_id is not None:
            rows = [r for r in rows if rel(r, "course") == course_id]
        if domain_id is not None:
            rows = [r for r in rows if rel(r, "domain") == domain_id]
        if live is not None:
            rows = [r for r in rows
                    if bool(r.get("attributes", {}).get("live")) is live]
        return self._page(rows, cursor, page_size, "/v2/published-courses/")

    def get_published_course(self, *, published_course_id: str) -> Envelope:
        for row in self._published:
            if row.get("id") == published_course_id:
                return {"data": row}
        raise exc.NotFoundError(f"no published course with id {published_course_id}")

    def publish_courses(self, *, items: list[dict[str, Any]]) -> Envelope:
        def rel(r: dict[str, Any], k: str) -> Any:
            return r.get("relationships", {}).get(k, {}).get("data", {}).get("id")
        data: list[dict[str, Any]] = []
        for i, item in enumerate(items):
            course_id = str(item.get("course_id", ""))
            domain_id = str(item.get("domain_id", ""))
            clash = next((r for r in self._published
                          if rel(r, "course") == course_id
                          and rel(r, "domain") == domain_id), None)
            if clash is not None:
                # A PER-ITEM conflict. The rest of the batch still lands, which is why
                # a caller must read `failed` rather than treating 207 as failure.
                data.append({"status": "error", "code": "already_published",
                             "detail": f"course {course_id} is already published to "
                                       f"domain {domain_id}",
                             "source": {"pointer": f"/data/{i}"}})
                continue
            attrs = {k: v for k, v in item.items()
                     if k not in ("course_id", "domain_id")}
            new_id = f"pc{len(self._published) + 1}"
            self._published.append({
                "type": "published-courses", "id": new_id,
                "attributes": {"live": True, "slug": attrs.get("slug") or f"auto-{new_id}",
                               **attrs},
                "relationships": {
                    "course": {"data": {"type": "courses", "id": course_id}},
                    "domain": {"data": {"type": "domains", "id": domain_id}}}})
            data.append({"status": "created", "id": new_id})
        return self._batch(data)

    def update_published_courses(self, *, items: list[dict[str, Any]]) -> Envelope:
        data: list[dict[str, Any]] = []
        for i, item in enumerate(items):
            pid = str(item.get("id", ""))
            row = next((r for r in self._published if r.get("id") == pid), None)
            if row is None:
                data.append({"status": "error", "code": "not_found",
                             "detail": f"no published course with id {pid}",
                             "source": {"pointer": f"/data/{i}/id"}})
                continue
            # A plain merge, so an explicitly-null access_period_* clears the date.
            row["attributes"].update({k: v for k, v in item.items() if k != "id"})
            data.append({"status": "updated", "id": pid})
        return self._batch(data)

    def delete_published_course(self, *, published_course_id: str) -> Envelope:
        """A SOFT unpublish, matching v1's DELETE. The row survives; live goes false."""
        row = self.get_published_course(
            published_course_id=published_course_id)["data"]
        row["attributes"]["live"] = False
        row["attributes"]["slug"] = None          # the slug is freed
        return {"data": {"type": "published-courses", "id": published_course_id}}

    def unpublish_published_course(self, *, published_course_id: str) -> Envelope:
        row = self.get_published_course(
            published_course_id=published_course_id)["data"]
        row["attributes"]["live"] = False
        row["attributes"]["slug"] = None          # FREED - the URL stops resolving
        return {"data": row}

    def republish_published_course(self, *, published_course_id: str) -> Envelope:
        row = self.get_published_course(
            published_course_id=published_course_id)["data"]
        row["attributes"]["live"] = True
        # REASSIGNED, not restored. The new slug need not equal the old one, which is
        # how a republish silently changes a public URL.
        row["attributes"]["slug"] = f"re-{published_course_id}"
        return {"data": row}

    def list_visibility_overrides(self, *, group_id: str, is_visible: bool | None = None,
                                  published_course_id: str | None = None,
                                  cursor: str | None = None,
                                  page_size: int | None = None) -> Envelope:
        # Document-level 404 for a missing group, which is a different thing from an
        # empty list of overrides. A caller must be able to tell them apart.
        self.get_group(group_id=group_id)
        rows = [r for (g, _pc, _v), r in self._overrides.items() if g == group_id]
        if is_visible is not None:
            rows = [r for r in rows
                    if bool(r.get("attributes", {}).get("is_visible")) is is_visible]
        if published_course_id is not None:
            rows = [r for r in rows
                    if r.get("attributes", {}).get("published_course_id")
                    == published_course_id]
        return self._page(rows, cursor, page_size,
                          f"/v2/groups/{group_id}/relationships/"
                          "published-course-visibility/")

    def add_visibility_overrides(self, *, group_id: str,
                                 items: list[dict[str, Any]]) -> Envelope:
        self.get_group(group_id=group_id)     # BEFORE the envelope guard
        data: list[dict[str, Any]] = []
        seen: set[tuple[str, bool]] = set()
        for i, item in enumerate(items):
            pcid = str(item.get("published_course_id", ""))
            visible = bool(item.get("is_visible", True))
            if (pcid, visible) in seen:
                data.append({"status": "error", "code": "duplicate_in_batch",
                             "detail": f"{pcid} appears earlier in this batch",
                             "source": {"pointer":
                                        f"/data/{i}/attributes/published_course_id"}})
                continue
            seen.add((pcid, visible))
            key = (group_id, pcid, visible)
            # Idempotent on the whole tuple. Note the tuple INCLUDES is_visible, so an
            # allow row and a block row for the same course coexist rather than
            # replacing each other.
            row = self._overrides.setdefault(key, {
                "type": "visibility-overrides", "id": f"vo{len(self._overrides) + 1}",
                "attributes": {"published_course_id": pcid, "is_visible": visible,
                               "created_at": "2026-01-01T00:00:00Z",
                               "modified_at": "2026-01-01T00:00:00Z"}})
            data.append({"status": "created", "id": row["id"]})
        return self._batch(data)

    def remove_visibility_overrides(self, *, group_id: str,
                                    items: list[dict[str, Any]]) -> Envelope:
        self.get_group(group_id=group_id)
        data: list[dict[str, Any]] = []
        seen: set[tuple[str, bool]] = set()
        for i, item in enumerate(items):
            pcid = str(item.get("published_course_id", ""))
            visible = bool(item.get("is_visible", True))
            if (pcid, visible) in seen:
                data.append({"status": "error", "code": "duplicate_in_batch",
                             "detail": f"{pcid} appears earlier in this batch",
                             "source": {"pointer":
                                        f"/data/{i}/attributes/published_course_id"}})
                continue
            seen.add((pcid, visible))
            self._overrides.pop((group_id, pcid, visible), None)
            # The echoed id is the PUBLISHED COURSE id from the request, not the
            # override's own obfuscated id, so a caller can correlate without a lookup
            # table. Upstream does this deliberately; reproduce it.
            data.append({"status": "deleted", "id": pcid})
        return self._batch(data)

    def list_domains(self, *, access: str | None = None, name: str | None = None,
                     include: str | None = None, cursor: str | None = None,
                     page_size: int | None = None) -> Envelope:
        rows = self._domains
        def attr(r: dict[str, Any], k: str) -> Any:
            return r.get("attributes", {}).get(k)
        if access is not None:
            rows = [r for r in rows if attr(r, "access") == access]
        if name is not None:
            rows = [r for r in rows if attr(r, "name") == name]   # EXACT hostname
        return self._page(rows, cursor, page_size, "/v2/domains/")

    def get_domain(self, *, domain_id: str) -> Envelope:
        for row in self._domains:
            if row.get("id") == domain_id:
                return {"data": row}
        raise exc.NotFoundError(f"no domain with id {domain_id}")

    # --- web packages and client registration ----------------------------------------

    def list_web_packages(self) -> Envelope:
        # Not paginated upstream, and LIVE packages only.
        return {"data": [r for r in self._web_packages
                         if r.get("attributes", {}).get("state") != "DELETED"]}

    def get_web_package(self, *, web_package_id: str) -> Envelope:
        for row in self._web_packages:
            if row.get("id") == web_package_id:
                return {"data": row}
        raise exc.NotFoundError(f"no web package with id {web_package_id}")

    def create_web_packages(self, *, items: list[dict[str, Any]]) -> Envelope:
        """Rows come back PROCESSING. Ingestion happens later, in a worker."""
        data: list[dict[str, Any]] = []
        for item in items:
            # NO dedup on content_url: two identical URLs are a legitimate request for
            # two distinct packages, unlike every other create in this API.
            new_id = f"wp{len(self._web_packages) + 1}"
            title = item.get("title", "")
            self._web_packages.append({
                "type": "web-packages", "id": new_id,
                "attributes": {"title": title, "state": "PROCESSING",
                               # display_name is derived and does NOT track title until
                               # the package reaches READY.
                               "display_name": f"PROCESSING {item.get('content_url')}",
                               "type": "SCORM", "base_path": ""}})
            data.append({"status": "created", "id": new_id})
        return self._batch(data)

    def update_web_packages(self, *, items: list[dict[str, Any]]) -> Envelope:
        data: list[dict[str, Any]] = []
        for i, item in enumerate(items):
            wid = str(item.get("id", ""))
            row = next((r for r in self._web_packages if r.get("id") == wid), None)
            if row is None:
                data.append({"status": "error", "code": "not_found",
                             "detail": f"no web package with id {wid}",
                             "source": {"pointer": f"/data/{i}/id"}})
                continue
            row["attributes"]["title"] = item.get("title")
            # display_name only catches up at READY. Until then a title change looks
            # like it did nothing, which is the whole of trap 4.
            if row["attributes"].get("state") == "READY":
                row["attributes"]["display_name"] = item.get("title")
            data.append({"status": "updated", "id": wid})
        return self._batch(data)

    def delete_web_package(self, *, web_package_id: str) -> Envelope:
        row = self.get_web_package(web_package_id=web_package_id)["data"]
        if web_package_id in self.live_package_refs:
            # 409, not a per-row failure: deleting this would leave a live lesson with
            # no content at all.
            raise exc.ConflictError(
                f"web package {web_package_id} is still used by a lesson in a live "
                f"course. Unpublish the course or repoint the lesson first.")
        row["attributes"]["state"] = "DELETED"
        return {"data": {"type": "web-packages", "id": web_package_id}}

    def register_oauth_client(self, *, client_name: str,
                              redirect_uris: list[str] | None = None,
                              grant_types: list[str] | None = None,
                              scope: str | None = None,
                              token_endpoint_auth_method: str = "client_secret_post",
                              resource: str = "") -> Envelope:
        public = token_endpoint_auth_method == "none"  # nosec B105 # RFC 7591 enum value, not a password
        return {"data": {
            "client_id": "fake-client-id",
            # A public/PKCE client gets NO secret. A confidential one gets a ONE-TIME
            # secret that cannot be retrieved again.
            "client_secret": None if public else "fake-one-time-secret",
            "client_name": client_name,
            "redirect_uris": list(redirect_uris or []),
            "grant_types": list(grant_types or ["authorization_code"]),
            "token_endpoint_auth_method": token_endpoint_auth_method,
            "scope": scope or ""}}


    # --- credential administration (Block 10) -----------------------------------------

    _SCOPE_CATALOGUE = (
        ("courses:read", "Read courses", "content"),
        ("courses:write", "Create and change courses", "content"),
        ("students:read", "Read learner records", "people"),
        ("clients:read", "List and inspect API clients", "administration"),
        ("clients:write", "Create, change and rotate API clients", "administration"),
    )
    _SCOPE_PRESETS = {"read_only": ["courses:read", "students:read"],
                      "authoring": ["courses:read", "courses:write"]}

    def list_oauth_clients(self) -> Envelope:
        return {"data": list(self._clients)}

    def get_oauth_client(self, *, client_id: str) -> Envelope:
        for row in self._clients:
            if row.get("id") == client_id:
                return {"data": row}
        raise exc.NotFoundError(f"no OAuth client with id {client_id}")

    def create_oauth_client(self, *, name: str, description: str | None = None,
                            scope_codenames: list[str] | None = None,
                            scope_preset: str | None = None,
                            ip_allowlist: list[str] | None = None) -> Envelope:
        scopes = list(scope_codenames or [])
        if scope_preset:
            scopes = list(self._SCOPE_PRESETS.get(scope_preset, []))
        new_id = f"cl{len(self._clients) + 1}"
        # Annotated: without it mypy infers a union value type and `row["attributes"]`
        # stops being known as a dict, so the ** below is rejected.
        row: dict[str, Any] = {"type": "clients", "id": new_id,
               "attributes": {"name": name, "description": description,
                              "client_id": f"cid-{new_id}", "is_active": True,
                              "scope_codenames": scopes,
                              "ip_allowlist": list(ip_allowlist or [])}}
        self._clients.append(row)
        # The one-time secret is in the CREATE response and nowhere else - it is not
        # stored on the row, because it is not retrievable afterwards.
        out = {"type": "clients", "id": new_id,
               "attributes": {**row["attributes"], "client_secret": f"secret-{new_id}"}}
        return {"data": out}

    def update_oauth_client(self, *, client_id: str,
                            changes: dict[str, Any]) -> Envelope:
        row = self.get_oauth_client(client_id=client_id)["data"]
        if changes.get("scope_preset"):
            # READ IT BEFORE STRIPPING IT. This used to strip `scope_preset` and then look it
            # up in the stripped dict, so the lookup was always `None` and every preset
            # expanded to `[]` - the fake granted NO scopes for a request that named some.
            # Safe-failing, and wrong: a test asserting expansion would have encoded `[]` as
            # the expected answer. (#101)
            preset = str(changes["scope_preset"])
            changes = {k: v for k, v in changes.items() if k != "scope_preset"}
            changes["scope_codenames"] = list(self._SCOPE_PRESETS.get(preset, []))
        row["attributes"].update(changes)
        return {"data": row}

    def deactivate_oauth_client(self, *, client_id: str) -> Envelope:
        """DELETE upstream, but the summary says "Deactivate client". The row survives."""
        row = self.get_oauth_client(client_id=client_id)["data"]
        row["attributes"]["is_active"] = False
        return {"data": {"type": "clients", "id": client_id}}

    def rotate_oauth_client_secret(self, *, client_id: str) -> Envelope:
        row = self.get_oauth_client(client_id=client_id)["data"]
        n = len(self.revoked_tokens) + 1
        return {"data": {"type": "clients", "id": client_id,
                         "attributes": {**row["attributes"],
                                        "client_secret": f"rotated-{client_id}-{n}"}}}

    def list_oauth_scopes(self) -> Envelope:
        return {"data": [{"type": "scopes", "id": c,
                          "attributes": {"codename": c, "description": d, "category": cat}}
                         for c, d, cat in self._SCOPE_CATALOGUE],
                "meta": {"presets": dict(self._SCOPE_PRESETS)}}

    def revoke_refresh_token(self, *, token: str,
                             token_type_hint: str | None = None) -> Envelope:
        """RFC 7009: answer 200 whether or not the token existed.

        Deliberately records the attempt and reports nothing about it. A double that
        said "not found" for an unknown token would let a test assert behaviour the real
        endpoint does not have, which is how a fake teaches a wrong lesson.
        """
        self.revoked_tokens.append(token)
        return {"data": {"type": "revocations", "id": "ok"}}

# v2 documents a 406 for a caller whose Accept rules out its own type.
_ACCEPT = "application/vnd.api+json, application/json"
# A lost answer, an unreadable one, or a server error does not mean the change was not made.
def _maybe_done(what: object) -> exc.ResultUnknownError:
    # The waiting advice ends in "then try again", which is wrong for a change.
    said = str(what).removesuffix(".").removesuffix(", then try again")
    return exc.ResultUnknownError(
        f"{said}. The change may have been made. Look before trying again.")


# A stop for `_get_all`. At 100 rows a page this is 20,000 rows, for lists that hold tens.
_MAX_PAGES = 200


class V2Backend:
    """The v2 API. JSON:API envelopes, cursor pagination, per-operation OAuth scopes.

    The scope pre-check runs BEFORE the request: v2 declares `x-required-scope` on every
    operation and the granted scopes are readable from the token, so an impossible call
    is refused locally with an exact remedy and zero network traffic.
    """

    def __init__(self, credentials: V2Credentials, *,
                 base_url: str = "https://api.skilljar.com",
                 http: httpx.Client | None = None) -> None:
        self._creds = credentials; self._base = base_url.rstrip("/")
        self._http = http or httpx.Client(timeout=30.0)

    def _send(self, method: str, path: str, body: dict[str, Any] | None = None,
              *, template: str | None = None,
              params: dict[str, str] | None = None,
              headers: dict[str, str] | None = None,
              no_content: Envelope | None = None) -> Envelope:
        """POST/PATCH/DELETE with the same guarantees as `_get`.

        Deliberately shares `_check_scope` and `_receive` rather than duplicating them:
        the scope pre-check and the "a 200 that is not an envelope is an error" rule
        must not diverge between reads and writes.
        """
        spec_path = template or path
        _http.check_path(path, spec_path)
        self._check_scope(method, spec_path)
        # Passed only when used: `params=None` and no `params` are the same to httpx, but
        # not to every double that stands in for it.
        extra: dict[str, Any] = {"params": params} if params else {}
        try:
            sent = {"Authorization": f"Bearer {self._creds.token()}",
                    "Accept": _ACCEPT, "Content-Type": "application/json"}
            # Extra headers are per-call by design. X-Confirm-Destructive is Skilljar's
            # own gate on irreversible operations; sending it globally because it is
            # easier to thread would silently disarm it for every future one.
            sent.update(headers or {})
            r = self._http.request(method, f"{self._base}{path}", json=body, headers=sent,
                                   **extra)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as e:
            raise exc.ApiError(f"could not reach Skilljar, so nothing was sent: {e}") from e
        except httpx.HTTPError as e:
            raise _maybe_done(f"the connection to Skilljar failed ({e})") from e
        if no_content is not None and r.status_code in (202, 204) and not r.content:
            return no_content
        try:
            return self._receive(r, spec_path)
        except exc.ApiError as e:
            if r.status_code < 300 or r.status_code >= 500:
                raise _maybe_done(e) from e
            raise

    def _check_scope(self, method: str, spec_path: str) -> None:
        # ZD-2: an unknown path must not look like "declared, needs no scope". Without
        # this, a typo silently disables the scope pre-check - a control failing open
        # and saying nothing.
        if not is_known_operation(method, spec_path):
            raise exc.ApiError(
                f"{method} {spec_path} is not a known v2 operation. This is a bug in "
                f"csa-skilljar: the path is absent from the generated scope table. "
                f"Regenerate with scripts/gen_scopes.py if specs/ was refreshed.")
        needed = scopes_for(method, spec_path)
        if needed:
            granted = self._creds.granted_scopes()
            # None means the token does not declare its scopes, which is not the same
            # as declaring none. require_scope() owns that distinction; short-cutting
            # it here with `set(None or ())` would silently refuse every call.
            if granted is not None and not set(granted) & set(needed):
                self._creds.require_scope(needed[0])

    def _receive(self, r: httpx.Response, spec_path: str) -> Envelope:
        if r.status_code == 404:
            raise exc.NotFoundError(f"not found: {spec_path}")
        if r.status_code in (401, 403):
            raise exc.CredentialsRejected(
                "Skilljar rejected the v2 access token. The client may have been deleted "
                "or its credentials rotated. Re-issue the client and restart the server.")
        if r.status_code >= 400:
            raise exc.ApiError(
                _http.wait_message(r)
                or f"Skilljar returned HTTP {r.status_code} for {spec_path}",
                status=r.status_code)
        # ZD-2: "responses that technically succeed but look wrong - error on all of it."
        try:
            body = r.json()
        except ValueError as e:
            raise exc.ApiError(
                f"Skilljar returned HTTP {r.status_code} for {spec_path} with a body "
                f"that is not JSON", status=r.status_code) from e
        if not isinstance(body, dict):
            raise exc.ApiError(
                f"Skilljar returned HTTP {r.status_code} for {spec_path} with JSON that "
                f"is not an object (got {type(body).__name__})", status=r.status_code)
        result: Envelope = body
        return result

    def _get(self, path: str, params: dict[str, Any] | None = None,
             *, template: str | None = None) -> Envelope:
        """GET `path`, looking up the required scope under `template`.

        Scope lookup is by literal spec path, so an interpolated `/v2/courses/abc123`
        never matches `/v2/courses/{id}`. Callers with an id in the path pass the
        template separately rather than having the scope pre-check silently skipped.
        """
        spec_path = template or path
        _http.check_path(path, spec_path)
        self._check_scope("GET", spec_path)
        try:
            r = _http.send_read(lambda: self._http.get(
                f"{self._base}{path}",
                params={k: v for k, v in (params or {}).items() if v is not None},
                headers={"Authorization": f"Bearer {self._creds.token()}",
                         "Accept": _ACCEPT}))
        except httpx.HTTPError as e:
            raise exc.ApiError(f"could not reach Skilljar: {e}") from e
        page = _with_cursor(self._receive(r, spec_path), spec_path)
        # A next page that is this page would have a caller loop forever.
        if page.get("has_more") and page["next_cursor"] == (params or {}).get("page[cursor]"):
            raise exc.ApiError(
                f"Skilljar returned the same page cursor twice for {spec_path}")
        return page

    def _get_all(self, path: str, params: dict[str, Any] | None = None,
                 *, template: str | None = None) -> Envelope:
        """Every page of a list whose tool offers no cursor.

        These endpoints were unpaginated when their tools were written and now page at 25.
        The result carries no `has_more`: it is the whole list, not one page of it.
        """
        spec_path = template or path
        params = {**(params or {}), "page[size]": "100"}      # the most Skilljar serves
        first = page = self._get(path, params, template=template)
        rows = list(page["data"])
        seen: set[str] = set()
        while page.get("has_more"):
            cursor = page["next_cursor"]
            if len(seen) + 1 == _MAX_PAGES:
                raise exc.ApiError(
                    f"{spec_path} has more than {_MAX_PAGES} pages, which is far more than "
                    f"this list should ever hold. Stopped rather than return part of it.")
            if cursor in seen:
                raise exc.ApiError(
                    f"Skilljar returned the same page cursor twice for {spec_path}")
            seen.add(cursor)
            page = self._get(path, {**params, "page[cursor]": cursor},
                             template=template)
            rows.extend(page["data"])
        whole = {k: v for k, v in first.items()
                 if k not in ("has_more", "next_cursor", "links")}
        return {**whole, "data": rows}

    def _delete_one(self, path: str, *, template: str, kind: str,
                    resource_id: str) -> Envelope:
        """DELETE one resource. Success is 204 with no body, so name what was deleted."""
        return self._send("DELETE", path, {}, template=template,
                          no_content={"data": {"type": kind, "id": resource_id}})

    def list_courses(self, *, title: str | None = None, cursor: str | None = None,
                     page_size: int | None = None) -> Envelope:
        return self._get("/v2/courses/", {
            "filter[title]": title,
            "page[cursor]": cursor,
            "page[size]": page_size if page_size is None else str(page_size)})

    def get_course(self, *, course_id: str) -> Envelope:
        return self._get(f"/v2/courses/{course_id}", template="/v2/courses/{id}")

    def list_lessons(self, *, course_id: str | None = None, title: str | None = None,
                     lesson_type: str | None = None, updated_since: str | None = None,
                     cursor: str | None = None, page_size: int | None = None) -> Envelope:
        return self._get("/v2/lessons/", {
            "filter[course_id]": course_id, "filter[title]": title,
            "filter[type]": lesson_type, "filter[updated_since]": updated_since,
            "page[cursor]": cursor,
            "page[size]": page_size if page_size is None else str(page_size)})

    def get_lesson(self, *, lesson_id: str) -> Envelope:
        return self._get(f"/v2/lessons/{lesson_id}", template="/v2/lessons/{id}")

    def create_courses(self, *, items: list[dict[str, Any]]) -> Envelope:
        return self._send("POST", "/v2/courses/", {
            "data": [{"type": "courses", "attributes": a} for a in items]})

    def update_courses(self, *, items: list[dict[str, Any]]) -> Envelope:
        return self._send("PATCH", "/v2/courses/", {
            "data": [{"type": "courses", "id": a["id"],
                      "attributes": {k: v for k, v in a.items() if k != "id"}}
                     for a in items]})

    def create_lessons(self, *, items: list[dict[str, Any]]) -> Envelope:
        return self._send("POST", "/v2/lessons/", {
            "data": [{"type": "lessons", "attributes": a} for a in items]})

    def update_lessons(self, *, items: list[dict[str, Any]]) -> Envelope:
        return self._send("PATCH", "/v2/lessons/", {
            "data": [{"type": "lessons", "id": a["id"],
                      "attributes": {k: v for k, v in a.items() if k != "id"}}
                     for a in items]})

    def list_quizzes(self, *, name: str | None = None, updated_since: str | None = None,
                     cursor: str | None = None, page_size: int | None = None) -> Envelope:
        return self._get("/v2/quizzes/", {
            "filter[name]": name, "filter[updated_since]": updated_since,
            "page[cursor]": cursor,
            "page[size]": page_size if page_size is None else str(page_size)})

    def get_quiz(self, *, quiz_id: str) -> Envelope:
        return self._get(f"/v2/quizzes/{quiz_id}", template="/v2/quizzes/{id}")

    def create_quizzes(self, *, items: list[dict[str, Any]]) -> Envelope:
        return self._send("POST", "/v2/quizzes/", {
            "data": [{"type": "quizzes", "attributes": a} for a in items]})

    def update_quizzes(self, *, items: list[dict[str, Any]]) -> Envelope:
        return self._send("PATCH", "/v2/quizzes/", {
            "data": [{"type": "quizzes", "id": a["id"],
                      "attributes": {k: v for k, v in a.items() if k != "id"}}
                     for a in items]})

    def delete_quizzes(self, *, quiz_ids: list[str]) -> Envelope:
        return self._send("DELETE", "/v2/quizzes/", {
            "data": [{"type": "quizzes", "id": qid} for qid in quiz_ids]})

    def list_questions(self, *, quiz_id: str | None = None,
                       question_bank_id: str | None = None, cursor: str | None = None,
                       page_size: int | None = None) -> Envelope:
        return self._get("/v2/questions/", {
            "filter[quiz_id]": quiz_id, "filter[question_bank_id]": question_bank_id,
            "page[cursor]": cursor,
            "page[size]": page_size if page_size is None else str(page_size)})

    def get_question(self, *, question_id: str) -> Envelope:
        return self._get(f"/v2/questions/{question_id}", template="/v2/questions/{id}")

    def create_questions(self, *, items: list[dict[str, Any]]) -> Envelope:
        return self._send("POST", "/v2/questions/", {
            "data": [{"type": "questions", "attributes": a} for a in items]})

    def update_questions(self, *, items: list[dict[str, Any]]) -> Envelope:
        return self._send("PATCH", "/v2/questions/", {
            "data": [{"type": "questions", "id": a["id"],
                      "attributes": {k: v for k, v in a.items() if k != "id"}}
                     for a in items]})

    def delete_questions(self, *, question_ids: list[str]) -> Envelope:
        return self._send("DELETE", "/v2/questions/", {
            "data": [{"type": "questions", "id": qid} for qid in question_ids]})

    def list_question_banks(self, *, name: str | None = None,
                            updated_since: str | None = None, cursor: str | None = None,
                            page_size: int | None = None) -> Envelope:
        return self._get("/v2/question-banks/", {
            "filter[name]": name, "filter[updated_since]": updated_since,
            "page[cursor]": cursor,
            "page[size]": page_size if page_size is None else str(page_size)})

    def get_question_bank(self, *, bank_id: str) -> Envelope:
        return self._get(f"/v2/question-banks/{bank_id}",
                         template="/v2/question-banks/{id}")

    def create_question_banks(self, *, items: list[dict[str, Any]]) -> Envelope:
        return self._send("POST", "/v2/question-banks/", {
            "data": [{"type": "question-banks", "attributes": a} for a in items]})

    def update_question_banks(self, *, items: list[dict[str, Any]]) -> Envelope:
        return self._send("PATCH", "/v2/question-banks/", {
            "data": [{"type": "question-banks", "id": a["id"],
                      "attributes": {k: v for k, v in a.items() if k != "id"}}
                     for a in items]})

    def delete_question_banks(self, *, bank_ids: list[str]) -> Envelope:
        return self._send("DELETE", "/v2/question-banks/", {
            "data": [{"type": "question-banks", "id": b} for b in bank_ids]})

    def list_bank_assignments(self, *, quiz_id: str) -> Envelope:
        return self._get_all(f"/v2/quizzes/{quiz_id}/question-banks/",
                             template="/v2/quizzes/{quiz_id}/question-banks/")

    def bind_banks(self, *, quiz_id: str, items: list[dict[str, Any]]) -> Envelope:
        return self._send("POST", f"/v2/quizzes/{quiz_id}/question-banks/",
                          {"data": [{"type": "question-bank-assignments", "attributes": a}
                                    for a in items]},
                          template="/v2/quizzes/{quiz_id}/question-banks/")

    def update_bank_assignments(self, *, quiz_id: str,
                                items: list[dict[str, Any]]) -> Envelope:
        return self._send("PATCH", f"/v2/quizzes/{quiz_id}/question-banks/",
                          {"data": [{"type": "question-bank-assignments", "attributes": a}
                                    for a in items]},
                          template="/v2/quizzes/{quiz_id}/question-banks/")

    def unbind_banks(self, *, quiz_id: str, items: list[dict[str, Any]]) -> Envelope:
        return self._send("DELETE", f"/v2/quizzes/{quiz_id}/question-banks/",
                          {"data": [{"type": "question-bank-assignments", "attributes": a}
                                    for a in items]},
                          template="/v2/quizzes/{quiz_id}/question-banks/")

    def list_enrollments(self, *, active: bool | None = None,
                         completed_gte: str | None = None, completed_lte: str | None = None,
                         enrolled_gte: str | None = None, enrolled_lte: str | None = None,
                         course_id: str | None = None, domains: str | None = None,
                         progress_status: str | None = None,
                         student_email: str | None = None, student_id: str | None = None,
                         include: str | None = None, cursor: str | None = None,
                         page_size: int | None = None) -> Envelope:
        return self._get("/v2/enrollments/", {
            "filter[active]": None if active is None else str(active).lower(),
            "filter[completed_gte]": completed_gte, "filter[completed_lte]": completed_lte,
            "filter[enrolled_gte]": enrolled_gte, "filter[enrolled_lte]": enrolled_lte,
            "filter[course.id]": course_id, "filter[domains]": domains,
            "filter[progress_status]": progress_status,
            "filter[student.email]": student_email, "filter[student.id]": student_id,
            "include": include, "page[cursor]": cursor,
            "page[size]": page_size if page_size is None else str(page_size)})

    def get_enrollment(self, *, enrollment_id: str,
                       include: str | None = None) -> Envelope:
        return self._get(f"/v2/enrollments/{enrollment_id}", {"include": include},
                         template="/v2/enrollments/{id}")

    def update_enrollments(self, *, items: list[dict[str, Any]]) -> Envelope:
        return self._send("PATCH", "/v2/enrollments/", {
            "data": [{"type": "enrollments", "id": a["id"],
                      "attributes": {k: v for k, v in a.items() if k != "id"}}
                     for a in items]})

    def complete_enrollments(self, *, send_notifications: bool,
                             items: list[dict[str, Any]]) -> Envelope:
        return self._send("PATCH", "/v2/enrollments/completion", {
            "send_notifications": send_notifications,
            "data": [{"type": "enrollments", "id": a["id"],
                      "attributes": {k: v for k, v in a.items() if k != "id"}}
                     for a in items]})

    def bulk_enroll(self, *, published_course_id: str, emails: list[str],
                    expires_at: str | None = None) -> Envelope:
        body: dict[str, Any] = {
            "published_course_id": published_course_id,
            "data": [{"type": "enrollments", "attributes": {"email": e}} for e in emails]}
        if expires_at is not None:
            body["expires_at"] = expires_at
        return self._send("POST", "/v2/enrollments/", body)

    def list_certificates(self, *, course_id: str | None = None,
                          student_id: str | None = None, domains: str | None = None,
                          issued_gte: str | None = None, issued_lte: str | None = None,
                          status: str = "all", cursor: str | None = None,
                          page_size: int | None = None) -> Envelope:
        return self._get("/v2/certificates/", {
            "filter[course.id]": course_id, "filter[student.id]": student_id,
            "filter[domains]": domains, "filter[issued_gte]": issued_gte,
            "filter[issued_lte]": issued_lte, "filter[status]": status,
            "page[cursor]": cursor,
            "page[size]": page_size if page_size is None else str(page_size)})

    def get_certificate(self, *, certificate_id: str) -> Envelope:
        return self._get(f"/v2/certificates/{certificate_id}",
                         template="/v2/certificates/{id}")

    def get_course_analytics(self, *, course_id: str,
                             domains: str | None = None) -> Envelope:
        return self._get(f"/v2/analytics/courses/{course_id}",
                         {"filter[domains]": domains},
                         template="/v2/analytics/courses/{course_id}")

    def list_course_ratings(self, *, course_id: str,
                            student_id: str | None = None) -> Envelope:
        return self._get_all(f"/v2/analytics/courses/{course_id}/ratings/",
                             {"filter[student.id]": student_id},
                             template="/v2/analytics/courses/{course_id}/ratings/")

    def list_students(self, *, email: str | None = None, first_name: str | None = None,
                      last_name: str | None = None, is_inactive: bool | None = None,
                      cursor: str | None = None, page_size: int | None = None) -> Envelope:
        return self._get("/v2/students/", {
            "filter[email]": email, "filter[first_name]": first_name,
            "filter[last_name]": last_name,
            "filter[is_inactive]": None if is_inactive is None else str(is_inactive).lower(),
            "page[cursor]": cursor,
            "page[size]": page_size if page_size is None else str(page_size)})

    def get_student(self, *, student_id: str) -> Envelope:
        return self._get(f"/v2/students/{student_id}", template="/v2/students/{id}")

    def create_students(self, *, items: list[dict[str, Any]]) -> Envelope:
        return self._send("POST", "/v2/students/", {
            "data": [{"type": "students", "attributes": a} for a in items]})

    def update_students(self, *, items: list[dict[str, Any]]) -> Envelope:
        rows = []
        for a in items:
            entry: dict[str, Any] = {"type": "students",
                                     "attributes": {k: v for k, v in a.items() if k != "id"}}
            if a.get("id"):
                entry["id"] = a["id"]
            rows.append(entry)
        return self._send("PATCH", "/v2/students/", {"data": rows})

    def anonymize_student(self, *, student_id: str) -> Envelope:
        """The ONLY call that sends X-Confirm-Destructive. See `_send`."""
        return self._send("POST", f"/v2/students/{student_id}/anonymize/", {},
                          template="/v2/students/{id}/anonymize/",
                          no_content={"data": {"type": "students", "id": student_id}},
                          headers={"X-Confirm-Destructive": "true"})

    def deactivate_student(self, *, student_id: str) -> Envelope:
        return self._delete_one(f"/v2/students/{student_id}", template="/v2/students/{id}",
                                kind="students", resource_id=student_id)

    def set_student_password(self, *, student_id: str, password: str) -> Envelope:
        return self._send("POST", f"/v2/students/{student_id}/set-password/",
                          {"data": {"type": "password-sets",
                                    "attributes": {"password": password}}},
                          template="/v2/students/{id}/set-password/",
                          no_content={"data": {"type": "students", "id": student_id}})

    def send_password_reset(self, *, student_id: str, domain: str) -> Envelope:
        return self._send("POST",
                          f"/v2/students/{student_id}/send-password-reset/",
                          {}, template="/v2/students/{id}/send-password-reset/",
                          params={"domain": domain},
                          no_content={"data": {"type": "students", "id": student_id}})

    _STUDENT_DOMAINS = "/v2/students/{id}/relationships/domain-memberships/"

    def list_student_domains(self, *, student_id: str, is_active: bool | None = None,
                             cursor: str | None = None,
                             page_size: int | None = None) -> Envelope:
        return self._get(
            f"/v2/students/{student_id}/relationships/domain-memberships/",
            {"filter[active]": None if is_active is None else str(is_active).lower(),
             "page[cursor]": cursor,
             "page[size]": page_size if page_size is None else str(page_size)},
            template=self._STUDENT_DOMAINS)

    def add_student_domains(self, *, student_id: str, domain_ids: list[str]) -> Envelope:
        return self._send(
            "POST", f"/v2/students/{student_id}/relationships/domain-memberships/",
            {"data": [{"type": "domains", "id": d} for d in domain_ids]},
            template=self._STUDENT_DOMAINS)

    def remove_student_domain(self, *, student_id: str, domain_id: str) -> Envelope:
        return self._delete_one(
            f"/v2/students/{student_id}/relationships/domain-memberships/{domain_id}",
            template=self._STUDENT_DOMAINS + "{domain_id}", kind="domains",
            resource_id=domain_id)

    def list_audit_events(self, *, channel: str | None = None, user_id: str | None = None,
                          action: str | None = None, target_type: str | None = None,
                          request_id: str | None = None, created_since: str | None = None,
                          created_until: str | None = None, cursor: str | None = None,
                          page_size: int | None = None) -> Envelope:
        return self._get("/v2/audit-events/", {
            "filter[channel]": channel, "filter[user.id]": user_id,
            "filter[action]": action, "filter[target_type]": target_type,
            "filter[request_id]": request_id, "filter[created_gte]": created_since,
            "filter[created_lte]": created_until, "page[cursor]": cursor,
            "page[size]": page_size if page_size is None else str(page_size)})

    # --- groups ----------------------------------------------------------------------

    def list_groups(self, *, name: str | None = None, category_id: str | None = None,
                    cursor: str | None = None, page_size: int | None = None) -> Envelope:
        return self._get("/v2/groups/", {
            "filter[name]": name, "filter[category_id]": category_id,
            "page[cursor]": cursor,
            "page[size]": page_size if page_size is None else str(page_size)})

    def get_group(self, *, group_id: str) -> Envelope:
        return self._get(f"/v2/groups/{group_id}", template="/v2/groups/{id}")

    def create_groups(self, *, items: list[dict[str, Any]]) -> Envelope:
        return self._send("POST", "/v2/groups/", {
            "data": [{"type": "groups", "attributes": a} for a in items]})

    def update_groups(self, *, items: list[dict[str, Any]]) -> Envelope:
        # `attributes` is built by exclusion, not by an allowlist, so an explicitly-null
        # category_id survives to the wire. An allowlist that skipped None would turn a
        # deliberate "clear the category" into a silent no-op.
        return self._send("PATCH", "/v2/groups/", {
            "data": [{"type": "groups", "id": a.get("id"),
                      "attributes": {k: v for k, v in a.items() if k != "id"}}
                     for a in items]})

    def delete_groups(self, *, group_ids: list[str]) -> Envelope:
        return self._send("DELETE", "/v2/groups/", {
            "data": [{"type": "groups", "id": gid} for gid in group_ids]})

    def add_group_memberships(self, *, group_id: str,
                              student_ids: list[str]) -> Envelope:
        return self._send("POST", f"/v2/groups/{group_id}/relationships/students/", {
            "data": [{"type": "students", "id": sid} for sid in student_ids]},
            template="/v2/groups/{id}/relationships/students/")

    def remove_group_memberships(self, *, group_id: str,
                                 student_ids: list[str]) -> Envelope:
        return self._send("DELETE", f"/v2/groups/{group_id}/relationships/students/", {
            "data": [{"type": "students", "id": sid} for sid in student_ids]},
            template="/v2/groups/{id}/relationships/students/")

    # --- signup field values -----------------------------------------------------------

    def list_signup_field_values(self, *, student_id: str | None = None,
                                 signup_field_id: str | None = None,
                                 domains: str | None = None, cursor: str | None = None,
                                 page_size: int | None = None) -> Envelope:
        return self._get("/v2/signup-field-values/", {
            "filter[student.id]": student_id,
            "filter[signup-field.id]": signup_field_id,
            "filter[domains]": domains, "page[cursor]": cursor,
            "page[size]": page_size if page_size is None else str(page_size)})

    def get_signup_field_value(self, *, signup_field_value_id: str) -> Envelope:
        # The path parameter really is named signup_field_value_id upstream; every other
        # by-id path in v2 uses {id}. The template must match the spec or the scope
        # pre-check cannot find the operation.
        return self._get(f"/v2/signup-field-values/{signup_field_value_id}",
                         template="/v2/signup-field-values/{signup_field_value_id}")

    def create_signup_field_values(self, *, student_id: str,
                                   items: list[dict[str, Any]]) -> Envelope:
        # HYBRID envelope: student_id sits at the TOP level, not inside each item, and
        # each item is keyed by the signup-FIELD id. Putting student_id in the items is
        # the natural-looking mistake and the server would ignore it.
        return self._send("POST", "/v2/signup-field-values/", {
            "student_id": student_id,
            "data": [{"type": "signup-field-values", "id": i.get("id"),
                      "attributes": {"value": i.get("value")}} for i in items]})

    def update_signup_field_values(self, *, items: list[dict[str, Any]]) -> Envelope:
        # Keyed by the signup-field-VALUE id. Not the field id that create uses.
        return self._send("PATCH", "/v2/signup-field-values/", {
            "data": [{"type": "signup-field-values", "id": i.get("id"),
                      "attributes": {"value": i.get("value")}} for i in items]})

    # --- published courses, domains, visibility --------------------------------------

    def list_published_courses(self, *, course_id: str | None = None,
                               domain_id: str | None = None, live: bool | None = None,
                               include: str | None = None, cursor: str | None = None,
                               page_size: int | None = None) -> Envelope:
        return self._get("/v2/published-courses/", {
            "filter[course]": course_id, "filter[domain]": domain_id,
            "filter[live]": None if live is None else str(live).lower(),
            "include": include, "page[cursor]": cursor,
            "page[size]": page_size if page_size is None else str(page_size)})

    def get_published_course(self, *, published_course_id: str) -> Envelope:
        return self._get(f"/v2/published-courses/{published_course_id}",
                         template="/v2/published-courses/{id}")

    def publish_courses(self, *, items: list[dict[str, Any]]) -> Envelope:
        rows = []
        for item in items:
            attrs = {k: v for k, v in item.items()
                     if k not in ("course_id", "domain_id")}
            rows.append({
                "type": "published-courses", "attributes": attrs,
                "relationships": {
                    "course": {"data": {"type": "courses",
                                        "id": item.get("course_id")}},
                    "domain": {"data": {"type": "domains",
                                        "id": item.get("domain_id")}}}})
        return self._send("POST", "/v2/published-courses/", {"data": rows})

    def update_published_courses(self, *, items: list[dict[str, Any]]) -> Envelope:
        # course, domain and slug are create-only upstream. They are rejected at the
        # tool boundary (ADR-008) rather than filtered here, so a caller who sends one
        # is told instead of watching it vanish.
        return self._send("PATCH", "/v2/published-courses/", {
            "data": [{"type": "published-courses", "id": a.get("id"),
                      "attributes": {k: v for k, v in a.items() if k != "id"}}
                     for a in items]})

    def delete_published_course(self, *, published_course_id: str) -> Envelope:
        return self._delete_one(f"/v2/published-courses/{published_course_id}", template="/v2/published-courses/{id}",
                                kind="published-courses", resource_id=published_course_id)

    def unpublish_published_course(self, *, published_course_id: str) -> Envelope:
        return self._send("POST",
                          f"/v2/published-courses/{published_course_id}/unpublish/", {},
                          template="/v2/published-courses/{id}/unpublish/")

    def republish_published_course(self, *, published_course_id: str) -> Envelope:
        return self._send("POST",
                          f"/v2/published-courses/{published_course_id}/publish/", {},
                          template="/v2/published-courses/{id}/publish/")

    def list_visibility_overrides(self, *, group_id: str, is_visible: bool | None = None,
                                  published_course_id: str | None = None,
                                  cursor: str | None = None,
                                  page_size: int | None = None) -> Envelope:
        return self._get(
            f"/v2/groups/{group_id}/relationships/published-course-visibility/",
            {"filter[is_visible]": None if is_visible is None else str(is_visible).lower(),
             "filter[published_course_id]": published_course_id,
             "page[cursor]": cursor,
             "page[size]": page_size if page_size is None else str(page_size)},
            template="/v2/groups/{id}/relationships/published-course-visibility/")

    def add_visibility_overrides(self, *, group_id: str,
                                 items: list[dict[str, Any]]) -> Envelope:
        return self._send(
            "POST", f"/v2/groups/{group_id}/relationships/published-course-visibility/",
            {"data": [{"type": "visibility-overrides", "attributes": i} for i in items]},
            template="/v2/groups/{id}/relationships/published-course-visibility/")

    def remove_visibility_overrides(self, *, group_id: str,
                                    items: list[dict[str, Any]]) -> Envelope:
        return self._send(
            "DELETE", f"/v2/groups/{group_id}/relationships/published-course-visibility/",
            {"data": [{"type": "visibility-overrides", "attributes": i} for i in items]},
            template="/v2/groups/{id}/relationships/published-course-visibility/")

    def list_domains(self, *, access: str | None = None, name: str | None = None,
                     include: str | None = None, cursor: str | None = None,
                     page_size: int | None = None) -> Envelope:
        return self._get("/v2/domains/", {
            "filter[access]": access, "filter[name]": name, "include": include,
            "page[cursor]": cursor,
            "page[size]": page_size if page_size is None else str(page_size)})

    def get_domain(self, *, domain_id: str) -> Envelope:
        return self._get(f"/v2/domains/{domain_id}", template="/v2/domains/{id}")

    # --- web packages and client registration ----------------------------------------

    def list_web_packages(self) -> Envelope:
        # The tool offers no cursor, so collect every page.
        return self._get_all("/v2/web-packages/")

    def get_web_package(self, *, web_package_id: str) -> Envelope:
        return self._get(f"/v2/web-packages/{web_package_id}",
                         template="/v2/web-packages/{id}")

    def create_web_packages(self, *, items: list[dict[str, Any]]) -> Envelope:
        return self._send("POST", "/v2/web-packages/", {
            "data": [{"type": "web-packages", "attributes": a} for a in items]})

    def update_web_packages(self, *, items: list[dict[str, Any]]) -> Envelope:
        return self._send("PATCH", "/v2/web-packages/", {
            "data": [{"type": "web-packages", "id": a.get("id"),
                      "attributes": {"title": a.get("title")}} for a in items]})

    def delete_web_package(self, *, web_package_id: str) -> Envelope:
        return self._delete_one(f"/v2/web-packages/{web_package_id}", template="/v2/web-packages/{id}",
                                kind="web-packages", resource_id=web_package_id)

    def register_oauth_client(self, *, client_name: str,
                              redirect_uris: list[str] | None = None,
                              grant_types: list[str] | None = None,
                              scope: str | None = None,
                              token_endpoint_auth_method: str = "client_secret_post",
                              resource: str = "") -> Envelope:
        """One of two unauthenticated calls. See `_unauthenticated`."""
        body: dict[str, Any] = {"client_name": client_name,
                                "redirect_uris": list(redirect_uris or []),
                                "token_endpoint_auth_method":
                                    token_endpoint_auth_method,
                                "resource": resource}
        if grant_types is not None:
            body["grant_types"] = grant_types
        if scope is not None:
            body["scope"] = scope
        return self._unauthenticated("/v2/oauth/register", body)

    def _unauthenticated(self, spec_path: str, body: dict[str, Any]) -> Envelope:
        """POST to an endpoint that must NOT receive our credentials.

        Two operations qualify, both by upstream design:

          POST /v2/oauth/register   RFC 7591 Dynamic Client Registration
          POST /v2/auth/revoke      RFC 7009 token revocation

        Verified against live Skilljar: revoke answers 200 with no Authorization header
        at all.

        Deliberately NOT routed through `_send`, for two independent reasons:

        1. `_send` attaches `Authorization: Bearer <our token>`. Sending the
           organization's access token to an endpoint that does not want it leaks a live
           credential into a request that has no need of it - and would make the call
           fail outright when no credential is configured, which is exactly the
           situation someone registering or revoking is in.
        2. These endpoints use RFC 7591/7009 error shapes - `{error, error_description}`,
           not api_v2's JSON:API envelope. `_receive` would report the status code and
           throw the description away.
        """
        self._check_scope("POST", spec_path)      # known-operation check still applies
        try:
            r = self._http.post(f"{self._base}{spec_path}", json=body,
                                headers={"Accept": "application/json",
                                         "Content-Type": "application/json"})
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as e:
            raise exc.ApiError(f"could not reach Skilljar, so nothing was sent: {e}") from e
        except httpx.HTTPError as e:
            raise _maybe_done(f"the connection to Skilljar failed ({e})") from e
        wait = _http.wait_message(r)
        if r.status_code >= 500:
            raise _maybe_done(wait or f"{spec_path} returned HTTP {r.status_code}")
        if wait:
            raise exc.ApiError(wait, status=r.status_code)
        try:
            payload = r.json()
        except ValueError as e:
            # A 200 with an EMPTY body is correct for revoke (RFC 7009 returns no
            # content), so an unparseable body is only an error when the status is not
            # a success. Treating every non-JSON 200 as a failure would make every
            # successful revocation look broken.
            if 200 <= r.status_code < 300 and not r.content and spec_path == "/v2/auth/revoke":
                return {"data": {"type": "acknowledgement", "id": spec_path}}
            if 200 <= r.status_code < 300:
                raise _maybe_done(f"{spec_path} returned HTTP {r.status_code} with an "
                                  "unreadable body") from e
            raise exc.ApiError(
                f"{spec_path} returned HTTP {r.status_code} with a non-JSON body",
                status=r.status_code) from e
        if not isinstance(payload, dict) and r.status_code < 300:
            raise _maybe_done(f"{spec_path} returned HTTP {r.status_code} with an "
                              "unreadable body")
        if not isinstance(payload, dict):
            raise exc.ApiError(
                f"{spec_path} returned HTTP {r.status_code} with a "
                f"{type(payload).__name__}, not an object", status=r.status_code)
        if r.status_code >= 400 or "error" in payload:
            # RFC 7591 shape. error_description is the only useful part, so surface it
            # rather than the status code alone.
            detail = payload.get("error_description") or payload.get("error") or "no detail"
            raise exc.ApiError(f"{spec_path} refused the request: {detail}",
                               status=r.status_code)
        return {"data": payload}

    # --- credential administration (Block 10) -----------------------------------------

    def list_oauth_clients(self) -> Envelope:
        return self._get_all("/v2/clients/")

    def get_oauth_client(self, *, client_id: str) -> Envelope:
        return self._get(f"/v2/clients/{client_id}", template="/v2/clients/{id}")

    def create_oauth_client(self, *, name: str, description: str | None = None,
                            scope_codenames: list[str] | None = None,
                            scope_preset: str | None = None,
                            ip_allowlist: list[str] | None = None) -> Envelope:
        body: dict[str, Any] = {"name": name}
        if description is not None:
            body["description"] = description
        if scope_codenames is not None:
            body["scope_codenames"] = scope_codenames
        if scope_preset is not None:
            body["scope_preset"] = scope_preset
        if ip_allowlist is not None:
            body["ip_allowlist"] = ip_allowlist
        return self._send("POST", "/v2/clients/", body)

    def update_oauth_client(self, *, client_id: str,
                            changes: dict[str, Any]) -> Envelope:
        return self._send("PATCH", f"/v2/clients/{client_id}", changes,
                          template="/v2/clients/{id}")

    def deactivate_oauth_client(self, *, client_id: str) -> Envelope:
        return self._delete_one(f"/v2/clients/{client_id}", template="/v2/clients/{id}",
                                kind="clients", resource_id=client_id)

    def rotate_oauth_client_secret(self, *, client_id: str) -> Envelope:
        return self._send("POST", f"/v2/clients/{client_id}/rotate-secret", {},
                          template="/v2/clients/{id}/rotate-secret")

    def list_oauth_scopes(self) -> Envelope:
        return self._get_all("/v2/scopes/")

    def revoke_refresh_token(self, *, token: str,
                             token_type_hint: str | None = None) -> Envelope:
        """The second unauthenticated call. See `_unauthenticated`."""
        body: dict[str, Any] = {"token": token}
        if token_type_hint is not None:
            body["token_type_hint"] = token_type_hint
        return self._unauthenticated("/v2/auth/revoke", body)

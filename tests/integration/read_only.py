"""What the live suite may call. Its credentials reach CSA's production organization.

Hand-written and fail-closed: a method in neither list is refused. Deriving the list from
`policy._GATES` would be shorter and would allow whatever a gate mislabels, so the control
would agree with the bug. `tests/test_read_only_guard.py` checks the two agree, on every run
and without a credential.
"""
from __future__ import annotations

READ_ONLY_METHODS = frozenset({
    "get_certificate", "get_course", "get_course_analytics", "get_domain",
    "get_enrollment", "get_group", "get_lesson", "get_published_course", "get_question",
    "get_question_bank", "get_quiz", "get_signup_field_value", "get_student",
    "get_web_package", "list_bank_assignments", "list_certificates",
    "list_course_ratings", "list_courses", "list_domains", "list_enrollments",
    "list_groups", "list_lessons", "list_published_courses", "list_question_banks",
    "list_questions", "list_quizzes", "list_signup_field_values", "list_students",
    "list_visibility_overrides", "list_web_packages",
    # Catalogue structure and sample data: no learner, no money, no secret.
    "get_path", "get_sample_event_payload", "list_course_labels", "list_course_series",
    "list_group_categories", "list_labels", "list_offers", "list_path_items", "list_paths",
    "list_published_paths", "list_tags", "list_vilt_session_events",
})

# Reads that change nothing and still must not run live, each with its reason (#59). Do not
# move one across to make a test pass: that is a decision about real people's data.
READS_NOT_RUN_LIVE = {
    "list_student_domains": "says where a real learner may sign in",
    "list_audit_events": "names staff and holds whatever they typed",
    "find_learner": "looks up a real learner by email address",
    "list_learner_progress": "a real learner's course history",
    "get_learner_progress": "a real learner's course history",
    "list_learner_path_enrollments": "a real learner's course history",
    "list_vilt_registrations": "a learner's name and email address on every row",
    "list_ilt_instructors": "an instructor's name and email address on every row",
    "list_ilt_sessions": "may carry a live joining link",
    "get_purchase": "a real person's transaction",
    "list_promo_codes": "working discount codes",
    "list_promo_code_pools": "what each customer pays",
    "list_training_credit_codes": "prepaid balances that can be spent",
    "list_webhooks": "carries secrets",
    "get_webhook": "carries secrets",
    "list_assets": "course files, some not public",
    "get_asset": "returns a link that opens the file with no sign-in",
}


class WouldHaveWritten(AssertionError):
    """A test tried to call something this suite may not. Deliberately an AssertionError:
    this is a test-suite bug, not a Skilljar failure, and it must never be caught by an
    `except SkilljarError` in the code under test."""


class ReadOnlyClient:
    """Wraps the live client and refuses anything not on the read-only list."""

    def __init__(self, inner):
        self.__inner = inner

    @property
    def credentials(self):
        return self.__inner.credentials

    def __getattr__(self, name):
        # Private names are refused as well: `_backend.create_courses(...)` used to pass
        # straight through and reach production (#72).
        if name in READ_ONLY_METHODS:
            return getattr(self.__inner, name)
        if name.startswith("__"):       # Python's own protocol lookups, such as copying
            raise AttributeError(name)
        why = READS_NOT_RUN_LIVE.get(name, "it is not on the read-only list")
        raise WouldHaveWritten(
            f"`{name}` may not be called by the live suite: {why}. The only organization "
            f"these credentials reach is CSA's production one, with real learners in it. "
            f"See WAITING-FOR-003, and tests/integration/read_only.py for both lists.")

    def __repr__(self):
        return "ReadOnlyClient(<live client>)"

"""Structured-output shapes.

`TypedDict` MUST come from `typing_extensions`, unconditionally: from `typing` below
Python 3.12 pydantic silently emits NO schema - tests pass on 3.12+, the 3.10 user sees
null structured content and no error anywhere.
"""
from __future__ import annotations

from typing import Any, NotRequired

from typing_extensions import TypedDict


class CredentialState(TypedDict):
    configured: bool
    working: NotRequired[bool]
    detail: str


class AccessOut(TypedDict):
    version: str
    profile: str
    v2: CredentialState
    v1: CredentialState
    granted_scopes: list[str]
    # Set only when the token carries no recognised scope claim. Distinct from an empty
    # granted_scopes, which means the client really was issued nothing.
    scopes_unknown: NotRequired[bool]
    expires_in_seconds: NotRequired[float]


class CapabilitiesOut(TypedDict):
    profile: str
    enabled: list[str]
    available_but_disabled: list[str]
    # What would have to be set -> the tools it would add to the list.
    tools_not_shown: dict[str, list[str]]
    how_to_change: str


class ProblemReportOut(TypedDict):
    report: str
    where_to_file: str
    installed_version: str
    latest_version: NotRequired[str]
    # Left out when PyPI could not be reached: unknown is not the same as current.
    is_outdated: NotRequired[bool]
    upgrade_command: str
    notes: list[str]


class CourseOut(TypedDict):
    id: str
    title: str
    external_id: NotRequired[str]
    is_published: NotRequired[bool]
    lesson_count: NotRequired[int]


class CourseListOut(TypedDict):
    courses: list[CourseOut]
    has_more: bool
    next_cursor: NotRequired[str]
    note: str


class CourseDetailOut(TypedDict):
    id: str
    title: str
    short_description: NotRequired[str]
    long_description_html: NotRequired[str]
    enforce_sequential_navigation: NotRequired[bool]
    external_id: NotRequired[str]
    is_published: NotRequired[bool]
    lesson_count: NotRequired[int]
    created_at: NotRequired[str]
    modified_at: NotRequired[str]


class LessonOut(TypedDict):
    id: str
    title: str
    type: str
    course_id: NotRequired[str]
    order: NotRequired[int]


class LessonListOut(TypedDict):
    lessons: list[LessonOut]
    has_more: bool
    next_cursor: NotRequired[str]
    note: str


class LessonDetailOut(TypedDict):
    id: str
    title: str
    type: str
    course_id: NotRequired[str]
    order: NotRequired[int]
    description_html: NotRequired[str]
    content_html: NotRequired[str | None]
    quiz_id: NotRequired[str | None]
    web_package_id: NotRequired[str | None]
    width_px: NotRequired[int | None]
    height_px: NotRequired[int | None]
    content_items: NotRequired[list[dict[str, Any]] | None]
    external_id: NotRequired[str]
    created_at: NotRequired[str]
    modified_at: NotRequired[str]


class BatchFailureOut(TypedDict):
    id: NotRequired[str]        # when Skilljar says which record it was
    code: str
    detail: str
    pointer: str


class BatchResultOut(TypedDict):
    total: int
    succeeded: int
    failed: list[BatchFailureOut]
    ids: list[str]
    note: str


class QuizOut(TypedDict):
    id: str
    name: str
    passing_percentage_correct: NotRequired[int]
    max_attempts: NotRequired[int]


class QuizListOut(TypedDict):
    quizzes: list[QuizOut]
    has_more: bool
    next_cursor: NotRequired[str]
    note: str


class QuizDetailOut(TypedDict):
    id: str
    name: str
    description_html: NotRequired[str]
    alignment: NotRequired[str]
    passing_percentage_correct: NotRequired[int]
    max_attempts: NotRequired[int]
    limit_question_count: NotRequired[int]
    time_limit_seconds: NotRequired[int | None]
    randomize_questions: NotRequired[bool]
    randomize_answers: NotRequired[bool]
    require_correct_response: NotRequired[bool]
    show_question_feedback: NotRequired[bool]
    show_results_on_failure: NotRequired[bool]
    skip_start_screen: NotRequired[bool | None]
    external_id: NotRequired[str]
    created_at: NotRequired[str]
    modified_at: NotRequired[str]


class AnswerOut(TypedDict):
    answer_text: str
    correct: NotRequired[bool]
    order: NotRequired[int]


class QuestionOut(TypedDict):
    id: str
    question_html: str
    question_type: str
    quiz_id: NotRequired[str | None]
    question_bank_id: NotRequired[str | None]
    order: NotRequired[int]


class QuestionListOut(TypedDict):
    questions: list[QuestionOut]
    has_more: bool
    next_cursor: NotRequired[str]
    note: str


class QuestionDetailOut(TypedDict):
    id: str
    question_html: str
    question_type: str
    answers: list[AnswerOut]
    quiz_id: NotRequired[str | None]
    question_bank_id: NotRequired[str | None]
    order: NotRequired[int]
    correct_answer_feedback_html: NotRequired[str]
    incorrect_answer_feedback_html: NotRequired[str]
    answer_feedback_html: NotRequired[str]
    case_sensitive: NotRequired[bool]
    is_graded: NotRequired[bool]
    is_optional: NotRequired[bool]
    requires_manual_grading: NotRequired[bool]
    external_id: NotRequired[str]
    created_at: NotRequired[str]
    modified_at: NotRequired[str]


class QuestionBankOut(TypedDict):
    id: str
    name: str
    question_count: NotRequired[int]
    external_id: NotRequired[str]
    created_at: NotRequired[str]
    modified_at: NotRequired[str]


class QuestionBankListOut(TypedDict):
    question_banks: list[QuestionBankOut]
    has_more: bool
    next_cursor: NotRequired[str]
    note: str


class AssignmentOut(TypedDict):
    question_bank_id: str
    order: NotRequired[int]
    randomize_questions: NotRequired[bool]
    limit_question_count: NotRequired[int]


class AssignmentListOut(TypedDict):
    quiz_id: str
    assignments: list[AssignmentOut]
    note: str


class EnrollmentOut(TypedDict):
    id: str
    active: NotRequired[bool]
    progress_status: NotRequired[str]
    success_status: NotRequired[str]
    score: NotRequired[int | None]
    max_score: NotRequired[int | None]
    enrolled_at: NotRequired[str]
    completed_at: NotRequired[str | None]
    due_at: NotRequired[str | None]
    expires_at: NotRequired[str | None]
    has_certificate: NotRequired[bool]
    domain_name: NotRequired[str]
    channel: NotRequired[str]
    source: NotRequired[str]


class EnrollmentListOut(TypedDict):
    enrollments: list[EnrollmentOut]
    has_more: bool
    next_cursor: NotRequired[str]
    note: str


class CertificateOut(TypedDict):
    id: str
    status: NotRequired[str]
    issued_at: NotRequired[str]
    expires_at: NotRequired[str | None]
    code: NotRequired[str]
    score_as_percent: NotRequired[float | None]


class CertificateListOut(TypedDict):
    certificates: list[CertificateOut]
    has_more: bool
    next_cursor: NotRequired[str]
    note: str


class CourseAnalyticsOut(TypedDict):
    course_id: str
    attributes: dict[str, Any]
    note: str


class RatingOut(TypedDict):
    rating: NotRequired[int]
    feedback: NotRequired[str | None]
    created_at: NotRequired[str]


class RatingListOut(TypedDict):
    course_id: str
    ratings: list[RatingOut]
    note: str


class StudentOut(TypedDict):
    id: str
    email: NotRequired[str]
    first_name: NotRequired[str]
    last_name: NotRequired[str]
    is_inactive: NotRequired[bool]
    external_id: NotRequired[str]
    date_joined: NotRequired[str]


class StudentListOut(TypedDict):
    students: list[StudentOut]
    has_more: bool
    next_cursor: NotRequired[str]
    note: str


class StudentDomainOut(TypedDict):
    id: str                 # the membership
    domain_id: str
    active: NotRequired[bool]
    expires_at: NotRequired[str | None]
    created_at: NotRequired[str]
    modified_at: NotRequired[str]


class StudentDomainListOut(TypedDict):
    domains: list[StudentDomainOut]
    has_more: bool
    next_cursor: NotRequired[str]


class StudentDomainRemovedOut(TypedDict):
    student_id: str
    domain_id: str
    note: str


class AuditEventOut(TypedDict):
    id: str
    created_at: NotRequired[str]
    action: NotRequired[str]
    channel: NotRequired[str]
    user_id: NotRequired[str]
    username: NotRequired[str]
    client_id: NotRequired[str]
    client_name: NotRequired[str]
    target_type: NotRequired[str]
    target_id: NotRequired[str]
    target_name: NotRequired[str]
    field: NotRequired[str]
    old_value: NotRequired[str]
    new_value: NotRequired[str]
    request_id: NotRequired[str]
    endpoint: NotRequired[str]


class AuditEventListOut(TypedDict):
    events: list[AuditEventOut]
    has_more: bool
    next_cursor: NotRequired[str]
    note: str


class AnonymizeOut(TypedDict):
    id: str
    anonymized: bool
    note: str


class DeactivateOut(TypedDict):
    id: str
    deactivated: bool
    note: str


class PasswordOut(TypedDict):
    id: str
    note: str


class PasswordResetOut(TypedDict):
    id: str
    sent: bool
    domain: str
    note: str


class GroupOut(TypedDict):
    id: str
    name: str
    rule_email_domains: NotRequired[list[str]]
    send_course_enrollment_email: NotRequired[bool | None]
    category_id: NotRequired[str | None]
    created_at: NotRequired[str]
    modified_at: NotRequired[str]


class GroupListOut(TypedDict):
    groups: list[GroupOut]
    has_more: bool
    next_cursor: NotRequired[str]
    note: str


class MembershipResultOut(TypedDict):
    group_id: str
    total: int
    succeeded: int
    failed: list[dict[str, Any]]
    student_ids: list[str]
    note: str


class SignupFieldValueOut(TypedDict):
    id: str
    label: NotRequired[str]
    value: NotRequired[str]
    student_id: NotRequired[str]
    signup_field_id: NotRequired[str]


class SignupFieldValueListOut(TypedDict):
    values: list[SignupFieldValueOut]
    has_more: bool
    next_cursor: NotRequired[str]
    note: str


class PublishedCourseOut(TypedDict):
    id: str
    course_id: NotRequired[str]
    domain_id: NotRequired[str]
    slug: NotRequired[str | None]
    live: NotRequired[bool]
    is_hidden: NotRequired[bool]
    visible_on_catalog: NotRequired[bool]
    open_access: NotRequired[bool]
    strict_enforce_group_visibility: NotRequired[bool]
    visibility_override_type: NotRequired[str]
    access_period_starts_at: NotRequired[str | None]
    access_period_ends_at: NotRequired[str | None]
    restrict_access_start_end_dates: NotRequired[bool]
    allow_self_service_reenroll: NotRequired[bool]
    unique_progress_per_enrollment: NotRequired[bool]
    require_all_prerequisites: NotRequired[bool]
    external_id: NotRequired[str]
    created_at: NotRequired[str]
    modified_at: NotRequired[str]


class PublishedCourseListOut(TypedDict):
    published_courses: list[PublishedCourseOut]
    has_more: bool
    next_cursor: NotRequired[str]
    note: str


class DomainOut(TypedDict):
    id: str
    name: str
    access: NotRequired[str]
    access_message_html: NotRequired[str]
    marketing_message: NotRequired[str]
    require_https: NotRequired[bool]
    external_id: NotRequired[str]
    created_at: NotRequired[str]
    modified_at: NotRequired[str]


class DomainListOut(TypedDict):
    domains: list[DomainOut]
    has_more: bool
    next_cursor: NotRequired[str]
    note: str


class VisibilityOverrideOut(TypedDict):
    id: str
    published_course_id: NotRequired[str]
    is_visible: NotRequired[bool]
    created_at: NotRequired[str]
    modified_at: NotRequired[str]


class VisibilityOverrideListOut(TypedDict):
    group_id: str
    overrides: list[VisibilityOverrideOut]
    has_more: bool
    next_cursor: NotRequired[str]
    note: str


class WebPackageOut(TypedDict):
    id: str
    title: NotRequired[str]
    # NOT the same as `title` until `state` is READY. See _tools/web_packages.py.
    display_name: NotRequired[str]
    state: NotRequired[str]
    package_type: NotRequired[str]
    base_path: NotRequired[str]
    created_at: NotRequired[str]
    modified_at: NotRequired[str]


class WebPackageListOut(TypedDict):
    web_packages: list[WebPackageOut]
    note: str


class RegisteredClientOut(TypedDict):
    client_id: str
    client_secret: NotRequired[str | None]
    client_name: NotRequired[str]
    redirect_uris: NotRequired[list[str]]
    grant_types: NotRequired[list[str]]
    token_endpoint_auth_method: NotRequired[str]
    scope: NotRequired[str]
    warning: str


class OAuthClientOut(TypedDict):
    id: str
    name: NotRequired[str]
    description: NotRequired[str | None]
    client_id: NotRequired[str]
    is_active: NotRequired[bool]
    scope_codenames: NotRequired[list[str]]
    ip_allowlist: NotRequired[list[str]]
    created_at: NotRequired[str]
    # Present ONLY on create and rotate. Never on a read - upstream does not store it in
    # a retrievable form, and neither does this.
    client_secret: NotRequired[str]
    warning: NotRequired[str]


class OAuthClientListOut(TypedDict):
    clients: list[OAuthClientOut]
    note: str


class ScopeOut(TypedDict):
    codename: str
    description: NotRequired[str]
    category: NotRequired[str]


class ScopeCatalogueOut(TypedDict):
    scopes: list[ScopeOut]
    presets: dict[str, list[str]]
    note: str


class RevocationOut(TypedDict):
    requested: bool
    note: str


class LearnerProgressOut(TypedDict):
    published_course_id: str | None
    course_id: NotRequired[str]
    course_title: NotRequired[str | None]
    domain_name: NotRequired[str | None]
    enrolled_at: NotRequired[str | None]
    enrollment_id: NotRequired[str | None]
    # v1-only: v2's enrolment carries no lesson counts at all.
    completed_lesson_count: NotRequired[int | None]
    completed_required_lesson_count: NotRequired[int | None]
    lesson_count: NotRequired[int | None]
    required_lesson_count: NotRequired[int | None]
    credits_earned: NotRequired[str | None]
    credit_unit_plural: NotRequired[str | None]
    latest_activity: NotRequired[str | None]
    completed_at: NotRequired[str | None]
    score: NotRequired[int | None]
    max_score: NotRequired[int | None]
    success_status: NotRequired[str | None]
    has_certificate: NotRequired[bool]
    enrollment_count: NotRequired[int]


class LearnerProgressListOut(TypedDict):
    user_id: str
    progress: list[LearnerProgressOut]
    total: NotRequired[int | None]
    note: str


class LearnerOut(TypedDict):
    id: str
    email: NotRequired[str | None]
    first_name: NotRequired[str | None]
    last_name: NotRequired[str | None]
    signed_up_at: NotRequired[str | None]
    registration_count: NotRequired[int | None]
    completion_count: NotRequired[int | None]
    latest_activity: NotRequired[str | None]


class LearnerListOut(TypedDict):
    learners: list[LearnerOut]
    total: NotRequired[int | None]
    note: str


class AssetOut(TypedDict):
    id: str
    name: NotRequired[str | None]
    asset_type: NotRequired[str | None]
    embed_link_url: NotRequired[str | None]
    sync_completion: NotRequired[bool | None]
    # Detail view only. A presigned, expiring, credential-free download link - see
    # _tools/assets.py, and the egress note in SECURITY-RESOURCES.md.
    download_url: NotRequired[str]
    warning: NotRequired[str]


class AssetListOut(TypedDict):
    assets: list[AssetOut]
    total: NotRequired[int | None]
    note: str


class PromoCodeOut(TypedDict):
    id: str
    code: NotRequired[str]
    active: NotRequired[bool]
    max_uses: NotRequired[int | None]
    use_count: NotRequired[int]
    promo_code_pool_id: NotRequired[str]


class PromoCodePoolOut(TypedDict):
    id: str
    name: NotRequired[str]
    active: NotRequired[bool]
    percent_off: NotRequired[int | None]
    price_cents: NotRequired[int | None]
    starts_at: NotRequired[str | None]
    expires_at: NotRequired[str | None]
    expire_content: NotRequired[bool]


class OfferOut(TypedDict):
    id: str
    sku: NotRequired[str]
    offer_type: NotRequired[str]
    active: NotRequired[bool]
    currency_code: NotRequired[str]
    price_cents: NotRequired[int | None]
    price_credits: NotRequired[int | None]
    domain_name: NotRequired[str]
    published_course_id: NotRequired[str | None]
    published_path_id: NotRequired[str | None]
    course_series_id: NotRequired[str | None]
    max_quantity: NotRequired[int | None]
    starts_at: NotRequired[str | None]
    ends_at: NotRequired[str | None]


class TrainingCreditCodeOut(TypedDict):
    id: str
    training_credit_code: NotRequired[str]
    tracking_identifier: NotRequired[str]
    credits_total: NotRequired[int]
    credits_used: NotRequired[int]
    expiration_date: NotRequired[str | None]
    expire_content: NotRequired[bool]


class CommerceListOut(TypedDict):
    rows: list[dict[str, Any]]
    total: NotRequired[int | None]
    page: NotRequired[int]
    has_more: NotRequired[bool]
    next_page: NotRequired[int | None]
    # Fields Skilljar sent that this server does not pass on, by name. Never their values.
    omitted_fields: NotRequired[list[str]]
    note: str

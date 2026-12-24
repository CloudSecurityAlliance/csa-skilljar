import pytest

from csa_skilljar import exceptions as exc
from csa_skilljar import policy as P
from csa_skilljar.backend import Backend, FakeBackend
from csa_skilljar.v1backend import FakeV1Backend

ROWS = [{"type": "courses", "id": "c1", "attributes": {"title": "t"}}]


def test_every_backend_method_has_a_declared_gate():
    """Fails CI when the protocol grows past the gate table. The direction of the
    default matters more than the test: an undeclared method is REFUSED, not delegated."""
    methods = {n for n in dir(Backend) if not n.startswith("_")}
    assert methods <= set(P._GATES), f"undeclared: {sorted(methods - set(P._GATES))}"


def test_undeclared_method_is_refused_not_delegated():
    class Grown(FakeBackend):
        def delete_everything(self, *, id: str) -> dict:
            return {"boom": True}

    pb = P.PolicyBackend(Grown(), P.Policy.from_profile("full"))
    with pytest.raises(exc.PolicyError):
        pb.delete_everything(id="x")


def test_read_passes_through_when_capability_is_enabled():
    pb = P.PolicyBackend(FakeBackend(courses=ROWS), P.Policy.from_profile("parity"))
    assert pb.list_courses()["data"][0]["id"] == "c1"


def test_disabled_capability_is_refused():
    pb = P.PolicyBackend(FakeBackend(), P.Policy(frozenset()))
    with pytest.raises(exc.PolicyError) as e:
        pb.list_courses()
    assert "content.read" in str(e.value)


def test_refusal_names_the_setting_the_operator_would_change():
    pb = P.PolicyBackend(FakeBackend(), P.Policy(frozenset()))
    with pytest.raises(exc.PolicyError) as e:
        pb.list_courses()
    assert "CSA_SKILLJAR_PROFILE" in str(e.value)


# Hand-written. NEVER derive this from _GATES: deriving it tests the table against
# itself and passes no matter what the table says. A gate wired to the WRONG capability
# is invisible to any test that reads _GATES, and that is the bug this exists to catch.
EXPECTED_BY_CAPABILITY = {
    "content.read": {"list_courses", "get_course", "list_lessons", "get_lesson",
                     "list_quizzes", "get_quiz",
                     "list_questions", "get_question",
                     "list_question_banks", "get_question_bank",
                     "list_bank_assignments",
                     # v1-only: an asset IS content, and list_lessons already returns
                     # content_asset_id under this same capability.
                     "list_assets", "get_asset",
                     # Block 14 - a path is a course sequence, i.e. content.
                     "list_paths", "get_path", "list_path_items",
                     "list_published_paths", "list_course_series",
                     # Blocks 16-17
                     "list_ilt_sessions", "list_vilt_session_events",
                     "list_labels", "list_tags", "list_course_labels"},
    "reporting.read": {"list_enrollments", "get_enrollment", "list_certificates",
                       "get_certificate", "get_course_analytics",
                       "list_course_ratings"},
    "enrolment.write": {"update_enrollments", "complete_enrollments",
                        "bulk_enroll"},
    "people.read": {"list_students", "get_student", "list_student_domains",
                    # Instructor emails and learner registrations are both personal data.
                    "list_ilt_instructors", "list_vilt_registrations"},
    "people.write": {"create_students", "update_students",
                     "add_student_domains", "remove_student_domain",
                     # A learner's own registration answers.
                     "create_signup_field_values", "update_signup_field_values"},
    # Deliberately NOT in people.write: a credential for routine learner administration
    # must not be able to erase anyone or take over their account.
    "people.destructive": {"anonymize_student", "deactivate_student",
                           "set_student_password", "send_password_reset"},
    "content.write": {"create_courses", "update_courses",
                      "create_lessons", "update_lessons",
                      "create_quizzes", "update_quizzes",
                      "create_questions", "update_questions",
                      "create_question_banks", "update_question_banks",
                      "bind_banks", "update_bank_assignments"},
    # Deliberately NOT in content.write: an authoring credential must not be able to
    # destroy what it can create.
    "content.delete": {"delete_quizzes", "delete_questions",
                       "delete_question_banks",
                       # T9: unbind_banks is annotated DESTRUCTIVE and was gated on
                       # content.write, which `authoring` holds.
                       "unbind_banks"},
    "groups.read": {"list_groups", "get_group",
                    "list_signup_field_values", "get_signup_field_value",
                    # Visibility overrides live here, not under publishing.*: upstream
                    # gates them with student-groups:* and hangs them off the group.
                    "list_visibility_overrides",
                    # Categories organise student GROUPS, so they sit with groups.read.
                    "list_group_categories"},
    "groups.write": {"create_groups", "update_groups",
                     "add_group_memberships", "remove_group_memberships",
                     "add_visibility_overrides", "remove_visibility_overrides"},
    # Deliberately NOT in groups.write: deleting a group is a HARD delete and takes its
    # memberships and course-visibility overrides with it at the database level.
    "groups.delete": {"delete_groups"},
    # Names staff and holds whatever they typed, so no reporting or people profile has it.
    "audit.read": {"list_audit_events"},
    "events.read": {"list_webhooks", "get_webhook", "get_sample_event_payload"},
    "commerce.read": {"list_promo_codes", "list_promo_code_pools", "list_offers",
                      "list_training_credit_codes", "get_purchase"},
    "publishing.read": {"list_published_courses", "get_published_course",
                        "list_domains", "get_domain"},
    # v1-only, and gated by the SAME table as every v2 method.
    "progress.read": {"find_learner", "list_learner_progress", "get_learner_progress",
                      "list_learner_path_enrollments"},
    # Deliberately NOT reachable from `authoring`: these change what anonymous visitors
    # to a customer-facing site can see.
    "publishing.write": {"publish_courses", "update_published_courses",
                         # unpublish is reversible - republish undoes it - so it is a
                         # write, not a delete.
                         "unpublish_published_course",
                         "republish_published_course"},
    "publishing.delete": {"delete_published_course"},
    "webpackages.read": {"list_web_packages", "get_web_package"},
    "webpackages.write": {"create_web_packages", "update_web_packages"},
    "webpackages.delete": {"delete_web_package"},
    # Mints a credential, so it needs `admin` named explicitly - the official server
    # ships it enabled.
    "admin.credentials": {"register_oauth_client",
                          # Block 10 - audit and remediation, gated as hard as minting.
                          "list_oauth_clients", "get_oauth_client",
                          "create_oauth_client", "update_oauth_client",
                          "deactivate_oauth_client", "rotate_oauth_client_secret",
                          "list_oauth_scopes", "revoke_refresh_token"},
}

# Arguments good enough to reach the gate. A NotFound from the fake means the gate
# OPENED, which is what is being asserted.
CALL_ARGS = {
    "list_courses": {}, "get_course": {"course_id": "c1"},
    "list_lessons": {}, "get_lesson": {"lesson_id": "l1"},
    "create_courses": {"items": []}, "update_courses": {"items": []},
    "create_lessons": {"items": []}, "update_lessons": {"items": []},
    "list_quizzes": {}, "get_quiz": {"quiz_id": "q1"},
    "create_quizzes": {"items": []}, "update_quizzes": {"items": []},
    "delete_quizzes": {"quiz_ids": []},
    "list_questions": {}, "get_question": {"question_id": "qu1"},
    "create_questions": {"items": []}, "update_questions": {"items": []},
    "delete_questions": {"question_ids": []},
    "list_question_banks": {}, "get_question_bank": {"bank_id": "b1"},
    "create_question_banks": {"items": []}, "update_question_banks": {"items": []},
    "delete_question_banks": {"bank_ids": []},
    "list_bank_assignments": {"quiz_id": "q1"},
    "bind_banks": {"quiz_id": "q1", "items": []},
    "update_bank_assignments": {"quiz_id": "q1", "items": []},
    "unbind_banks": {"quiz_id": "q1", "items": []},
    "list_enrollments": {}, "get_enrollment": {"enrollment_id": "e1"},
    "list_certificates": {}, "get_certificate": {"certificate_id": "cert1"},
    "get_course_analytics": {"course_id": "c1"}, "list_course_ratings": {"course_id": "c1"},
    "update_enrollments": {"items": []},
    "complete_enrollments": {"send_notifications": False, "items": []},
    "bulk_enroll": {"published_course_id": "pc1", "emails": []},
    "list_students": {}, "get_student": {"student_id": "s1"},
    "create_students": {"items": []}, "update_students": {"items": []},
    "anonymize_student": {"student_id": "s1"},
    "deactivate_student": {"student_id": "s1"},
    "list_student_domains": {"student_id": "s1"},
    "add_student_domains": {"student_id": "s1", "domain_ids": []},
    "remove_student_domain": {"student_id": "s1", "domain_id": "d1"},
    "list_audit_events": {},
    "set_student_password": {"student_id": "s1", "password": "x"},
    "send_password_reset": {"student_id": "s1", "domain": "d"},
    "list_groups": {}, "get_group": {"group_id": "g1"},
    "create_groups": {"items": []}, "update_groups": {"items": []},
    "delete_groups": {"group_ids": []},
    "add_group_memberships": {"group_id": "g1", "student_ids": []},
    "remove_group_memberships": {"group_id": "g1", "student_ids": []},
    "list_signup_field_values": {}, "get_signup_field_value": {"signup_field_value_id": "v1"},
    "create_signup_field_values": {"student_id": "s1", "items": []},
    "update_signup_field_values": {"items": []},
    "list_published_courses": {}, "get_published_course": {"published_course_id": "pc1"},
    "publish_courses": {"items": []}, "update_published_courses": {"items": []},
    "delete_published_course": {"published_course_id": "pc1"},
    "unpublish_published_course": {"published_course_id": "pc1"},
    "republish_published_course": {"published_course_id": "pc1"},
    "list_visibility_overrides": {"group_id": "g1"},
    "add_visibility_overrides": {"group_id": "g1", "items": []},
    "remove_visibility_overrides": {"group_id": "g1", "items": []},
    "list_domains": {}, "get_domain": {"domain_id": "d1"},
    "list_web_packages": {}, "get_web_package": {"web_package_id": "wp1"},
    "create_web_packages": {"items": []}, "update_web_packages": {"items": []},
    "delete_web_package": {"web_package_id": "wp1"},
    "register_oauth_client": {"client_name": "c"},
    "list_oauth_clients": {}, "get_oauth_client": {"client_id": "cl1"},
    "create_oauth_client": {"name": "c"},
    "update_oauth_client": {"client_id": "cl1", "changes": {"name": "c"}},
    "deactivate_oauth_client": {"client_id": "cl1"},
    "rotate_oauth_client_secret": {"client_id": "cl1"},
    "list_oauth_scopes": {}, "revoke_refresh_token": {"token": "t"},
    "find_learner": {"email": "a@b.c"},
    "list_learner_progress": {"user_id": "u1"},
    "get_learner_progress": {"user_id": "u1", "published_course_id": "pc1"},
    "list_assets": {}, "get_asset": {"asset_id": "a1"},
    "list_promo_codes": {}, "list_promo_code_pools": {}, "list_offers": {},
    "list_training_credit_codes": {}, "get_purchase": {"purchase_id": "pur1"},
    "list_webhooks": {}, "get_webhook": {"webhook_id": "w1"},
    "list_ilt_instructors": {}, "list_ilt_sessions": {},
    "list_vilt_session_events": {}, "list_vilt_registrations": {},
    "list_labels": {}, "list_tags": {}, "list_group_categories": {},
    "list_course_labels": {"course_id": "c1"},
    "get_sample_event_payload": {"slug": "course-completion"},
    "list_paths": {}, "get_path": {"path_id": "p1"},
    "list_path_items": {"path_id": "p1"},
    "list_published_paths": {"domain_name": "d"}, "list_course_series": {"domain_name": "d"},
    "list_learner_path_enrollments": {"user_id": "u1"},
}


def test_the_matrix_covers_every_gated_method():
    """If a block adds a Backend method and forgets the matrix, that is a hole."""
    covered = set().union(*EXPECTED_BY_CAPABILITY.values())
    assert covered == set(P._GATES), (
        f"matrix and _GATES disagree: {sorted(covered ^ set(P._GATES))}"
    )


class BothBackends(FakeBackend):
    """A v2 fake that also answers the v1 method names.

    The matrix tests the GATE, not the backend, and `PolicyBackend` refuses before it
    delegates - so what matters here is that every gated name is reachable. Since Block
    11 the gate table covers two APIs, and a v2-only double made every v1 row raise
    AttributeError before the gate could be observed at all.
    """

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._v1 = FakeV1Backend()

    def find_learner(self, **kw):
        return self._v1.find_learner(**kw)

    def list_learner_progress(self, **kw):
        return self._v1.list_learner_progress(**kw)

    def get_learner_progress(self, **kw):
        return self._v1.get_learner_progress(**kw)

    def list_assets(self, **kw):
        return self._v1.list_assets(**kw)

    def get_asset(self, **kw):
        return self._v1.get_asset(**kw)

    def list_promo_codes(self, **kw):
        return self._v1.list_promo_codes(**kw)

    def list_promo_code_pools(self, **kw):
        return self._v1.list_promo_code_pools(**kw)

    def list_offers(self, **kw):
        return self._v1.list_offers(**kw)

    def list_training_credit_codes(self, **kw):
        return self._v1.list_training_credit_codes(**kw)

    def get_purchase(self, **kw):
        return self._v1.get_purchase(**kw)

    def list_ilt_instructors(self, **kw):
        return self._v1.list_ilt_instructors(**kw)

    def list_ilt_sessions(self, **kw):
        return self._v1.list_ilt_sessions(**kw)

    def list_vilt_session_events(self, **kw):
        return self._v1.list_vilt_session_events(**kw)

    def list_vilt_registrations(self, **kw):
        return self._v1.list_vilt_registrations(**kw)

    def list_labels(self, **kw):
        return self._v1.list_labels(**kw)

    def list_tags(self, **kw):
        return self._v1.list_tags(**kw)

    def list_group_categories(self, **kw):
        return self._v1.list_group_categories(**kw)

    def list_course_labels(self, **kw):
        return self._v1.list_course_labels(**kw)

    def list_webhooks(self, **kw):
        return self._v1.list_webhooks(**kw)

    def get_webhook(self, **kw):
        return self._v1.get_webhook(**kw)

    def get_sample_event_payload(self, **kw):
        return self._v1.get_sample_event_payload(**kw)

    def list_paths(self, **kw):
        return self._v1.list_paths(**kw)

    def get_path(self, **kw):
        return self._v1.get_path(**kw)

    def list_path_items(self, **kw):
        return self._v1.list_path_items(**kw)

    def list_published_paths(self, **kw):
        return self._v1.list_published_paths(**kw)

    def list_course_series(self, **kw):
        return self._v1.list_course_series(**kw)

    def list_learner_path_enrollments(self, **kw):
        return self._v1.list_learner_path_enrollments(**kw)


def test_one_capability_at_a_time_matrix():
    """Enable exactly one capability; assert precisely which operations become possible."""
    every_method = set().union(*EXPECTED_BY_CAPABILITY.values())
    for cap in P.ALL_CAPABILITIES:
        allowed = EXPECTED_BY_CAPABILITY.get(cap, set())
        # Reach and orange are opted in here on purpose: this test isolates the
        # CAPABILITY axis. Leaving either off would make the matrix silently assert
        # three axes at once, and a failure would not say which one refused.
        pb = P.PolicyBackend(BothBackends(courses=ROWS),
                             P.Policy(frozenset({cap}), may_contact_people=True,
                                      orange_allowed=P.ORANGE_TOOLS))
        for name in sorted(every_method):
            if name in allowed:
                try:
                    getattr(pb, name)(**CALL_ARGS[name])
                except exc.PolicyError:
                    pytest.fail(f"{cap} should permit {name} but it was refused")
                except exc.SkilljarError:
                    pass          # not-found from the fake: the GATE opened, which is the point
            else:
                with pytest.raises(exc.PolicyError):
                    getattr(pb, name)(**CALL_ARGS[name])


def test_no_capability_is_an_accidental_superset_of_another():
    read_only = P.PolicyBackend(FakeBackend(courses=ROWS),
                                P.Policy(frozenset({P.READ_CONTENT})))
    with pytest.raises(exc.PolicyError):
        read_only.create_courses(items=[])
    write_only = P.PolicyBackend(FakeBackend(courses=ROWS),
                                 P.Policy(frozenset({P.WRITE_CONTENT})))
    with pytest.raises(exc.PolicyError):
        write_only.list_courses()


def test_unknown_profile_is_a_loud_error_not_a_silent_default():
    with pytest.raises(ValueError):
        P.Policy.from_profile("editorr")


# Written by hand from what each profile is for, never copied from PROFILES: the table
# cannot vouch for itself. Changing a profile means changing it in both places (#68).
WHAT_EACH_PROFILE_HOLDS = {
    "parity": {"content.read", "people.read", "reporting.read", "groups.read",
               "publishing.read", "webpackages.read", "progress.read"},
    "authoring": {"content.read", "content.write", "webpackages.read", "webpackages.write"},
    "people": {"people.read", "people.write", "groups.read", "groups.write"},
    "reporting": {"reporting.read", "content.read", "commerce.read"},
    "operations": {"content.read", "people.read", "reporting.read", "enrolment.write",
                   "groups.read", "publishing.read", "webpackages.read", "progress.read"},
    "admin": {"admin.credentials", "audit.read"},
    "package-cleanup": {"publishing.read", "publishing.write", "webpackages.read",
                        "webpackages.delete"},
}


@pytest.mark.parametrize("name", sorted(P.PROFILES))
def test_each_profile_holds_exactly_what_it_should(name):
    if name == "full":
        assert set(P.PROFILES[name]) == set(P.ALL_CAPABILITIES) == set(EXPECTED_BY_CAPABILITY)
    else:
        assert set(P.PROFILES[name]) == WHAT_EACH_PROFILE_HOLDS[name]


def test_the_default_profile_only_reads():
    from csa_skilljar.mcp._config import settings_from_env
    held = P.PROFILES[settings_from_env({}).profile]
    assert held and all(c.endswith(".read") for c in held)


def test_profiles_are_all_subsets_of_full():
    for name, caps in P.PROFILES.items():
        assert set(caps) <= set(P.ALL_CAPABILITIES), f"{name} names an unknown capability"


def test_policy_is_reachable_for_inspection():
    pol = P.Policy.from_profile("parity")
    assert P.PolicyBackend(FakeBackend(), pol).policy is pol


# ── T9 / T14 · the gate has to actually gate ────────────────────────────────────
#
# Both expectations below are written BY HAND. Deriving them from PROFILES or _GATES
# would test the tables against themselves, which is how T9 survived: the principle was
# stated in a comment and contradicted by the table three lines down.

DELETE_CAPABILITIES = {
    "content.delete", "groups.delete", "webpackages.delete", "publishing.delete",
}


def test_only_full_and_package_cleanup_grant_a_delete():
    """policy.py states the delete/write split as a principle. This enforces it.

    An authoring credential that can create and update content must not thereby be able
    to destroy it. There are two pinned exceptions: `full`, the "I mean it" profile, and
    `package-cleanup`, which holds `webpackages.delete` and no other delete. The substance
    of the split holds: delete does not ride along with write, because `package-cleanup`
    has neither `webpackages.write` nor `content.write`.
    """
    import csa_skilljar.policy as P
    offenders = {
        name: sorted(set(caps) & DELETE_CAPABILITIES)
        for name, caps in P.PROFILES.items()
        if name != "full" and set(caps) & DELETE_CAPABILITIES
    }
    # The one reviewed exception: `package-cleanup` exists to delete web packages, and
    # holds no other delete. Written by hand, so a second delete in it still fails here.
    assert offenders.pop("package-cleanup", None) == ["webpackages.delete"]
    assert offenders == {}, (
        f"these profiles grant a delete capability: {offenders}. Either the profile is "
        f"wrong, or it is a new exception, which needs the same explicit, named pin as "
        f"`package-cleanup` above and a note in policy.py - not a looser test.")


def test_every_destructive_op_is_gated_on_a_delete_capability():
    """Named one at a time, on purpose, so adding a destructive tool needs a decision."""
    import csa_skilljar.policy as P
    expected = {
        "delete_quizzes": "content.delete",
        "delete_questions": "content.delete",
        "delete_question_banks": "content.delete",
        "unbind_banks": "content.delete",          # T9: was content.write
        "delete_groups": "groups.delete",
        "delete_web_package": "webpackages.delete",       # T9: was webpackages.write
        "delete_published_course": "publishing.delete",   # T9: was publishing.write
    }
    actual = {name: P._GATES[name] for name in expected}
    assert actual == expected


def test_credentials_property_does_not_hand_out_the_credential():
    """T14 - `Client.credentials` returned the raw V2Credentials, with token() and the
    client id and secret, reaching straight around the capability gate."""
    from csa_skilljar.client import CredentialView

    class FakeCreds:
        def granted_scopes(self): return ("a", "b")
        def expires_in(self): return 1800.0
        def token(self): raise AssertionError("token() must not be reachable")
        client_id = "id"
        client_secret = "secret"           # noqa: S105 - a fixture, not a credential

    view = CredentialView(FakeCreds())
    assert view.granted_scopes() == ["a", "b"]
    assert view.expires_in() == 1800.0
    for forbidden in ("token", "client_id", "client_secret", "_creds_"):
        assert not hasattr(view, forbidden), f"{forbidden} is reachable through the view"
    assert "secret" not in repr(view) and "id" not in repr(view)

# ── Reach · does the effect leave the building? ─────────────────────────────────
#
# A fourth axis, orthogonal to the capability tree. A capability says what authority the
# caller holds; this says whether an effect of that authority reaches a human. They
# cross-cut - `send_password_reset` is support work, `bulk_enroll_students` is routine
# operations, neither is administration, and both cause someone to receive an email.
#
# The expectation is hand-written. Deriving it from CONTACTS_PEOPLE would assert the set
# equals itself, which is how T9 survived.

def test_the_tools_that_email_real_people_are_named():
    import csa_skilljar.policy as P
    assert P.ALWAYS_CONTACTS == {
        "send_password_reset", "set_student_password", "bulk_enroll", "add_student_domains",
    }, ("a method was added to or removed from ALWAYS_CONTACTS. That is a decision about "
        "whether this server can email CSA's learners - make it deliberately.")
    assert P.CONTACTS_WHEN == {"complete_enrollments": "send_notifications"}, (
        "a conditional contactor changed. The value must be the parameter name that "
        "requests the notification.")


def test_reach_is_off_by_default_even_for_a_profile_that_holds_the_capability():
    """`operations` legitimately holds enrolment.write. It still may not email anyone."""
    import csa_skilljar.policy as P
    pol = P.Policy.from_profile("operations")
    assert pol.allows("enrolment.write"), "precondition: operations can enrol"
    assert not pol.allows_reach("bulk_enroll")
    assert pol.allows_reach("list_enrollments"), "a read must not be caught by reach"


def test_a_conditional_contactor_is_refused_only_when_it_asks_to_notify():
    """complete_enrollments takes send_notifications. Marking an enrolment complete is
    useful work; the email is a separable choice, and the upstream API says so."""
    import pytest

    import csa_skilljar.exceptions as exc
    import csa_skilljar.policy as P

    class Fake:
        def complete_enrollments(self, **kw): return {"ok": True}

    pb = P.PolicyBackend(Fake(), P.Policy.from_profile("operations"))
    assert pb.complete_enrollments(send_notifications=False, items=[]) == {"ok": True}
    with pytest.raises(exc.PolicyError) as e:
        pb.complete_enrollments(send_notifications=True, items=[])
    assert "send_notifications=false" in str(e.value)


def test_reach_and_capability_are_independent():
    import csa_skilljar.policy as P
    # capability yes, reach no -> refused. Uses an ALWAYS contactor: a conditional one
    # would pass here for the boring reason that no notification was requested.
    assert not P.Policy.from_profile("operations").allows_reach("bulk_enroll")
    # capability yes, reach yes -> permitted
    opted_in = P.Policy.from_profile("operations", may_contact_people=True)
    assert opted_in.allows_reach("bulk_enroll")
    # reach yes never grants the capability
    assert not opted_in.allows("people.destructive"), (
        "opting into contact must not widen authority")


def test_the_seam_refuses_a_contacting_tool_and_says_which_switch():
    import pytest

    import csa_skilljar.exceptions as exc
    import csa_skilljar.policy as P

    class Fake:
        def bulk_enroll(self, **kw): return {"ok": True}

    pb = P.PolicyBackend(Fake(), P.Policy.from_profile("operations"))
    with pytest.raises(exc.PolicyError) as e:
        pb.bulk_enroll(course_id="c1", emails=[])
    msg = str(e.value)
    assert "CSA_SKILLJAR_ALLOW_CONTACTING_PEOPLE" in msg
    assert "email" in msg.lower()

    allowed = P.PolicyBackend(Fake(), P.Policy.from_profile(
        "operations", may_contact_people=True))
    assert allowed.bulk_enroll(course_id="c1", emails=[]) == {"ok": True}


def test_every_contacting_name_is_a_real_gated_method():
    """CONTACTS_PEOPLE holds BACKEND method names, and the MCP tool names differ.

    Written after naming `bulk_enroll_students` - the tool - where the seam expects
    `bulk_enroll`. A reach entry that matches nothing silently protects nothing.
    """
    import csa_skilljar.policy as P
    unknown = sorted(P.CONTACTS_PEOPLE - set(P._GATES))
    assert unknown == [], (
        f"{unknown} are in CONTACTS_PEOPLE but have no gate entry, so the reach check "
        f"will never fire for them. Use the backend method name, not the tool name.")


# ── DEC-016 · orange lines need a second grant, in a second place ───────────────
#
# Hand-written, like everything else in this file. Deriving the expectation from
# ORANGE_TOOLS would assert the set equals itself.

def test_the_orange_tools_are_named():
    import csa_skilljar.policy as P
    assert P.ORANGE_TOOLS == {
        "register_oauth_client", "set_student_password", "send_password_reset",
    }, ("ORANGE_TOOLS changed. These are control-defeating: minting a credential, or "
        "taking over an account. Adding or removing one is a DEC-016 decision.")


def test_the_capability_alone_does_not_reach_an_orange_tool():
    import csa_skilljar.policy as P
    pol = P.Policy.from_profile("admin")
    assert pol.allows("admin.credentials"), "precondition: admin holds the capability"
    assert not pol.allows_orange("register_oauth_client"), (
        "the capability alone must not reach it - that is the whole of DEC-016")


def test_full_does_not_grant_orange():
    """`full` is the 'I mean it' profile for capabilities. It is still one setting."""
    import csa_skilljar.policy as P
    pol = P.Policy.from_profile("full")
    for name in P.ORANGE_TOOLS:
        assert not pol.allows_orange(name), f"`full` must not reach {name}"


def test_naming_one_orange_tool_does_not_enable_the_others():
    import csa_skilljar.policy as P
    pol = P.Policy.from_profile("full", orange_allowed=frozenset({"register_oauth_client"}))
    assert pol.allows_orange("register_oauth_client")
    assert not pol.allows_orange("set_student_password")
    assert not pol.allows_orange("send_password_reset")


def test_the_seam_refuses_an_orange_tool_and_names_the_second_switch():
    import pytest

    import csa_skilljar.exceptions as exc
    import csa_skilljar.policy as P

    class Fake:
        def register_oauth_client(self, **kw): return {"ok": True}

    pb = P.PolicyBackend(Fake(), P.Policy.from_profile("admin"))
    with pytest.raises(exc.PolicyError) as e:
        pb.register_oauth_client(name="x")
    msg = str(e.value)
    assert "CSA_SKILLJAR_ORANGE" in msg
    assert "full" in msg, "the message must say `full` does not grant it either"

    ok = P.PolicyBackend(Fake(), P.Policy.from_profile(
        "admin", orange_allowed=frozenset({"register_oauth_client"})))
    assert ok.register_oauth_client(name="x") == {"ok": True}


def test_every_orange_name_is_a_real_gated_method():
    """Same guard as CONTACTS_PEOPLE: a name matching nothing protects nothing."""
    import csa_skilljar.policy as P
    unknown = sorted(P.ORANGE_TOOLS - set(P._GATES))
    assert unknown == [], f"{unknown} are in ORANGE_TOOLS but have no gate entry"


# ── package-cleanup · a one-off, narrow profile ─────────────────────────────────

def test_package_cleanup_profile_is_exactly_its_four_capabilities():
    assert set(P.PROFILES["package-cleanup"]) == {
        "publishing.read", "publishing.write", "webpackages.read", "webpackages.delete"}


def test_package_cleanup_cannot_touch_content_people_or_credentials():
    caps = set(P.PROFILES["package-cleanup"])
    assert not caps & {"content.write", "content.delete", "webpackages.write",
                       "people.write", "people.destructive", "admin.credentials",
                       "publishing.delete", "enrolment.write"}

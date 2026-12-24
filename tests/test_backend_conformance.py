import inspect

import pytest

from csa_skilljar.backend import Backend, FakeBackend, V2Backend
from csa_skilljar.v1backend import FakeV1Backend, V1Backend

IMPLEMENTATIONS = [FakeBackend, V2Backend]


@pytest.mark.parametrize("impl", IMPLEMENTATIONS, ids=lambda c: c.__name__)
def test_implementation_matches_the_protocol_signature_for_signature(impl):
    """The fake powers every unit test. If it drifts from the protocol the whole suite
    exercises a stale double; if the real backend drifts, the fake tests prove nothing
    about production. Compare signatures rather than trusting either."""
    for name in (n for n in dir(Backend) if not n.startswith("_")):
        proto = inspect.signature(getattr(Backend, name))
        got = inspect.signature(getattr(impl, name))
        assert proto == got, f"{impl.__name__}.{name} drifted: protocol {proto} vs {got}"


@pytest.mark.parametrize("impl", IMPLEMENTATIONS, ids=lambda c: c.__name__)
def test_implementation_covers_every_protocol_method(impl):
    missing = {n for n in dir(Backend) if not n.startswith("_")} - set(dir(impl))
    assert not missing, f"{impl.__name__} is missing: {sorted(missing)}"


def public(cls):
    return {n for n in dir(cls) if not n.startswith("_")}


# On the test double only, so a test can look at what a call changed.
ONLY_ON_THE_FAKE = {FakeBackend: {"group_members", "KNOWN_MEMBERS"}, FakeV1Backend: set()}


@pytest.mark.parametrize("impl", IMPLEMENTATIONS, ids=lambda c: c.__name__)
def test_implementation_adds_nothing_the_protocol_lacks(impl):
    """The gate, routing and overlap checks all walk the protocol, so a method missing from
    it would escape every one of them (#60)."""
    assert public(impl) - public(Backend) == ONLY_ON_THE_FAKE.get(impl, set())


def test_the_v1_pair_agree_with_each_other():
    """v1 has no protocol class, so its double is checked against the real one directly."""
    assert public(FakeV1Backend) - public(V1Backend) == ONLY_ON_THE_FAKE[FakeV1Backend]
    for name in public(V1Backend):
        # Names, kinds and defaults. The double leaves its annotations off.
        real, fake = ([(p.name, p.kind, p.default) for p in
                       inspect.signature(getattr(c, name)).parameters.values()]
                      for c in (V1Backend, FakeV1Backend))
        assert real == fake, f"{name} drifted: {real} vs {fake}"


def test_fake_returns_a_jsonapi_envelope():
    b = FakeBackend(courses=[{"type": "courses", "id": "c1", "attributes": {"title": "Zero Trust"}}])
    out = b.list_courses()
    assert out["data"][0]["id"] == "c1"
    assert out["has_more"] is False
    assert out["next_cursor"] is None


def test_fake_filters_by_title_case_insensitively():
    b = FakeBackend(courses=[
        {"type": "courses", "id": "c1", "attributes": {"title": "Zero Trust"}},
        {"type": "courses", "id": "c2", "attributes": {"title": "AI Security"}},
    ])
    assert [c["id"] for c in b.list_courses(title="zero")["data"]] == ["c1"]


def test_fake_paginates_and_reports_more():
    b = FakeBackend(courses=[
        {"type": "courses", "id": f"c{i}", "attributes": {"title": str(i)}} for i in range(5)
    ])
    page = b.list_courses(page_size=2)
    assert len(page["data"]) == 2
    assert page["has_more"] is True
    assert page["next_cursor"] == "2"
    rest = b.list_courses(page_size=2, cursor=page["next_cursor"])
    assert [c["id"] for c in rest["data"]] == ["c2", "c3"]


def test_the_fake_never_mutates_the_rows_it_was_given():
    """A double that rewrites its caller's fixture is a trap. This happened: a
    module-level ROWS constant was renamed by one test and broke another."""
    rows = [{"type": "courses", "id": "c1", "attributes": {"title": "Original"}}]
    fake = FakeBackend(courses=rows)
    fake.update_courses(items=[{"id": "c1", "title": "Changed"}])
    assert rows[0]["attributes"]["title"] == "Original"
    assert fake.get_course(course_id="c1")["data"]["attributes"]["title"] == "Changed"

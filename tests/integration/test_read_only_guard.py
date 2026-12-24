"""The live fixture is the guarded one. The guard itself is tested in tests/test_read_only_guard.py."""
import pytest

from .read_only import ReadOnlyClient, WouldHaveWritten


def test_the_live_fixture_is_actually_wrapped(live_client):
    """The control is only worth anything if the fixture every other test uses is the
    guarded one."""
    assert isinstance(live_client, ReadOnlyClient)
    with pytest.raises(WouldHaveWritten):
        live_client.create_courses(items=[{"title": "this must never be created"}])

"""An install with only the older key works for the tools that use it (#63)."""
import pytest

from csa_skilljar import exceptions as exc
from csa_skilljar.mcp._config import ClientProvider, settings_from_env
from csa_skilljar.v1backend import V1Backend

V1_ONLY = {"CSA_SKILLJAR_V1_API_KEY": "k"}


def client(env):
    return ClientProvider(settings_from_env(env))()


def test_v1_tools_run_with_only_the_v1_key(monkeypatch):
    monkeypatch.setattr(V1Backend, "list_labels", lambda self, **k: {"rows": ["ran"]})
    assert client(V1_ONLY).list_labels()["rows"] == ["ran"]


def test_v2_tools_name_the_missing_credential():
    with pytest.raises(exc.CredentialsMissing, match="CSA_SKILLJAR_V2_CLIENT_ID"):
        client(V1_ONLY).list_courses()


def test_the_policy_still_applies_and_answers_first():
    c = client({**V1_ONLY, "CSA_SKILLJAR_PROFILE": "people"})
    assert c.policy is not None
    with pytest.raises(exc.PolicyError):
        c.list_labels()
    with pytest.raises(exc.PolicyError):
        c.list_courses()


def test_there_is_no_v2_credential_to_look_at():
    assert client(V1_ONLY).credentials is None


def test_with_neither_the_remedy_names_both():
    with pytest.raises(exc.CredentialsMissing) as e:
        client({})
    assert "CSA_SKILLJAR_V2_CLIENT_ID" in str(e.value)
    assert "CSA_SKILLJAR_V1_API_KEY" in str(e.value)

import traceback

import httpx
import pytest
import respx

from csa_skilljar import exceptions as exc
from csa_skilljar.auth import V2Credentials


def test_hierarchy_roots_at_skilljar_error():
    for cls in (exc.AuthError, exc.NotFoundError, exc.PolicyError, exc.ApiError):
        assert issubclass(cls, exc.SkilljarError)


def test_credentials_errors_are_auth_errors():
    assert issubclass(exc.CredentialsMissing, exc.AuthError)
    assert issubclass(exc.CredentialsRejected, exc.AuthError)
    assert issubclass(exc.ScopeError, exc.AuthError)


def test_scope_error_carries_required_and_granted():
    e = exc.ScopeError("nope", required="question-banks:write", granted=("courses:read",))
    assert e.required == "question-banks:write"
    assert e.granted == ("courses:read",)
    assert "question-banks:write" in str(e)


def test_api_error_carries_status():
    e = exc.ApiError("boom", status=503)
    assert e.status == 503


@respx.mock
def test_a_refused_sign_in_does_not_repeat_the_credential():
    """Through the real sign-in, with a refusal that echoes what was sent: a credential must
    never reach a log line by way of an exception."""
    ident, secret = "-".join(("my", "client")), "-".join(("sk", "live", "DEADBEEF"))
    respx.post("https://api.skilljar.com/v2/auth/token").mock(
        return_value=httpx.Response(401, text=f"bad client {ident} {secret}"))
    with pytest.raises(exc.CredentialsRejected) as e:
        V2Credentials(ident, secret).token()
    # Joined above so the source line a traceback quotes does not contain either value.
    shown = "".join(traceback.format_exception(e.value))
    assert "Re-issue" in shown or "re-issue" in shown
    assert ident not in shown and secret not in shown

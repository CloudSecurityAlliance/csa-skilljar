"""Environment -> Settings -> SkilljarClient.

Two design points, both easy to "fix" into bugs:

* **Nothing resolves eagerly.** Credentials are looked up on first tool use, not at
  startup. An MCP client reports a startup crash as an opaque "server failed to start",
  so failing fast here is a *silent* failure; deferring makes it a tool error the user
  reads in chat, with the remedy in it.
* **One client per thread.** mcp 2.x dispatches sync tool handlers through
  `anyio.to_thread.run_sync`, so concurrent calls land on different threads.
"""
from __future__ import annotations

import logging
import os
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import exceptions as exc
from ..auth import V2Credentials
from ..backend import V2Backend
from ..client import SkilljarClient
from ..policy import Policy, PolicyBackend
from ..v1backend import V1Backend, V1Credentials

log = logging.getLogger(__name__)

V2_ID_VAR = "CSA_SKILLJAR_V2_CLIENT_ID"
V2_SECRET_VAR = "CSA_SKILLJAR_V2_CLIENT_SECRET"      # nosec B105 # a variable name, not a secret
V1_KEY_VAR = "CSA_SKILLJAR_V1_API_KEY"
PROFILE_VAR = "CSA_SKILLJAR_PROFILE"
CONTACT_VAR = "CSA_SKILLJAR_ALLOW_CONTACTING_PEOPLE"
ORANGE_VAR = "CSA_SKILLJAR_ORANGE"

# Module constants, not f-strings built at call time. The startup-warning path must have
# no data dependency on the environment whatsoever - only a control-flow one - or CodeQL
# reports py/clear-text-logging-sensitive-data, since `os.environ` is a taint source and
# it does not distinguish "a value from env" from "a constant chosen because of env".
V2_MISSING_WARNING = (
    f"{V2_ID_VAR} / {V2_SECRET_VAR} not set - v2 tools will report setup steps. "
    f"Call `check_access` for details."
)
V1_MISSING_WARNING = (
    f"{V1_KEY_VAR} not set - the v1-only capabilities are unavailable. Learner progress "
    f"(lesson counts, credits, re-enrolment history) is v1-only; everything else works "
    f"without it. Call `check_access` for details."
)


@dataclass(frozen=True)
class Settings:
    v2_client_id: str | None = None
    v2_client_secret: str | None = None
    v1_api_key: str | None = None
    profile: str = "parity"
    # Off unless someone said so. Separate from the profile because `operations` reads
    # as routine and can otherwise cause Skilljar to email hundreds of learners.
    may_contact_people: bool = False
    # Orange-line tools named one at a time (DEC-016). Deliberately NOT a profile:
    # a second grant in the same place as the first is one thing to edit.
    orange_allowed: frozenset[str] = frozenset()
    base_url: str = "https://api.skilljar.com"

    def __repr__(self) -> str:      # never let a credential reach a log line
        return (f"Settings(v2_client_id={'set' if self.v2_client_id else 'unset'}, "
                f"v2_client_secret={'set' if self.v2_client_secret else 'unset'}, "
                f"v1_api_key={'set' if self.v1_api_key else 'unset'}, "
                f"profile={self.profile!r}, "
                f"may_contact_people={self.may_contact_people}, "
                f"orange_allowed={sorted(self.orange_allowed)!r})")


ENV_FILE_VAR = "CSA_SKILLJAR_ENV_FILE"

# Our own prefix, so a file that is somebody's general-purpose `.env` cannot inject PATH,
# LD_PRELOAD or another service's key into this process. A convenience that imports
# arbitrary names is a privilege-escalation seam, not a convenience.
_OUR_PREFIX = "CSA_SKILLJAR_"


def _open_to_others(path: Path) -> bool:
    """Whether anyone but its owner can read or change the file. Always False on Windows, where these
    permission bits do not say."""
    return os.name == "posix" and bool(path.stat().st_mode & 0o066)


def env_with_file(env: Mapping[str, str]) -> Mapping[str, str]:
    """`env`, plus any `CSA_SKILLJAR_*` set in the file `CSA_SKILLJAR_ENV_FILE` names.

    The installers write the credential to an owner-only file and point the MCP
    registration at it by PATH, rather than baking values into the registration - so a
    rotation is one file edit instead of re-registering on every desktop. This is what
    makes that work. `scripts/mcp-launch.sh` implements the same contract for a
    developer checkout, but it is a repo script and is not shipped in the wheel, while
    the installers register the console script; without this the file was written,
    announced, and then silently ignored.

    Contract, matching `mcp-launch.sh` exactly:

    * **An already-set variable wins.** An override must not require editing the file.
    * **Parsed, never executed.** `source` would run the file, so a stray backtick in a
      secret becomes a command. This reads lines.
    * **Only `CSA_SKILLJAR_*`.** See `_OUR_PREFIX`.

    Returns `env` itself when the variable is unset, so the common path allocates
    nothing. Never raises: a credential problem must surface as a tool reporting its
    setup steps, not as a server that failed to start.
    """
    path = env.get(ENV_FILE_VAR)
    if not path:
        return env

    try:
        text = Path(path).read_text(encoding="utf-8")
        exposed = _open_to_others(Path(path))
    except OSError as e:
        # Named, not swallowed (ZD-1). The distinction matters: "you pointed me at a file
        # that is not there" and "I cannot read the file you pointed me at" have different
        # remedies. Chained cause, generic message - the path may itself be revealing.
        log.warning("%s was set but the file could not be read (%s); "
                    "continuing without it", ENV_FILE_VAR, type(e).__name__)
        return env

    if exposed:
        # A warning, not a refusal: refusing would turn a slip into "no credentials", and
        # the reason would be in a log nobody reads (#137).
        log.warning("the file %s names is open to other accounts on this machine; "
                    "run `chmod 600` on it", ENV_FILE_VAR)

    merged = dict(env)
    found = 0
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        if not key.startswith(_OUR_PREFIX):
            continue
        found += 1
        if key in env and env[key].strip():
            continue                    # already set wins
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        merged[key] = value

    if not found:
        # ZD-17. A file that yields nothing must not look identical to one that worked -
        # that is precisely how the installer's "credential installed" became a lie.
        log.warning("%s points at a file containing no %s* variables; "
                    "continuing without it", ENV_FILE_VAR, _OUR_PREFIX)
    return merged


def settings_from_env(env: Mapping[str, str]) -> Settings:
    return Settings(
        v2_client_id=env.get(V2_ID_VAR) or None,
        v2_client_secret=env.get(V2_SECRET_VAR) or None,
        v1_api_key=env.get(V1_KEY_VAR) or None,
        profile=env.get(PROFILE_VAR) or "parity",
        # Anything but an explicit true is false: a typo must not enable email.
        may_contact_people=(env.get(CONTACT_VAR) or "").strip().lower()
        in {"1", "true", "yes", "on"},
        orange_allowed=frozenset(
            t.strip() for t in (env.get(ORANGE_VAR) or "").split(",") if t.strip()),
    )


def policy_from_settings(s: Settings) -> Policy:
    """Raises ValueError for a profile name that does not exist."""
    return Policy.from_profile(s.profile, may_contact_people=s.may_contact_people,
                               orange_allowed=s.orange_allowed)


def presence_from_env(env: Mapping[str, str]) -> CredentialPresence:
    """Which credentials are present, computed from the environment's KEYS.

    Deliberately does not read any value, and deliberately does not go through
    `Settings`. The startup-warning path therefore has no data dependency on a secret
    at all - not the value, not a boolean derived from it. This is what finally
    satisfied CodeQL's `py/clear-text-logging-sensitive-data`, and it is also simply
    the more honest expression of the question being asked: *is the variable set?*
    """
    def _set(name: str) -> bool:
        value = env.get(name)
        return value is not None and value.strip() != ""

    return CredentialPresence(
        v2=_set(V2_ID_VAR) and _set(V2_SECRET_VAR),
        v1=_set(V1_KEY_VAR),
    )


@dataclass(frozen=True)
class CredentialPresence:
    """Which credentials are configured - and nothing else.

    Exists so the startup-warning path never receives an object that holds a secret.
    CodeQL flagged `py/clear-text-logging-sensitive-data` on the original design, where
    `Settings` flowed into `startup_warnings()` and its output was printed. No value was
    ever printed - the messages are built from constants - but nothing *structurally*
    prevented a later edit from interpolating one. Narrowing the input makes "a startup
    warning cannot contain a credential" a property of the types rather than of careful
    coding, which is a better answer than an inline suppression.
    """

    v2: bool
    v1: bool


def startup_warnings(presence: CredentialPresence) -> list[str]:
    """Tier 1: synchronous, zero network. Written to stderr by the CLI.

    Takes only booleans by design - see `CredentialPresence`.

    Tier 2 - actually validating the credential - happens in the background after
    `initialize` returns, because a blocking network call here turns a slow Skilljar
    into an opaque "server failed to start".
    """
    out: list[str] = []
    if not presence.v2:
        out.append(V2_MISSING_WARNING)
    if not presence.v1:
        out.append(V1_MISSING_WARNING)
    return out


_NO_V2 = (f"v2 credentials are not configured, so this tool cannot run. Set {V2_ID_VAR} and "
          f"{V2_SECRET_VAR} in your MCP client configuration and restart the server. Obtain "
          f"a v2 API client from the Skilljar Dashboard. Call `check_access` to see what is "
          f"currently available.")


class _NoV2Backend:
    """Stands in for v2 on an install that has only the v1 key.

    Every operation is refused with the remedy, so the v1 tools still work. It sits inside
    `PolicyBackend` like the real one, so the policy still answers first.
    """

    is_missing = True

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        raise exc.CredentialsMissing(_NO_V2)


class ClientProvider:
    """Callable returning a thread-local `SkilljarClient`. Resolves credentials lazily."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings; self._local = threading.local()

    def __call__(self) -> SkilljarClient:
        existing = getattr(self._local, "client", None)
        if existing is not None:
            return existing
        s = self._settings
        if not (s.v2_client_id and s.v2_client_secret) and not s.v1_api_key:
            raise exc.CredentialsMissing(
                f"{_NO_V2} Tools that use Skilljar's v1 API need {V1_KEY_VAR} instead.")
        policy = policy_from_settings(s)
        v2: Any = _NoV2Backend()
        if s.v2_client_id and s.v2_client_secret:
            v2 = V2Backend(V2Credentials(s.v2_client_id, s.v2_client_secret,
                                         base_url=s.base_url), base_url=s.base_url)
        backend = PolicyBackend(v2, policy)
        # The v1 backend is OPTIONAL and policy-wrapped with the SAME policy: one gate
        # table covers both APIs, so a capability cannot be gated in one and open in the
        # other. Absent, the v1-only tools raise a typed error naming the variable to
        # set - a v1 key is not needed for any of the v2 surface.
        v1 = None
        if s.v1_api_key:
            v1 = PolicyBackend(
                V1Backend(V1Credentials(s.v1_api_key), base_url=s.base_url), policy)
        client = SkilljarClient(backend, v1=v1)
        self._local.client = client
        return client

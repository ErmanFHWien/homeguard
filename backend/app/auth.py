"""Dashboard authentication: a single admin password and signed session cookies.

Dependency-light (stdlib hmac/secrets only). One admin password protects the
dashboard and the browser-facing API; the hub keeps its own API-key auth.

Config:
  HOMEGUARD_ADMIN_PASSWORD  the dashboard password. If unset, a random one is
                            generated per run and printed to the log, so the
                            dashboard is never left open by accident.
  HOMEGUARD_SECRET          key used to sign session cookies. If unset, a random
                            one is generated per run (sessions reset on restart).
"""
import hashlib
import hmac
import os
import secrets
import time

COOKIE = "hg_session"
SESSION_TTL = 12 * 3600  # seconds

SECRET = os.environ.get("HOMEGUARD_SECRET") or secrets.token_hex(32)

_pw = os.environ.get("HOMEGUARD_ADMIN_PASSWORD")
if not _pw:
    _pw = secrets.token_urlsafe(9)
    print(f"[auth] HOMEGUARD_ADMIN_PASSWORD not set -- generated one for this run: {_pw}",
          flush=True)
ADMIN_PASSWORD = _pw


def check_password(password: str) -> bool:
    """Constant-time password comparison."""
    return hmac.compare_digest(password or "", ADMIN_PASSWORD)


def make_token() -> str:
    """A signed session token: '<issued_at>.<hmac>'."""
    issued = str(int(time.time()))
    sig = hmac.new(SECRET.encode(), issued.encode(), hashlib.sha256).hexdigest()
    return f"{issued}.{sig}"


def valid_token(token: str | None) -> bool:
    """True if the token's signature checks out and it has not expired."""
    if not token or "." not in token:
        return False
    issued, sig = token.rsplit(".", 1)
    expected = hmac.new(SECRET.encode(), issued.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return False
    try:
        return (time.time() - int(issued)) < SESSION_TTL
    except ValueError:
        return False

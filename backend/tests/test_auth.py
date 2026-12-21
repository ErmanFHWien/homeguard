"""Auth + endpoint-protection tests. Run with: cd backend && pytest

Needs httpx for the TestClient (see requirements-dev.txt)."""
import os

# Must be set before importing the app, since auth reads these at import time.
os.environ["HOMEGUARD_ADMIN_PASSWORD"] = "testpass"
os.environ["HOMEGUARD_SECRET"] = "testsecret"
os.environ.setdefault("HOMEGUARD_DB", "/tmp/hg_auth_test.db")

from fastapi.testclient import TestClient  # noqa: E402

from app import auth  # noqa: E402
from app.main import app  # noqa: E402


def test_token_roundtrip():
    token = auth.make_token()
    assert auth.valid_token(token)
    assert not auth.valid_token("garbage")
    assert not auth.valid_token(token + "x")


def test_check_password():
    assert auth.check_password("testpass")
    assert not auth.check_password("wrong")


def test_api_requires_login():
    client = TestClient(app)
    assert client.get("/api/devices").status_code == 401
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_login_flow_opens_api():
    client = TestClient(app)
    assert client.post("/login", json={"password": "wrong"}).status_code == 401
    assert client.post("/login", json={"password": "testpass"}).status_code == 200
    # the session cookie is stored on the client -> protected endpoint now works
    assert client.get("/api/devices").status_code == 200


def test_rule_rejects_bad_action():
    client = TestClient(app)
    client.post("/login", json={"password": "testpass"})
    bad = client.post("/api/rules", json={"dest": "x.example", "action": "drop"})
    assert bad.status_code == 422  # Literal validation rejects it

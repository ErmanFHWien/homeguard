"""Tests for the /api/geo map-data endpoint. Run with: cd backend && pytest"""
import os

os.environ.setdefault("HOMEGUARD_ADMIN_PASSWORD", "testpass")
os.environ.setdefault("HOMEGUARD_SECRET", "testsecret")
os.environ.setdefault("HOMEGUARD_DB", "/tmp/hg_geo_test.db")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def test_geo_requires_login():
    assert TestClient(app).get("/api/geo").status_code == 401


def test_geo_returns_list():
    client = TestClient(app)
    client.post("/login", json={"password": os.environ["HOMEGUARD_ADMIN_PASSWORD"]})
    r = client.get("/api/geo")
    assert r.status_code == 200 and isinstance(r.json(), list)

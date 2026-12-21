"""Tests for the push-notification helper. Run with: cd backend && pytest"""
from app import notify


def test_disabled_without_topic(monkeypatch):
    monkeypatch.setattr(notify, "NTFY_TOPIC", "")
    assert notify.enabled() is False
    # No topic -> no network call, returns False.
    assert notify.send_push("t", "m", "hoch") is False


def test_enabled_flag(monkeypatch):
    monkeypatch.setattr(notify, "NTFY_TOPIC", "my-topic")
    assert notify.enabled() is True

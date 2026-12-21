"""Tests for offline device recognition."""
from app.identify import identify


def test_tv_by_destination():
    assert identify("aa:bb:cc:00:00:02", ["api.netflix.com"])["type"] == "tv"


def test_vacuum_by_destination():
    r = identify("de:ad:be:ef:00:01", ["prod.iot.irobot.com"])
    assert r["type"] == "vacuum" and r["vendor"] == "iRobot"


def test_smarthome_tuya():
    assert identify("aa:bb:cc:00:00:01", ["cloud.tuya.com"])["type"] == "smarthome"


def test_vendor_from_oui_only():
    r = identify("00:17:88:11:22:33", [])
    assert r["vendor"] == "Philips Hue" and r["type"] == "light"


def test_unknown():
    assert identify("12:34:56:78:9a:bc", ["8.8.8.8"])["type"] == "unknown"


def test_destination_overrides_label_icon():
    r = identify("aa:bb:cc:00:00:03", ["avs-alexa-7-na.amazon.com"])
    assert r["type"] == "speaker" and r["icon"] and r["label"]

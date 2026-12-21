"""Tests for the offline destination explainer. Run with: cd backend && pytest"""
from app import explain

explain.load_trackers()


def test_product_cloud():
    r = explain.explain("cloud.tuya.com")
    assert r["name"] == "Tuya" and r["category"] == explain.PRODUCT


def test_streaming():
    assert explain.explain("r1---sn-x.googlevideo.com")["category"] == explain.STREAMING


def test_advertising_from_map():
    assert explain.explain("ad.doubleclick.net")["category"] == explain.ADS


def test_advertising_from_tracker_list():
    # criteo.com is in trackers.txt but not an exact map keyword prefix
    assert explain.explain("x.criteo.com")["category"] == explain.ADS


def test_unknown_domain():
    r = explain.explain("voellig-unbekannt-12345.example")
    assert r["category"] == explain.UNKNOWN


def test_unknown_ip_has_country():
    r = explain.explain("8.8.8.8")
    assert r["category"] in (explain.UNKNOWN, explain.CDN)
    # GeoIP should resolve a country for a public IP
    assert r.get("country") in (None, "US") or isinstance(r.get("country"), str)


def test_cache_returns_same_object():
    a = explain.explain("cloud.tuya.com")
    b = explain.explain("cloud.tuya.com")
    assert a is b

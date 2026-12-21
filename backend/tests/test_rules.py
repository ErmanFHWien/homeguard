"""Unit tests for the analysis rules. Run with: cd backend && pytest"""
from app import analysis

DEVICE = {"id": 1, "learning": 0}


def test_blocklist_hit(monkeypatch):
    monkeypatch.setattr(analysis, "_blocklist", {"malware-c2.example"})
    hit = analysis.rule_blocklist({}, "malware-c2.example", DEVICE, True)
    assert hit and hit[0] == "hoch"
    assert analysis.rule_blocklist({}, "harmlos.example", DEVICE, True) is None


def test_volume_spike():
    big = {"bytes_out": analysis.VOLUME_BYTES + 1}
    hit = analysis.rule_volume(big, "backup.example", DEVICE, True)
    assert hit and hit[0] == "mittel"
    assert analysis.rule_volume({"bytes_out": 100}, "backup.example", DEVICE, True) is None


def test_geoip_new_country(monkeypatch):
    analysis._seen_countries.clear()
    codes = iter(["US", "CN"])  # first = home country, second = new country
    monkeypatch.setattr(analysis, "_country", lambda ip: next(codes))
    dev = {"id": 42, "learning": 0}
    assert analysis.rule_geoip({"dest_ip": "8.8.8.8"}, "a", dev, True) is None
    hit = analysis.rule_geoip({"dest_ip": "114.114.114.114"}, "b", dev, True)
    assert hit and hit[0] == "mittel" and "CN" in hit[1]


def test_geoip_no_ip():
    assert analysis.rule_geoip({}, "a", DEVICE, True) is None


def test_new_destination():
    hit = analysis.rule_new_destination({}, "neu.example", DEVICE, True)
    assert hit and hit[0] == "niedrig"

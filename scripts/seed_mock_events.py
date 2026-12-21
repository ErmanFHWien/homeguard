#!/usr/bin/env python3
"""Drive the backend with synthetic events so the whole pipeline can be demoed
without root or a real network -- useful for tests and the presentation.

Run the backend with a short learning window first, e.g.:
    HOMEGUARD_LEARN_SECONDS=4 uvicorn app.main:app
Then:
    python scripts/seed_mock_events.py
You should see two normal devices appear, then two alerts (a new destination and
a blocklisted one)."""
import json
import os
import time
import urllib.request

SERVER = os.environ.get("HOMEGUARD_SERVER", "http://localhost:8000").rstrip("/")
API_KEY = os.environ.get("HOMEGUARD_API_KEY", "demo-hub-key")
LEARN = int(os.environ.get("HOMEGUARD_LEARN_SECONDS", "4"))


def send(events):
    req = urllib.request.Request(
        f"{SERVER}/api/events",
        data=json.dumps({"source_id": "hub-01", "events": events}).encode(),
        headers={"Content-Type": "application/json", "X-API-Key": API_KEY},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read())


CAMERA = "aa:bb:cc:00:00:01"
TV = "aa:bb:cc:00:00:02"
VACUUM = "aa:bb:cc:00:00:03"
SPEAKER = "aa:bb:cc:00:00:04"

print("1) Lernphase: normales Verhalten senden…")
for _ in range(3):
    print("  ", send([
        {"mac": CAMERA, "dest_domain": "cloud.tuya.com", "dest_port": 443, "bytes_out": 1200},
        {"mac": TV, "dest_domain": "api.netflix.com", "dest_port": 443, "bytes_out": 5000},
        {"mac": VACUUM, "dest_domain": "prod.iot.irobot.com", "dest_port": 443, "bytes_out": 800},
        {"mac": SPEAKER, "dest_domain": "avs-alexa-7-na.amazon.com", "dest_port": 443, "bytes_out": 2000},
    ]))
    time.sleep(1)

print(f"2) Lernphase abwarten ({LEARN + 1}s)…")
time.sleep(LEARN + 1)

print("3) Auffälligkeiten senden…")
print("  neu: ", send([
    {"mac": CAMERA, "dest_domain": "unknown-server.cn", "dest_port": 443, "bytes_out": 8000},
]))
print("  blockliste: ", send([
    {"mac": CAMERA, "dest_domain": "malware-c2.example", "dest_port": 443, "bytes_out": 400},
]))
print("  volumen: ", send([
    {"mac": CAMERA, "dest_domain": "backup.example", "dest_port": 443, "bytes_out": 60_000_000},
]))
# Real IPs in two countries -> the second country triggers a new-country alert.
print("  land US: ", send([
    {"mac": CAMERA, "dest_ip": "8.8.8.8", "dest_port": 443, "bytes_out": 500},
]))
print("  land CN: ", send([
    {"mac": CAMERA, "dest_ip": "114.114.114.114", "dest_port": 443, "bytes_out": 500},
]))
print("\nFertig. Dashboard öffnen:", SERVER)

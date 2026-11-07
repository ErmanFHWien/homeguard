#!/usr/bin/env python3
"""HomeGuard hub: capture traffic and report metadata to the central server.

Watches the hub's network interface, maps destination IPs to domain names from
observed DNS answers, and sends batched events (device MAC -> destination) to
the backend. It also polls the backend for block/allow commands and applies
them via blocker.py.

Needs root (raw sockets). Without root or scapy, use scripts/seed_mock_events.py
to drive the backend with synthetic events instead.

Env:
  HOMEGUARD_IFACE    interface to watch        (default: eth0)
  HOMEGUARD_SERVER   backend base URL          (default: http://localhost:8000)
  HOMEGUARD_API_KEY  hub API key               (default: demo-hub-key)
  HOMEGUARD_SOURCE   this hub's source id       (default: hub-01)
"""
import ipaddress
import os
import threading
import time
import urllib.request
import json

IFACE = os.environ.get("HOMEGUARD_IFACE", "eth0")
SERVER = os.environ.get("HOMEGUARD_SERVER", "http://localhost:8000").rstrip("/")
API_KEY = os.environ.get("HOMEGUARD_API_KEY", "demo-hub-key")
SOURCE = os.environ.get("HOMEGUARD_SOURCE", "hub-01")

ip_to_name: dict[str, str] = {}
buffer: list[dict] = []
_lock = threading.Lock()


def is_public(ip: str) -> bool:
    a = ipaddress.ip_address(ip)
    return not (a.is_private or a.is_multicast or a.is_loopback
                or a.is_link_local or a.is_reserved)


def post(path: str, payload: dict) -> dict:
    req = urllib.request.Request(
        f"{SERVER}{path}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "X-API-Key": API_KEY},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read())


def get(path: str) -> dict:
    req = urllib.request.Request(f"{SERVER}{path}", headers={"X-API-Key": API_KEY})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read())


def flush_loop():
    """Send buffered events to the backend every 5 seconds (SRS FR-04)."""
    while True:
        time.sleep(5)
        with _lock:
            batch, buffer[:] = buffer[:], []
        if batch:
            try:
                post("/api/events", {"source_id": SOURCE, "events": batch})
            except Exception as e:
                print(f"[warn] send failed: {e}", flush=True)


def command_loop():
    """Poll for block/allow rules and apply them locally (SRS FR-13)."""
    import blocker
    while True:
        time.sleep(10)
        try:
            for cmd in get(f"/api/sources/{SOURCE}/commands")["commands"]:
                if cmd["action"] == "block":
                    blocker.block(cmd["dest"])
                elif cmd["action"] == "allow":
                    blocker.allow(cmd["dest"])
        except Exception as e:
            print(f"[warn] command poll failed: {e}", flush=True)


def handle(pkt):
    from scapy.all import DNS, IP, Ether
    if not (pkt.haslayer(IP) and pkt.haslayer(Ether)):
        return
    if pkt.haslayer(DNS) and pkt[DNS].ancount:
        for rr in pkt[DNS].an:
            if getattr(rr, "type", None) == 1:
                ip_to_name[str(rr.rdata)] = rr.rrname.decode().rstrip(".")
    src, dst = pkt[IP].src, pkt[IP].dst
    if not (ipaddress.ip_address(src).is_private and is_public(dst)):
        return
    ev = {
        "mac": pkt[Ether].src,
        "dest_domain": ip_to_name.get(dst),
        "dest_ip": dst,
        "dest_port": int(pkt.dport) if hasattr(pkt, "dport") else None,
        "bytes_out": len(pkt),
    }
    with _lock:
        buffer.append(ev)


def main():
    from scapy.all import sniff
    print(f"HomeGuard hub on {IFACE} -> {SERVER}", flush=True)
    threading.Thread(target=flush_loop, daemon=True).start()
    threading.Thread(target=command_loop, daemon=True).start()
    sniff(iface=IFACE, prn=handle, store=False, filter="ip")


if __name__ == "__main__":
    main()

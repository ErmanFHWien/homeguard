"""The analysis engine: turns raw connection events into alerts.

Each check is a small function with the same shape (event + context -> reason or
None). Adding a new rule means adding one function and listing it in RULES --
no change to the rest (see NFR-10 'Wartbarkeit' in the SRS)."""
import os
import time

from . import db

# Learning window per device, in seconds. Default 24 h (SRS FR-05 / FR-07).
LEARN_SECONDS = int(os.environ.get("HOMEGUARD_LEARN_SECONDS", str(24 * 3600)))

_blocklist: set[str] = set()


def load_blocklist() -> None:
    """Load known-bad domains from blocklist.txt (one per line, # = comment)."""
    _blocklist.clear()
    path = os.path.join(os.path.dirname(__file__), "blocklist.txt")
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                line = line.strip().lower()
                if line and not line.startswith("#"):
                    _blocklist.add(line)


def _matches_blocklist(dest: str) -> bool:
    dest = dest.lower()
    return any(dest == b or dest.endswith("." + b) for b in _blocklist)


# --- individual rules --------------------------------------------------------

def rule_blocklist(dest: str, device, is_new: bool) -> tuple[str, str] | None:
    if _matches_blocklist(dest):
        return ("hoch", f"{dest} steht auf der Blockliste bekannter Schad-Server")
    return None


def rule_new_destination(dest: str, device, is_new: bool) -> tuple[str, str] | None:
    if is_new and not device["learning"]:
        return ("niedrig", f"{dest} ist ein neues, bisher ungesehenes Ziel")
    return None


# Order matters: the first rule that fires wins (highest severity first).
RULES = [rule_blocklist, rule_new_destination]


def device_for(mac: str) -> dict:
    """Find or create the device for a MAC address."""
    now = time.time()
    rows = db.query("SELECT * FROM devices WHERE mac = ?", (mac,))
    if rows:
        d = dict(rows[0])
        # Leave the learning phase once the window has passed.
        if d["learning"] and now - d["first_seen"] > LEARN_SECONDS:
            db.execute("UPDATE devices SET learning = 0 WHERE id = ?", (d["id"],))
            d["learning"] = 0
        db.execute("UPDATE devices SET last_seen = ? WHERE id = ?", (now, d["id"]))
        return d
    dev_id = db.execute(
        "INSERT INTO devices (mac, name, first_seen, last_seen) VALUES (?,?,?,?)",
        (mac, mac, now, now),
    )
    return dict(db.query("SELECT * FROM devices WHERE id = ?", (dev_id,))[0])


def process_event(ev: dict) -> dict | None:
    """Store one connection event and return an alert dict if one was raised."""
    now = time.time()
    device = device_for(ev["mac"])
    dest = ev.get("dest_domain") or ev.get("dest_ip") or "unbekannt"
    port = ev.get("dest_port")
    nbytes = int(ev.get("bytes_out") or 0)

    # Upsert the connection record (dedupe: one row per device+dest).
    existing = db.query(
        "SELECT * FROM connections WHERE device_id = ? AND dest = ?",
        (device["id"], dest),
    )
    if existing:
        db.execute(
            "UPDATE connections SET bytes = bytes + ?, count = count + 1, last_seen = ? "
            "WHERE id = ?",
            (nbytes, now, existing[0]["id"]),
        )
    else:
        db.execute(
            "INSERT INTO connections (device_id, dest, port, bytes, count, first_seen, last_seen) "
            "VALUES (?,?,?,?,1,?,?)",
            (device["id"], dest, port, nbytes, now, now),
        )

    known = bool(db.query(
        "SELECT 1 FROM baseline WHERE device_id = ? AND dest = ?",
        (device["id"], dest),
    ))

    # During the learning phase, everything is recorded as normal.
    if device["learning"]:
        if not known:
            db.execute(
                "INSERT OR IGNORE INTO baseline (device_id, dest) VALUES (?,?)",
                (device["id"], dest),
            )
        return None

    if known:
        return None

    # New destination after learning -> run the rules.
    severity, reason = "niedrig", f"{dest} ist ein neues Ziel"
    for rule in RULES:
        result = rule(dest, device, is_new=True)
        if result:
            severity, reason = result
            break

    # Add to baseline so the same destination is not reported again.
    db.execute("INSERT OR IGNORE INTO baseline (device_id, dest) VALUES (?,?)",
               (device["id"], dest))

    # Dedupe: skip if an open alert already exists for this device+dest.
    if db.query(
        "SELECT 1 FROM alerts WHERE device_id = ? AND dest = ? AND status = 'open'",
        (device["id"], dest),
    ):
        return None

    alert_id = db.execute(
        "INSERT INTO alerts (device_id, dest, reason, severity, status, created_at) "
        "VALUES (?,?,?,?, 'open', ?)",
        (device["id"], dest, reason, severity, now),
    )
    return dict(db.query("SELECT * FROM alerts WHERE id = ?", (alert_id,))[0])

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


# --- configuration for the extra rules ---------------------------------------

# Upload size (bytes) above which a single connection counts as a volume spike.
VOLUME_BYTES = int(os.environ.get("HOMEGUARD_VOLUME_BYTES", str(50_000_000)))  # 50 MB

_geo = None
_seen_countries: dict[int, set[str]] = {}  # device_id -> country codes seen so far


def _country(ip: str | None) -> str | None:
    """ISO country code for an IP (e.g. 'US', 'CN'), or None. A safe no-op when the
    GeoIP library or its data is unavailable, so a rule never breaks the pipeline."""
    global _geo
    if not ip:
        return None
    if _geo is None:
        try:
            from geoip2fast import GeoIP2Fast
            _geo = GeoIP2Fast()
        except Exception as e:  # library missing or data not loadable
            print(f"[geoip] disabled: {e}", flush=True)
            _geo = False
    if not _geo:
        return None
    try:
        code = _geo.lookup(ip).country_code
        return code if code and code not in ("--", "") else None
    except Exception:
        return None


# --- individual rules --------------------------------------------------------
# Each rule has the shape (event, destination, device, is_new) -> (severity, reason) | None.

def rule_blocklist(ev, dest, device, is_new):
    if _matches_blocklist(dest):
        return ("hoch", f"{dest} steht auf der Blockliste bekannter Schad-Server")
    return None


def rule_geoip(ev, dest, device, is_new):
    """Alert when a device reaches a country it has not contacted before (SRS FR-16)."""
    country = _country(ev.get("dest_ip"))
    if not country:
        return None
    seen = _seen_countries.setdefault(device["id"], set())
    first_ever = not seen
    is_new_country = country not in seen
    seen.add(country)
    if first_ever or not is_new_country:
        return None  # first country establishes "normal"; a known country is fine
    return ("mittel", f"{dest} liegt in einem neuen Land ({country})")


def rule_volume(ev, dest, device, is_new):
    """Alert on an unusually large upload to a destination (SRS FR-17)."""
    nbytes = int(ev.get("bytes_out") or 0)
    if nbytes >= VOLUME_BYTES:
        return ("mittel", f"{dest} erhielt ungewoehnlich viele Daten ({nbytes / 1_000_000:.0f} MB)")
    return None


def rule_new_destination(ev, dest, device, is_new):
    if is_new and not device["learning"]:
        return ("niedrig", f"{dest} ist ein neues, bisher ungesehenes Ziel")
    return None


# Order matters: the first rule that fires wins (highest severity first).
RULES = [rule_blocklist, rule_geoip, rule_volume, rule_new_destination]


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
    country = _country(ev.get("dest_ip"))  # ISO code for the world map, if resolvable

    # Upsert the connection record (dedupe: one row per device+dest).
    existing = db.query(
        "SELECT * FROM connections WHERE device_id = ? AND dest = ?",
        (device["id"], dest),
    )
    if existing:
        db.execute(
            "UPDATE connections SET bytes = bytes + ?, count = count + 1, last_seen = ?, "
            "country = COALESCE(country, ?) WHERE id = ?",
            (nbytes, now, country, existing[0]["id"]),
        )
    else:
        db.execute(
            "INSERT INTO connections (device_id, dest, port, bytes, count, country, first_seen, last_seen) "
            "VALUES (?,?,?,?,1,?,?,?)",
            (device["id"], dest, port, nbytes, country, now, now),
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
        result = rule(ev, dest, device, is_new=True)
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

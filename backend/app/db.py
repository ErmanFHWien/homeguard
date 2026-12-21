"""SQLite storage for HomeGuard. Uses the stdlib sqlite3 driver so the
backend needs no database server during development."""
import os
import sqlite3
import threading
import time

DB_PATH = os.environ.get("HOMEGUARD_DB", "homeguard.db")

_lock = threading.Lock()
_conn: sqlite3.Connection | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    id         TEXT PRIMARY KEY,
    type       TEXT NOT NULL,            -- 'hub' | 'agent'
    name       TEXT,
    api_key    TEXT NOT NULL,
    last_seen  REAL
);
CREATE TABLE IF NOT EXISTS devices (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    mac        TEXT UNIQUE NOT NULL,
    name       TEXT,
    first_seen REAL NOT NULL,
    last_seen  REAL NOT NULL,
    learning   INTEGER NOT NULL DEFAULT 1,
    blocked    INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS connections (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id  INTEGER NOT NULL,
    dest       TEXT NOT NULL,            -- domain name, or IP if unknown
    port       INTEGER,
    bytes      INTEGER NOT NULL DEFAULT 0,
    count      INTEGER NOT NULL DEFAULT 0,
    country    TEXT,                     -- ISO code of the destination, if known
    first_seen REAL NOT NULL,
    last_seen  REAL NOT NULL,
    UNIQUE(device_id, dest)
);
CREATE TABLE IF NOT EXISTS baseline (
    device_id  INTEGER NOT NULL,
    dest       TEXT NOT NULL,
    PRIMARY KEY(device_id, dest)
);
CREATE TABLE IF NOT EXISTS alerts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id  INTEGER NOT NULL,
    dest       TEXT NOT NULL,
    reason     TEXT NOT NULL,
    severity   TEXT NOT NULL,            -- 'low' | 'medium' | 'high'
    status     TEXT NOT NULL DEFAULT 'open',  -- open | acknowledged | blocked | allowed
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS rules (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id  INTEGER,                  -- NULL = applies to every device
    dest       TEXT NOT NULL,
    action     TEXT NOT NULL,            -- 'block' | 'allow'
    delivered  INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
"""


def connect() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.executescript(SCHEMA)
        _conn.commit()
        _migrate(_conn)
    return _conn


def _migrate(conn: sqlite3.Connection) -> None:
    """Add columns that may be missing on a database created by an older version."""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(connections)").fetchall()]
    if "country" not in cols:
        conn.execute("ALTER TABLE connections ADD COLUMN country TEXT")
        conn.commit()


def query(sql: str, args: tuple = ()) -> list[sqlite3.Row]:
    with _lock:
        cur = connect().execute(sql, args)
        return cur.fetchall()


def execute(sql: str, args: tuple = ()) -> int:
    with _lock:
        conn = connect()
        cur = conn.execute(sql, args)
        conn.commit()
        return cur.lastrowid


def ensure_demo_source() -> str:
    """Make sure a default hub API key exists so the demo works out of the box."""
    key = os.environ.get("HOMEGUARD_API_KEY", "demo-hub-key")
    rows = query("SELECT id FROM sources WHERE api_key = ?", (key,))
    if not rows:
        execute(
            "INSERT INTO sources (id, type, name, api_key, last_seen) VALUES (?,?,?,?,?)",
            ("hub-01", "hub", "Demo-Hub", key, time.time()),
        )
    return key

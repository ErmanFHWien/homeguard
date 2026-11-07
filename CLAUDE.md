# HomeGuard — project context for Claude Code

HomeGuard is a home-network security monitor and a software-engineering semester
project (FH Campus Wien, 3-person team, ~3 months). It shows which servers smart
devices talk to, learns what is normal, alerts on anomalies, and can block them.
Only metadata is handled (device, destination, bytes, time) — never packet
contents.

## Architecture

```
Smart devices ──(hub Wi-Fi)──► hub/capture.py ──POST /api/events──► backend
                                                                       │
                              dashboard (browser) ◄──WS /ws/alerts─────┤
                                                                       │
                              hub ◄──GET /commands── block/allow rules ┘
```

- `backend/app/main.py` — FastAPI: ingest, read API, dashboard, WebSocket.
- `backend/app/db.py` — SQLite schema + tiny query helpers (stdlib sqlite3, no ORM).
- `backend/app/analysis.py` — baseline learning + pluggable rules (see `RULES`).
- `hub/capture.py` — scapy capture; batches events; polls for commands.
- `hub/blocker.py` — nftables wrapper; no-ops when not root (safe in dev).
- `scripts/seed_mock_events.py` — drives the pipeline without root (tests/demo).
- `packaging/` — `.deb` build + systemd unit for the hub.

## How it works

1. Each event = one device (MAC) contacting one destination (domain or IP) + bytes.
2. During a per-device learning window (`HOMEGUARD_LEARN_SECONDS`, default 24 h)
   every destination is recorded as baseline.
3. After learning, a new destination runs the rule chain. First match wins:
   blocklist hit → `hoch`, otherwise new destination → `niedrig`.
4. Alerts are deduped per (device, destination). New alerts are pushed over the
   WebSocket to the dashboard.
5. "Block"/"Allow" in the dashboard writes a rule; the hub polls `/commands`,
   applies it with nftables, and "Allow" adds the destination to the baseline.

## Conventions

- Python 3.12. Keep the backend dependency-light (FastAPI + Jinja + stdlib).
- UI text and alert reasons are German; code, comments and identifiers English.
- Add an analysis rule by writing one function in `analysis.py` and appending it
  to `RULES` — do not touch the ingest path (SRS NFR-10 maintainability).
- Store metadata only; never log or persist packet payloads (SRS NFR-01).

## Run

```bash
# backend (fast learning window for a demo)
cd backend && pip install -r requirements.txt
HOMEGUARD_LEARN_SECONDS=4 uvicorn app.main:app --reload
# drive it
HOMEGUARD_LEARN_SECONDS=4 python scripts/seed_mock_events.py
# dashboard: http://localhost:8000
```

## Roadmap (next, by MoSCoW)

- Should: push notifications (ntfy), GeoIP country rule, volume-spike rule,
  device rename, hub-offline alert, dashboard login (currently open).
- Could: Linux agent (per-app visibility), weekly per-device report.

## Status

Must-core vertical slice works end to end (capture → store → learn → alert →
dashboard → block). Auth, GeoIP, and push are stubs/TODO.

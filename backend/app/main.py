"""HomeGuard central server.

Receives events from the hub, stores them, runs the analysis engine, serves the
dashboard and pushes live alerts over a WebSocket. Blocking rules are handed
back to the hub when it polls GET /api/sources/{id}/commands."""
import asyncio
import os
import time
from typing import Literal

from fastapi import (Depends, FastAPI, Header, HTTPException, Request, WebSocket,
                     WebSocketDisconnect)
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from . import analysis, auth, db, explain, identify, notify

HERE = os.path.dirname(__file__)
app = FastAPI(title="HomeGuard")
app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(HERE, "templates"))


# --- security headers (sent on every response) -------------------------------

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'self'; connect-src 'self'; img-src 'self' data:; "
        "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    ),
}


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    resp = await call_next(request)
    for key, value in SECURITY_HEADERS.items():
        resp.headers.setdefault(key, value)
    return resp


# --- models ------------------------------------------------------------------

class Event(BaseModel):
    mac: str
    dest_domain: str | None = None
    dest_ip: str | None = None
    dest_port: int | None = None
    bytes_out: int | None = 0


class EventBatch(BaseModel):
    source_id: str
    events: list[Event]


class RuleIn(BaseModel):
    device_id: int | None = None
    dest: str
    action: Literal["block", "allow"] = "block"


# --- live alert push ---------------------------------------------------------

class Hub:
    def __init__(self):
        self.clients: set[WebSocket] = set()

    async def broadcast(self, message: dict):
        dead = set()
        for ws in self.clients:
            try:
                await ws.send_json(message)
            except Exception:
                dead.add(ws)
        self.clients -= dead


ws_hub = Hub()


@app.on_event("startup")
def startup():
    db.connect()
    if db.ensure_demo_source() == "demo-hub-key":
        print("[warn] HOMEGUARD_API_KEY not set -- using the insecure default "
              "'demo-hub-key'. Set a strong key before any real deployment.", flush=True)
    analysis.load_blocklist()
    explain.load_trackers()


def check_key(api_key: str | None):
    if not api_key:
        raise HTTPException(401, "Missing X-API-Key")
    rows = db.query("SELECT id FROM sources WHERE api_key = ?", (api_key,))
    if not rows:
        raise HTTPException(403, "Unknown API key")
    db.execute("UPDATE sources SET last_seen = ? WHERE api_key = ?", (time.time(), api_key))
    return rows[0]["id"]


# --- dashboard authentication ------------------------------------------------

def require_login(request: Request):
    """Dependency: reject browser-facing API calls without a valid session."""
    if not auth.valid_token(request.cookies.get(auth.COOKIE)):
        raise HTTPException(status_code=401, detail="Login required")


class LoginIn(BaseModel):
    password: str


_login_hits: dict[str, list[float]] = {}


def _login_allowed(ip: str) -> bool:
    """Simple in-memory throttle: at most 10 attempts per IP per minute."""
    now = time.time()
    hits = [t for t in _login_hits.get(ip, []) if now - t < 60]
    hits.append(now)
    _login_hits[ip] = hits
    return len(hits) <= 10


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html")


@app.post("/login")
def login(request: Request, body: LoginIn):
    ip = request.client.host if request.client else "unknown"
    if not _login_allowed(ip):
        raise HTTPException(status_code=429, detail="Zu viele Versuche")
    if not auth.check_password(body.password):
        raise HTTPException(status_code=401, detail="Falsches Passwort")
    resp = JSONResponse({"ok": True})
    resp.set_cookie(auth.COOKIE, auth.make_token(), httponly=True,
                    samesite="lax", max_age=auth.SESSION_TTL)
    return resp


@app.get("/logout")
def logout():
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie(auth.COOKIE)
    return resp


# --- ingest ------------------------------------------------------------------

@app.post("/api/events")
async def post_events(batch: EventBatch, x_api_key: str | None = Header(default=None)):
    check_key(x_api_key)
    new_alerts = []
    for ev in batch.events:
        alert = analysis.process_event(ev.model_dump())
        if alert:
            new_alerts.append(alert)
    for alert in new_alerts:
        view = _alert_view(alert)
        await ws_hub.broadcast({"type": "alert", "alert": view})
        # Push medium/high alerts to the phone (SRS FR-26); fire-and-forget so a
        # slow push never delays the hub's request.
        if alert["severity"] in ("mittel", "hoch"):
            asyncio.create_task(asyncio.to_thread(
                notify.send_push,
                f"HomeGuard Alarm ({alert['severity']})",
                f"{view['device_name']} -> {alert['dest']}: {alert['reason']}",
                alert["severity"],
            ))
    return {"accepted": len(batch.events), "alerts": len(new_alerts)}


# --- read API ----------------------------------------------------------------

def _alert_view(a: dict) -> dict:
    dev = db.query("SELECT name, mac FROM devices WHERE id = ?", (a["device_id"],))
    name = dev[0]["name"] if dev else "?"
    return {**a, "device_name": name}


@app.get("/api/devices")
def get_devices(_: None = Depends(require_login)):
    rows = db.query("SELECT * FROM devices ORDER BY last_seen DESC")
    out = []
    for r in rows:
        d = dict(r)
        conns = db.query(
            "SELECT dest FROM connections WHERE device_id = ? ORDER BY count DESC LIMIT 60",
            (r["id"],),
        )
        d["connections"] = db.query(
            "SELECT COUNT(*) AS n FROM connections WHERE device_id = ?", (r["id"],)
        )[0]["n"]
        d["status"] = (
            "blockiert" if d["blocked"] else "lernt" if d["learning"] else "aktiv"
        )
        d["kind"] = identify.identify(d["mac"], [c["dest"] for c in conns])
        out.append(d)
    return out


@app.get("/api/devices/{device_id}/connections")
def get_connections(device_id: int, _: None = Depends(require_login)):
    return [dict(r) for r in db.query(
        "SELECT dest, port, bytes, count, last_seen FROM connections "
        "WHERE device_id = ? ORDER BY last_seen DESC", (device_id,)
    )]


@app.get("/api/geo")
def get_geo(_: None = Depends(require_login)):
    """Connection counts per destination country, for the world map."""
    rows = db.query(
        "SELECT country, COUNT(*) AS n, SUM(bytes) AS bytes FROM connections "
        "WHERE country IS NOT NULL GROUP BY country ORDER BY n DESC", ()
    )
    return [dict(r) for r in rows]


@app.get("/api/geo/{country}")
def get_geo_country(country: str, _: None = Depends(require_login)):
    """The individual destinations behind one country, for the map detail panel."""
    rows = db.query(
        "SELECT dest, SUM(bytes) AS bytes, SUM(count) AS count FROM connections "
        "WHERE country = ? GROUP BY dest ORDER BY count DESC, bytes DESC LIMIT 100",
        (country,),
    )
    return [dict(r) for r in rows]


@app.get("/api/explain")
def api_explain(dest: str, _: None = Depends(require_login)):
    """Plain-language note about a destination (offline, keyless)."""
    return explain.explain(dest)


@app.get("/api/alerts")
def get_alerts(status: str = "open", _: None = Depends(require_login)):
    rows = db.query(
        "SELECT * FROM alerts WHERE status = ? ORDER BY created_at DESC", (status,)
    )
    return [_alert_view(dict(r)) for r in rows]


class AlertPatch(BaseModel):
    status: Literal["open", "acknowledged", "blocked", "allowed"]


@app.patch("/api/alerts/{alert_id}")
def patch_alert(alert_id: int, patch: AlertPatch, _: None = Depends(require_login)):
    db.execute("UPDATE alerts SET status = ? WHERE id = ?", (patch.status, alert_id))
    return {"ok": True}


@app.post("/api/rules")
def post_rule(rule: RuleIn, _: None = Depends(require_login)):
    db.execute(
        "INSERT INTO rules (device_id, dest, action, created_at) VALUES (?,?,?,?)",
        (rule.device_id, rule.dest, rule.action, time.time()),
    )
    if rule.action == "block" and rule.device_id:
        db.execute("UPDATE devices SET blocked = 1 WHERE id = ?", (rule.device_id,))
    if rule.action == "allow" and rule.device_id:
        db.execute("INSERT OR IGNORE INTO baseline (device_id, dest) VALUES (?,?)",
                   (rule.device_id, rule.dest))
        db.execute(
            "UPDATE alerts SET status = 'allowed' WHERE device_id = ? AND dest = ?",
            (rule.device_id, rule.dest),
        )
    return {"ok": True}


@app.get("/api/sources/{source_id}/commands")
def get_commands(source_id: str, x_api_key: str | None = Header(default=None)):
    """The hub polls this to pick up pending block/allow rules and apply them."""
    check_key(x_api_key)
    rows = db.query("SELECT * FROM rules WHERE delivered = 0 ORDER BY created_at", ())
    cmds = [dict(r) for r in rows]
    for r in rows:
        db.execute("UPDATE rules SET delivered = 1 WHERE id = ?", (r["id"],))
    return {"commands": cmds}


# --- dashboard ---------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    if not auth.valid_token(request.cookies.get(auth.COOKIE)):
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse(
        request, "dashboard.html",
        {"home_country": os.environ.get("HOMEGUARD_HOME_COUNTRY", "AT")},
    )


@app.websocket("/ws/alerts")
async def ws_alerts(ws: WebSocket):
    if not auth.valid_token(ws.cookies.get(auth.COOKIE)):
        await ws.close(code=1008)
        return
    await ws.accept()
    ws_hub.clients.add(ws)
    try:
        while True:
            await ws.receive_text()  # keep the connection open
    except WebSocketDisconnect:
        ws_hub.clients.discard(ws)

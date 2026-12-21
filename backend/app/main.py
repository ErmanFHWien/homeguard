"""HomeGuard central server.

Receives events from the hub, stores them, runs the analysis engine, serves the
dashboard and pushes live alerts over a WebSocket. Blocking rules are handed
back to the hub when it polls GET /api/sources/{id}/commands."""
import asyncio
import os
import time

from fastapi import FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from . import analysis, db, notify

HERE = os.path.dirname(__file__)
app = FastAPI(title="HomeGuard")
app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(HERE, "templates"))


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
    action: str = "block"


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
    db.ensure_demo_source()
    analysis.load_blocklist()


def check_key(api_key: str | None):
    if not api_key:
        raise HTTPException(401, "Missing X-API-Key")
    rows = db.query("SELECT id FROM sources WHERE api_key = ?", (api_key,))
    if not rows:
        raise HTTPException(403, "Unknown API key")
    db.execute("UPDATE sources SET last_seen = ? WHERE api_key = ?", (time.time(), api_key))
    return rows[0]["id"]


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
def get_devices():
    rows = db.query("SELECT * FROM devices ORDER BY last_seen DESC")
    out = []
    for r in rows:
        d = dict(r)
        d["connections"] = db.query(
            "SELECT COUNT(*) AS n FROM connections WHERE device_id = ?", (r["id"],)
        )[0]["n"]
        d["status"] = (
            "blockiert" if d["blocked"] else "lernt" if d["learning"] else "aktiv"
        )
        out.append(d)
    return out


@app.get("/api/devices/{device_id}/connections")
def get_connections(device_id: int):
    return [dict(r) for r in db.query(
        "SELECT dest, port, bytes, count, last_seen FROM connections "
        "WHERE device_id = ? ORDER BY last_seen DESC", (device_id,)
    )]


@app.get("/api/alerts")
def get_alerts(status: str = "open"):
    rows = db.query(
        "SELECT * FROM alerts WHERE status = ? ORDER BY created_at DESC", (status,)
    )
    return [_alert_view(dict(r)) for r in rows]


class AlertPatch(BaseModel):
    status: str


@app.patch("/api/alerts/{alert_id}")
def patch_alert(alert_id: int, patch: AlertPatch):
    db.execute("UPDATE alerts SET status = ? WHERE id = ?", (patch.status, alert_id))
    return {"ok": True}


@app.post("/api/rules")
def post_rule(rule: RuleIn):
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
    return templates.TemplateResponse(request, "dashboard.html")


@app.websocket("/ws/alerts")
async def ws_alerts(ws: WebSocket):
    await ws.accept()
    ws_hub.clients.add(ws)
    try:
        while True:
            await ws.receive_text()  # keep the connection open
    except WebSocketDisconnect:
        ws_hub.clients.discard(ws)

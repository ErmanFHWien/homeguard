// HomeGuard dashboard: loads devices + alerts, then listens for live alerts.
const $ = (sel) => document.querySelector(sel);

// fetch wrapper: on an expired/absent session, go to the login page.
async function api(url, opts) {
  const res = await fetch(url, opts);
  if (res.status === 401) { location.href = "/login"; throw new Error("unauthorized"); }
  return res;
}

async function loadDevices() {
  const rows = await (await api("/api/devices")).json();
  const tbody = $("#devices tbody");
  tbody.innerHTML = "";
  for (const d of rows) {
    const tr = document.createElement("tr");
    const seen = new Date(d.last_seen * 1000).toLocaleTimeString("de-AT");
    tr.innerHTML = `<td>${esc(d.name)}</td>
      <td><span class="pill ${d.status}">${d.status}</span></td>
      <td>${d.connections}</td>
      <td>${seen}</td>`;
    tbody.appendChild(tr);
  }
}

async function loadAlerts() {
  const rows = await (await api("/api/alerts")).json();
  const box = $("#alerts");
  if (!rows.length) { box.innerHTML = '<p class="empty">Keine offenen Alarme.</p>'; return; }
  box.innerHTML = "";
  rows.forEach(renderAlert);
}

function renderAlert(a) {
  const box = $("#alerts");
  if (box.querySelector(".empty")) box.innerHTML = "";
  const el = document.createElement("div");
  el.className = `alert ${a.severity}`;
  el.innerHTML = `
    <div class="msg"><span class="sev">${a.severity}</span><br>
      <strong>${esc(a.device_name)}</strong> → ${esc(a.dest)}<br>
      <span>${esc(a.reason)}</span>
      <br><button class="explain" type="button">Was ist das?</button><span class="explain-out"></span></div>
    <div>
      <button class="block" data-dev="${a.device_id}" data-dest="${esc(a.dest)}">Blockieren</button>
      <button class="allow" data-dev="${a.device_id}" data-dest="${esc(a.dest)}">Erlauben</button>
    </div>`;
  el.querySelector(".block").onclick = () => rule(a.device_id, a.dest, "block", el);
  el.querySelector(".allow").onclick = () => rule(a.device_id, a.dest, "allow", el);
  el.querySelector(".explain").onclick = (e) =>
    explainDest(a.dest, el.querySelector(".explain-out"), e.target);
  box.prepend(el);
}

async function rule(device_id, dest, action, el) {
  await api("/api/rules", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ device_id, dest, action }),
  });
  el.remove();
  loadDevices();
  if (!$("#alerts").children.length)
    $("#alerts").innerHTML = '<p class="empty">Keine offenen Alarme.</p>';
}

// Fetch and show a plain-language note about a destination.
async function explainDest(dest, out, btn) {
  btn.disabled = true;
  try {
    const info = await (await api("/api/explain?dest=" + encodeURIComponent(dest))).json();
    const country = info.country ? ` · ${esc(info.country)}` : "";
    out.innerHTML = ` — <strong>${esc(info.name)}</strong> ` +
      `<span class="tag">${esc(info.category)}${country}</span><br><span>${esc(info.text)}</span>`;
  } catch (e) {
    out.textContent = " — Info nicht verfügbar";
    btn.disabled = false;
  }
}

function esc(s) {
  return String(s).replace(/[&<>"]/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

// --- world map: colours each country by how many connections went there ---
let mapCounts = {};

async function loadMap() {
  const host = $("#map");
  if (!host) return;
  if (!host.dataset.loaded) {
    const svg = await (await fetch("/static/world.svg")).text();
    host.innerHTML = svg;
    host.dataset.loaded = "1";
    host.querySelectorAll("path").forEach((p) => {
      p.addEventListener("mouseenter", () => {
        const name = p.getAttribute("data-name");
        const n = mapCounts[p.getAttribute("data-c")] || 0;
        $("#map-tip").textContent = n ? `${name}: ${n} Verbindungen` : name;
      });
    });
  }
  const rows = await (await api("/api/geo")).json();
  mapCounts = {};
  let max = 1;
  rows.forEach((r) => { mapCounts[r.country] = r.n; if (r.n > max) max = r.n; });
  host.querySelectorAll("path").forEach((p) => {
    const n = mapCounts[p.getAttribute("data-c")] || 0;
    p.style.fill = n ? `rgba(31,122,107,${(0.2 + 0.75 * (n / max)).toFixed(2)})` : "";
    p.classList.toggle("active", n > 0);
  });
}

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/alerts`);
  ws.onopen = () => { $("#status").textContent = "live"; };
  ws.onclose = () => { $("#status").textContent = "getrennt – erneut…"; setTimeout(connect, 2000); };
  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    if (msg.type === "alert") { renderAlert(msg.alert); loadDevices(); }
  };
}

loadDevices();
loadAlerts();
loadMap();
connect();
setInterval(loadDevices, 10000);
setInterval(loadMap, 15000);

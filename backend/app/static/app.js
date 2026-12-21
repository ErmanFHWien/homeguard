// HomeGuard dashboard: loads devices + alerts, then listens for live alerts.
const $ = (sel) => document.querySelector(sel);

// fetch wrapper: on an expired/absent session, go to the login page.
async function api(url, opts) {
  const res = await fetch(url, opts);
  if (res.status === 401) { location.href = "/login"; throw new Error("unauthorized"); }
  return res;
}

// --- overview stat tiles ------------------------------------------------
const stats = {};

function fmtBytes(b) {
  if (!b) return "0 B";
  const u = ["B", "KB", "MB", "GB", "TB"];
  let i = 0, n = b;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return `${n.toFixed(i && n < 10 ? 1 : 0)} ${u[i]}`;
}

function renderStats() {
  const set = (id, v) => { const e = $(id); if (e && v != null) e.textContent = v; };
  set("#s-devices", stats.devices);
  set("#s-dest", stats.dest);
  set("#s-countries", stats.countries);
  if (stats.bytes != null) set("#s-data", fmtBytes(stats.bytes));
  if (stats.alerts != null) {
    set("#s-alerts", stats.alerts);
    const tile = $("#s-alerts") && $("#s-alerts").closest(".stat");
    if (tile) tile.classList.toggle("warn", stats.alerts > 0);
  }
}

function refreshAlertStat() {
  const box = $("#alerts");
  stats.alerts = box ? box.querySelectorAll(".alert").length : 0;
  renderStats();
}

async function loadDevices() {
  const rows = await (await api("/api/devices")).json();
  stats.devices = rows.length;
  stats.dest = rows.reduce((s, d) => s + (d.connections || 0), 0);
  renderStats();

  const grid = $("#devices");
  grid.innerHTML = rows.length ? "" : '<p class="empty">Noch keine Geräte.</p>';
  for (const d of rows) {
    const seen = new Date(d.last_seen * 1000).toLocaleTimeString("de-AT");
    const k = d.kind || { icon: "❓", label: "Unbekanntes Gerät", vendor: null, type: "unknown" };
    // if the device hasn't been renamed, its name is just the MAC -> lead with the type
    const named = d.name && d.name !== d.mac;
    const title = named ? d.name : k.label;
    // named device: show "Vendor · Type". Unnamed: title is already the type, so
    // the chip only adds the vendor (if any).
    const chipText = named
      ? (k.vendor ? esc(k.vendor) + " · " : "") + esc(k.label)
      : (k.vendor ? esc(k.vendor) : "");
    const typeChip = chipText ? `<span class="dc-type">${chipText}</span>` : "";
    const card = document.createElement("div");
    card.className = "device-card";
    card.innerHTML = `
      <div class="dc-head">
        <div class="dc-id"><div class="dc-name">${k.icon} ${esc(title)}</div>
          ${typeChip}
          <div class="dc-mac">${esc(d.mac || "")}</div></div>
        <span class="pill ${d.status}">${d.status}</span>
      </div>
      <div class="dc-metrics">
        <div><span class="dc-v">${d.connections}</span><span class="dc-k">Ziele</span></div>
        <div><span class="dc-v">${seen}</span><span class="dc-k">Zuletzt gesehen</span></div>
      </div>
      <button class="dc-toggle" type="button">Ziele anzeigen</button>
      <div class="dc-conns" hidden></div>`;
    const btn = card.querySelector(".dc-toggle");
    const box = card.querySelector(".dc-conns");
    btn.onclick = () => toggleConns(d.id, box, btn);
    grid.appendChild(card);
  }
}

async function toggleConns(id, box, btn) {
  if (!box.hidden) { box.hidden = true; btn.textContent = "Ziele anzeigen"; return; }
  btn.textContent = "lädt…";
  const cs = await (await api(`/api/devices/${id}/connections`)).json();
  box.innerHTML = cs.length ? "" : '<p class="empty">Keine Ziele.</p>';
  cs.slice(0, 50).forEach((c) => {
    const row = document.createElement("div");
    row.className = "dc-conn";
    row.innerHTML = `<span class="dc-dest">${esc(c.dest)}</span>` +
      `<span class="dc-b">${c.count}× · ${fmtBytes(c.bytes)}</span>`;
    box.appendChild(row);
  });
  box.hidden = false;
  btn.textContent = "Ziele ausblenden";
}

async function loadAlerts() {
  const rows = await (await api("/api/alerts")).json();
  const box = $("#alerts");
  box.innerHTML = rows.length ? "" : '<p class="empty">Keine offenen Alarme.</p>';
  rows.forEach(renderAlert);
  refreshAlertStat();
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
  refreshAlertStat();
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
  refreshAlertStat();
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

// --- world map: colours each country by how many connections went there,
//     draws connection arcs from the home country, and links map <-> list ---
const SVGNS = "http://www.w3.org/2000/svg";
let mapCounts = {};
let reg = {};          // ISO code -> { path, li, link }

// Centroid of a country's *largest* land part (so Alaska/islands don't pull
// the point into the ocean). Cached on the path element.
function centroid(path) {
  if (path._c) return path._c;
  const parts = (path.getAttribute("d") || "").split("Z").filter((s) => s.trim());
  const tmp = document.createElementNS(SVGNS, "path");
  path.parentNode.appendChild(tmp);
  let best = null, bestArea = -1;
  for (const seg of parts) {
    tmp.setAttribute("d", seg + "Z");
    const b = tmp.getBBox();
    const area = b.width * b.height;
    if (area > bestArea) { bestArea = area; best = { x: b.x + b.width / 2, y: b.y + b.height / 2 }; }
  }
  tmp.remove();
  path._c = best;
  return best;
}

function arc(a, b) {
  // gentle curve lifted above the straight line between the two points
  const mx = (a.x + b.x) / 2;
  const my = (a.y + b.y) / 2 - Math.hypot(b.x - a.x, b.y - a.y) * 0.18;
  return `M${a.x} ${a.y} Q${mx} ${my} ${b.x} ${b.y}`;
}

function highlight(code, on) {
  const e = reg[code];
  if (!e) return;
  e.path.classList.toggle("hl", on);
  if (e.li) e.li.classList.toggle("hl", on);
  if (e.link) e.link.classList.toggle("hl", on);
  if (on) {
    const r = e.row;
    $("#map-tip").textContent =
      `${e.name}: ${r.n} Verbindung${r.n === 1 ? "" : "en"}` +
      (r.bytes ? ` · ${(r.bytes / 1e6).toFixed(1)} MB` : "");
  }
}

// --- click to filter the map down to one country + list its destinations ---
let filter = null;

function applyFilter() {
  const on = filter != null;
  for (const code in reg) {
    const e = reg[code];
    const sel = code === filter;
    e.path.classList.toggle("dim", on && !sel);
    if (e.link) e.link.classList.toggle("dim", on && !sel);
    if (e.li) e.li.classList.toggle("sel", sel);
  }
}

async function selectCountry(code) {
  if (!reg[code]) return;                 // country with no connections: ignore
  filter = filter === code ? null : code; // click again to clear
  applyFilter();
  const box = $("#map-detail");
  if (filter == null) { box.hidden = true; box.innerHTML = ""; return; }

  const e = reg[code];
  box.hidden = false;
  box.innerHTML =
    `<div class="md-head"><strong>${e.name}</strong>` +
    `<button type="button" id="md-clear">Alle Länder</button></div>` +
    `<p class="md-load">lädt…</p>`;
  $("#md-clear").addEventListener("click", () => selectCountry(code));

  const dests = await (await api("/api/geo/" + code)).json();
  if (filter !== code) return;            // user moved on while loading
  const load = box.querySelector(".md-load");
  if (!dests.length) { load.textContent = "Keine Ziele."; return; }
  load.remove();
  const ul = document.createElement("ul");
  ul.className = "md-list";
  dests.forEach((d) => {
    const li = document.createElement("li");
    li.innerHTML =
      `<span class="md-dest">${d.dest}</span>` +
      `<span class="md-n">${d.count}× · ${(d.bytes / 1e6).toFixed(1)} MB</span>`;
    ul.appendChild(li);
  });
  box.appendChild(ul);
}

async function loadMap() {
  const host = $("#map");
  if (!host) return;
  const svgEl = () => host.querySelector("svg");

  if (!host.dataset.loaded) {
    host.innerHTML = await (await fetch("/static/world.svg")).text();
    host.dataset.loaded = "1";
    host.querySelectorAll("path").forEach((p) => {
      const code = p.getAttribute("data-c");
      p.addEventListener("mouseenter", () => highlight(code, true));
      p.addEventListener("mouseleave", () => highlight(code, false));
      p.addEventListener("click", () => selectCountry(code));
    });
    // mark the home country
    const home = host.dataset.home;
    const hp = host.querySelector(`path[data-c="${home}"]`);
    if (hp) {
      hp.classList.add("home");
      const c = centroid(hp);
      const dot = document.createElementNS(SVGNS, "circle");
      dot.setAttribute("cx", c.x); dot.setAttribute("cy", c.y); dot.setAttribute("r", 3.2);
      dot.setAttribute("class", "home-dot");
      svgEl().appendChild(dot);
    }
  }

  const rows = await (await api("/api/geo")).json();
  const home = host.dataset.home;
  const homePath = host.querySelector(`path[data-c="${home}"]`);
  const homeC = homePath ? centroid(homePath) : null;

  // (re)build the links layer and the registry
  let links = svgEl().querySelector("#links");
  if (links) links.remove();
  links = document.createElementNS(SVGNS, "g");
  links.id = "links";
  svgEl().appendChild(links);
  reg = {};

  mapCounts = {};
  let max = 1;
  rows.forEach((r) => { mapCounts[r.country] = r.n; if (r.n > max) max = r.n; });

  stats.countries = rows.length;
  stats.bytes = rows.reduce((s, r) => s + (r.bytes || 0), 0);
  renderStats();

  // colour every country
  host.querySelectorAll("path").forEach((p) => {
    const n = mapCounts[p.getAttribute("data-c")] || 0;
    p.style.fill = n ? `rgba(31,122,107,${(0.2 + 0.75 * (n / max)).toFixed(2)})` : "";
    p.classList.toggle("active", n > 0);
  });

  // build the list + arcs, in the backend's order (most connections first)
  const list = $("#map-list");
  list.innerHTML = "";
  rows.forEach((r) => {
    const path = host.querySelector(`path[data-c="${r.country}"]`);
    const name = path ? path.getAttribute("data-name") : r.country;

    const li = document.createElement("li");
    li.innerHTML = `<span class="c-name">${name}</span><span class="c-n">${r.n}</span>`;
    li.addEventListener("mouseenter", () => highlight(r.country, true));
    li.addEventListener("mouseleave", () => highlight(r.country, false));
    li.addEventListener("click", () => selectCountry(r.country));
    list.appendChild(li);

    let link = null;
    if (homeC && path && r.country !== home) {
      link = document.createElementNS(SVGNS, "path");
      link.setAttribute("d", arc(homeC, centroid(path)));
      link.setAttribute("class", "link");
      link.style.strokeWidth = (0.4 + 1.1 * (r.n / max)).toFixed(2);
      links.appendChild(link);
    }
    reg[r.country] = { path, li, link, name, row: r };
  });

  // keep a sticky filter across the 15s refresh (drop it if its country vanished)
  if (filter && !reg[filter]) { filter = null; $("#map-detail").hidden = true; $("#map-detail").innerHTML = ""; }
  applyFilter();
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

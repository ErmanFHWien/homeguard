# Testing HomeGuard

Two ways to test, from easiest to most realistic:

| Mode | Hardware | Real TV traffic? | Needs root |
|------|----------|------------------|------------|
| **A. Mock pipeline** | any laptop (your Mac) | no — synthetic events | no |
| **B. Live capture**  | the Windows PC booted into Ubuntu | yes — the 2 smart TVs | yes |

Start with **A** to see the whole product (dashboard, login, alerts, world map)
in two minutes. Use **B** when you want real TVs showing up on the map.

Everything below assumes the `integration/all-features` branch — the one that
has GeoIP/volume rules, push, login, the explainer and the map all merged:

```bash
git clone https://github.com/ErmanFHWien/homeguard.git
cd homeguard
git checkout integration/all-features
```

---

## Mode A — mock pipeline (your Mac, no hardware)

This drives the real backend with fake device traffic. No scapy, no root, no TVs.

```bash
./scripts/setup.sh          # makes a venv, installs deps, generates your admin password
```

It prints an admin password and the run commands. Then, in two terminals:

```bash
# terminal 1 — the backend
source .venv/bin/activate && set -a && source .env && set +a
uvicorn app.main:app --app-dir backend --reload

# terminal 2 — fake traffic (same folder)
source .venv/bin/activate && set -a && source .env && set +a
python scripts/seed_mock_events.py
```

Open **http://localhost:8000**, log in with the printed password, and you should see:

- two devices learn their baseline, then **two alerts** — a new destination
  (`niedrig`) and a blocklisted one (`hoch`);
- the **world map** lighting up the destination countries (the seed hits US + CN);
- the **"Was ist das?"** button explaining a destination in plain language;
- **Block / Allow** writing a rule (the hub would apply it — here it's a no-op).

Run the automated tests while you're here:

```bash
cd backend && pytest -q        # 21 tests, all green
```

### Testing from the Mac against a remote backend
The Mac is also the right place to *watch* the dashboard while the PC (Mode B)
captures. Just point your browser at the PC's address, e.g. `http://192.168.50.1:8000`.

---

## Mode B — live capture with the two TVs

The Mac can't see the TVs' traffic (it's not in the path). The **Windows PC with
the wireless card** can, if you boot it into Ubuntu and make it the Wi-Fi the TVs
connect to. Then every packet the TVs send passes through it.

### Why a USB-boot Ubuntu, not the `.ova`
The capture needs **direct access to the wireless card** — to run it as an access
point and sniff the TVs' traffic. A VM from the `.ova` only gets a *virtual* NIC
(NAT/bridge); it can't put your real Wi-Fi adapter into AP mode or see the TVs.
So:

- **`.ova` / VirtualBox** → fine for Mode A (backend + dashboard + mock events) on
  the Windows PC without touching Windows. Not enough for real TV capture.
- **USB-boot Ubuntu ("Try Ubuntu")** → gives the real wireless card. Use this for Mode B.

### One-time USB prep
1. On the Mac, download **Ubuntu 24.04 Desktop** and write it to a USB stick with
   **balenaEtcher** (or Raspberry Pi Imager → "Use custom").
2. Boot the PC from USB (mash `F12`/`F2`/`Del` at power-on, pick the USB) and
   choose **"Try Ubuntu"** — nothing is installed, Windows is untouched.
3. Connect the PC to the internet with an **Ethernet cable** (so the Wi-Fi card is
   free to serve the TVs).

### Make the PC the TVs' Wi-Fi and run HomeGuard
In the Ubuntu live session:

```bash
# get the project
git clone https://github.com/ErmanFHWien/homeguard.git
cd homeguard && git checkout integration/all-features
./scripts/setup.sh --hub        # installs backend + scapy + nftables

# find your wireless interface name (e.g. wlan0, wlp3s0)
ip link

# turn that interface into a hotspot the TVs join (GNOME: Settings → Wi-Fi →
# "⋮" → Turn On Wi-Fi Hotspot), note the SSID + password it shows.
```

Then on **each TV**: Settings → Network → pick that hotspot SSID → connect.
Now the TVs route through the PC, so the hub can see them.

Start the backend and the hub (two terminals):

```bash
# terminal 1 — backend
source .venv/bin/activate && set -a && source .env && set +a
uvicorn app.main:app --app-dir backend --host 0.0.0.0 --reload

# terminal 2 — the capture hub, as root, on the hotspot interface
sudo HOMEGUARD_IFACE=wlan0 \
     HOMEGUARD_SERVER=http://localhost:8000 \
     HOMEGUARD_API_KEY=demo-hub-key \
     .venv/bin/python hub/capture.py
```

Replace `wlan0` with the name `ip link` showed. Open the dashboard from the Mac at
`http://<PC-IP>:8000` (the PC's address is shown by `ip addr` on the hotspot interface,
usually `10.42.0.1`).

### What to look for with real TVs
- Power a TV on and open an app (YouTube, Netflix, the TV's home screen). Within the
  learning window its destinations are recorded as **baseline** (no alerts yet — this
  is correct).
- After the window (`HOMEGUARD_LEARN_SECONDS`, 4s for the demo, 24h default), open a
  **new** app or channel → a new destination fires `niedrig`.
- The **world map** fills in as the TV talks to CDNs and ad servers around the world —
  smart TVs are chatty, so expect several countries. This is the strongest live demo.
- Click **"Was ist das?"** on a destination to get the plain-language explanation
  (known company, tracker/ads, or just the country for a bare IP).
- Hit **Block** on an ad/tracker destination → the hub applies an nftables rule and
  that destination stops.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `uvicorn: command not found` | `source .venv/bin/activate` first |
| Login page rejects the password | it's in `.env` (`HOMEGUARD_ADMIN_PASSWORD`); re-run `./scripts/setup.sh` to see it |
| No alerts, only baseline | still inside the learning window — lower `HOMEGUARD_LEARN_SECONDS` or wait |
| Hub prints nothing | wrong `HOMEGUARD_IFACE`; check `ip link`, and the TVs must be on the PC's hotspot |
| Map is blank | expected until a connection resolves to a country; the mock seed always fills US + CN |
| Dashboard unreachable from the Mac | start uvicorn with `--host 0.0.0.0` and use the PC's LAN IP |
| TVs won't join the hotspot | some TVs dislike WPA3 — in hotspot settings force WPA2, or use a cheap travel router the PC captures behind |

## Notes
- Only **metadata** is handled (device, destination, bytes, time) — never packet
  contents (SRS NFR-01). The hub maps IPs to domains from DNS it already sees.
- `hub/blocker.py` no-ops when not root, so Mode A never touches your firewall.
- The learning window is **per device**: each new TV learns its own baseline.

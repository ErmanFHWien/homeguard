# HomeGuard

HomeGuard macht sichtbar, mit welchen Servern die smarten Geräte im Heimnetz
kommunizieren, lernt das Normalverhalten und warnt bei verdächtigen Verbindungen,
die sich mit einem Klick blockieren lassen. Ausgewertet werden nur Metadaten
(Gerät, Ziel, Datenmenge, Zeit), niemals Inhalte.

Software-Engineering-Semesterprojekt, FH Campus Wien.

## Architektur

```
Smart-Home-Geräte ──(Hub-WLAN)──► Hub ──► Server ──► Dashboard + Push
                                 (capture)  (Analyse)     (Browser)
```

- **hub/** – erfasst den Verkehr am Hub (PC mit WLAN-Karte), sendet Events an den Server, setzt Blockierungen per `nftables` um.
- **backend/** – FastAPI-Server: Event-Annahme, Analyse (Baseline, Blockliste), Alarme, Dashboard, Live-Updates per WebSocket.
- **scripts/** – `seed_mock_events.py` treibt die Pipeline mit synthetischen Events (Demo ohne root).
- **packaging/** – `.deb`-Installer und systemd-Service für den Hub.

## Schnellstart (Entwicklung)

```bash
# 1. Backend starten (kurze Lernphase für die Demo)
cd backend
pip install -r requirements.txt
HOMEGUARD_LEARN_SECONDS=4 uvicorn app.main:app --reload

# 2. In einem zweiten Terminal die Demo-Events senden
cd ..
HOMEGUARD_LEARN_SECONDS=4 python scripts/seed_mock_events.py

# 3. Dashboard öffnen
open http://localhost:8000
```

Du siehst zwei Geräte und danach zwei Alarme (ein neues Ziel und ein Treffer
auf der Blockliste). Über „Blockieren“ / „Erlauben“ werden Regeln erstellt.

## Mit Docker

```bash
docker compose up --build        # Server + Dashboard auf http://localhost:8000
```

## Hub auf einem Raspberry Pi / Linux-PC

```bash
# Installer bauen und installieren
packaging/build-deb.sh
sudo apt install ./dist/homeguard-hub_0.1.0_all.deb
sudoedit /etc/homeguard/hub.env      # Interface, Server-URL, API-Key
sudo systemctl start homeguard-hub
```

Der Hub braucht eine WLAN-Karte im Access-Point-Modus; die Einrichtung des
Hotspots (hostapd/NetworkManager) ist in `docs/` beschrieben.

## Anforderungen (SRS)

Stakeholder, Use Cases und Anforderungen stehen im separaten SRS-Dokument.
Prioritäten folgen MoSCoW; der aktuelle Fokus ist der Must-Kern:
Erfassen → Lernen → Warnen → Dashboard → Blockieren.

## Tech-Stack

Python 3.12, FastAPI, SQLite, scapy, nftables, Docker, systemd.

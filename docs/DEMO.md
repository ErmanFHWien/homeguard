# HomeGuard — 5-minute demo script

A rehearsed walkthrough for the presentation. Goal: show the **Must-core vertical
slice working end to end** (capture → store → learn → alert → dashboard → block),
then the **Should features** on top, each tied to a requirement in the SRS.

Team roles below are a suggestion — adjust to taste.

---

## Before you start (pre-flight, do this off-screen)

1. On the demo laptop:
   ```bash
   git checkout integration/all-features
   ./scripts/setup.sh                       # note the admin password it prints
   source .venv/bin/activate && set -a && source .env && set +a
   ```
2. **Two terminals + browser ready**, nothing started yet:
   - Terminal 1: backend command typed but not run.
   - Terminal 2: `python scripts/seed_mock_events.py` typed but not run.
   - Browser on `http://localhost:8000`, logged out.
3. Keep `HOMEGUARD_LEARN_SECONDS=4` (from `.env`) so alerts appear in seconds, not 24 h.
4. **Fallback:** if anything misbehaves live, you have a screen recording of this exact
   run. Say "here's the same flow from our test run" and play it — never debug on stage.

> Reliability beats ambition. Do Mode A (mock pipeline) live; mention Mode B (real TVs)
> as "we also tested with two physical smart TVs" and show a screenshot. Only run real
> capture live if you rehearsed it on the venue Wi-Fi.

---

## The script (≈5 min)

### 0:00 — Framing (speaker: Erman) — 30 s
> "HomeGuard watches what your smart devices talk to. A TV or a doorbell contacts
> dozens of servers worldwide. HomeGuard learns what's normal for each device, alerts
> on anything new, and can block it — using **only metadata**, never packet contents."

Point at the architecture slide. One sentence: *hub captures → backend stores and
learns → dashboard shows alerts → you block.*

### 0:30 — Login & security (speaker: Bejza) — 30 s
- Open the dashboard → it **redirects to /login**. Log in with the password.
> "The dashboard was open in the first prototype. It's now behind a password with
> signed session cookies, a login rate-limit, and strict security headers."

**Proves:** *Should — dashboard login*; security hardening (**NFR**: the system must
not expose data to unauthorized users).
*Optional one-liner:* open DevTools → Network → show the `HttpOnly` cookie and the
`Content-Security-Policy: default-src 'self'` header.

### 1:00 — Start the pipeline (speaker: Mowladi) — 45 s
- Terminal 1: run the backend. Terminal 2: run the seed script.
> "The seed script plays the role of the hub — it posts real event batches to the
> same `/api/events` endpoint a physical hub uses."
- On the dashboard, **two devices appear** and learn their baseline.

**Proves:** *Must-core* — capture → store → learn. The learning window is **per device**.

### 1:45 — Alerts (speaker: Mowladi) — 45 s
- After the 4-second window, **two alerts** pop in live over the WebSocket:
  - a **new destination** → severity `niedrig`;
  - a **blocklisted destination** → severity `hoch`.
> "Alerts arrive live over a WebSocket — no refresh. Reasons and severities are in
> German, as specified. Alerts are deduplicated per device + destination."

**Proves:** *Must-core* — alert + live dashboard; the rule chain (first match wins).

### 2:30 — The analysis rules (speaker: Erman) — 45 s
> "New rules were added **without touching the ingest path** — each is one function
> appended to a `RULES` list. That's the maintainability requirement, NFR-10."
- Point to the **GeoIP** and **volume** alerts in the list (a destination in an
  unusual country; a device sending an unusually large amount of data).

**Proves:** *Should — GeoIP country rule, volume-spike rule*; **NFR-10 maintainability**
(pluggable rules, ingest untouched).

### 3:15 — "Was ist das?" explainer (speaker: Bejza) — 30 s
- Click **"Was ist das?"** on a destination.
> "For a non-technical user, a raw domain means nothing. This explains it in plain
> language — the company, whether it's a known tracker/ad server, and the country.
> Fully offline and keyless: a curated map plus GeoIP, no external API, nothing leaves
> the box."

**Proves:** usability for a non-expert user; consistent with *metadata-only / privacy*.

### 3:45 — The world map (speaker: Erman) — 45 s
- Scroll to **"Weltkarte"**. Countries are shaded by how much traffic went there;
  hover one for the count.
> "This is where the data is going, at a glance. With the two real TVs this fills with
> servers across the US, Europe and Asia — people are always surprised how far their
> TV reaches. It's a single 128 KB SVG, no map library, no external tiles, so the
> strict CSP still holds."

**Proves:** *Should — at-a-glance visibility*; reinforces the privacy story (map is
self-hosted, no third-party map provider).

### 4:30 — Block (speaker: Mowladi) — 30 s
- Click **Block** on an ad/tracker destination → a rule is written; the hub polls
  `/commands` and applies it with nftables.
> "Block writes a rule the hub enforces with nftables. **Allow** does the opposite and
> adds the destination to the baseline so it won't alert again."

**Proves:** *Must-core* — the final step, block/allow closing the loop.

### 5:00 — Close (speaker: Erman) — 15 s
> "Must-core works end to end; the Should features — GeoIP, volume, push, login,
> explainer, map — are all in and tested, 21 automated tests. Push notifications via
> ntfy are wired in too, off by default."

---

## Mapping to the SRS (have this ready for questions)

| Shown on screen | Requirement class | Notes |
|---|---|---|
| Learn baseline → alert → block | **Must-core** | the vertical slice |
| Login + signed cookies + headers | Should + NFR (security) | was an open dashboard before |
| GeoIP rule, volume rule | Should | added via `RULES`, ingest untouched |
| New rule without touching ingest | **NFR-10** maintainability | one function, appended |
| Only device/dest/bytes/time stored | **NFR-01** privacy | never packet contents |
| World map, explainer | Should (visibility/usability) | offline, no third-party calls |
| ntfy push (mention) | Should | off unless `HOMEGUARD_NTFY_TOPIC` set |

## Likely questions — short answers

- **"Does it read my traffic?"** No. Only metadata: which device, which destination,
  how many bytes, when. No payloads are logged or stored (NFR-01).
- **"What if a device is new?"** It gets its own learning window; destinations seen in
  that window become its baseline, so you don't get alert spam on day one.
- **"Why not a real map library / tiles?"** Privacy and footprint — a self-hosted SVG
  keeps `default-src 'self'` and adds ~128 KB, no third-party map server sees your IPs.
- **"How do you add detection logic?"** One function appended to `RULES` in
  `analysis.py`; the ingest path never changes (NFR-10).
- **"Did you test on real hardware?"** Yes — two smart TVs behind an Ubuntu Wi-Fi
  hotspot on the capture PC. See `docs/TESTING.md`, Mode B.

## Timing cheat-sheet
`0:00` framing · `0:30` login · `1:00` start · `1:45` alerts · `2:30` rules ·
`3:15` explainer · `3:45` map · `4:30` block · `5:00` close.

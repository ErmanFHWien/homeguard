# HomeGuard – Sicherheitskonzept

HomeGuard sieht selbst sensiblen Netzwerkverkehr, daher ist die Absicherung des
Systems Teil der Anforderungen (SRS §16, NFR-01..05). Dieses Dokument fasst die
umgesetzten Maßnahmen und die bekannten Restrisiken zusammen.

## Umgesetzte Maßnahmen

| Bereich | Maßnahme | Bezug |
| --- | --- | --- |
| Authentifizierung (Dashboard) | Login mit Passwort; signierte Session-Cookies (HMAC-SHA256, 12 h Gültigkeit), `HttpOnly`, `SameSite=Lax`. Ohne gültige Session sind Dashboard und Lese-/Schreib-API gesperrt. | FR-25, NFR-04 |
| Authentifizierung (Hub/Agent) | Jede Quelle sendet einen API-Key im Header `X-API-Key`; unbekannte Keys werden abgewiesen. | FR-05 |
| Passwort-Handling | Vergleich in konstanter Zeit (`hmac.compare_digest`); kein Passwort im Klartext in der DB. Ohne gesetztes `HOMEGUARD_ADMIN_PASSWORD` wird pro Start ein Zufallspasswort erzeugt und geloggt (nie offen). | NFR-04 |
| Brute-Force-Schutz | Login ist auf 10 Versuche pro IP und Minute begrenzt. | — |
| SQL-Injection | Alle Abfragen sind parametrisiert (`?`-Platzhalter), keine String-Verkettung. | — |
| XSS | Alle dynamischen Werte im Dashboard werden HTML-escaped (`esc()`); strikte Content-Security-Policy (`default-src 'self'`). | — |
| Clickjacking | `X-Frame-Options: DENY` und `frame-ancestors 'none'`. | — |
| Weitere Header | `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `base-uri`/`form-action 'self'`. | — |
| Eingabevalidierung | `action` und `status` sind auf feste Werte beschränkt (Pydantic `Literal`). | — |
| Datensparsamkeit | Es werden nur Metadaten gespeichert, nie Paketinhalte. | NFR-01 |
| Nachvollziehbarkeit | Block-/Erlauben-Aktionen werden als Regeln mit Zeitstempel protokolliert. | NFR-05 |

## Konfiguration für den Produktivbetrieb

```bash
HOMEGUARD_ADMIN_PASSWORD=<starkes Passwort>   # Dashboard-Login
HOMEGUARD_SECRET=<zufälliger 64-Hex-String>   # Cookie-Signatur (stabil halten)
HOMEGUARD_API_KEY=<starker Key>               # Hub/Agent, NICHT 'demo-hub-key'
HOMEGUARD_NTFY_TOPIC=<optional>               # Push-Benachrichtigungen
```

Der Server warnt beim Start, wenn der unsichere Default-API-Key verwendet wird.

## Bekannte Restrisiken (bewusst außerhalb des Codes)

- **HTTPS/TLS** wird über einen vorgelagerten Reverse Proxy (nginx/Caddy) bereitgestellt (NFR-03). Der Anwendungs-Server spricht intern HTTP; ohne Proxy werden Cookies unverschlüsselt übertragen. Hinter TLS zusätzlich `Secure` am Cookie setzen.
- **Session-Secret** ist bei nicht gesetztem `HOMEGUARD_SECRET` pro Neustart zufällig – Sessions enden dann beim Neustart. Für Dauerbetrieb setzen.
- **Ein gemeinsames Admin-Passwort** (keine Einzelkonten). Für ein Mehrbenutzer-System wäre eine Benutzertabelle nötig.
- **Rate-Limit und Session-Store** liegen im Arbeitsspeicher – bei mehreren Instanzen nicht geteilt.
- **/docs und /openapi.json** (API-Schema) sind erreichbar; sie zeigen kein Datenmaterial, können für den Produktivbetrieb aber deaktiviert werden.

## Was HomeGuard bewusst NICHT tut

Keine Entschlüsselung oder Inhaltsanalyse (DPI), keine Überwachung fremder Netze,
kein automatisches Blockieren ohne Bestätigung der Nutzer:in.

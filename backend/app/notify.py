"""Optional push notifications via ntfy (https://ntfy.sh). Stdlib only.

Enable by setting HOMEGUARD_NTFY_TOPIC to a topic name and subscribing to the
same topic in the ntfy app. With no topic set it is a no-op, so the backend
runs unchanged without it (SRS FR-26)."""
import os
import urllib.request

NTFY_SERVER = os.environ.get("HOMEGUARD_NTFY_SERVER", "https://ntfy.sh").rstrip("/")
NTFY_TOPIC = os.environ.get("HOMEGUARD_NTFY_TOPIC", "").strip()

# Map the German severities to ntfy priorities.
_PRIORITY = {"hoch": "urgent", "mittel": "high", "niedrig": "default"}


def enabled() -> bool:
    return bool(NTFY_TOPIC)


def send_push(title: str, message: str, severity: str = "mittel") -> bool:
    """Send one push notification. Returns True if sent, False if disabled or on
    error. Never raises, so a failed push cannot break the request handling."""
    if not NTFY_TOPIC:
        return False
    try:
        # ntfy header values must be ASCII; keep the title ASCII and put the full
        # (possibly German) text in the UTF-8 body.
        ascii_title = title.encode("ascii", "ignore").decode() or "HomeGuard"
        req = urllib.request.Request(
            f"{NTFY_SERVER}/{NTFY_TOPIC}",
            data=message.encode("utf-8"),
            headers={
                "Title": ascii_title,
                "Priority": _PRIORITY.get(severity, "default"),
                "Tags": "warning",
            },
            method="POST",
        )
        urllib.request.urlopen(req, timeout=5)
        return True
    except Exception as e:  # network error, bad topic, timeout...
        print(f"[ntfy] push failed: {e}", flush=True)
        return False

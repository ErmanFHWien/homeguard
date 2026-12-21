"""Best-effort device recognition — fully offline, no API key.

Two deterministic signals, combined:
  1. The destinations a device talks to (strong hint for the *type*): a TV phones
     Netflix/Samsung/LG servers, a vacuum phones iRobot/Roborock, a speaker phones
     Alexa, etc.
  2. The MAC address prefix (OUI), which the IEEE assigns per manufacturer (hint for
     the *vendor*). Only a small, common starter set is bundled here; extend `OUI`
     from the official IEEE OUI registry for fuller coverage.

Nothing here reaches the network or needs a key, matching the project's privacy and
offline goals.
"""
from __future__ import annotations

# type -> (German label, emoji icon)
TYPES = {
    "tv": ("Fernseher / Streaming", "📺"),
    "vacuum": ("Saugroboter", "🤖"),
    "speaker": ("Smart Speaker", "🔊"),
    "camera": ("Überwachungskamera", "📷"),
    "light": ("Smarte Beleuchtung", "💡"),
    "plug": ("Smarte Steckdose", "🔌"),
    "thermostat": ("Thermostat / Klima", "🌡️"),
    "console": ("Spielkonsole", "🎮"),
    "phone": ("Smartphone / Tablet", "📱"),
    "computer": ("Computer", "🖥️"),
    "printer": ("Drucker", "🖨️"),
    "smarthome": ("Smart-Home-Gerät", "🏠"),
    "unknown": ("Unbekanntes Gerät", "❓"),
}

# Ordered most-specific first; first keyword hit in any destination wins.
DEST_HINTS: list[tuple[tuple[str, ...], str, str | None]] = [
    (("irobot", "roomba"), "vacuum", "iRobot"),
    (("roborock",), "vacuum", "Roborock"),
    (("ecovacs",), "vacuum", "Ecovacs"),
    (("samsungcloudsolution", "samsungotn", "samsungads", "samsung-tv", "samsungtv"), "tv", "Samsung"),
    (("lgtvsdp", "lgappstv", "lgsmartplatform", "lge.com"), "tv", "LG"),
    (("roku",), "tv", "Roku"),
    (("vizio",), "tv", "Vizio"),
    (("netflix", "nflxvideo"), "tv", None),
    (("googlevideo", "youtube"), "tv", None),
    (("primevideo", "aiv-delivery", "aiv-cdn"), "tv", None),
    (("hulu", "disneyplus", "disney-plus"), "tv", None),
    (("avs-alexa", "amazonalexa", "dss.amazon", "device-metrics-us", "alexa"), "speaker", "Amazon Echo"),
    (("sonos",), "speaker", "Sonos"),
    (("spotify",), "speaker", None),
    (("ring.com", "ring-devices"), "camera", "Ring"),
    (("wyze",), "camera", "Wyze"),
    (("reolink", "hikvision", "dahua", "lorex"), "camera", None),
    (("nestlabs", "dropcam", "nest.com"), "camera", "Google Nest"),
    (("ecobee",), "thermostat", "ecobee"),
    (("tado",), "thermostat", "tado"),
    (("meethue", "philips-hue"), "light", "Philips Hue"),
    (("lifx",), "light", "LIFX"),
    (("playstation", "psn.", "sonyentertainmentnetwork"), "console", "PlayStation"),
    (("xboxlive", "xbox"), "console", "Xbox"),
    (("nintendo",), "console", "Nintendo"),
    (("hpeprint", "hpprint", "ipp.hp"), "printer", "HP"),
    (("tuya", "smartlife"), "smarthome", "Tuya"),
    (("tplinkcloud", "tplinkra", "kasa"), "smarthome", "TP-Link"),
    (("icloud", "itunes.apple", "push.apple"), "phone", "Apple"),
    (("windowsupdate", "msftconnecttest"), "computer", "Windows"),
]

# MAC OUI (first 3 bytes, hex, no separators) -> vendor. Confident common prefixes;
# extend from the IEEE registry for more.
OUI = {
    "001788": "Philips Hue",
    "000E58": "Sonos",
    "B827EB": "Raspberry Pi",
    "DCA632": "Raspberry Pi",
    "E45F01": "Raspberry Pi",
    "240AC4": "Espressif (ESP32)",
    "30AEA4": "Espressif (ESP32)",
    "A020A6": "Espressif (ESP32)",
}

# When only the vendor is known (from OUI), guess a type.
VENDOR_DEFAULT = {
    "Philips Hue": "light",
    "Sonos": "speaker",
    "Raspberry Pi": "computer",
    "Espressif (ESP32)": "smarthome",
}


def _oui_vendor(mac: str | None) -> str | None:
    if not mac:
        return None
    hexdigits = "".join(c for c in mac.upper() if c in "0123456789ABCDEF")
    return OUI.get(hexdigits[:6]) if len(hexdigits) >= 6 else None


def identify(mac: str | None, dests) -> dict:
    """Return {type, label, icon, vendor} for a device from its MAC and destinations."""
    low = [str(d).lower() for d in (dests or []) if d]
    vendor = _oui_vendor(mac)

    dtype = None
    for keys, t, v in DEST_HINTS:
        if any(k in d for d in low for k in keys):
            dtype = t
            if v:
                vendor = v
            break

    if dtype is None:
        dtype = VENDOR_DEFAULT.get(vendor, "unknown") if vendor else "unknown"

    label, icon = TYPES[dtype]
    return {"type": dtype, "label": label, "icon": icon, "vendor": vendor}

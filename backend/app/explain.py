"""Human-friendly explanations for destinations -- fully offline and keyless.

Turns a cryptic destination (e.g. 'cloud.tuya.com' or an IP) into a short
plain-language note, so the dashboard is usable by non-technical people
(SRS NFR-09). Resolution order:

    1. a curated company map (bundled below),
    2. a public tracker/ad list (trackers.txt, replaceable),
    3. GeoIP country for a bare IP,
    4. otherwise 'unknown'.

Everything is a local lookup: no external service, no API key, no self-hosted
model. Results are cached, since destinations repeat constantly."""
import ipaddress
import os

from .analysis import _country  # reuse the GeoIP helper (offline, geoip2fast)

PRODUCT = "Produkt-Cloud"
STREAMING = "Streaming"
ADS = "Werbung & Tracking"
CDN = "CDN / Infrastruktur"
TIME = "Zeitserver"
UNKNOWN = "Unbekannt"

# (keywords, company, category, text) -- the first keyword found as a substring
# of the destination wins, so put more specific entries first.
_MAP = [
    # --- smart-home product clouds ---
    (("samsungads",), "Samsung Ads", ADS, "Werbe- und Analyse-Dienst in Samsung-Fernsehern."),
    (("tuya",), "Tuya", PRODUCT, "Steuer-Cloud vieler smarter Steckdosen und Kameras."),
    (("tplink", "tplinkcloud", "tplinkra"), "TP-Link / Kasa", PRODUCT, "Cloud für TP-Link/Kasa-Geräte."),
    (("xiaomi", "miot", "mi.com"), "Xiaomi", PRODUCT, "Cloud für Xiaomi-/Mi-Smart-Home-Geräte."),
    (("ewelink", "coolkit"), "Sonoff / eWeLink", PRODUCT, "Cloud für Sonoff-/eWeLink-Geräte."),
    (("shelly",), "Shelly", PRODUCT, "Cloud für Shelly-Smart-Home-Geräte."),
    (("meethue", "philips-hue", "hue."), "Philips Hue", PRODUCT, "Cloud für Philips-Hue-Beleuchtung."),
    (("ring.com", "ring-"), "Ring (Amazon)", PRODUCT, "Cloud für Ring-Türklingeln und -Kameras."),
    (("nest.com", "nest-"), "Google Nest", PRODUCT, "Cloud für Nest-/Google-Smart-Home-Geräte."),
    # --- smart TVs ---
    (("samsung", "samsungcloud", "samsungotn", "samsungrm"), "Samsung TV", PRODUCT,
     "Dienst von Samsung-Smart-TVs (Updates, Apps, Konto)."),
    (("lgtv", "lgappstv", "lgtvcommon", "lge.com", "lgsmartplatform"), "LG TV", PRODUCT,
     "Dienst von LG-Smart-TVs."),
    (("roku",), "Roku", PRODUCT, "Streaming-Plattform/TV-Dienst von Roku."),
    (("tvinteractive", "vizio"), "Vizio ACR", ADS,
     "Erkennt, was am Fernseher läuft (Automatic Content Recognition)."),
    (("vewd", "foxxum"), "Smart-TV-App-Plattform", PRODUCT, "App-Plattform für Smart-TVs."),
    # --- streaming ---
    (("netflix", "nflxvideo", "nflximg"), "Netflix", STREAMING, "Netflix-Streaming und -Auslieferung."),
    (("youtube", "googlevideo", "ytimg", "youtubei"), "YouTube (Google)", STREAMING, "YouTube-Streaming."),
    (("primevideo", "aiv-cdn", "aiv-delivery", "pv-cdn"), "Amazon Prime Video", STREAMING, "Prime-Video-Streaming."),
    (("disney", "dssott", "bamgrid"), "Disney+", STREAMING, "Disney+-Streaming."),
    (("spotify",), "Spotify", STREAMING, "Spotify-Musikstreaming."),
    (("twitch", "ttvnw"), "Twitch", STREAMING, "Twitch-Livestreaming."),
    # --- advertising / tracking / measurement ---
    (("doubleclick", "googlesyndication", "googleadservices", "adservice.google"), "Google Ads", ADS,
     "Werbenetzwerk von Google."),
    (("google-analytics", "analytics.google"), "Google Analytics", ADS, "Nutzungs-Analyse von Google."),
    (("amazon-adsystem",), "Amazon Ads", ADS, "Werbenetzwerk von Amazon."),
    (("scorecardresearch", "imrworldwide", "nielsen"), "Comscore / Nielsen", ADS,
     "Reichweiten- und TV-Messung."),
    (("adnxs", "criteo", "taboola", "outbrain", "rubiconproject", "pubmatic"), "Werbenetzwerk", ADS,
     "Werbe-/Tracking-Netzwerk."),
    (("segment.io", "segment.com", "mixpanel", "amplitude", "branch.io"), "Analytics-Dienst", ADS,
     "Verhaltens-Analyse / Tracking."),
    (("conviva",), "Conviva", ADS, "Streaming-Analyse/-Messung."),
    # --- CDN / infrastructure ---
    (("akamai", "akamaized"), "Akamai", CDN, "Content-Delivery-Netzwerk (liefert Inhalte aus)."),
    (("cloudfront",), "Amazon CloudFront", CDN, "CDN von Amazon."),
    (("fastly",), "Fastly", CDN, "Content-Delivery-Netzwerk."),
    (("cloudflare",), "Cloudflare", CDN, "CDN/Netzwerk-Dienst."),
    (("amazonaws", "aws."), "Amazon AWS", CDN, "Server in der Amazon-AWS-Cloud."),
    (("azureedge", "azure", "windows.net"), "Microsoft Azure", CDN, "Server in der Microsoft-Azure-Cloud."),
    (("gstatic", "googleapis", "1e100.net", "google.com"), "Google-Infrastruktur", CDN,
     "Allgemeine Google-Server."),
    (("ntp", "pool.ntp", "time.", "time-"), "Zeitserver", TIME, "Synchronisiert die Uhrzeit (NTP)."),
]

_trackers: set[str] = set()


def load_trackers() -> None:
    """Load tracker/ad domains from trackers.txt (one per line, # = comment).
    Replace or extend the file with a public list (StevenBlack, Disconnect)."""
    _trackers.clear()
    path = os.path.join(os.path.dirname(__file__), "trackers.txt")
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                line = line.strip().lower()
                if line and not line.startswith("#"):
                    _trackers.add(line)


def _normalise(dest: str) -> str:
    return (dest or "").strip().lower().rstrip(".")


def _is_ip(dest: str) -> bool:
    try:
        ipaddress.ip_address(dest)
        return True
    except ValueError:
        return False


def _on_tracker_list(dest: str) -> bool:
    return any(dest == t or dest.endswith("." + t) for t in _trackers)


def _match_map(dest: str):
    for keys, name, category, text in _MAP:
        if any(k in dest for k in keys):
            return {"name": name, "category": category, "text": text}
    return None


_cache: dict[str, dict] = {}


def explain(dest: str) -> dict:
    """Return {name, category, text, country?} for a destination."""
    dest = _normalise(dest)
    if not dest:
        return {"name": "unbekannt", "category": UNKNOWN, "text": "Kein Ziel angegeben."}
    if dest in _cache:
        return _cache[dest]

    result = _match_map(dest)
    if result is None:
        if _on_tracker_list(dest):
            result = {"name": dest, "category": ADS,
                      "text": "Auf einer öffentlichen Tracker-/Werbeliste."}
        elif _is_ip(dest):
            result = {"name": "Unbekannter Server", "category": UNKNOWN,
                      "text": "Kein bekannter Dienst -- nur eine IP-Adresse sichtbar."}
            country = _country(dest)
            if country:
                result["country"] = country
        else:
            result = {"name": dest, "category": UNKNOWN,
                      "text": "Kein bekannter Dienst hinterlegt."}

    _cache[dest] = result
    return result

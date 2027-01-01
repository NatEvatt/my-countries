#!/usr/bin/env python3
"""Tiny local server for the visited-countries map.

Serves the static site and saves profile edits to data/profiles.json.
Bind to localhost only. A later static deploy can ship the saved JSON
without this server.
"""

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote
import json
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
PROFILES_PATH = ROOT / "data" / "profiles.json"
GEOCACHE_DIR = ROOT / "data" / "geocaches"
HOST = "127.0.0.1"
PORT = 8765
CODE_RE = re.compile(r"^[A-Z]{2,4}$")
PROFILE_NAMES = ["Dad", "Mum", "Ozzie", "Margot", "Theo"]
UK_NATION_CODES = ["ENG", "SCT", "WLS", "NIR"]
GPX_NS = {
    "gpx": "http://www.topografix.com/GPX/1/0",
    "gs": "http://www.groundspeak.com/cache/1/0",
}


def normalize_codes(codes):
    if not isinstance(codes, list):
        raise ValueError("Visited countries must be a JSON array")
    normalized = []
    seen = set()
    for code in codes:
        value = str(code).strip().upper()
        values = UK_NATION_CODES if value == "GB" else [value]
        for item in values:
            if not CODE_RE.fullmatch(item):
                raise ValueError(f"Invalid country code: {code}")
            if item not in seen:
                seen.add(item)
                normalized.append(item)
    return sorted(normalized)


def normalize_lived(places):
    if places is None:
        return []
    if not isinstance(places, list):
        raise ValueError("Lived places must be a JSON array")

    normalized = []
    seen = set()
    for item in places:
        if not isinstance(item, dict):
            raise ValueError("Each lived place must be an object")
        city_id = str(item.get("id") or "").strip()
        name = str(item.get("name") or "").strip()
        if not city_id or not name:
            raise ValueError("Lived places need an id and name")
        try:
            lat = float(item["lat"])
            lon = float(item["lon"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"Lived place {name} needs latitude and longitude") from error
        if not -90 <= lat <= 90 or not -180 <= lon <= 180:
            raise ValueError(f"Lived place {name} has invalid coordinates")
        if city_id in seen:
            continue
        seen.add(city_id)
        normalized.append(
            {
                "id": city_id,
                "name": name,
                "region": str(item.get("region") or "").strip(),
                "country": str(item.get("country") or "").strip(),
                "code": str(item.get("code") or "").strip().upper(),
                "lat": round(lat, 4),
                "lon": round(lon, 4),
            }
        )
    normalized.sort(key=lambda place: (place["name"].lower(), place["country"].lower(), place["id"]))
    return normalized


def empty_profile():
    return {"visited": [], "lived": []}


def empty_profiles():
    return {name: empty_profile() for name in PROFILE_NAMES}


def normalize_profile(value):
    if isinstance(value, list):
        return {"visited": normalize_codes(value), "lived": []}
    if isinstance(value, dict):
        return {
            "visited": normalize_codes(value.get("visited", [])),
            "lived": normalize_lived(value.get("lived", [])),
        }
    raise ValueError("Each profile must be a visit list or an object with visited and lived places")


def read_profiles():
    if not PROFILES_PATH.exists():
        return empty_profiles()
    with PROFILES_PATH.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("profiles.json must contain an object of profiles")

    profiles = empty_profiles()
    for name in PROFILE_NAMES:
        profiles[name] = normalize_profile(data.get(name, []))
    return profiles


def write_profiles(profiles):
    PROFILES_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(profiles, indent=2) + "\n"
    temp_path = PROFILES_PATH.with_suffix(".json.tmp")
    temp_path.write_text(payload, encoding="utf-8")
    temp_path.replace(PROFILES_PATH)


def gpx_text(node, path):
    found = node.find(path, GPX_NS)
    if found is None or found.text is None:
        return ""
    return found.text.strip()


def read_geocaches():
    caches = []
    seen = set()
    if not GEOCACHE_DIR.exists():
        return caches

    for path in sorted(GEOCACHE_DIR.glob("*.gpx")):
        root = ET.parse(path).getroot()
        for wpt in root.findall("gpx:wpt", GPX_NS):
            cache = wpt.find("gs:cache", GPX_NS)
            if cache is None:
                continue
            code = gpx_text(wpt, "gpx:name")
            if not code or code in seen:
                continue
            seen.add(code)
            caches.append(
                {
                    "code": code,
                    "name": gpx_text(cache, "gs:name") or gpx_text(wpt, "gpx:urlname") or code,
                    "type": gpx_text(cache, "gs:type"),
                    "country": gpx_text(cache, "gs:country"),
                    "state": gpx_text(cache, "gs:state"),
                    "lat": float(wpt.attrib["lat"]),
                    "lon": float(wpt.attrib["lon"]),
                }
            )
    return caches


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/profiles":
            self.send_profiles()
            return
        if path == "/api/geocaches":
            self.send_geocaches()
            return
        super().do_GET()

    def end_headers(self):
        if self.path.split("?", 1)[0].endswith(".json"):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_PUT(self):
        path = self.path.split("?", 1)[0]
        prefix = "/api/profiles/"
        if not path.startswith(prefix):
            self.send_error(404, "Not found")
            return

        profile = unquote(path[len(prefix) :])
        if profile not in PROFILE_NAMES:
            self.send_json(404, {"error": f"Unknown profile: {profile}"})
            return

        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
            profiles = read_profiles()
            profiles[profile] = normalize_profile(payload)
            write_profiles(profiles)
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
            self.send_json(400, {"error": str(error)})
            return

        self.send_json(200, profiles)

    def send_profiles(self):
        try:
            self.send_json(200, read_profiles())
        except (OSError, ValueError, json.JSONDecodeError) as error:
            self.send_json(500, {"error": str(error)})

    def send_geocaches(self):
        try:
            caches = read_geocaches()
            self.send_json(200, {"count": len(caches), "caches": caches})
        except (OSError, ValueError, ET.ParseError, KeyError, json.JSONDecodeError) as error:
            self.send_json(500, {"error": str(error)})

    def send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        print(f"{self.address_string()} - {format % args}")


def main():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Serving http://{HOST}:{PORT}/")
    print(f"Saving profiles to {PROFILES_PATH}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
        server.server_close()


if __name__ == "__main__":
    main()

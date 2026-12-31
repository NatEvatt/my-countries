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
import math
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
PROFILES_PATH = ROOT / "data" / "profiles.json"
PROJECTION_PATH = ROOT / "data" / "map-projection.json"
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
ROBINSON_X = [
    1.0000, 0.9986, 0.9954, 0.9900, 0.9822, 0.9730, 0.9600, 0.9427, 0.9216,
    0.8962, 0.8679, 0.8350, 0.7986, 0.7597, 0.7186, 0.6732, 0.6213, 0.5722, 0.5322,
]
ROBINSON_Y = [
    0.0000, 0.0620, 0.1240, 0.1860, 0.2480, 0.3100, 0.3720, 0.4340, 0.4958,
    0.5571, 0.6176, 0.6769, 0.7346, 0.7903, 0.8435, 0.8936, 0.9394, 0.9761, 1.0000,
]
US_STATES = {
    "Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado",
    "Connecticut", "Delaware", "District of Columbia", "Florida", "Georgia",
    "Hawaii", "Idaho", "Illinois", "Indiana", "Iowa", "Kansas", "Kentucky",
    "Louisiana", "Maine", "Maryland", "Massachusetts", "Michigan", "Minnesota",
    "Mississippi", "Missouri", "Montana", "Nebraska", "Nevada", "New Hampshire",
    "New Jersey", "New Mexico", "New York", "North Carolina", "North Dakota",
    "Ohio", "Oklahoma", "Oregon", "Pennsylvania", "Rhode Island", "South Carolina",
    "South Dakota", "Tennessee", "Texas", "Utah", "Vermont", "Virginia",
    "Washington", "West Virginia", "Wisconsin", "Wyoming",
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


def empty_profiles():
    return {name: [] for name in PROFILE_NAMES}


def read_profiles():
    if not PROFILES_PATH.exists():
        return empty_profiles()
    with PROFILES_PATH.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("profiles.json must contain an object of profiles")

    profiles = empty_profiles()
    for name in PROFILE_NAMES:
        profiles[name] = normalize_codes(data.get(name, []))
    return profiles


def write_profiles(profiles):
    PROFILES_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(profiles, indent=2) + "\n"
    temp_path = PROFILES_PATH.with_suffix(".json.tmp")
    temp_path.write_text(payload, encoding="utf-8")
    temp_path.replace(PROFILES_PATH)


def robinson(lon, lat, wrap=True):
    lat = max(-90.0, min(90.0, lat))
    if wrap:
        lon = ((lon + 180.0) % 360.0) - 180.0
    alat = abs(lat)
    idx = min(int(alat // 5), 17)
    t = (alat - idx * 5) / 5.0
    xmul = ROBINSON_X[idx] + (ROBINSON_X[idx + 1] - ROBINSON_X[idx]) * t
    ymul = ROBINSON_Y[idx] + (ROBINSON_Y[idx + 1] - ROBINSON_Y[idx]) * t
    x = 0.8487 * xmul * math.radians(lon)
    y = 1.3523 * ymul
    if lat < 0:
        y = -y
    return x, y


def align_to_box(x, y, src_box, dst_box):
    sx0, sy0, sx1, sy1 = src_box
    dx0, dy0, dx1, dy1 = dst_box
    scale_x = (dx1 - dx0) / (sx1 - sx0)
    scale_y = (dy1 - dy0) / (sy1 - sy0)
    return (x - sx0) * scale_x + dx0, (y - sy0) * scale_y + dy0


def us_region(country, state, lat, lon):
    if state == "Alaska":
        return "AK"
    if state == "Hawaii":
        return "HI"
    if state in US_STATES or country == "United States":
        if 18.0 <= lat <= 23.0 and -161.0 <= lon <= -154.0:
            return "HI"
        if lat >= 51.0 or lon <= -129.0 or lon >= 170.0:
            return "AK"
        return "L48"
    return None


def project_point(lat, lon, country, state, projection):
    region = us_region(country, state, lat, lon)
    rx, ry = robinson(lon, lat, wrap=region != "AK")
    x = projection["ax"] * rx + projection["bx"]
    y = projection["ay"] * ry + projection["by"]
    if region:
        boxes = projection["regions"][region]
        x, y = align_to_box(x, y, boxes["src"], boxes["dst"])
    return round(x, 2), round(y, 2)


def gpx_text(node, path):
    found = node.find(path, GPX_NS)
    if found is None or found.text is None:
        return ""
    return found.text.strip()


def read_geocaches():
    projection = json.loads(PROJECTION_PATH.read_text(encoding="utf-8"))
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
            lat = float(wpt.attrib["lat"])
            lon = float(wpt.attrib["lon"])
            country = gpx_text(cache, "gs:country")
            state = gpx_text(cache, "gs:state")
            x, y = project_point(lat, lon, country, state, projection)
            caches.append(
                {
                    "code": code,
                    "name": gpx_text(cache, "gs:name") or gpx_text(wpt, "gpx:urlname") or code,
                    "type": gpx_text(cache, "gs:type"),
                    "country": country,
                    "state": state,
                    "lat": lat,
                    "lon": lon,
                    "x": x,
                    "y": y,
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
            codes = normalize_codes(json.loads(raw.decode("utf-8")))
            profiles = read_profiles()
            profiles[profile] = codes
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

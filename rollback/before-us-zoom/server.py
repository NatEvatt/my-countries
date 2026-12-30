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

ROOT = Path(__file__).resolve().parent
PROFILES_PATH = ROOT / "data" / "profiles.json"
HOST = "127.0.0.1"
PORT = 8765
CODE_RE = re.compile(r"^[A-Z]{2,4}$")
PROFILE_NAMES = ["Dad", "Mum", "Ozzie", "Margot", "Theo"]
UK_NATION_CODES = ["ENG", "SCT", "WLS", "NIR"]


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


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/profiles":
            self.send_profiles()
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

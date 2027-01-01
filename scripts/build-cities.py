"""Build a compact city catalog for the places-lived search."""

from pathlib import Path
from urllib.request import urlretrieve
import json

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT / "data" / "natural-earth"
SOURCE_NAME = "ne_10m_populated_places_simple.geojson"
SOURCE_URL = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/"
    "master/geojson/ne_10m_populated_places_simple.geojson"
)
OUTPUT_PATH = ROOT / "data" / "cities.json"


def ensure_source():
    SOURCE_DIR.mkdir(parents=True, exist_ok=True)
    dest = SOURCE_DIR / SOURCE_NAME
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    print(f"Downloading {SOURCE_NAME}...")
    urlretrieve(SOURCE_URL, dest)
    return dest


def city_record(feature):
    props = feature.get("properties") or {}
    name = str(props.get("name") or "").strip()
    city_id = props.get("ne_id")
    lat = props.get("latitude")
    lon = props.get("longitude")
    if not name or city_id is None or lat is None or lon is None:
        return None

    country_code = str(props.get("iso_a2") or "").strip().upper()
    if country_code in {"", "-1", "-99"}:
        country_code = ""

    return {
        "id": str(city_id),
        "name": name,
        "ascii": str(props.get("nameascii") or name).strip(),
        "region": str(props.get("adm1name") or "").strip(),
        "country": str(props.get("adm0name") or "").strip(),
        "code": country_code,
        "lat": round(float(lat), 4),
        "lon": round(float(lon), 4),
    }


def main():
    source = json.loads(ensure_source().read_text(encoding="utf-8"))
    cities = []
    seen = set()
    for feature in source.get("features") or []:
        city = city_record(feature)
        if city is None or city["id"] in seen:
            continue
        seen.add(city["id"])
        cities.append(city)

    cities.sort(key=lambda city: (city["name"].lower(), city["country"].lower(), city["id"]))
    OUTPUT_PATH.write_text(json.dumps(cities, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size} bytes, {len(cities)} cities)")
    for sample in ["San Diego", "Hong Kong", "London", "Singapore"]:
        matches = [city for city in cities if city["name"] == sample]
        print(sample, len(matches), matches[0] if matches else "missing")


if __name__ == "__main__":
    main()

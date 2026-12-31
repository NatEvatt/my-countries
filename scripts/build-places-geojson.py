"""Build a compact places GeoJSON for the MapLibre visit map.

Countries come from Natural Earth 10m admin-0. The United Kingdom is replaced
with England, Scotland, Wales, and Northern Ireland dissolved from admin-1.
US states come from admin-1 and use the existing USXX codes.
"""

from collections import defaultdict
from pathlib import Path
from urllib.request import urlretrieve
import json

from shapely.geometry import mapping, shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT / "data" / "natural-earth"
OUTPUT_PATH = ROOT / "maps" / "places.geojson"

SOURCES = {
    "ne_10m_admin_0_countries.geojson": "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_admin_0_countries.geojson",
    "ne_10m_admin_1_states_provinces.geojson": "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_admin_1_states_provinces.geojson",
}

UK_NATIONS = {
    "England": ("ENG", "England"),
    "Scotland": ("SCT", "Scotland"),
    "Wales": ("WLS", "Wales"),
    "Northern Ireland": ("NIR", "Northern Ireland"),
}

SKIP_COUNTRY_CODES = {"AQ", "GB"}


def ensure_sources():
    SOURCE_DIR.mkdir(parents=True, exist_ok=True)
    for name, url in SOURCES.items():
        dest = SOURCE_DIR / name
        if dest.exists() and dest.stat().st_size > 0:
            continue
        print(f"Downloading {name}...")
        urlretrieve(url, dest)


def load_geojson(name):
    return json.loads((SOURCE_DIR / name).read_text(encoding="utf-8"))


def country_code(props):
    code = props.get("ISO_A2_EH") or props.get("ISO_A2")
    if not code or len(str(code)) != 2 or not str(code).isalpha():
        return None
    return str(code).upper()


def clean_geometry(geom, tolerance):
    if geom.is_empty:
        return None
    if not geom.is_valid:
        geom = geom.buffer(0)
    if geom.is_empty:
        return None
    simplified = geom.simplify(tolerance, preserve_topology=True)
    if simplified.is_empty:
        simplified = geom
    if not simplified.is_valid:
        simplified = simplified.buffer(0)
    return None if simplified.is_empty else simplified


def round_coords(value, digits=4):
    if isinstance(value, (list, tuple)):
        if value and isinstance(value[0], (int, float)):
            return [round(float(value[0]), digits), round(float(value[1]), digits)]
        return [round_coords(item, digits) for item in value]
    return value


def feature(code, name, kind, geom):
    geometry = mapping(geom)
    geometry["coordinates"] = round_coords(geometry["coordinates"])
    return {
        "type": "Feature",
        "properties": {"code": code, "name": name, "kind": kind},
        "geometry": geometry,
    }


def merge_geometries(geoms, tolerance):
    merged = unary_union(geoms)
    return clean_geometry(merged, tolerance)


def build_countries(countries):
    grouped = defaultdict(list)
    names = {}
    areas = {}
    for item in countries["features"]:
        props = item["properties"]
        code = country_code(props)
        if not code or code in SKIP_COUNTRY_CODES:
            continue
        geom = clean_geometry(shape(item["geometry"]), 0.008)
        if geom is None:
            continue
        grouped[code].append(geom)
        if code not in names or geom.area >= areas[code]:
            names[code] = props.get("NAME_EN") or props.get("NAME") or code
            areas[code] = geom.area

    features = []
    for code, geoms in grouped.items():
        geom = merge_geometries(geoms, 0.008)
        if geom is None:
            continue
        kind = "outline" if code == "US" else "country"
        name = "United States" if code == "US" else names[code]
        features.append(feature(code, name, kind, geom))
    return features


def build_uk_nations(admin1):
    grouped = defaultdict(list)
    for item in admin1["features"]:
        props = item["properties"]
        if props.get("adm0_a3") != "GBR":
            continue
        nation = props.get("geonunit")
        if nation not in UK_NATIONS:
            continue
        geom = shape(item["geometry"])
        if not geom.is_valid:
            geom = geom.buffer(0)
        grouped[nation].append(geom)

    features = []
    for nation, (code, name) in UK_NATIONS.items():
        geom = merge_geometries(grouped[nation], 0.004)
        if geom is None:
            raise RuntimeError(f"Could not build geometry for {name}")
        features.append(feature(code, name, "country", geom))
    return features


def build_us_states(admin1):
    features = []
    for item in admin1["features"]:
        props = item["properties"]
        if props.get("adm0_a3") != "USA":
            continue
        postal = str(props.get("postal") or "").upper()
        if len(postal) != 2:
            continue
        geom = clean_geometry(shape(item["geometry"]), 0.004)
        if geom is None:
            continue
        features.append(feature(f"US{postal}", props.get("name") or postal, "state", geom))
    features.sort(key=lambda item: item["properties"]["code"])
    return features


def main():
    ensure_sources()
    countries = load_geojson("ne_10m_admin_0_countries.geojson")
    admin1 = load_geojson("ne_10m_admin_1_states_provinces.geojson")

    features = []
    features.extend(build_countries(countries))
    features.extend(build_uk_nations(admin1))
    features.extend(build_us_states(admin1))
    features.sort(key=lambda item: (item["properties"]["kind"], item["properties"]["name"]))

    collection = {"type": "FeatureCollection", "features": features}
    OUTPUT_PATH.write_text(json.dumps(collection, separators=(",", ":")), encoding="utf-8")

    kinds = defaultdict(int)
    codes = [item["properties"]["code"] for item in features]
    for item in features:
        kinds[item["properties"]["kind"]] += 1
    print(f"Wrote {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size} bytes)")
    print(dict(kinds))
    print("unique codes", len(set(codes)), "features", len(codes))
    for needed in ["ENG", "SCT", "WLS", "NIR", "HK", "US", "USCA", "USAK", "USHI", "SG", "FR", "ES"]:
        print(needed, needed in codes)


if __name__ == "__main__":
    main()

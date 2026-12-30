"""Rebuild US state shapes and outline from a shared border coverage."""

from __future__ import annotations

import importlib.util
import json
import os
import re
from pathlib import Path

import shapely
from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
SVG_PATH = ROOT / "maps" / "world.svg"
ROLLBACK_SVG = ROOT / "rollback" / "before-us-zoom" / "maps" / "world.svg"
GEO_DIR = Path(os.environ["TEMP"]) / "countries-geo"
SIMPLIFY_TOLERANCE = 0.22
PRECISION = 0.01

spec = importlib.util.spec_from_file_location("add_us_states", ROOT / "scripts" / "add-us-states.py")
states_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(states_mod)

STATE_PATH_RE = re.compile(
    r'\s*<path d="[^"]+" data-code="US[A-Z]{2}" data-name="[^"]+">\s*</path>'
)
OUTLINE_PATH_RE = re.compile(
    r'\s*<path class="us-outline" d="[^"]+" data-code="US" data-name="United States">\s*</path>'
)


def convert_polygon(coords, ax, bx, ay, by, postal, src_box, dst_box):
    def convert_ring(ring):
        projected = states_mod.project_ring(ring, ax, bx, ay, by, postal)
        return states_mod.align_to_bbox(projected, src_box, dst_box)

    exterior = convert_ring(coords[0])
    holes = [convert_ring(hole) for hole in coords[1:]]
    polygon = Polygon(exterior, holes)
    if not polygon.is_valid:
        polygon = polygon.buffer(0)
    return polygon


def transform_feature(geometry, ax, bx, ay, by, postal, src_box, dst_box):
    if geometry["type"] == "Polygon":
        polygons = [geometry["coordinates"]]
    elif geometry["type"] == "MultiPolygon":
        polygons = geometry["coordinates"]
    else:
        raise ValueError(geometry["type"])

    parts = []
    for coords in polygons:
        if not states_mod.keep_ring(postal, coords[0]):
            continue
        polygon = convert_polygon(coords, ax, bx, ay, by, postal, src_box, dst_box)
        if polygon.is_empty:
            continue
        if polygon.geom_type == "Polygon":
            parts.append(polygon)
        elif polygon.geom_type == "MultiPolygon":
            parts.extend(list(polygon.geoms))
    if not parts:
        raise RuntimeError(f"No geometry kept for {postal}")
    return unary_union(parts)


def iter_polygons(geom):
    if geom.is_empty:
        return
    if geom.geom_type == "Polygon":
        yield geom
    elif geom.geom_type == "MultiPolygon":
        yield from geom.geoms
    elif geom.geom_type == "GeometryCollection":
        for part in geom.geoms:
            yield from iter_polygons(part)


def path_from_geom(geom) -> str:
    parts = []
    for polygon in iter_polygons(geom):
        rings = [polygon.exterior, *polygon.interiors]
        for ring in rings:
            if len(ring.coords) < 4:
                continue
            coords = " ".join(f"{x:.2f} {y:.2f}" for x, y in ring.coords)
            parts.append(f"M {coords} Z")
    return " ".join(parts)


def state_path(d: str, code: str, name: str) -> str:
    return f' <path d="{d}" data-code="{code}" data-name="{name}">\n </path>'


def outline_path(d: str) -> str:
    return (
        f' <path class="us-outline" d="{d}" data-code="US" data-name="United States">\n'
        " </path>"
    )


def projection_fit(svg_text: str):
    svg = states_mod.svg_centroids(svg_text)
    geo = states_mod.geo_centroids()
    samples = [
        "DE", "IT", "JP", "AU", "BR", "IN", "ZA", "EG", "MX", "AR",
        "CN", "GB", "IE", "NL", "PL", "KR", "CA", "MX",
    ]
    pairs = [(geo[code], svg[code]) for code in samples if code in svg and code in geo]
    return states_mod.fit(pairs)


def load_states(ax, bx, ay, by, dst_boxes):
    data = json.loads((GEO_DIR / "admin1_10m.geojson").read_text(encoding="utf-8"))
    features = []
    grouped = {"AK": [], "HI": [], "L48": []}
    for feat in data["features"]:
        props = feat["properties"]
        if props.get("adm0_a3") != "USA" and props.get("iso_a2") != "US":
            continue
        postal = props.get("postal")
        name = props.get("name_en") or props.get("name")
        if not postal or not name:
            continue
        rings = [
            states_mod.project_ring(ring, ax, bx, ay, by, postal)
            for ring in states_mod.iter_rings(feat["geometry"])
            if states_mod.keep_ring(postal, ring)
        ]
        if not rings:
            raise RuntimeError(f"No rings kept for {postal}")
        features.append((postal, name, feat["geometry"]))
        grouped[states_mod.region_for(postal)].extend(point for ring in rings for point in ring)

    if len(features) != 51:
        raise RuntimeError(f"Expected 51 states, found {len(features)}")

    src_boxes = {name: states_mod.bbox(points) for name, points in grouped.items()}
    built = []
    for postal, name, geometry in features:
        region = states_mod.region_for(postal)
        geom = transform_feature(
            geometry, ax, bx, ay, by, postal, src_boxes[region], dst_boxes[region]
        )
        built.append((postal, name, geom))
    return built


def clean_coverage(geoms):
    snapped = [shapely.set_precision(geom, PRECISION) for geom in geoms]
    if not shapely.coverage_is_valid(snapped):
        raise RuntimeError("State shapes do not form a valid coverage")
    simplified = list(shapely.coverage_simplify(snapped, SIMPLIFY_TOLERANCE))
    simplified = [shapely.set_precision(geom, PRECISION) for geom in simplified]
    if not shapely.coverage_is_valid(simplified):
        raise RuntimeError("Simplified states do not form a valid coverage")
    return simplified


def main() -> None:
    svg_text = SVG_PATH.read_text(encoding="utf-8")
    rollback = ROLLBACK_SVG.read_text(encoding="utf-8")
    ax, bx, ay, by = projection_fit(svg_text)
    dst_boxes = states_mod.svg_us_region_boxes(rollback)
    built = load_states(ax, bx, ay, by, dst_boxes)

    lower = [(postal, name, geom) for postal, name, geom in built if postal not in {"AK", "HI"}]
    lower_geoms = clean_coverage([geom for _, _, geom in lower])
    lower = [
        (postal, name, geom)
        for (postal, name, _), geom in zip(lower, lower_geoms)
    ]

    cleaned = {postal: (name, geom) for postal, name, geom in lower}
    for postal, name, geom in built:
        if postal in {"AK", "HI"}:
            simplified = shapely.set_precision(geom.simplify(SIMPLIFY_TOLERANCE, preserve_topology=True), PRECISION)
            cleaned[postal] = (name, simplified)

    if "DC" in cleaned:
        name, geom = cleaned["DC"]
        cleaned["DC"] = ("District of Columbia", geom)

    lower_union = unary_union([cleaned[postal][1] for postal, _, _ in lower])
    outline_geoms = [
        lower_union,
        cleaned["AK"][1],
        cleaned["HI"][1],
    ]

    paths = []
    for postal in sorted(cleaned, key=lambda code: cleaned[code][0]):
        name, geom = cleaned[postal]
        d = path_from_geom(geom)
        if not d:
            raise RuntimeError(f"Empty path for {postal}")
        paths.append(state_path(d, f"US{postal}", name))
    paths.extend(outline_path(path_from_geom(geom)) for geom in outline_geoms)

    svg_text = STATE_PATH_RE.sub("", svg_text)
    svg_text = OUTLINE_PATH_RE.sub("", svg_text)
    if 'data-code="US' in svg_text or 'class="us-outline"' in svg_text:
        raise RuntimeError("Old state or outline paths are still present")

    insert_at = svg_text.rfind("</svg>")
    svg_text = svg_text[:insert_at] + "\n".join(paths) + "\n" + svg_text[insert_at:]
    SVG_PATH.write_text(svg_text, encoding="utf-8")

    print("states", len(cleaned))
    print("lower coverage", shapely.coverage_is_valid([cleaned[postal][1] for postal, _, _ in lower]))
    print("outline parts", sum(1 for _ in iter_polygons(lower_union)))
    print("svg bytes", SVG_PATH.stat().st_size)


if __name__ == "__main__":
    main()

"""Rebuild the US outline from the current state shapes."""

from __future__ import annotations

import re
from pathlib import Path

from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
SVG_PATH = ROOT / "maps" / "world.svg"
STATE_RE = re.compile(
    r'<path d="([^"]+)" data-code="(US[A-Z]{2})" data-name="[^"]+">\s*</path>'
)
OUTLINE_RE = re.compile(
    r'\s*<path class="us-outline" d="[^"]+" data-code="US" data-name="United States">\s*</path>'
)


def parse_rings(d: str) -> list[list[tuple[float, float]]]:
    rings = []
    for part in d.split("Z"):
        nums = [float(value) for value in re.findall(r"-?\d*\.?\d+", part)]
        if len(nums) < 6:
            continue
        ring = list(zip(nums[0::2], nums[1::2]))
        if ring[0] != ring[-1]:
            ring.append(ring[0])
        rings.append(ring)
    return rings


def geom_from_rings(rings: list[list[tuple[float, float]]]):
    polygons = []
    for ring in rings:
        polygon = Polygon(ring)
        if not polygon.is_valid:
            polygon = polygon.buffer(0)
        if not polygon.is_empty:
            polygons.append(polygon)
    if not polygons:
        return None
    return unary_union(polygons)


def path_from_geom(geom) -> str:
    if geom.is_empty:
        return ""
    polygons = list(geom.geoms) if isinstance(geom, MultiPolygon) else [geom]
    parts = []
    for polygon in polygons:
        if polygon.is_empty:
            continue
        rings = [polygon.exterior, *polygon.interiors]
        for ring in rings:
            coords = " ".join(f"{x:.2f} {y:.2f}" for x, y in ring.coords)
            parts.append(f"M {coords} Z")
    return " ".join(parts)


def outline_path(d: str) -> str:
    return (
        f' <path class="us-outline" d="{d}" data-code="US" data-name="United States">\n'
        " </path>"
    )


def main() -> None:
    svg = SVG_PATH.read_text(encoding="utf-8")
    states = {code: d for d, code in STATE_RE.findall(svg)}
    if len(states) != 51:
        raise RuntimeError(f"Expected 51 state paths, found {len(states)}")

    lower_geoms = []
    for code, d in states.items():
        if code in {"USAK", "USHI"}:
            continue
        geom = geom_from_rings(parse_rings(d))
        if geom is None:
            raise RuntimeError(f"Could not build geometry for {code}")
        lower_geoms.append(geom)

    lower_union = unary_union(lower_geoms)
    lower_d = path_from_geom(lower_union)
    if not lower_d:
        raise RuntimeError("Lower 48 outline is empty")

    outlines = [
        outline_path(lower_d),
        outline_path(states["USAK"]),
        outline_path(states["USHI"]),
    ]

    svg = OUTLINE_RE.sub("", svg)
    if 'class="us-outline"' in svg:
        raise RuntimeError("Old US outline paths are still present")

    insert_at = svg.rfind("</svg>")
    svg = svg[:insert_at] + "\n".join(outlines) + "\n" + svg[insert_at:]
    SVG_PATH.write_text(svg, encoding="utf-8")
    print("wrote outline paths", len(outlines), "svg bytes", SVG_PATH.stat().st_size)


if __name__ == "__main__":
    main()

"""Replace the United States country shape with state shapes on the world SVG."""

from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SVG_PATH = ROOT / "maps" / "world.svg"
GEO_DIR = Path(os.environ["TEMP"]) / "countries-geo"

TOKEN_RE = re.compile(r"([MmLlHhVvCcSsQqTtAaZz])|(-?\d*\.?\d+(?:e[-+]?\d+)?)")
ROBINSON_X = [
    1.0000, 0.9986, 0.9954, 0.9900, 0.9822, 0.9730, 0.9600, 0.9427, 0.9216,
    0.8962, 0.8679, 0.8350, 0.7986, 0.7597, 0.7186, 0.6732, 0.6213, 0.5722, 0.5322,
]
ROBINSON_Y = [
    0.0000, 0.0620, 0.1240, 0.1860, 0.2480, 0.3100, 0.3720, 0.4340, 0.4958,
    0.5571, 0.6176, 0.6769, 0.7346, 0.7903, 0.8435, 0.8936, 0.9394, 0.9761, 1.0000,
]


def robinson(lon: float, lat: float, wrap: bool = True) -> tuple[float, float]:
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


def parse_path(d: str) -> list[tuple[float, float]]:
    tokens = TOKEN_RE.findall(d)
    values: list[str | float] = []
    for cmd, num in tokens:
        values.append(cmd if cmd else float(num))

    points: list[tuple[float, float]] = []
    i = 0
    cx = cy = 0.0
    startx = starty = 0.0
    command = "M"

    def take(n: int) -> list[float]:
        nonlocal i
        chunk = values[i : i + n]
        i += n
        return [float(v) for v in chunk]

    while i < len(values):
        if isinstance(values[i], str):
            command = values[i]
            i += 1
            if command in "Zz":
                cx, cy = startx, starty
                continue
        relative = command.islower()
        op = command.upper()
        if op == "M":
            x, y = take(2)
            if relative:
                x += cx
                y += cy
            cx, cy = x, y
            startx, starty = x, y
            points.append((cx, cy))
            command = "l" if relative else "L"
        elif op == "L":
            x, y = take(2)
            if relative:
                x += cx
                y += cy
            cx, cy = x, y
            points.append((cx, cy))
        elif op == "H":
            x = take(1)[0]
            cx = x + cx if relative else x
            points.append((cx, cy))
        elif op == "V":
            y = take(1)[0]
            cy = y + cy if relative else y
            points.append((cx, cy))
        elif op == "C":
            nums = take(6)
            if relative:
                nums = [
                    nums[0] + cx, nums[1] + cy,
                    nums[2] + cx, nums[3] + cy,
                    nums[4] + cx, nums[5] + cy,
                ]
            cx, cy = nums[4], nums[5]
            points.append((cx, cy))
        else:
            raise ValueError(f"Unsupported path command: {command}")
    return points


def centroid(points: list[tuple[float, float]]) -> tuple[float, float]:
    return sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points)


def bbox(points: list[tuple[float, float]]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def svg_centroids(svg_text: str) -> dict[str, tuple[float, float]]:
    grouped: dict[str, list[tuple[float, float]]] = {}
    for match in re.finditer(r"<path\b([^>]*)>", svg_text):
        attrs = match.group(1)
        code_m = re.search(r'data-code="([^"]+)"', attrs)
        d_m = re.search(r'\bd="([^"]+)"', attrs)
        if not code_m or not d_m:
            continue
        grouped.setdefault(code_m.group(1), []).extend(parse_path(d_m.group(1)))
    return {code: centroid(pts) for code, pts in grouped.items() if pts}


def largest_ring(geom: dict) -> list[list[float]]:
    if geom["type"] == "Polygon":
        return max(geom["coordinates"], key=len)
    rings = [ring for poly in geom["coordinates"] for ring in poly]
    return max(rings, key=len)


def geo_centroids() -> dict[str, tuple[float, float]]:
    data = json.loads((GEO_DIR / "countries_50m.geojson").read_text(encoding="utf-8"))
    result = {}
    for feat in data["features"]:
        iso = feat["properties"].get("ISO_A2")
        if not iso or iso == "-99":
            continue
        ring = largest_ring(feat["geometry"])
        lon = sum(pt[0] for pt in ring) / len(ring)
        lat = sum(pt[1] for pt in ring) / len(ring)
        result[iso] = robinson(lon, lat)
    return result


def fit(pairs):
    n = len(pairs)
    sum_rx = sum(rx for (rx, _), _ in pairs)
    sum_ry = sum(ry for (_, ry), _ in pairs)
    sum_sx = sum(sx for _, (sx, _) in pairs)
    sum_sy = sum(sy for _, (_, sy) in pairs)
    sum_rx2 = sum(rx * rx for (rx, _), _ in pairs)
    sum_ry2 = sum(ry * ry for (_, ry), _ in pairs)
    sum_rx_sx = sum(rx * sx for (rx, _), (sx, _) in pairs)
    sum_ry_sy = sum(ry * sy for (_, ry), (_, sy) in pairs)
    ax = (n * sum_rx_sx - sum_rx * sum_sx) / (n * sum_rx2 - sum_rx * sum_rx)
    bx = (sum_sx - ax * sum_rx) / n
    ay = (n * sum_ry_sy - sum_ry * sum_sy) / (n * sum_ry2 - sum_ry * sum_ry)
    by = (sum_sy - ay * sum_ry) / n
    return ax, bx, ay, by


def iter_rings(geom: dict):
    if geom["type"] == "Polygon":
        yield from geom["coordinates"]
    elif geom["type"] == "MultiPolygon":
        for poly in geom["coordinates"]:
            yield from poly
    else:
        raise ValueError(geom["type"])


def project_ring(ring, ax, bx, ay, by, postal: str):
    points = []
    for lon, lat in ring:
        if postal == "AK" and lon > 0:
            lon -= 360.0
        rx, ry = robinson(lon, lat, wrap=postal != "AK")
        points.append((ax * rx + bx, ay * ry + by))
    return points


def align_to_bbox(points, src_box, dst_box):
    sx0, sy0, sx1, sy1 = src_box
    dx0, dy0, dx1, dy1 = dst_box
    scale_x = (dx1 - dx0) / (sx1 - sx0)
    scale_y = (dy1 - dy0) / (sy1 - sy0)
    return [((x - sx0) * scale_x + dx0, (y - sy0) * scale_y + dy0) for x, y in points]


def douglas_peucker(points, tolerance):
    if len(points) < 3:
        return points

    def dist(point, start, end):
        if start == end:
            return math.hypot(point[0] - start[0], point[1] - start[1])
        num = abs(
            (end[1] - start[1]) * point[0]
            - (end[0] - start[0]) * point[1]
            + end[0] * start[1]
            - end[1] * start[0]
        )
        den = math.hypot(end[0] - start[0], end[1] - start[1])
        return num / den

    max_dist = 0.0
    index = 0
    for i in range(1, len(points) - 1):
        current = dist(points[i], points[0], points[-1])
        if current > max_dist:
            index = i
            max_dist = current
    if max_dist > tolerance:
        left = douglas_peucker(points[: index + 1], tolerance)
        right = douglas_peucker(points[index:], tolerance)
        return left[:-1] + right
    return [points[0], points[-1]]


def simplify_ring(ring, tolerance):
    closed = len(ring) > 1 and ring[0] == ring[-1]
    points = ring[:-1] if closed else list(ring)
    if len(points) < 3:
        return points
    farthest = max(
        range(len(points)),
        key=lambda i: math.hypot(points[i][0] - points[0][0], points[i][1] - points[0][1]),
    )
    first = douglas_peucker(points[: farthest + 1], tolerance)
    second = douglas_peucker(points[farthest:] + [points[0]], tolerance)
    simplified = first[:-1] + second[:-1]
    return simplified if len(simplified) >= 3 else points


def path_from_rings(rings, tolerance):
    parts = []
    for ring in rings:
        simplified = simplify_ring(ring, tolerance)
        if len(simplified) < 3:
            continue
        coords = " ".join(f"{x:.2f} {y:.2f}" for x, y in simplified)
        parts.append(f"M {coords} Z")
    return " ".join(parts)


def svg_us_region_boxes(svg_text: str):
    regions = {"HI": [], "AK": [], "L48": []}
    for match in re.finditer(r"<path\b([^>]*)>", svg_text):
        attrs = match.group(1)
        if 'data-code="US"' not in attrs:
            continue
        d_m = re.search(r'\bd="([^"]+)"', attrs)
        points = parse_path(d_m.group(1))
        ys = [point[1] for point in points]
        if min(ys) > 350:
            regions["HI"].extend(points)
        elif max(ys) < 160:
            regions["AK"].extend(points)
        else:
            regions["L48"].extend(points)
    return {name: bbox(points) for name, points in regions.items()}


def region_for(postal: str) -> str:
    if postal == "AK":
        return "AK"
    if postal == "HI":
        return "HI"
    return "L48"


def keep_ring(postal: str, ring) -> bool:
    if postal != "HI":
        return True
    lons = [point[0] for point in ring]
    lats = [point[1] for point in ring]
    return min(lons) >= -161.0 and max(lats) <= 23.5


def main() -> None:
    svg_text = SVG_PATH.read_text(encoding="utf-8")
    svg = svg_centroids(svg_text)
    geo = geo_centroids()
    samples = ["DE", "IT", "JP", "AU", "BR", "IN", "ZA", "EG", "MX", "AR", "CN", "GB", "IE", "NL", "PL", "KR", "CA", "MX"]
    pairs = [(geo[code], svg[code]) for code in samples if code in svg and code in geo]
    ax, bx, ay, by = fit(pairs)

    states = json.loads((GEO_DIR / "admin1_10m.geojson").read_text(encoding="utf-8"))
    projected = []
    grouped_points = {"AK": [], "HI": [], "L48": []}
    for feat in states["features"]:
        props = feat["properties"]
        if props.get("adm0_a3") != "USA" and props.get("iso_a2") != "US":
            continue
        postal = props.get("postal")
        name = props.get("name_en") or props.get("name")
        if not postal or not name:
            continue
        rings = [
            project_ring(ring, ax, bx, ay, by, postal)
            for ring in iter_rings(feat["geometry"])
            if keep_ring(postal, ring)
        ]
        if not rings:
            raise RuntimeError(f"No rings kept for {postal}")
        projected.append((postal, name, rings))
        grouped_points[region_for(postal)].extend(pt for ring in rings for pt in ring)

    if len(projected) < 51:
        raise RuntimeError(f"Expected 50 states plus DC, found {len(projected)}")

    src_boxes = {name: bbox(points) for name, points in grouped_points.items()}
    dst_boxes = svg_us_region_boxes(svg_text)
    print("projected", src_boxes)
    print("svg", dst_boxes)

    paths = []
    for postal, name, rings in sorted(projected, key=lambda item: item[1]):
        region = region_for(postal)
        aligned = [align_to_bbox(ring, src_boxes[region], dst_boxes[region]) for ring in rings]
        code = f"US{postal}"
        d = path_from_rings(aligned, 0.12)
        paths.append(f' <path d="{d}" data-code="{code}" data-name="{name}">\n </path>')

    svg_text = re.sub(r'\s*<path class="United States"[\s\S]*?</path>', "", svg_text)
    if 'data-code="US"' in svg_text:
        raise RuntimeError("United States country paths are still present")

    insert_at = svg_text.rfind("</svg>")
    svg_text = svg_text[:insert_at] + "\n".join(paths) + "\n" + svg_text[insert_at:]
    SVG_PATH.write_text(svg_text, encoding="utf-8")
    print("wrote", len(paths), "state paths", "svg bytes", SVG_PATH.stat().st_size)


if __name__ == "__main__":
    main()

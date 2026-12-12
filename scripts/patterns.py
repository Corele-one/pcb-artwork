"""Pattern generators in mm, always clipped to an explicit allowed field."""

import math

from cam import EMPTY, parts, require, snap
from shapely import union_all
from shapely.geometry import LineString, Point, Polygon


def clean(g, width, area):
    if g.is_empty:
        return EMPTY
    r = width / 2
    opened = g.buffer(-r, quad_segs=12).buffer(r, quad_segs=12)
    return snap(
        union_all([p for p in parts(opened) if p.area >= area]).simplify(0.0005, preserve_topology=True)
    )


def shapes(b, s):
    x, y, X, Y = b.bounds
    cx, cy = s.get("center", [(x + X) / 2, (y + Y) / 2])
    R = math.hypot(max(abs(cx - x), abs(cx - X)), max(abs(cy - y), abs(cy - Y))) + 1
    kind = s["kind"]
    if kind == "rays":
        count = s.get("count", 24)
        fill = s.get("fill", 0.32)
        require(3 <= count <= 1000 and 0 < fill < 1, "Ray count or fill")
        for i in range(count):
            a = math.tau * i / count + math.radians(s.get("angle", 0))
            d = math.pi * fill / count
            yield Polygon(
                [(cx, cy)]
                + [(cx + 2 * R * math.cos(t), cy + 2 * R * math.sin(t)) for t in (a - d, a + d)]
            )
        return
    pitch, w = s.get("pitch", 3.0), s.get("width", 0.9 if kind == "dots" else 0.36)
    require(pitch > w > 0 and R / pitch < 1000, "Invalid pitch/width")
    n = math.ceil(R / pitch) + 1
    if kind == "rings":
        for i in range(1, n + 1):
            q = Point(cx, cy)
            yield q.buffer(i * pitch, quad_segs=96).difference(q.buffer(i * pitch - w, quad_segs=96))
    elif kind == "dots":
        for i in range(-n, n + 1):
            for j in range(-n, n + 1):
                a, c = cx + i * pitch, cy + j * pitch
                if x - w < a < X + w and y - w < c < Y + w:
                    yield Point(a, c).buffer(w / 2 * (0.4 + 0.6 * (c - y) / (Y - y)))
    elif kind == "waves":
        for i in range(-n, n + 1):
            pts = [
                (cx + j * pitch / 16, cy + i * pitch + 0.32 * pitch * math.sin(j * math.pi / 32))
                for j in range(-16 * n, 16 * n + 1)
            ]
            yield LineString(pts).buffer(w / 2)
    elif kind == "meander":
        for i in range(-n, n + 1):
            pts = [
                (cx + (j + u) * pitch, cy + (i + v) * pitch)
                for j in range(-n, n + 1)
                for u, v in [(0, 0), (0.25, 0), (0.25, 0.5), (0.75, 0.5), (0.75, 0)]
            ]
            yield LineString(pts).buffer(w / 2)
    elif kind == "circuit":
        for i in range(-n, n + 1):
            a = cy + i * pitch
            yield LineString(
                [(x, a), (cx - pitch, a), (cx, a + 0.5 * pitch), (X, a + 0.5 * pitch)]
            ).buffer(w / 2)
            yield Point(cx, a + 0.5 * pitch).buffer(w)
    elif kind == "clouds":
        for i in range(-n, n + 1):
            for j in range(-n, n + 1):
                a, c = cx + j * pitch, cy + i * pitch
                if x - pitch < a < X + pitch and y - pitch < c < Y + pitch:
                    cloud = union_all(
                        [
                            Point(a + u * pitch, c + v * pitch).buffer(rad * pitch)
                            for u, v, rad in [(-0.22, 0, 0.16), (0, 0.09, 0.22), (0.22, 0, 0.16)]
                        ]
                    )
                    cloud = cloud.buffer(0.06 * pitch).buffer(-0.06 * pitch)
                    yield cloud.difference(
                        cloud.buffer(-w - 0.04 * pitch).buffer(0.04 * pitch)
                    ).simplify(0.002, preserve_topology=True)
    else:
        raise ValueError("Unknown pattern " + kind)


def covered_copper_mask(b, specs, custom, cu, op, ink, guard, r):
    margin = r["margin"]
    zone = b.buffer(-r["edge"] - margin)
    for g, gap in [
        (cu, max(r["pattern_copper"], r["copper_gap"])),
        (op, r["pattern_opening"]),
        (ink.union(guard), r["art_gap"]),
    ]:
        zone = zone.difference(g.buffer(gap + margin))
    field = union_all([custom] + [p for s in specs for p in shapes(b, s)])
    return clean(field.intersection(zone), r["copper_width"] + 2 * margin, r["pattern_piece_mm2"])

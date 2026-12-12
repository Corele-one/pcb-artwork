"""Independent post-CAM manufacturing checks. KLayout units are 10 nm."""

import math

from cam import SIDES, parts, require
from klayout import db
from shapely import STRtree, union_all
from shapely.geometry import Point

SCALE = 100000


def rule_checks(g, width, gap):
    def ring(r):
        return [db.Point(round(x * SCALE), round(y * SCALE)) for x, y in r.coords[:-1]]

    region = db.Region()
    for p in parts(g):
        poly = db.Polygon(ring(p.exterior))
        for hole in p.interiors:
            poly.insert_hole(ring(hole))
        region.insert(poly)
    region.merge()
    results = {}
    for name, rule, limit in [("width", region.width_check, width), ("space", region.space_check, gap)]:
        if not limit:
            continue
        pairs = rule(round(limit * SCALE), False, db.Region.Euclidian, 45)
        results[name + "_errors"] = pairs.size()
        if pairs.size():
            results[name + "_first_mm"] = str(next(pairs.each()).to_dtype(1 / SCALE))
    if gap:
        polygons = parts(g)
        tree = STRtree(polygons)
        for i, p in enumerate(polygons):
            for j in tree.query(p, predicate="dwithin", distance=gap):
                if j > i and p.distance(polygons[j]) + 1e-8 < gap:
                    results["separate_gap_errors"] = results.get("separate_gap_errors", 0) + 1
                    results.setdefault("separate_first_mm", p.distance(polygons[j]))
    return results


def slab(board, holes):
    return board.difference(union_all([Point(x, y).buffer(d / 2, quad_segs=256) for x, y, d in holes]))


def measure(board, holes, layers, r):
    require(board.is_valid and board.geom_type == "Polygon" and not board.is_empty, "Invalid board")
    x, y, X, Y = board.bounds
    errors = []

    def test(ok, why):
        if not ok:
            errors.append(why)

    test(X - x <= r["max_width"] + 1e-8 and Y - y <= r["max_height"] + 1e-8, "Board size")
    area = board.area
    for i, (u, v, d) in enumerate(holes):
        p = Point(u, v)
        require(
            d > 0 and board.contains(p) and p.distance(board.boundary) > d / 2, "Hole outside profile"
        )
        test(
            d >= r["min_drill"] and p.distance(board.boundary) - d / 2 >= r["web"],
            "Drill diameter or edge web",
        )
        for a, b, c in holes[:i]:
            dist = math.hypot(a - u, b - v) - (d + c) / 2
            require(dist > 0, "Overlapping drills")
            test(dist >= r["web"], "Drill web")
        area -= math.pi * (d / 2) ** 2
    require(area > 0, "No effective area")
    data = {
        "bounds_mm": board.bounds,
        "net_mm2": area,
        "holes": holes,
        "errors": errors,
        "cutouts": len(board.interiors),
        "profile": rule_checks(board, r["web"], r["web"]),
    }
    test(not any(data["profile"].values()), "Profile width or space")
    total = 0
    for side, keys in SIDES.items():
        cu, op, ink = [layers[k] for k in keys]
        gold = cu.intersection(op)
        test(op.difference(cu).area < 1e-9, side + " unsupported opening")
        gap = None if op.is_empty or ink.is_empty else op.distance(ink)
        test(gap is None or gap + 1e-8 >= r["silk_opening"], side + " silk to opening")
        item = data[side] = {
            "gold_mm2": gold.area,
            "pct": gold.area * 100 / area,
            "silk_to_opening_mm": gap,
        }
        total += gold.area
        for name, g, w, s in [
            ("copper", cu, r["copper_width"], r["copper_gap"]),
            ("gold", gold, r["gold_width"], r["gold_gap"]),
            ("silk", ink, r["silk_width"], None),
        ]:
            stats = item[name] = rule_checks(g, w, s)
            test(not any(stats.values()), side + " " + name + " width or space")
            ps = parts(g)
            stats.update(pieces=len(ps), interiors=sum(len(p.interiors) for p in ps))
            if g.is_empty:
                continue
            test(g.is_valid and board.covers(g), side + " " + name + " containment")
            dist = min(
                [g.distance(board.boundary)] + [g.distance(Point(a, b)) - d / 2 for a, b, d in holes]
            )
            stats["edge_or_hole_mm"] = dist
            test(
                dist + 1e-8 >= r["silk_edge" if name == "silk" else "edge"],
                side + " " + name + " edge/hole",
            )
            stats["smallest_mm2"] = min(p.area for p in ps)
            test(stats["smallest_mm2"] + 1e-8 >= r["min_piece_mm2"], side + " " + name + " islands")
    data.update(total_gold_mm2=total, total_pct=100 * total / area)
    test(data["total_pct"] <= r["limit_pct"], "Hard gold limit")
    test(data["total_pct"] <= r["target_pct"], "Design gold ceiling")
    return data

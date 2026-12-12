"""Semantic material composition. Inputs for both sides use face-on coordinates."""

from collections import defaultdict

from cam import SIDES, parts, require, snap, view
from extract import Source
from patterns import clean, covered_copper_mask
from shapely import union_all
from shapely.geometry import Polygon, box, shape


def region(spec, src, old, r):
    if "geometry" in spec:
        g = shape(spec["geometry"])
        require(g.is_valid and g.geom_type in ("Polygon", "MultiPolygon"), "Invalid polygon")
    elif "component" in spec:
        hit = shape(spec["probe"])
        g = union_all([p for p in parts(old[spec["component"]]) if p.intersects(hit)])
    else:
        require(src is not None, "Selector needs a source image")
        g = src.geometry(spec, r["simplify"])
    require(g.area > 0 or spec.get("optional"), "Empty selection " + str(spec)[:160])
    return g


def profile(cfg, root, r):
    spec = cfg["board"]
    require(not set(spec) - {"long_mm", "outline", "radius", "cutouts", "holes"}, "Unknown board key")
    long = spec["long_mm"]
    require(long > 0, "Invalid size")
    src = Source(root, cfg["front"], long_mm=long)
    if "outline" in spec:
        g = region(spec["outline"], src, {}, r)
        require(len(parts(g)) == 1, "Select one continuous board silhouette")
        b = Polygon(parts(g)[0].exterior)
    else:
        b = box(*src.bounds)
    if spec.get("radius"):
        radius = spec["radius"]
        b = b.buffer(-radius).buffer(radius)
    for cut in spec.get("cutouts", []):
        q = region(cut, src, {}, r)
        require(b.contains_properly(q), "Cutout must be internal and separate")
        b = b.difference(q)
    b = snap(b)
    require(not b.is_empty and b.geom_type == "Polygon" and b.is_valid, "Disconnected or invalid board")
    hits = [tuple(round(float(v), 5) for v in row) for row in spec.get("holes", [])]
    return b, hits, src


def scene(side, cfg, root, board, usable, original, src, r):
    keys = SIDES[side]
    b = view(usable, board, side)
    old = {k: view(original[e], board, side) for k, e in zip(("copper", "opening", "silk"), keys)}
    if src is None and "image" in cfg:
        src = Source(root, cfg, board.bounds)
    reference = (
        Source(root, {"image": cfg["reference"]}, src.bounds if src else board.bounds)
        if "reference" in cfg
        else None
    )

    def get(s):
        return region(s, src, old, r)

    items = []
    for s in cfg.get("regions", []):
        require(
            not set(s)
            - {
                "name",
                "material",
                "select",
                "priority",
                "review",
                "padding",
                "required",
                "fallback",
                "hollow_mm",
            },
            "Unknown region key",
        )
        require(
            s["material"] in ("gold", "silk", "dark", "covered", "protect", "highlight"),
            "Unknown material",
        )
        require(s.get("fallback") in (None, "silk", "covered", "dark", "hollow"), "Invalid fallback")
        g = get(s["select"])
        items.append((s, g))
    require(len({s["name"] for s, g in items}) == len(items), "Duplicate region name")
    locks = union_all([get(s) for s in cfg.get("locks", [])])
    require(locks.is_empty or "baseline" in cfg, "Lock needs baseline")
    baseline = "baseline" in cfg
    mode = cfg.get("mode", "keep" if baseline else "replace")
    require(mode in ("keep", "replace"), "Invalid edit mode")
    if mode == "keep":
        require(
            all(s["material"] in ("covered", "protect") for s, g in items),
            "Use replace with explicit edit area",
        )
    if baseline and mode == "replace":
        require("edit" in cfg or cfg.get("whole_side") is True, "Specify edit scope or whole_side")
    scope = (get(cfg["edit"]) if "edit" in cfg else view(board, board, side)).difference(locks)
    require(not scope.is_empty or not items, "Empty edit scope")
    return {
        "b": b,
        "src": src,
        "reference": reference,
        "items": items,
        "scope": scope,
        "old": old,
        "keep": mode == "keep",
        "patterns": cfg.get("patterns", []),
        "choices": {},
        "locks": locks,
    }


def compose(sc, r):
    old = sc["old"]
    scope = sc["scope"]
    b = sc["b"]
    m = r["margin"]
    sep = r["silk_opening"] + m

    def frozen(k):
        return old[k] if sc["keep"] else old[k].difference(scope)

    fixed_cu, fixed_op, fixed_ink = map(frozen, ("copper", "opening", "silk"))
    groups = defaultdict(list)
    claims = []
    for s, g in sorted(sc["items"], key=lambda t: t[0].get("priority", 3)):
        mat = sc["choices"].get(s["name"], s["material"])
        if mat == "hollow":
            g = g.difference(g.buffer(-s["hollow_mm"]))
            mat = "gold"
        if mat == "gold":
            claims.append((s["name"], g))
        groups[mat].append(g)

    def group(k):
        return union_all(groups[k])

    dark = group("dark")
    hi = group("highlight").difference(dark)
    block = dark.union(hi.buffer(sep)).union(fixed_ink.buffer(sep))
    new = group("gold").difference(block).intersection(scope).intersection(b.buffer(-r["edge"] - m))
    metal = clean(new, max(r["gold_width"], r["copper_width"]) + 2 * m, r["min_piece_mm2"])
    op = snap(fixed_op.union(metal.intersection(scope)))
    cu = snap(fixed_cu.union(metal.intersection(scope)))
    white = (
        group("silk")
        .union(hi)
        .difference(dark)
        .intersection(scope)
        .intersection(b.buffer(-r["silk_edge"] - m))
    )
    # Vector equivalent of subtracting a dilated opening from the white mask.
    ink = clean(white.difference(op.buffer(sep)), r["silk_width"] + 2 * m, r["min_piece_mm2"])
    ink = snap(ink.intersection(scope).union(fixed_ink))
    guard = group("protect").union(dark).union(b.difference(scope))
    pattern = covered_copper_mask(b, sc["patterns"], group("covered"), cu, op, ink, guard, r)
    layers = (snap(cu.union(pattern)), op, ink)
    sc.update(layers=layers, base_cu=cu, pattern=pattern, guard=guard, claims=claims)
    return op.intersection(cu).area


def allocate(scenes, r, net):
    ceiling = net * r["target_pct"] / 100
    areas = {side: compose(sc, r) for side, sc in scenes.items()}
    options = [
        (s.get("priority", 3), side, s["name"], s["fallback"])
        for side, sc in scenes.items()
        for s, g in sc["items"]
        if s["material"] == "gold" and s.get("fallback") and not s.get("required")
    ]
    for _, side, name, action in sorted(options, reverse=True):
        if sum(areas.values()) <= ceiling:
            break
        sc = scenes[side]
        sc["choices"][name] = action
        areas[side] = compose(sc, r)


def audit_side(sc, actual, board, side, r, data):
    """Compare final CAM with intended side view and immutable baseline."""
    info = data[side]
    errors = data["errors"]
    cu, op, ink = [view(actual[e], board, side) for e in SIDES[side]]
    lock = board if side == "front" else view(board, board, side)
    lock = lock.difference(sc["scope"])
    bills = {}
    remain = cu.intersection(op)
    for name, g in sc["claims"]:
        bills[name] = remain.intersection(g).area
        remain = remain.difference(g)
    if sc["keep"] and not remain.is_empty:
        for i, p in enumerate(sorted(parts(remain), key=lambda p: (-p.area, p.bounds)), 1):
            bills[f"CAM-{i}"] = p.area
        remain = remain.difference(remain)
    info.update(
        region_gold_mm2=bills,
        baseline_or_rounding_mm2=remain.area,
        budget_changes=sc["choices"],
        lock_xor_mm2={},
        roundtrip_xor_mm2={},
    )
    if abs(sum(bills.values()) + remain.area - info["gold_mm2"]) > 1e-6:
        errors.append(side + " regional total")
    for k, g, intent in zip(("copper", "opening", "silk"), (cu, op, ink), sc["layers"]):
        delta = g.symmetric_difference(intent).area
        info["roundtrip_xor_mm2"][k] = delta
        if delta > 1e-7:
            errors.append(side + " mirror/readback " + k)
        old = sc["old"][k]
        change = g.symmetric_difference(old).intersection(lock).area
        info["lock_xor_mm2"][k] = change
        if change > 1e-7:
            errors.append(side + " region lock " + k)
        if sc["keep"] and (
            old.difference(g).area > 1e-7 or (k != "copper" and g.difference(old).area > 1e-7)
        ):
            errors.append(side + " changed existing " + k)
    added = snap(cu).difference(sc["base_cu"])
    info["pattern_mm2"] = added.area
    if added.symmetric_difference(sc["pattern"]).area > 1e-7 or added.intersection(op).area > 1e-9:
        errors.append(side + " pattern geometry/opening")
    info["old_copper_lost_mm2"] = sc["old"]["copper"].difference(cu).area
    info["pattern_gold_mm2"] = added.intersection(op).area
    info["gold_delta_mm2"] = (
        info["gold_mm2"] - sc["old"]["copper"].intersection(sc["old"]["opening"]).area
    )
    if sc["patterns"] and added.area <= 1e-7:
        errors.append(side + " requested pattern is empty")
    if added.area > 1e-7:
        info["pattern_to_profile_or_hole_mm"] = added.distance(sc["b"].boundary)
        if min(p.area for p in parts(added)) < r["pattern_piece_mm2"] - 1e-7:
            errors.append(side + " small pattern fragment")
        for name, g, minimum in [
            ("original_copper", sc["base_cu"], r["pattern_copper"]),
            ("openings", op, r["pattern_opening"]),
            ("silk", ink, r["art_gap"]),
            ("protected", sc["guard"], r["art_gap"]),
        ]:
            if g.is_empty:
                continue
            d = added.distance(g)
            info["pattern_to_" + name + "_mm"] = d
            if d + 1e-8 < minimum:
                errors.append(side + " pattern to " + name)
    for s, g in sc["items"]:
        if s["material"] == "gold":
            bills.setdefault(s["name"], 0)
        if s.get("required"):
            target = {"gold": op, "silk": ink, "highlight": ink, "covered": added}.get(s["material"])
            if target is not None and target.intersection(g).area <= 1e-8:
                errors.append(side + " lost required " + s["name"])

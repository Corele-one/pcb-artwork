"""Render only parsed CAM, including nested positive islands inside clear holes."""

from cam import SIDES, ordered, view
from PIL import Image, ImageChops, ImageDraw, ImageOps


def raster(g, bounds, ppm):
    x, y, X, Y = bounds
    image = Image.new("L", (max(1, round((X - x) * ppm)), max(1, round((Y - y) * ppm))))
    draw = ImageDraw.Draw(image)

    def pts(r):
        return [((a - x) * ppm, (Y - c) * ppm) for a, c in r.coords]

    for p in ordered(g):
        draw.polygon(pts(p.exterior), fill=255)
        for hole in p.interiors:
            draw.polygon(pts(hole), fill=0)
    return image


def render(out, board, usable, layers, scenes, r, original=None):
    for side, keys in SIDES.items():
        render_side(out, board, usable, layers, scenes, r, original, side, keys)


def render_side(out, board, usable, layers, scenes, r, original, side, keys):
    colors = r["palette"]
    ppm = r["ppm"]
    x, _, _, Y = board.bounds
    sc = scenes[side]
    base = view(usable, board, side)
    mask = raster(base, board.bounds, ppm)

    def picture(data, save=False):
        cu, op, ink = [view(data[k], board, side) for k in keys]
        im = Image.new("RGB", mask.size, colors["outside"])
        im.paste(colors["mask"], mask=mask)
        for label, g in [("covered", cu.difference(op)), ("gold", cu.intersection(op)), ("silk", ink)]:
            a = raster(g, board.bounds, ppm)
            im.paste(colors[label], mask=a)
            if save:
                a.save(out / f"{side}-{label}.png")
        return im

    im = picture(layers, True)
    im.save(out / f"{side}.png")
    raster(view(layers[keys[0]], board, side).difference(sc["base_cu"]), board.bounds, ppm).save(
        out / f"{side}-pattern.png"
    )

    def pair(other, label):
        sheet = Image.new("RGB", (2 * im.width, im.height))
        sheet.paste(other)
        sheet.paste(im, (im.width, 0))
        sheet.save(out / f"{side}-{label}.png")

    for src, label in [(sc["src"], "compare"), (sc["reference"], "reference")]:
        if src is None:
            continue
        ref = Image.new("RGB", im.size, colors["outside"])
        source = Image.fromarray(src.image)
        a = source.resize(
            (max(1, round(src.w * ppm / src.ppm)), max(1, round(src.h * ppm / src.ppm))),
            Image.Resampling.LANCZOS,
        )
        ref.paste(a, (round((src.x - x) * ppm), round((Y - src.top) * ppm)), a)
        pair(ref, label)
    for i, (spec, g) in enumerate(sc["items"]):
        if spec.get("review") and not g.is_empty:
            a, c, A, C = g.buffer(spec.get("padding", 1)).bounds
            crop = im.crop(
                (round((a - x) * ppm), round((Y - C) * ppm), round((A - x) * ppm), round((Y - c) * ppm))
            )
            crop.resize((crop.width * 2, crop.height * 2)).save(out / f"{side}-roi-{i}.png")
    if original:
        prev = picture(original)
        pair(prev, "before-after")
        ImageOps.autocontrast(ImageChops.difference(im, prev)).save(out / f"{side}-diff.png")

"""Create a face-on polygon selector for a single line of display type."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from shapely.affinity import scale, skew, translate
from shapely.geometry import mapping

from cam import require, snap
from extract import trace


def lettering(text, font, center, height, max_width=None, slant=0, index=0):
    require(text.strip() and "\n" not in text and height > 0, "Need one line and positive height")
    face = ImageFont.truetype(str(font), 384, index=index)
    x, y, X, Y = face.getbbox(text)
    image = Image.new("L", (X - x + 8, Y - y + 8))
    ImageDraw.Draw(image).text((4 - x, 4 - y), text, font=face, fill=255)
    g = trace(np.asarray(image) >= 128, lambda a: a * [1, -1], 0.7)
    require(not g.is_empty, "Empty lettering")
    g = skew(g, xs=slant)
    l, b, r, t = g.bounds
    size = height / (t - b)
    if max_width is not None:
        require(max_width > 0, "Need positive width")
        size = min(size, max_width / (r - l))
    g = scale(g, xfact=size, yfact=size)
    return snap(translate(g, center[0] - (l + r) / 2, center[1] - (b + t) / 2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("text")
    parser.add_argument("font", type=Path)
    parser.add_argument("--center", type=float, nargs=2, required=True)
    parser.add_argument("--height", type=float, required=True)
    parser.add_argument("--max-width", type=float)
    parser.add_argument("--slant", type=float, default=0)
    parser.add_argument("--index", type=int, default=0)
    print(json.dumps({"geometry": mapping(lettering(**vars(parser.parse_args())))}))

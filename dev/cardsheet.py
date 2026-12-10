"""One contact sheet of every card design (chapter, title, stat, list item, lower third, quote; the base design and
each v6 variant) for one look, drawn over frames of any video.

  python dev/cardsheet.py --background my_video.mp4 [--pair editorial] [--font condensed] [--palette gold] [--at 1.6]
"""
import argparse
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "muse_video_autopilot" / "scripts"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from PIL import Image, ImageDraw  # noqa: E402

import cards  # noqa: E402
import common  # noqa: E402
import gfx  # noqa: E402
from fxsheet import frames_of  # noqa: E402

ITEMS = {"chapter": {"text": "The Quiet Method", "number": 2},
         "title": {"text": "Assume It Once", "sub": "Neville Goddard"},
         "stat": {"text": "30", "sub": "years of lectures about Abdullah"},
         "list_item": {"text": "Name the end", "number": 1, "sub": "a state, not a scene"},
         "lower_third": {"text": "Neville Goddard", "sub": "teacher, New York"},
         "quote": {"text": "Neville, you are six months late.", "sub": "Abdullah, as Neville told it", "position": "center"}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--background", required=True)
    ap.add_argument("--pair", default="editorial")
    ap.add_argument("--font", default="condensed")
    ap.add_argument("--palette", default="gold")
    ap.add_argument("--at", type=float, default=1.6)
    ap.add_argument("--out", default="cardsheet.jpg")
    a = ap.parse_args()
    style = common.read_json(common.STYLES_DIR / "documentary.json")
    st = common.apply_recipe(style, {"seed": 1, "palettes": a.palette, "fonts": a.font, "type_pairs": a.pair,
                                     "text_sets": "editorial", "card_sets": "classic"})
    g = st["gfx"]
    cases = [(k, "base") for k in ITEMS] + [tuple(c.split(":")) for c in cards.KINDS]
    tiles = []
    with tempfile.TemporaryDirectory() as tmp:
        bgs = frames_of(a.background, 4, tmp)
        for i, (kind, var) in enumerate(cases):
            g2 = dict(g, card_set={kind: var})
            it = {"kind": kind, "start": 0, "dur": 3.0, **ITEMS[kind]}
            d = Path(tmp) / f"{kind}_{var}"
            res = gfx.render_item(it, g2, d)
            lst = (d / "list.ffconcat").read_text().split("\n")
            files, t = [], 0.0
            for j, ln in enumerate(lst):
                if ln.startswith("file") and j + 1 < len(lst) and lst[j + 1].startswith("duration"):
                    files.append((t, ln[6:-1]))
                    t += float(lst[j + 1].split()[1])
            fn = [f for tt, f in files if tt <= a.at][-1]
            bg = Image.open(bgs[i % 4]).convert("RGBA")
            bg.alpha_composite(Image.open(d / fn), (max(0, res["x"]), max(0, res["y"])))
            im = bg.convert("RGB").resize((640, 360))
            ImageDraw.Draw(im).text((8, 6), f"{kind}:{var}", fill=(255, 255, 0))
            tiles.append(im)
            shutil.rmtree(d, ignore_errors=True)
    sheet = Image.new("RGB", (4 * 640, ((len(tiles) + 3) // 4) * 360))
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % 4) * 640, (i // 4) * 360))
    sheet.save(a.out, quality=85)
    print(a.out, len(tiles), "tiles")


if __name__ == "__main__":
    main()

"""One contact sheet of every text effect for a look (type pair + display font + palette), drawn over frames
of any video, at a moment of the animation. For judging the text system without rendering a video.

  python dev/fxsheet.py --background my_video.mp4 --pair hand --font grotesk --palette amber [--at 1.6] [--out sheet.jpg]

Names: see styles/documentary.json, variety.type_pairs / fonts / palettes.
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "muse_video_autopilot" / "scripts"
sys.path.insert(0, str(ROOT))
from PIL import Image  # noqa: E402

import common  # noqa: E402
import gfx  # noqa: E402

TEXTS = ["The state is simpler", "Assume it once and let go", "Feel it as already true", "Nothing outside can stop it"]
EMPH = ["simpler", "assume", "already", "outside"]
SPOTS = ["lower_left", "mid_right", "lower_center", "upper_left"]


def frames_of(video, n, tmp):
    total = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", video],
                                 capture_output=True, text=True, check=True).stdout.strip())
    out = []
    for i in range(n):
        p = Path(tmp) / f"bg{i}.jpg"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{total * (0.15 + 0.7 * i / max(1, n - 1)):.2f}", "-i", video,
                        "-frames:v", "1", "-vf", "scale=1920:1080", str(p)], check=True)
        out.append(p)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--background", required=True)
    ap.add_argument("--pair", default="editorial")
    ap.add_argument("--font", default="condensed")
    ap.add_argument("--palette", default="gold")
    ap.add_argument("--at", type=float, default=1.6, help="seconds into each effect's animation")
    ap.add_argument("--out", default="fxsheet.jpg")
    a = ap.parse_args()
    style = common.read_json(common.STYLES_DIR / "documentary.json")
    effects = sorted({e for ts in style["variety"]["text_sets"] for e in ts["effects"]})
    st = common.apply_recipe(style, {"seed": 1, "palettes": a.palette, "fonts": a.font, "type_pairs": a.pair,
                                     "text_sets": "editorial"})
    tiles = []
    with tempfile.TemporaryDirectory() as tmp:
        bgs = frames_of(a.background, 4, tmp)
        for k, eff in enumerate(effects):
            d = Path(tmp) / eff
            it = {"kind": eff, "text": TEXTS[k % 4], "emph": EMPH[k % 4], "start": 0, "dur": 3.0, "position": SPOTS[k % 4]}
            res = gfx.render_item(it, st["gfx"], d)
            lst = (d / "list.ffconcat").read_text().split("\n")
            files, t = [], 0.0
            for i, ln in enumerate(lst):
                if ln.startswith("file") and i + 1 < len(lst) and lst[i + 1].startswith("duration"):
                    files.append((t, ln[6:-1]))
                    t += float(lst[i + 1].split()[1])
            fn = [f for tt, f in files if tt <= a.at][-1]
            bg = Image.open(bgs[k % 4]).convert("RGBA")
            bg.alpha_composite(Image.open(d / fn), (max(0, res["x"]), max(0, res["y"])))
            tiles.append((eff, bg.convert("RGB").resize((640, 360))))
            shutil.rmtree(d, ignore_errors=True)
    cols = 4
    sheet = Image.new("RGB", (cols * 640, ((len(tiles) + cols - 1) // cols) * 360))
    for i, (_, t) in enumerate(tiles):
        sheet.paste(t, ((i % cols) * 640, (i // cols) * 360))
    sheet.save(a.out, quality=85)
    print(a.out, "-", ", ".join(e for e, _ in tiles))


if __name__ == "__main__":
    main()

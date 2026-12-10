"""One contact sheet of every frame style and split kind for a test job (after build_media.py), each at a
moment of its shot, without rendering a whole video.

  python dev/layoutsheet.py --job dev_jobs/T1 [--at 1.4] [--out layouts.jpg]
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "muse_video_autopilot" / "scripts"
sys.path.insert(0, str(ROOT))
from PIL import Image, ImageDraw  # noqa: E402

import common  # noqa: E402
import frames  # noqa: E402
import render  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--at", type=float, default=1.4)
    ap.add_argument("--out", default="layouts.jpg")
    a = ap.parse_args()
    job = Path(a.job).resolve()
    style = common.load_style("documentary", job)
    media = common.read_json(job / "media.json")["shots"]
    vids = [job / "media" / v["file"] for v in media.values() if v["file"].endswith(".mp4")][:2]
    pics = [(p, common.probe(p)) for p in vids]
    tiles = []
    N = 90
    with tempfile.TemporaryDirectory() as tmp:
        cases = [("frame", st, None) for st in frames.STYLES] + [("split", None, k) for k in frames.SPLITS]
        for i, (lay, fst, sk) in enumerate(cases):
            s = {"sid": f"t{i}", "frames": N, "k": i, "layout": lay, "side": i, "caption": "New York, 1931",
                 "frame_style": fst, "split_kind": sk, "fxdir": str(Path(tmp) / "fx"), "treatment": None}
            srcs = pics if lay == "split" else pics[:1]
            inp, fc = render.shot_graph(s, srcs[0][0], srcs[0][1], style, "cut", "cut", [], srcs)
            out = Path(tmp) / f"c{i}.jpg"
            cmd = ["ffmpeg", "-y", "-v", "error", *inp, "-filter_complex", fc + f";[v]trim=start={a.at},setpts=PTS-STARTPTS[o]",
                   "-map", "[o]", "-frames:v", "1", str(out)]
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode or not out.exists():
                print("failed", lay, fst or sk, r.stderr[-400:])
                continue
            im = Image.open(out).convert("RGB").resize((640, 360))
            ImageDraw.Draw(im).text((8, 6), f"{lay}: {fst or sk}", fill=(255, 255, 0))
            tiles.append(im)
    sheet = Image.new("RGB", (4 * 640, ((len(tiles) + 3) // 4) * 360))
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % 4) * 640, (i // 4) * 360))
    sheet.save(a.out, quality=85)
    print(a.out, len(tiles), "tiles")


if __name__ == "__main__":
    main()

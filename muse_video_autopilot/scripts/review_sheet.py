"""Contact sheets of a finished video for the visual review.

  python3 review_sheet.py --job <dir> [--per-sheet 16] [--every 0]

Grabs one frame from the middle of EVERY shot in timeline.json by seeking (fast, exact), so
no shot goes unseen (found live: a 20-minute video sampled every 28 s showed only 34 of 218
shots). Each tile is labelled with its time and shot id; shots the fetcher filled on its own
(nobody ranked them) are labelled AUTO in red: look at those first. Tiles go 4 per row, 16 per
sheet. Without a timeline, or with --every N, frames are evenly spaced instead.
Writes review/sheet_NN.jpg and returns their paths with the time of each tile.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ASSETS_DIR, StepError, main_wrap, probe, read_json, run  # noqa: E402


def shot_list(tl):
    res = []
    for sc in tl.get("scenes", []):
        for j, sh in enumerate(sc["shots"]):
            res.append((sh.get("sid") or f"s{int(sc['id']):04d}_{j}", sh["start"], sh["end"]))
    return res


def shot_at(shots, t):
    return next((sid for sid, s, e in shots if s <= t < e), "")


def main(a):
    from PIL import Image, ImageDraw, ImageFont
    job = Path(a.job)
    video = job / "out" / "video.mp4"
    dur = probe(video)["duration"]
    shots = shot_list(read_json(job / "timeline.json", default={}))
    auto = {k for k, v in read_json(job / "media.json", default={"shots": {}})["shots"].items() if v.get("auto")}
    if shots and not a.every:
        times = [min((s + e) / 2, dur - 0.1) for _, s, e in shots]
    elif a.every:
        n = max(1, int(dur // a.every))
        times = [a.every * (i + 0.5) for i in range(n)]
    else:
        n = max(16, min(128, int(dur / 28)))
        times = [dur * (i + 0.5) / n for i in range(n)]
    out = job / "review"
    (out / "f").mkdir(parents=True, exist_ok=True)
    frames = []
    for i, t in enumerate(times):
        p = out / "f" / f"{i:04d}.jpg"
        run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=480:-2",
             "-q:v", "4", str(p)], "review", timeout=120)
        if not p.exists():
            raise StepError("review", f"could not grab a frame at {t:.1f}s")
        frames.append((t, p))
    f = ImageFont.truetype(str(ASSETS_DIR / "fonts" / "Inter.ttf"), 18)
    sheets = []
    for si in range(0, len(frames), a.per_sheet):
        chunk = frames[si:si + a.per_sheet]
        cols, TW, TH = 4, 480, 270
        rows = (len(chunk) + cols - 1) // cols
        img = Image.new("RGB", (cols * (TW + 6) + 6, rows * (TH + 30) + 6), (20, 20, 24))
        d = ImageDraw.Draw(img)
        for k, (t, p) in enumerate(chunk):
            x, y = 6 + (k % cols) * (TW + 6), 6 + (k // cols) * (TH + 30)
            img.paste(Image.open(p).convert("RGB").resize((TW, TH)), (x, y))
            sid = shot_at(shots, t)
            label = f"{int(t // 60)}:{t % 60:04.1f}  {sid}" + ("  AUTO" if sid in auto else "")
            d.text((x + 4, y + TH + 4), label, font=f, fill=(255, 70, 70) if sid in auto else (255, 210, 0))
        sp = out / f"sheet_{si // a.per_sheet + 1:02d}.jpg"
        img.save(sp, quality=85)
        sheets.append({"sheet": str(sp), "times": [round(t, 1) for t, _ in chunk]})
    return {"sheets": sheets, "frames": len(frames), "duration": round(dur, 1), "auto_shots": sorted(auto)}


def cli():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--per-sheet", type=int, default=16)
    ap.add_argument("--every", type=float, default=0)
    return main(ap.parse_args())


if __name__ == "__main__":
    main_wrap(cli)

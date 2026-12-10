"""Stand-in footage for a local test job: one clip per shot of timeline.json, cut from any video you have
(every 5th shot a still, to exercise the photo moves). Writes media/ and media.json like fetch_media.py does.

  python dev/build_media.py --job dev_jobs/T1 --footage my_video.mp4 [--skip 0:00-0:20,5:10-5:30]

--skip: stretches of the footage not to use (burned-in text, black frames...), as start-end in m:ss.
"""
import argparse
import json
import random
import subprocess
from pathlib import Path


def secs(x):
    m, _, s = x.strip().partition(":")
    return float(m) * 60 + float(s) if s else float(m)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--footage", required=True)
    ap.add_argument("--skip", default="")
    ap.add_argument("--seed", type=int, default=5)
    a = ap.parse_args()
    job = Path(a.job)
    total = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                  a.footage], capture_output=True, text=True, check=True).stdout.strip())
    skips = [tuple(secs(p) for p in r.split("-")) for r in a.skip.split(",") if "-" in r]
    tl = json.loads((job / "timeline.json").read_text(encoding="utf-8"))
    rnd = random.Random(a.seed)
    (job / "media").mkdir(exist_ok=True)
    media, k = {}, 0
    for sc in tl["scenes"]:
        for j, sh in enumerate(sc["shots"]):
            sid = f"s{int(sc['id']):04d}_{j}"
            if sh.get("layout") in ("map", "chart", "timeline"):
                continue
            need = sh["dur"] + 1.0
            for _ in range(200):
                st = rnd.uniform(total * 0.03, max(total * 0.03, total * 0.97 - need))
                if not any(st < b and st + need > a_ for a_, b in skips):
                    break
            k += 1
            if k % 5 == 0:
                out = job / "media" / f"{sid}.jpg"
                cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{st:.2f}", "-i", a.footage, "-frames:v", "1", "-q:v", "2", str(out)]
            else:
                out = job / "media" / f"{sid}.mp4"
                cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{st:.2f}", "-t", f"{need:.2f}", "-i", a.footage, "-an",
                       "-c:v", "libx264", "-crf", "16", "-preset", "veryfast", str(out)]
            subprocess.run(cmd, check=True)
            media[sid] = {"file": out.name, "source": "test", "id": f"test-{sid}"}
            if sh.get("layout") == "split":
                media[sid + "b"] = media[sid]
    (job / "media.json").write_text(json.dumps({"shots": media}, indent=1), encoding="utf-8")
    print(json.dumps({"shots": len(media)}))


if __name__ == "__main__":
    main()

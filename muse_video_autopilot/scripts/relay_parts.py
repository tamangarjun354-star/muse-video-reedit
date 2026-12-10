"""Cut a finished video into pieces for the PC relay (v6.0.4).

  python3 relay_parts.py --job <dir> [--part-mb 500]
      -> {"dir": ".../out/relay", "parts": [...], "manifest": "relay.json", "size_mb": ..., "sha256": ...}

Why: Muse's Drive tool sends a file in one unchunked request, and Google's server often breaks it on big files
(1.2-2.8 GB failed again and again, 770-800 MB always went through). With Settings.pc_relay = on, a video over
1 GB is not shrunk: it is cut into exact byte pieces of --part-mb (no re-encode, nothing lost), Muse uploads the
pieces and then relay.json into a `_relay` folder inside the video's Drive folder, and the user's always-on PC
(pc_relay/muse_relay.py, through Google Drive for desktop) joins them back into the identical video.mp4, checks
its SHA-256 and saves it next to them. Muse's next relay check sees video.mp4 at the full size and marks the row
DONE.

relay.json is uploaded last on purpose: the PC starts only when it is there, so it never joins half the pieces.
"""
import argparse
import hashlib
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import StepError, log, main_wrap, write_json  # noqa: E402

PART_MB = 500
CHUNK = 8 << 20


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--part-mb", type=int, default=PART_MB)
    a = ap.parse_args()
    job = Path(a.job).resolve()
    video = job / "out" / "video.mp4"
    if not video.exists():
        raise StepError("relay", "out/video.mp4 missing: render first", retry=False)
    rdir = job / "out" / "relay"
    rdir.mkdir(parents=True, exist_ok=True)
    for old in rdir.glob("video.mp4.part*"):   # pieces of an earlier cut of this job only
        old.unlink()
    size = video.stat().st_size
    part_bytes = a.part_mb * 1_000_000
    n = max(1, -(-size // part_bytes))
    full, parts = hashlib.sha256(), []
    with open(video, "rb") as src:
        for i in range(n):
            name = f"video.mp4.part{i + 1:02d}of{n:02d}"
            h, left = hashlib.sha256(), min(part_bytes, size - i * part_bytes)
            with open(rdir / name, "wb") as dst:
                while left:
                    b = src.read(min(CHUNK, left))
                    if not b:
                        raise StepError("relay", f"video.mp4 ended early while writing {name}")
                    dst.write(b)
                    h.update(b)
                    full.update(b)
                    left -= len(b)
            parts.append({"name": name, "size": (rdir / name).stat().st_size, "sha256": h.hexdigest()})
    if sum(p["size"] for p in parts) != size:
        raise StepError("relay", "the pieces don't add up to the video's size")
    manifest = {"kind": "muse_video_autopilot_relay", "version": 1, "id": job.name, "file": "video.mp4",
                "size": size, "sha256": full.hexdigest(), "parts": parts,
                "made": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    write_json(rdir / "relay.json", manifest)
    log(f"relay: {size / 1e6:.0f} MB in {n} pieces of {a.part_mb} MB")
    return {"dir": str(rdir), "parts": [p["name"] for p in parts], "manifest": "relay.json",
            "upload_order": [p["name"] for p in parts] + ["relay.json"], "size": size,
            "size_mb": round(size / 1e6, 1), "sha256": manifest["sha256"]}


if __name__ == "__main__":
    main_wrap(main)

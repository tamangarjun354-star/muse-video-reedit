"""Keep a finished video under the size Muse's Drive upload gets through (v6.0.3).

  python3 fit_size.py --job <dir> [--max-mb 750]
      -> {"changed": bool, "size_mb": ..., "from_mb": ..., "codec": ..., "video_kbps": ...}

Found live: Muse's Drive tool sends a file in one unchunked request (no resumable upload). Across V0011-V0016:
about 1.8 GB always failed, about 1.17 GB was a coin toss (V0013 failed 13 times), 770-800 MB went through
first time, every time (a 1.9 GB file did get through once: the failures are a long single upload breaking,
so the bigger the file the worse its odds). A video over --max-mb is encoded again at the bitrate that fits it (1080p kept, audio
copied untouched), checked for length and size, and replaces out/video.mp4. The full-size file is kept as
render/video_full.mp4 until the job folder is cleaned. When the bitrate that fits is low (a long video), HEVC
is used if this ffmpeg has it: about the same picture at half the bitrate of H.264, and YouTube takes it.

The upload step (SKILL.md step 9) tries the full-quality file first and runs this only when Drive's upload of
it keeps failing; then --max-mb 550 if a 750 MB upload fails too (it starts again from the original).
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import StepError, log, main_wrap, probe, run  # noqa: E402

MAX_MB = 750        # the largest size that uploaded reliably (see above)
HEVC_BELOW = 4500   # kbit/s: under this H.264 1080p starts to look soft, so HEVC is used when available
LOW_KBPS = 1800     # under this (HEVC) a long video looks soft: still made, but reported


def has_encoder(name):
    try:
        out = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=60).stdout
        return f" {name} " in out
    except Exception:
        return False


def audio_kbps(video):
    try:
        raw = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=bit_rate",
                              "-of", "json", str(video)], capture_output=True, text=True, timeout=120).stdout
        br = (json.loads(raw).get("streams") or [{}])[0].get("bit_rate")
        return int(br) / 1000 if br and str(br).isdigit() else 192.0
    except Exception:
        return 192.0


def encode(src, dst, kbps, codec):
    v = (["-c:v", "libx265", "-preset", "faster", "-tag:v", "hvc1", "-x265-params", "log-level=error"] if codec == "hevc"
         else ["-c:v", "libx264", "-preset", "veryfast"])
    run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0", *v,
         "-b:v", f"{kbps}k", "-maxrate", f"{int(kbps * 1.3)}k", "-bufsize", f"{kbps * 2}k", "-pix_fmt", "yuv420p",
         "-g", "60", "-c:a", "copy", "-map_metadata", "-1", "-movflags", "+faststart", str(dst)],
        "fit_size", timeout=8 * 3600)


def fit(video, max_mb=MAX_MB, keep=None):
    """encode `video` again when it is over max_mb; returns what happened (the file is replaced in place)"""
    video = Path(video)
    keep = Path(keep) if keep else video.parent.parent / "render" / "video_full.mp4"
    size = video.stat().st_size / 1e6
    if size <= max_mb:
        return {"changed": False, "size_mb": round(size, 1), "max_mb": max_mb}
    # a second, smaller fit (550 after 750) starts again from the full-quality original, never from a fit
    src = keep if keep.exists() and keep.stat().st_size > video.stat().st_size else video
    src_mb = src.stat().st_size / 1e6
    p = probe(src)
    dur = p["duration"]
    # MB -> kbit/s over the whole length; 6% kept back for the container and the bitrate's swing around its target
    kbps = int(max_mb * 8000 * 0.94 / dur - audio_kbps(src))
    if kbps < 300:
        raise StepError("fit_size", f"{dur / 60:.0f} min cannot fit in {max_mb} MB", retry=False)
    codec = "hevc" if kbps < HEVC_BELOW and has_encoder("libx265") else "h264"
    tmp = video.with_name(video.stem + "_fit.mp4")
    log(f"fit_size: {size:.0f} MB over {max_mb} MB - {codec} at {kbps} kbit/s")
    for attempt in range(2):
        encode(src, tmp, kbps, codec)
        got = tmp.stat().st_size / 1e6
        if got <= max_mb:
            break
        kbps = int(kbps * max_mb / got * 0.95)   # single-pass rate control overshot: once more, lower
        log(f"fit_size: came out {got:.0f} MB - again at {kbps} kbit/s")
    else:
        tmp.unlink(missing_ok=True)
        raise StepError("fit_size", f"still {got:.0f} MB after two encodes (limit {max_mb} MB)")
    q = probe(tmp)
    if not q["has_video"] or not q["has_audio"] or abs(q["duration"] - dur) > 0.5 or (q["width"], q["height"]) != (p["width"], p["height"]):
        tmp.unlink(missing_ok=True)
        raise StepError("fit_size", f"the smaller file is wrong: {q['duration']:.1f} s {q['width']}x{q['height']}, "
                                    f"expected {dur:.1f} s {p['width']}x{p['height']}")
    keep.parent.mkdir(parents=True, exist_ok=True)
    if src == video:
        os.replace(video, keep)     # the original is kept for a later, smaller fit
    os.replace(tmp, video)
    res = {"changed": True, "from_mb": round(src_mb, 1), "size_mb": round(got, 1), "max_mb": max_mb,
           "codec": codec, "video_kbps": kbps, "full_size_kept": str(keep)}
    if kbps < (LOW_KBPS if codec == "hevc" else HEVC_BELOW * 0.6):
        res["warning"] = f"{kbps} kbit/s {codec}: the picture will be softer than usual (a long video in {max_mb} MB)"
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--max-mb", type=int, default=MAX_MB)
    a = ap.parse_args()
    video = Path(a.job) / "out" / "video.mp4"
    if not video.exists():
        raise StepError("fit_size", "out/video.mp4 missing: render first", retry=False)
    return fit(video, a.max_mb, Path(a.job) / "render" / "video_full.mp4")


if __name__ == "__main__":
    main_wrap(main)

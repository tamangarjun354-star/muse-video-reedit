"""A ready video from the row's Video column: check it and take its sound as the voice track.

  python3 ready_video.py prep --job <dir>

The row's Video link (a finished video from the user's own video maker, with its voice and its music) is
downloaded by Muse into <job>/ready/ (Drive files with the Drive connector; other links with
`links.py --into ready`). prep then:
  - checks the file: a picture of at least 640 px wide, a sound track, at least 10 s
  - writes <job>/voice.mp3 = the video's whole sound (voice + its own music), stereo, untouched.
    The rest of the pipeline treats it as the voice-over: ai33.py stt times the words from it, the
    render lays it under the new edit as it is and only normalises the final loudness.
  - writes <job>/ready.json (the source file, its length, size, frame rate)

Then: ai33.py stt -> plan.json -> plan.py timeline -> fetch_media.py --mode ready (every shot cut from
the ready video at the same moment of the narration) -> render with --music none (the video already has
its music) -> review -> qc -> upload, as for every other row.

Prints one JSON line, as every script here.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import StepError, log, main_wrap, probe, read_json, run, write_json  # noqa: E402

VIDEO_EXT = (".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi", ".mpg", ".mpeg", ".ts")


def source_file(job):
    """the ready video in <job>/ready/ (the biggest video file there)"""
    d = job / "ready"
    files = [p for p in d.glob("*") if p.is_file() and p.suffix.lower() in VIDEO_EXT] if d.is_dir() else []
    if not files:
        raise StepError("ready", f"no video in {d}: download the row's Video link there first", retry=False)
    return max(files, key=lambda p: p.stat().st_size)


def black_ranges(src):
    """[[start, end], ...] of black picture of 0.5 s or more (decoded at 4 frames a second, small: quick)"""
    import re
    import subprocess
    try:
        err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(src), "-an", "-vf",
                              "fps=4,scale=320:-2,blackdetect=d=0.5:pix_th=0.10", "-f", "null", "-"],
                             capture_output=True, text=True, timeout=5400, encoding="utf-8", errors="replace").stderr
    except subprocess.TimeoutExpired:
        log("warning: black detection timed out: skipped")
        return []
    return [[round(float(a), 2), round(float(b), 2)]
            for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", err or "")]


def prep(a):
    job = Path(a.job).resolve()
    src = source_file(job)
    info = probe(src)
    if not info["has_video"]:
        raise StepError("ready", f"{src.name} has no picture", retry=False)
    if not info["has_audio"]:
        raise StepError("ready", f"{src.name} has no sound: the ready video must carry its voice-over", retry=False)
    if info["duration"] < 10:
        raise StepError("ready", f"{src.name} is only {info['duration']:.1f} s long", retry=False)
    if info["width"] < 640:
        raise StepError("ready", f"{src.name} is only {info['width']}x{info['height']}: too small for a 1080p edit",
                        retry=False)
    if info["width"] < 1280:
        log(f"warning: the ready video is {info['width']}x{info['height']}; it will look soft at 1920x1080")

    voice = job / "voice.mp3"
    old = read_json(job / "ready.json", default={})
    fresh = voice.exists() and old.get("source") == src.name and old.get("bytes") == src.stat().st_size
    if fresh:
        try:
            fresh = abs(probe(voice)["duration"] - info["duration"]) < 1.0
        except StepError:
            fresh = False
    if not fresh:
        # the whole sound, kept stereo and as loud as it is (render.py normalises the final mix to -14 LUFS)
        run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-map", "0:a:0", "-vn", "-ac", "2", "-ar", "48000",
             "-b:a", "192k", str(voice)], "ready", timeout=3600)
    # black stretches (fade-outs, a black intro): no shot may sit on one (render.py fails a video with >2 s of black)
    if fresh and "black" in old:
        black = old["black"]
    else:
        black = black_ranges(src)
        if black:
            log(f"black stretches in the ready video: {black[:10]}")
    vd = probe(voice)["duration"]
    if abs(vd - info["duration"]) > 1.5:
        log(f"warning: the sound ({vd:.1f} s) and the picture ({info['duration']:.1f} s) differ in length")
    data = {"source": src.name, "path": str(src), "bytes": src.stat().st_size, "duration": round(info["duration"], 2),
            "width": info["width"], "height": info["height"], "fps": round(info["fps"], 3),
            "audio": "voice + music (from the video)", "black": black}
    write_json(job / "ready.json", data)
    return {**{k: data[k] for k in ("source", "duration", "width", "height")}, "voice": str(voice),
            "minutes": round(info["duration"] / 60, 1),
            "next": "ai33.py stt --job <dir> (add --keep-script if the row also gave the script)"}


def cli():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    x = sp.add_parser("prep")
    x.add_argument("--job", required=True)
    a = ap.parse_args()
    return {"prep": prep}[a.cmd](a)


if __name__ == "__main__":
    main_wrap(cli)

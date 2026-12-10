"""Download the row's Footage Links (the user's own or licensed clips) into <job>/own/.

  python3 links.py --job <dir> --links "<one link per line>"
  python3 links.py --job <dir> --links "<the Video cell>" --into ready   (a ready video: whole file, no limits
                                                                          on length, into <job>/ready/)

Uses yt-dlp for pages (Vimeo with downloads allowed by its owner, Internet Archive, Wikimedia
Commons, Dailymotion/other sites the user has rights to) and curl for direct file links.
Google Drive links are NOT handled here: Muse downloads those with the Drive connector.

YouTube links are always skipped: YouTube's terms forbid downloading except through its own
buttons, and reposting other channels' clips is what YouTube's reused-content rules demonetise.
To use a YouTube video you own, download it in YouTube Studio and put it in Drive.

Each link gets up to 1080p, max 400 MB, and the first 20 minutes. Prints one JSON line:
{"ok": true, "saved": [...], "skipped": [{"link", "why"}]}  (ok is false only if nothing was saved)
"""
import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import StepError, download, log, main_wrap, probe  # noqa: E402

BLOCKED = re.compile(r"(^|\.)(youtube\.com|youtu\.be|youtube-nocookie\.com)$", re.I)
FILE_EXT = (".mp4", ".mov", ".mkv", ".webm", ".m4v", ".ogv", ".avi", ".mpg", ".mpeg", ".flv", ".jpg", ".jpeg", ".png")


def host(url):
    m = re.match(r"https?://([^/:?#]+)", url.strip(), re.I)
    return (m.group(1).lower() if m else "")


PYLIB = Path.home() / "workspace" / "video-autopilot" / "tools" / "pylib"   # survives VM restarts


def _works(cmd, env=None):
    try:
        subprocess.run(cmd + ["--version"], capture_output=True, check=True, timeout=60, env=env)
        return True
    except Exception:
        return False


def ytdlp_cmd():
    """find yt-dlp; if missing, install it into the work folder (found live: a VM restart wiped the
    system-wide copy, and PYTHONNOUSERSITE=1 hides ~/.local). Returns (cmd, env) or (None, None)."""
    import os
    if shutil.which("yt-dlp") and _works(["yt-dlp"]):
        return ["yt-dlp"], None
    if _works([sys.executable, "-m", "yt_dlp"]):
        return [sys.executable, "-m", "yt_dlp"], None
    env = dict(os.environ, PYTHONPATH=str(PYLIB) + os.pathsep + os.environ.get("PYTHONPATH", ""))
    if not _works([sys.executable, "-m", "yt_dlp"], env):
        log(f"yt-dlp missing: installing it into {PYLIB}")
        PYLIB.mkdir(parents=True, exist_ok=True)
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--upgrade", "--target", str(PYLIB), "yt-dlp"],
                           capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            log("pip failed: " + (r.stderr or "").strip()[-200:])
            return None, None
    return ([sys.executable, "-m", "yt_dlp"], env) if _works([sys.executable, "-m", "yt_dlp"], env) else (None, None)


def main(a):
    job = Path(a.job)
    ready = a.into == "ready"
    dest = job / a.into
    dest.mkdir(parents=True, exist_ok=True)
    links = [x.strip() for x in re.split(r"[\n\r,; ]+", a.links or "") if x.strip().startswith("http")]
    if not links:
        raise StepError("links", "no http(s) links given", retry=False)
    saved, skipped = [], []
    ytdlp, ytenv = None, None
    for i, url in enumerate(links, 1):
        h = host(url)
        if BLOCKED.search(h):
            skipped.append({"link": url, "why": "YouTube links are skipped (YouTube's terms): upload the file to Drive"})
            continue
        if "drive.google.com" in h or "docs.google.com" in h:
            skipped.append({"link": url, "why": "Drive link: download it with the Drive connector into own/"})
            continue
        if ready and saved:
            skipped.append({"link": url, "why": "a row takes one ready video: only the first link is used"})
            continue
        base = dest / (f"ready{i:02d}" if ready else f"link{i:02d}")
        try:
            if url.lower().split("?")[0].endswith(FILE_EXT):
                ext = "." + url.lower().split("?")[0].rsplit(".", 1)[1]
                p = download(url, base.with_suffix(ext), "links", max_mb=6000 if ready else 400)
            else:
                if not ytdlp:
                    ytdlp, ytenv = ytdlp_cmd()
                if not ytdlp:
                    raise StepError("links", "yt-dlp is missing and could not be installed", retry=True)
                cmd = ytdlp + ["--no-playlist", "--no-progress", "--restrict-filenames", "--max-filesize", "6G" if ready else "400M",
                               "-f", "bv*[height<=1080][ext=mp4]+ba/b[height<=1080]/bv*+ba/b", "--merge-output-format", "mp4",
                               *([] if ready else ["--download-sections", "*0-1200"]), "-o", str(base) + ".%(ext)s", url]
                log("run: " + " ".join(cmd[:3]) + " ... " + url)
                r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3600, env=ytenv)
                got = sorted(dest.glob(base.name + ".*"))
                got = [g for g in got if g.suffix.lower() in FILE_EXT]
                if not got:   # (a finished file counts even if yt-dlp exits non-zero on a side step)
                    tail = (r.stderr or "").strip().splitlines()[-1:] or ["no file"]
                    raise StepError("links", f"yt-dlp: {tail[0][:200]}")
                p = got[0]
            info = probe(p)
            if not info["has_video"]:
                raise StepError("links", "no picture in the file")
            if ready and not info["has_audio"]:
                p.unlink(missing_ok=True)
                raise StepError("links", "the ready video has no sound")
            if info["width"] < (640 if ready else 960):
                p.unlink(missing_ok=True)
                raise StepError("links", f"only {info['width']}x{info['height']}: too low for a 1080p video")
            saved.append({"link": url, "file": str(p), "duration": round(info["duration"], 1),
                          "size": f"{info['width']}x{info['height']}"})
        except StepError as e:
            skipped.append({"link": url, "why": e.msg})
    if not saved:
        raise StepError("links", f"nothing downloaded: {skipped[:5]}", retry=False)
    return {"saved": saved, "skipped": skipped, "next": "ready_video.py prep" if ready else "fetch_media.py --mode own"}


def cli():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--links", required=True, help="the Footage Links cell: one link per line")
    ap.add_argument("--into", default="own", choices=["own", "ready"], help="ready: the row's Video (one whole video)")
    return main(ap.parse_args())


if __name__ == "__main__":
    main_wrap(cli)

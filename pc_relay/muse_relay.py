"""PC relay for Muse Video Autopilot: puts full-size videos into Google Drive.

Muse's Drive tool can't reliably upload a video over about 1 GB in one go. With the sheet's Settings.pc_relay = on,
Muse cuts a big video into exact 500 MB pieces and uploads them, with relay.json last, into a `_relay` folder inside
the video's Drive folder. This script runs on your always-on Windows PC every 15 minutes (install_task.ps1). Through
Google Drive for desktop it finds each `_relay/relay.json`, joins the pieces back into the identical video (every
piece and the whole file are checked by SHA-256), and saves `video.mp4` in the video's folder. Drive for desktop then
uploads it in resumable chunks, which works at any size. Muse's next run sees the full-size video.mp4 and marks the
row DONE.

  pythonw muse_relay.py            one pass (what the scheduled task runs)
  python  muse_relay.py --status   what is waiting, done or missing, without changing anything

Needs: Python 3.8+, and Google Drive for desktop signed in to the Google account that owns the Muse sheet (its
"Muse Video Autopilot/Output" folder must show up under "My Drive" on one of its drive letters).
Settings in config.json next to this file (all optional):
  "roots": ["G:\\\\My Drive\\\\Muse Video Autopilot\\\\Output"]  folders that hold the video folders (default: found)
  "work_dir": "E:\\\\muse_relay"                                 where the video is joined first (default: temp)
  "delete_parts_after_join": false     true = move the pieces to Drive's trash once video.mp4 is saved and checked
Log: relay.log next to this file.
"""
import argparse
import hashlib
import json
import os
import shutil
import string
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "config.json"
LOG = HERE / "relay.log"
LOCK = HERE / "relay.lock"
OUTPUT_SUBPATH = Path("My Drive") / "Muse Video Autopilot" / "Output"
DRIVE_LAUNCHER = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Google" / "Drive File Stream" / "launch.bat"
CHUNK = 8 << 20


def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}"
    print(line)
    try:
        if LOG.exists() and LOG.stat().st_size > 2_000_000:   # keep the log small
            LOG.replace(LOG.with_suffix(".old.log"))
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def load_config(path=CONFIG):
    cfg = {"roots": [], "work_dir": "", "delete_parts_after_join": False}
    if path.exists():
        try:
            cfg.update(json.loads(path.read_text(encoding="utf-8")))
        except Exception as e:
            log(f"config.json unreadable ({e}): using defaults")
    return cfg


def drive_letters():
    """drive letters that look like Google Drive for desktop mounts (they hold a 'My Drive' folder)"""
    return [f"{d}:\\" for d in string.ascii_uppercase if os.path.isdir(f"{d}:\\My Drive")]


def ensure_drive_running():
    if drive_letters():
        return True
    if DRIVE_LAUNCHER.exists():
        log("Google Drive for desktop isn't running: starting it")
        subprocess.Popen(["cmd", "/c", str(DRIVE_LAUNCHER)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for _ in range(60):
            time.sleep(2)
            if drive_letters():
                return True
    return False


def roots(cfg):
    if cfg.get("roots"):
        return [Path(r) for r in cfg["roots"] if Path(r).is_dir()]
    return [Path(d) / OUTPUT_SUBPATH for d in drive_letters() if (Path(d) / OUTPUT_SUBPATH).is_dir()]


def manifests(root):
    for folder in sorted(root.iterdir()):
        m = folder / "_relay" / "relay.json"
        if folder.is_dir() and m.is_file():
            yield m


def read_manifest(path):
    m = json.loads(path.read_text(encoding="utf-8"))
    if m.get("kind") != "muse_video_autopilot_relay" or not m.get("parts"):
        raise ValueError("not a Muse relay manifest")
    return m


def state(mpath, m):
    folder, rdir = mpath.parent.parent, mpath.parent
    target = folder / m["file"]
    if target.is_file() and target.stat().st_size == m["size"]:
        return "done"
    if (rdir / "relay_error.json").is_file():              # failed before: Muse falls back; don't retry forever
        return "failed: " + json.loads((rdir / "relay_error.json").read_text(encoding="utf-8")).get("error", "?")
    if (rdir / "relay_cancelled.json").is_file():          # Muse gave up waiting and uploaded a smaller copy
        return "cancelled"
    missing = [p["name"] for p in m["parts"] if not (rdir / p["name"]).is_file()
               or (rdir / p["name"]).stat().st_size != p["size"]]
    return f"waiting for {len(missing)} piece(s)" if missing else "ready"


def join(mpath, m, cfg):
    folder, rdir = mpath.parent.parent, mpath.parent
    work = Path(cfg.get("work_dir") or tempfile.gettempdir()) / "muse_relay" / str(m.get("id", folder.name))
    work.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(work).free
    if free < m["size"] * 1.1:
        raise RuntimeError(f"not enough space in {work} ({free / 1e9:.1f} GB free, need {m['size'] / 1e9:.1f} GB)")
    local = work / m["file"]
    t0, full = time.time(), hashlib.sha256()
    with open(local, "wb") as out:
        for p in m["parts"]:
            h = hashlib.sha256()
            with open(rdir / p["name"], "rb") as src:   # Drive for desktop downloads the piece as it is read
                while True:
                    b = src.read(CHUNK)
                    if not b:
                        break
                    out.write(b)
                    h.update(b)
                    full.update(b)
            if h.hexdigest() != p["sha256"]:
                raise RuntimeError(f"{p['name']} is damaged (checksum differs): Muse will upload a smaller copy instead")
    if local.stat().st_size != m["size"] or full.hexdigest() != m["sha256"]:
        raise RuntimeError("the joined video doesn't match relay.json (size or checksum)")
    log(f"{folder.name}: joined {len(m['parts'])} pieces, {m['size'] / 1e6:.0f} MB, checksum ok "
        f"({time.time() - t0:.0f} s)")
    tmp = folder / (m["file"] + ".relaytmp")
    shutil.copyfile(local, tmp)                      # into Drive for desktop: it uploads in resumable chunks
    if tmp.stat().st_size != m["size"]:
        raise RuntimeError("the copy into Google Drive came out the wrong size")
    os.replace(tmp, folder / m["file"])
    local.unlink(missing_ok=True)
    (rdir / "relay_done.json").write_text(json.dumps(
        {"file": m["file"], "size": m["size"], "sha256": m["sha256"],
         "joined_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, indent=2), encoding="utf-8")
    log(f"{folder.name}: video.mp4 saved in its Drive folder; Drive for desktop is uploading it")
    if cfg.get("delete_parts_after_join"):
        for p in m["parts"]:
            (rdir / p["name"]).unlink(missing_ok=True)   # goes to Drive's trash (recoverable for 30 days)
        log(f"{folder.name}: pieces moved to Drive's trash")


def heartbeat(root):
    """tell Muse this PC is on: <root>/_pc_relay_alive.json, rewritten at most once an hour"""
    hb = root / "_pc_relay_alive.json"
    try:
        if hb.is_file() and time.time() - json.loads(hb.read_text(encoding="utf-8")).get("t", 0) < 3600:
            return
    except Exception:
        pass
    try:
        hb.write_text(json.dumps({"t": int(time.time()), "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                  "every_minutes": 15}), encoding="utf-8")
    except OSError as e:
        log(f"couldn't write {hb.name}: {e}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", action="store_true", help="list relays and change nothing")
    ap.add_argument("--config", default=str(CONFIG), help="another config file (testing)")
    a = ap.parse_args()
    cfg = load_config(Path(a.config))
    if not a.status:
        if LOCK.exists() and time.time() - LOCK.stat().st_mtime < 4 * 3600:
            return 0                                     # the previous pass is still joining
        LOCK.write_text(str(os.getpid()))
    try:
        if not cfg.get("roots") and not ensure_drive_running():
            log("Google Drive for desktop isn't running and couldn't be started")
            return 1
        rs = roots(cfg)
        if not rs:
            log("no 'My Drive\\Muse Video Autopilot\\Output' folder on any Google Drive letter "
                f"({', '.join(drive_letters()) or 'none'}): add the Muse sheet's Google account to Drive for desktop, "
                "or set \"roots\" in config.json")
            return 1
        for root in rs:
            if not a.status:
                heartbeat(root)
            for mpath in manifests(root):
                name = mpath.parent.parent.name
                try:
                    m = read_manifest(mpath)
                    st = state(mpath, m)
                    if a.status:
                        print(f"{name}: {st}")
                    elif st == "ready":
                        try:
                            join(mpath, m, cfg)
                        except Exception as e:      # tell Muse at once, so it stops waiting
                            (mpath.parent / "relay_error.json").write_text(json.dumps(
                                {"error": f"{type(e).__name__}: {e}",
                                 "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}), encoding="utf-8")
                            raise
                    elif st.startswith("waiting"):
                        log(f"{name}: {st}")
                except Exception as e:
                    log(f"{name}: {type(e).__name__}: {e}")
        return 0
    finally:
        if not a.status:
            LOCK.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())

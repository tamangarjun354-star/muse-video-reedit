"""Motion graphics drawn in a headless browser: animated map, chart and timeline layouts.

  python3 motion.py setup [--work ~/workspace/video-autopilot]   install + a 1-second test render
  (render.py calls render() for every map / chart / timeline scene)

The designs live in <skill>/motion/templates/ (our own HTML/canvas code). The Node packages
(Puppeteer + its Chrome, d3-geo, topojson-client, world-atlas) are installed into
$WORK/tools/motion, which survives VM restarts, and re-installed only when motion/package.json
changes. If Node or Chrome can't run, render() raises StepError and render.py falls back to a
plain card for that scene, so a video never fails because of a graphic.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ASSETS_DIR, SKILL_DIR, StepError, log, main_wrap, write_json  # noqa: E402

MOTION_DIR = SKILL_DIR / "motion"
DEFAULT_WORK = Path.home() / "workspace" / "video-autopilot"


def install_dir(work=None):
    return Path(work or DEFAULT_WORK) / "tools" / "motion"


def _env(inst):
    env = dict(os.environ)
    env["PUPPETEER_CACHE_DIR"] = str(inst / ".cache")   # Chrome kept in the work folder, not ~/.cache
    return env


def ensure(work=None):
    """node + npm + the packages (and Puppeteer's Chrome) in the work folder; returns the install dir"""
    if not shutil.which("node") or not shutil.which("npm"):
        raise StepError("motion", "Node.js / npm is not installed on this computer", retry=False)
    inst = install_dir(work)
    inst.mkdir(parents=True, exist_ok=True)
    pkg = (MOTION_DIR / "package.json").read_bytes()
    want = hashlib.md5(pkg).hexdigest()
    mark = inst / ".installed"
    if mark.exists() and mark.read_text().strip() == want and (inst / "node_modules" / "puppeteer").exists() \
            and chrome_path(inst):
        return inst
    (inst / "package.json").write_bytes(pkg)
    log(f"motion: npm install into {inst} (first time or package.json changed)")
    env = _env(inst)
    env["PUPPETEER_SKIP_DOWNLOAD"] = "true"   # Chrome is installed explicitly below (found live on Muse: the
    p = subprocess.run(["npm", "install", "--no-audit", "--no-fund", "--loglevel=error"], cwd=inst, env=env,  # npm hook
                       capture_output=True, text=True, timeout=1800, shell=os.name == "nt")       # left it empty)
    if p.returncode != 0:
        raise StepError("motion", "npm install failed: " + (p.stderr or p.stdout or "").strip()[-400:])
    if not chrome_path(inst) and not os.environ.get("CHROME_PATH"):
        log("motion: installing Puppeteer's Chrome")
        p = subprocess.run(["npx", "--yes", "puppeteer", "browsers", "install", "chrome"], cwd=inst, env=_env(inst),
                           capture_output=True, text=True, timeout=1800, shell=os.name == "nt")
        if p.returncode != 0 or not chrome_path(inst):
            raise StepError("motion", "Chrome install failed: " + (p.stderr or p.stdout or "").strip()[-400:])
    mark.write_text(want)
    return inst


def chrome_path(inst):
    """Puppeteer's Chrome, if it is really there (an executable file, not an empty folder)"""
    if os.environ.get("CHROME_PATH") and Path(os.environ["CHROME_PATH"]).exists():
        return os.environ["CHROME_PATH"]
    try:
        p = subprocess.run(["node", "-e", "const p=require('puppeteer');Promise.resolve(p.executablePath()).then(x=>console.log(x))"], cwd=inst,
                           env=_env(inst), capture_output=True, text=True, timeout=120)
        path = (p.stdout or "").strip().splitlines()[-1:] or [""]
        return path[0] if path[0] and Path(path[0]).is_file() else None
    except Exception:
        return None


def render(template, card, theme, dur, out_dir, work=None):
    """-> path of list.ffconcat (cached: a folder already holding a list is reused)"""
    out_dir = Path(out_dir)
    lst = out_dir / "list.ffconcat"
    if lst.exists():
        return lst
    inst = ensure(work)
    out_dir.mkdir(parents=True, exist_ok=True)
    data = out_dir / "data.json"
    write_json(data, {"theme": theme, "card": card})
    cmd = ["node", str(MOTION_DIR / "render.mjs"), "--template", template, "--data", str(data), "--dur", f"{dur:.3f}",
           "--out", str(out_dir), "--modules", str(inst / "node_modules"), "--fonts", str(ASSETS_DIR / "fonts")]
    log("motion: " + " ".join(cmd[:4]) + f" ({dur:.1f}s)")
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=1200, env=_env(inst))
    except subprocess.TimeoutExpired:
        raise StepError("motion", f"{template} graphic took over 20 minutes")
    line = (p.stdout or "").strip().splitlines()[-1:] or [""]
    try:
        res = json.loads(line[0])
    except ValueError:
        res = {"ok": False, "error": (p.stderr or "no output").strip()[-400:]}
    if not res.get("ok") or not lst.exists():
        raise StepError("motion", f"{template} graphic failed: {res.get('error')}")
    return lst


def setup(a):
    inst = ensure(a.work)
    out = inst / "selftest"
    shutil.rmtree(out, ignore_errors=True)
    lst = render("timeline", {"title": "Self test", "events": [{"year": "1900", "label": "a"}, {"year": "2000", "label": "b"}]},
                 {"accent": "#4CC9F0", "dark": "#0A1A2F", "display": "Oswald.ttf", "body": "Inter.ttf"}, 1.0, out, a.work)
    return {"motion": "ready", "install": str(inst), "test_list": str(lst)}


def cli():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["setup"])
    ap.add_argument("--work", default=None)
    return setup(ap.parse_args())


if __name__ == "__main__":
    main_wrap(cli)

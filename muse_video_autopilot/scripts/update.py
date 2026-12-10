"""Keep the installed skill up to date with GitHub, safely.

  python3 update.py check [--channel stable|main]  -> {"installed", "latest", "update", "channel"}
  python3 update.py apply [--channel stable|main]  -> downloads that channel's newest commit, swaps it in,
                                 runs the offline selftest, and ROLLS BACK to the previous version if it fails.

Channels (the sheet's Settings.update_channel):
  stable  (default) the `stable` branch: versions that have made a real test video. Scheduled runs use it.
  main    the newest work, untested in a real video. Only for a deliberate test run.

The skill folder is replaced as a whole: local edits are dropped (fixes belong in the repo).
Nothing outside the skill folder is touched: sheet, Vault keys, $WORK and schedules stay as they are.
The installed version is recorded in <skill>/VERSION (commit sha).
"""
import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import SKILL_DIR, StepError, http, log, main_wrap  # noqa: E402

REPO = "tamangarjun354-star/muse-video-reedit"
CHANNELS = ("stable", "main")
DEFAULT_CHANNEL = "stable"
FOLDER = "muse_video_autopilot"


def installed():
    v = SKILL_DIR / "VERSION"
    return v.read_text().strip() if v.exists() else ""


def latest(channel=DEFAULT_CHANNEL):
    """newest commit on the branch. git ls-remote first: it has no rate limit (found live: the GitHub
    API's 60 requests/hour per IP ran out on Muse's shared address). The API is the fallback."""
    if shutil.which("git"):
        try:
            r = subprocess.run(["git", "ls-remote", f"https://github.com/{REPO}.git", f"refs/heads/{channel}"],
                               capture_output=True, text=True, timeout=60)
            sha = (r.stdout or "").split()[0] if r.returncode == 0 and r.stdout.strip() else ""
            if len(sha) == 40:
                return sha
            log(f"git ls-remote gave nothing ({(r.stderr or '').strip()[:120]}) - trying the API")
        except (OSError, subprocess.TimeoutExpired) as e:
            log(f"git ls-remote failed ({e}) - trying the API")
    d = http(f"https://api.github.com/repos/{REPO}/commits/{channel}", "update",
             headers={"Accept": "application/vnd.github+json"}, tries=3)
    return d["sha"]


def check(channel=DEFAULT_CHANNEL):
    cur, new = installed(), latest(channel)
    return {"installed": cur or "unknown", "latest": new, "update": cur != new, "channel": channel}


def apply(channel=DEFAULT_CHANNEL):
    cur, new = installed(), latest(channel)
    if cur == new:
        return {"updated": False, "version": cur, "note": "already up to date", "channel": channel}
    raw = http(f"https://codeload.github.com/{REPO}/tar.gz/{new}", "update", want="bytes", timeout=120, tries=3)
    tmp = Path(tempfile.mkdtemp(prefix="mva_update_"))
    try:
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tf:
            for m in tf.getmembers():   # refuse paths that escape the folder
                if m.name.startswith("/") or ".." in Path(m.name).parts or m.issym() or m.islnk():
                    raise StepError("update", f"unsafe path in archive: {m.name}", retry=False)
            tf.extractall(tmp)
        roots = [p for p in tmp.iterdir() if p.is_dir()]
        src = roots[0] / FOLDER if roots else None
        if not src or not (src / "SKILL.md").exists() or not (src / "scripts" / "selftest.py").exists():
            raise StepError("update", "downloaded archive has no skill folder", retry=False)
        (src / "VERSION").write_text(new + "\n")

        backup = SKILL_DIR.with_name(SKILL_DIR.name + ".previous")
        if backup.exists():
            shutil.rmtree(backup)
        shutil.copytree(SKILL_DIR, backup)
        shutil.rmtree(SKILL_DIR)
        shutil.copytree(src, SKILL_DIR)

        ok, why = True, ""
        r = subprocess.run([sys.executable, "-m", "py_compile", *[str(p) for p in (SKILL_DIR / "scripts").glob("*.py")]],
                           capture_output=True, text=True)
        if r.returncode != 0:
            ok, why = False, "compile failed: " + r.stderr[-300:]
        else:
            r = subprocess.run([sys.executable, str(SKILL_DIR / "scripts" / "selftest.py")], capture_output=True, text=True,
                               timeout=1800)
            last = (r.stdout.strip().splitlines() or ["{}"])[-1]
            try:
                res = json.loads(last)
            except ValueError:
                res = {"ok": False, "error": last[:300]}
            if not res.get("ok"):
                ok, why = False, "selftest failed: " + str(res.get("error"))[:400]
        if not ok:
            shutil.rmtree(SKILL_DIR)
            shutil.copytree(backup, SKILL_DIR)
            raise StepError("update", f"new version {new[:7]} rejected and rolled back to {cur[:7] or 'previous'}: {why}",
                            retry=False)
        return {"updated": True, "from": cur or "unknown", "to": new, "backup": str(backup), "channel": channel}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def cli():
    args = sys.argv[1:]
    if not args or args[0] not in ("check", "apply"):
        raise StepError("update", "usage: update.py check|apply [--channel stable|main]", retry=False)
    channel = DEFAULT_CHANNEL
    if "--channel" in args:
        i = args.index("--channel")
        channel = (args[i + 1] if i + 1 < len(args) else "").strip().lower() or DEFAULT_CHANNEL
    if channel not in CHANNELS:
        raise StepError("update", f"unknown channel '{channel}': use stable or main", retry=False)
    return check(channel) if args[0] == "check" else apply(channel)


if __name__ == "__main__":
    main_wrap(cli)

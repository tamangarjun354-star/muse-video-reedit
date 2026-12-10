"""Touch every website the skill uses so Muse's network approvals happen while the user is there.

  python3 netcheck.py [--wait 300]   -> {"ok": true|false, "reachable": N, "blocked": [...]}
  python3 netcheck.py --quick        -> the same in about 20 s, for the start of a scheduled run

Muse asks the user to approve each new website a program contacts (the card "Share info with <site>").
The Browser settings do not cover this. A scheduled run has nobody to click it, the card times out and
the site is lost for that run. So Setup and every update made with the user present run this, and the
user picks "Always allow this site" on each card (it covers the site and its subdomains).

v6.0.3: every site is touched at the same time, so all the cards appear together, and each one is tried
again until --wait seconds have passed (found live: one site at a time with a 20 s limit gave up on a card
before the user had reached it, and the approval never happened). Any HTTP answer, even an error page,
means the site is reachable; only a failed connection counts as blocked.

Writes $WORK/netcheck.json ({"t", "blocked_sites"}): fetch_media.py leaves a blocked search site out of
the run from the start instead of raising a card at night that nobody answers.
"""
import argparse
import sys
import time
import urllib.error
from concurrent.futures import ThreadPoolExecutor
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import SSL_CTX, USER_AGENT, main_wrap, write_json  # noqa: E402

WORK = Path.home() / "workspace" / "video-autopilot"

# (site to allow, a URL on it that answers quickly, what it is for)
SITES = [
    ("ai33.pro", "https://api.ai33.pro/v1/health-check", "AI33 voice, speech-to-text, music (API)"),
    ("ai33.pro", "https://cdn.ai33.pro/", "AI33 audio downloads"),
    ("pexels.com", "https://api.pexels.com/", "Pexels search"),
    ("pexels.com", "https://videos.pexels.com/", "Pexels video files"),
    ("pexels.com", "https://images.pexels.com/", "Pexels photo files"),
    ("pixabay.com", "https://pixabay.com/api/", "Pixabay search"),
    ("pixabay.com", "https://cdn.pixabay.com/", "Pixabay files"),
    ("wikimedia.org", "https://commons.wikimedia.org/w/api.php", "Wikimedia Commons search"),
    ("wikimedia.org", "https://upload.wikimedia.org/", "Wikimedia files"),
    ("openverse.org", "https://api.openverse.org/v1/", "Openverse search"),
    ("staticflickr.com", "https://live.staticflickr.com/", "Flickr photo files (via Openverse)"),
    ("archive.org", "https://archive.org/advancedsearch.php", "Internet Archive search and films"),
    ("nasa.gov", "https://images-api.nasa.gov/search?q=moon&page_size=1", "NASA search"),
    ("nasa.gov", "https://images-assets.nasa.gov/", "NASA files"),
    ("github.com", "https://github.com/", "skill updates"),
    ("github.com", "https://codeload.github.com/", "skill update downloads"),
    ("npmjs.org", "https://registry.npmjs.org/", "motion graphics packages"),
    ("googleapis.com", "https://storage.googleapis.com/chrome-for-testing-public/", "Chrome for motion graphics"),
    ("pypi.org", "https://pypi.org/simple/yt-dlp/", "yt-dlp install (Footage Links)"),
    ("pythonhosted.org", "https://files.pythonhosted.org/", "Python package files"),
    ("nodesource.com", "https://deb.nodesource.com/", "system package list (Node.js)"),
    ("ubuntu.com", "http://archive.ubuntu.com/ubuntu/", "system packages (libraries for Chrome)"),
    ("ubuntu.com", "http://security.ubuntu.com/ubuntu/", "system package updates"),
]


def touch(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
            return True, f"HTTP {r.status}"
    except urllib.error.HTTPError as e:   # the site answered: reachable
        return True, f"HTTP {e.code}"
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)[:120]}"


def until_reachable(url, wait, per_try):
    """touch a URL again and again until it answers or `wait` seconds are over (the user may still be
    reaching its card)"""
    end = time.time() + wait
    while True:
        ok, how = touch(url, per_try)
        if ok or time.time() + 5 > end:
            return ok, how
        time.sleep(5)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wait", type=int, default=300, help="seconds to keep retrying a site whose card is waiting")
    ap.add_argument("--quick", action="store_true", help="one short try per site (scheduled runs)")
    ap.add_argument("--work", default=str(WORK))
    a = ap.parse_args()
    wait, per_try = (0, 15) if a.quick else (a.wait, 60)
    with ThreadPoolExecutor(max_workers=len(SITES)) as ex:   # all at once: every card shows together
        results = list(ex.map(lambda x: until_reachable(x[1], wait, per_try), SITES))
    reachable, blocked = [], []
    for (site, url, what), (ok, how) in zip(SITES, results):
        (reachable if ok else blocked).append({"site": site, "url": url, "for": what, "result": how})
    blocked_sites = sorted({b["site"] for b in blocked})
    try:
        write_json(Path(a.work) / "netcheck.json", {"t": time.time(), "blocked_sites": blocked_sites})
    except OSError:
        pass
    res = {"reachable": len(reachable), "blocked": blocked, "blocked_sites": blocked_sites,
           "sites_to_always_allow": sorted({s for s, _, _ in SITES})}
    if blocked:
        res["next"] = "approve each blocked site ('Always allow this site'), then run netcheck.py again"
    return res if not blocked else _fail(res)


def _fail(res):
    from common import StepError
    raise StepError("netcheck", f"{len(res['blocked'])} site(s) not reachable: "
                    + ", ".join(sorted({b['site'] for b in res['blocked']})), retry=True)


if __name__ == "__main__":
    main_wrap(main)

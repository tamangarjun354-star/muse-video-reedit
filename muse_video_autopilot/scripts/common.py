"""Shared helpers for the muse_video_autopilot scripts.

Every script prints one final JSON line on stdout: {"ok": true|false, ...}.
Muse reads that line to decide the next step and never guesses: ok=false
always carries "error" (what failed) and "step" (where).
Exit code 0 = ok, 1 = failed, 2 = bad input or setup.
"""
import http.client as httpclient  # (not "http": this module has its own http() function)
import json
import os
import random
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
STYLES_DIR = SKILL_DIR / "styles"
ASSETS_DIR = SKILL_DIR / "assets"
USER_AGENT = "muse-video-autopilot/1.0 (+https://github.com/tamangarjun354-star/muse-video-reedit)"


def _ssl_context():
    import ssl
    try:
        import certifi  # present wherever `requests` is installed (Muse has it)
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


SSL_CTX = _ssl_context()


def _is_cert_error(e):
    return "CERTIFICATE_VERIFY_FAILED" in str(e) or "SSLCertVerificationError" in type(getattr(e, "reason", e)).__name__


class StepError(Exception):
    """A failure that ends the current step. `step` says which, `retry` says if trying again later can help."""

    def __init__(self, step, msg, retry=True):
        super().__init__(msg)
        self.step, self.msg, self.retry = step, msg, retry


def out(ok, **kw):
    print(json.dumps({"ok": ok, **kw}, ensure_ascii=False))
    sys.stdout.flush()


def main_wrap(fn):
    """Run fn(); turn every exception into the final JSON line + exit code."""
    try:
        res = fn() or {}
        out(True, **res)
        sys.exit(0)
    except StepError as e:
        out(False, step=e.step, error=e.msg, retry=e.retry)
        sys.exit(1)
    except KeyboardInterrupt:
        out(False, step="interrupted", error="stopped by signal", retry=True)
        sys.exit(1)
    except Exception as e:  # unexpected: report it, never hide it
        out(False, step="unexpected", error=f"{type(e).__name__}: {e}", retry=True)
        sys.exit(1)


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr)
    sys.stderr.flush()


def read_json(p, default=None):
    p = Path(p)
    if not p.exists():
        if default is not None:
            return default
        raise StepError("read", f"missing file: {p}", retry=False)
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def write_json(p, data):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)  # atomic: a crash never leaves half a file


# One style ("documentary") whose look is re-drawn per video. The old style names still work:
# each becomes "documentary" leaning to the pool entries that match its old look.
STYLE_ALIASES = {
    "history_documentary": {"fonts": ["serif", "classic"], "grades": ["warm", "faded_film"], "transitions": ["film", "calm"],
                            "texture": ["filmic", "light"], "palettes": ["gold", "paper", "amber"]},
    "true_crime_mystery": {"grades": ["bleach", "cool"], "palettes": ["crimson", "ice"], "transitions": ["dynamic", "punchy"],
                           "fonts": ["impact", "condensed"], "text_kinds": ["typed"]},
    "explainer_facts": {"transitions": ["punchy", "dynamic"], "grades": ["rich", "neutral"], "fonts": ["heavy", "poster", "impact"],
                        "texture": ["clean"], "text_kinds": ["pop", "marker"]},
    "business_biography": {"fonts": ["condensed", "serif"], "grades": ["neutral", "cool"], "transitions": ["clean", "calm"],
                           "texture": ["clean", "light"], "palettes": ["ice", "gold", "paper"]},
    "world_documentary": {"grades": ["cool", "teal_orange", "neutral"], "transitions": ["dynamic", "calm", "clean"]},
}
POOLS = ("palettes", "fonts", "grades", "transitions", "texture", "text_kinds", "placement", "pacing", "type_pairs",
         "text_sets", "frame_sets", "split_sets", "card_sets", "overlays")


def make_recipe(style, seed, lean=None):
    """one entry (by name) from every variety pool, seeded so a video keeps its look across resumes"""
    rnd = random.Random(seed)
    var, out = style.get("variety", {}), {"seed": seed}
    for pool in POOLS:
        items = var.get(pool) or []
        names = [x["name"] for x in items]
        allowed = [n for n in (lean or {}).get(pool, []) if n in names] or names
        if allowed:
            out[pool] = rnd.choice(allowed)
    moods = var.get("music_moods") or []
    if moods:
        out["music_mood"] = rnd.randrange(len(moods))
    return out


def apply_recipe(style, r):
    import copy
    s = copy.deepcopy(style)
    var = s.get("variety", {})
    pick = {p: next((x for x in var.get(p, []) if x.get("name") == r.get(p)), None) for p in POOLS}
    g = s["gfx"]
    if pick["palettes"]:
        pal = pick["palettes"]
        g["accent"] = pal["accent"]
        g["caption"]["hl_color"] = pal["accent"]
        g["stamp_box"]["color"] = pal["dark"]
        g["lower_third"]["bar"] = pal["dark"]
        g["lower_third"]["sub_color"] = pal["soft"]
        g["quote"]["card"] = pal["dark"]
        s["leak_palette"] = pal["leak"]
    if pick["fonts"]:
        f = pick["fonts"]
        g["font"], g["weight"], g["uppercase"], g["size"] = f["display"], f.get("weight"), f["uppercase"], f["size"]
        g["title_card"].update(font=f["display"], weight=f.get("weight"), uppercase=f["uppercase"])
        g.setdefault("layout", {})["display_font"] = f["display"]
        g["layout"]["display_weight"] = f.get("weight")
    if pick["grades"]:
        s["grade"].update({k: v for k, v in pick["grades"].items() if k != "name"})
    if pick["texture"]:
        s["grade"]["grain"], s["grade"]["vignette"] = pick["texture"]["grain"], pick["texture"]["vignette"]
    if pick["transitions"]:
        s["transitions"] = {k: v for k, v in pick["transitions"].items() if k != "name"}
    if pick["placement"]:
        g.setdefault("positions", {}).update({k: v for k, v in pick["placement"].items() if k != "name"})
    if pick["text_kinds"]:
        s["kind_map"].update({k: v for k, v in pick["text_kinds"].items() if k != "name"})
    if pick.get("type_pairs"):
        g["type_pair"] = {k: v for k, v in pick["type_pairs"].items() if k != "name"}
    if pick.get("text_sets"):   # key words and facts rotate through the video's own text effects
        s["text_set"] = list(pick["text_sets"]["effects"])
        s["kind_map"]["keyword"] = s["kind_map"]["fact"] = "auto"
    if pick.get("frame_sets"):   # v6: the frame styles and split kinds this video rotates through
        s["frame_set"] = list(pick["frame_sets"]["styles"])
    if pick.get("split_sets"):
        s["split_set"] = list(pick["split_sets"]["kinds"])
    if pick.get("overlays"):     # a texture over the whole video: none, film dust, paper, a highlight glow
        s["overlay"] = pick["overlays"]["name"]
    if pick.get("card_sets"):    # one design per card type for the whole video
        g["card_set"] = {k: v for k, v in pick["card_sets"].items() if k != "name"}
    moods = var.get("music_moods") or []
    if moods and isinstance(r.get("music_mood"), int):
        s["music"]["mood_prompt"] = moods[r["music_mood"] % len(moods)]
    s["recipe"] = r
    return s


FINGERPRINT_KEEP = 30


def fingerprints(job):
    """{job name: {t, structure, layouts, recipe}} of this channel's recent videos (written by plan.py timeline)"""
    return read_json(Path(job).resolve().parent.parent / "fingerprints.json", default={})


def record_fingerprint(job, data):
    p = Path(job).resolve().parent.parent / "fingerprints.json"
    fp = read_json(p, default={})
    fp[Path(job).resolve().name] = {**data, "t": time.time()}
    keep = sorted(fp.items(), key=lambda kv: -kv[1].get("t", 0))[:200]
    write_json(p, dict(keep))


def recipe_overlap(a, b):
    return sum(1 for k in POOLS if a.get(k) is not None and a.get(k) == b.get(k))


def load_style(name, job=None):
    """the style; with a job folder, the video's own recipe applied (made once, kept in recipe.json)"""
    lean = STYLE_ALIASES.get(name)
    if lean is not None and not (STYLES_DIR / f"{name}.json").exists():
        name = "documentary"
    p = STYLES_DIR / f"{name}.json"
    if not p.exists():
        have = sorted(x.stem for x in STYLES_DIR.glob("*.json"))
        raise StepError("style", f"unknown style '{name}'. Available: {', '.join(have)}", retry=False)
    style = read_json(p)
    if job is None or "variety" not in style:
        return style
    import hashlib
    rp = Path(job) / "recipe.json"
    r = read_json(rp) if rp.exists() else None
    if not r:
        seed = int(hashlib.md5(Path(job).resolve().name.encode()).hexdigest()[:8], 16)
        r = make_recipe(style, seed, lean)
        # v6: never the same look as a recent video. With 14 pools two random recipes rarely match much, but
        # across hundreds of videos some would: redraw while it shares more than half its picks with one of the
        # last FINGERPRINT_KEEP videos.
        me = Path(job).resolve().name
        recent = [v.get("recipe") or {} for k, v in sorted(fingerprints(job).items(), key=lambda kv: -kv[1].get("t", 0))
                  if k != me][:FINGERPRINT_KEEP]
        tries = 0
        while recent and max(recipe_overlap(r, x) for x in recent) > len(POOLS) // 2 and tries < 25:
            tries += 1
            r = make_recipe(style, seed + 7919 * tries, lean)
        write_json(rp, r)
    else:   # a recipe from an older version: draw only the pools it lacks, keep everything it has
        new = make_recipe(style, int(r.get("seed", 0)) + 101, lean)
        missing = {k: new[k] for k in POOLS if k not in r and k in new}
        if missing:
            r.update(missing)
            write_json(rp, r)
    return apply_recipe(style, r)


# ---------- tools ----------

def need_tool(name):
    if not shutil.which(name):
        raise StepError("setup", f"'{name}' is not installed on this computer", retry=False)


def run(cmd, step, timeout=None):
    """Run a command, return stdout. Failure -> StepError with the tail of stderr."""
    log("run: " + " ".join(str(c) for c in cmd)[:400])
    try:
        p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        raise StepError(step, f"timed out after {timeout}s: {cmd[0]}")
    if p.returncode != 0:
        tail = "\n".join((p.stderr or "").strip().splitlines()[-6:])
        raise StepError(step, f"{Path(str(cmd[0])).name} failed ({p.returncode}): {tail}")
    return p.stdout


def probe(path):
    """ffprobe a media file -> {duration, width, height, has_video, has_audio}. Raises if unreadable."""
    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        raise StepError("probe", f"file missing or empty: {path.name}")
    raw = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
              "probe", timeout=120)
    d = json.loads(raw)
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in d.get("streams", []) if s.get("codec_type") == "audio"), None)
    dur = float(d.get("format", {}).get("duration") or (v or a or {}).get("duration") or 0)
    fps = 0.0
    for key in ("avg_frame_rate", "r_frame_rate"):
        try:
            n, dd = str((v or {}).get(key) or "0/0").split("/")
            if float(dd) and 1 <= float(n) / float(dd) <= 240:
                fps = float(n) / float(dd)
                break
        except ValueError:
            pass
    return {"duration": dur, "vduration": float((v or {}).get("duration") or dur), "fps": fps,
            "width": int(v["width"]) if v else 0, "height": int(v["height"]) if v else 0,
            "has_video": v is not None, "has_audio": a is not None,
            "is_image": bool(v) and (d.get("format", {}).get("format_name", "") in ("image2", "png_pipe", "jpeg_pipe", "webp_pipe")
                                     or path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))}


# ---------- http ----------

def http(url, step, method="GET", headers=None, data=None, auth=None, timeout=60, tries=5, want="json", fail_fast_429=False):
    """HTTP with retries on 429/5xx/network errors (honours Retry-After).
    auth = connector name (e.g. "custom.ai33") -> the key is added by creds.py.
    want = "json" | "bytes" | "response"."""
    from creds import authorize  # local import: creds may need the Muse runtime
    hdrs = {"User-Agent": USER_AGENT, **(headers or {})}
    delay = 2.0
    last = ""
    for attempt in range(1, tries + 1):
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        if auth:
            req = authorize(req, auth)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
                body = r.read()
                if want == "bytes":
                    return body
                if want == "response":
                    return r, body
                return json.loads(body.decode("utf-8") or "null")
        except urllib.error.HTTPError as e:
            body = e.read()[:600].decode("utf-8", "replace")
            last = f"HTTP {e.code} from {urllib.parse.urlsplit(url).netloc}: {body}"
            if e.code == 429 and fail_fast_429:   # caller has other sources: don't sit out the limit here
                raise StepError(step, last, retry=True)
            if e.code == 429 or e.code >= 500:
                ra = e.headers.get("Retry-After")
                wait = min(float(ra), 120.0) if ra and ra.replace(".", "", 1).isdigit() else delay
                log(f"{last[:160]} - retry {attempt}/{tries} in {wait:.0f}s")
                time.sleep(wait + random.uniform(0, 1.5))
                delay = min(delay * 2, 120)
                continue
            raise StepError(step, last, retry=e.code in (408, 409))
        except (urllib.error.URLError, TimeoutError, ConnectionError, httpclient.HTTPException) as e:
            # HTTPException covers IncompleteRead: a response cut off mid-body (found live on AI33's STT result)
            last = f"network error to {urllib.parse.urlsplit(url).netloc}: {type(e).__name__}: {e}"
            if _is_cert_error(e):  # will not fix itself by waiting
                raise StepError(step, last + " (this computer's CA certificates need updating)", retry=False)
            log(f"{last} - retry {attempt}/{tries}")
            time.sleep(delay + random.uniform(0, 1.5))
            delay = min(delay * 2, 120)
    raise StepError(step, f"gave up after {tries} tries: {last}")


def _curl_download(url, tmp, step, max_mb, timeout, tries):
    """curl with resume (-C -). Found live: AI33's CDN cut every large file (voice, music)
    part-way; urllib's resume stalled at the same byte, a plain Range resume got it in 2s.
    Returns True when done, False when curl itself is unusable (then urllib takes over)."""
    delay = 2.0
    for attempt in range(1, tries + 1):
        cmd = ["curl", "-sS", "-L", "-f", "-C", "-", "--connect-timeout", "30",
               "--speed-limit", "4096", "--speed-time", "30", "--max-time", str(max(timeout * 10, 600)),
               "--max-filesize", str(max_mb * 1024 * 1024), "-A", USER_AGENT,
               "-w", "%{http_code}", "-o", str(tmp), url]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=max(timeout * 10, 600) + 60)
        except (OSError, subprocess.TimeoutExpired) as e:
            log(f"curl unusable ({e}) - using urllib")
            return False
        code = (p.stdout or "").strip()[-3:]
        if p.returncode == 0 and tmp.exists() and tmp.stat().st_size > 0:
            return True
        if p.returncode == 63:
            raise StepError(step, f"download larger than {max_mb} MB: {url[:120]}", retry=False)
        if p.returncode == 22 and code.isdigit() and code != "429" and int(code) < 500 and code != "416":
            raise StepError(step, f"HTTP {code} downloading {url[:100]}", retry=False)
        if code == "416" or p.returncode == 33:   # bad resume point / no Range support: start clean
            tmp.unlink(missing_ok=True)
        have = tmp.stat().st_size if tmp.exists() else 0
        log(f"curl exit {p.returncode} (HTTP {code or '?'}), have {have} bytes - resume {attempt}/{tries}")
        time.sleep(delay + random.uniform(0, 1))
        delay = min(delay * 2, 30)
    return None   # tried and failed


def download(url, dest, step, max_mb=400, timeout=120, tries=10):
    """Stream a public URL to dest (no credentials). Size-capped, atomic.
    Uses curl with resume when it is installed, else urllib. urllib verifies the byte count
    against Content-Length and resumes a cut-off transfer with a Range request (found live:
    a CDN dropped a voice file 2% short with no error)."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.unlink(missing_ok=True)
    if shutil.which("curl"):
        done = _curl_download(url, tmp, step, max_mb, timeout, tries)
        if done:
            os.replace(tmp, dest)
            return dest
        if done is None:
            tmp.unlink(missing_ok=True)
            raise StepError(step, f"could not download {url[:120]} completely")
        tmp.unlink(missing_ok=True)
    expected = None
    delay = 2.0
    for attempt in range(1, tries + 1):
        have = tmp.stat().st_size if tmp.exists() else 0
        hdrs = {"User-Agent": USER_AGENT}
        if have and expected:
            hdrs["Range"] = f"bytes={have}-"
        try:
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
                if r.status == 206:
                    mode = "ab"
                else:  # full body: start over
                    mode, have = "wb", 0
                    cl = r.headers.get("Content-Length")
                    expected = int(cl) if cl and cl.isdigit() else None
                with open(tmp, mode) as f:
                    total = have
                    while True:
                        chunk = r.read(1 << 16)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > max_mb * 1024 * 1024:
                            raise StepError(step, f"download larger than {max_mb} MB: {url[:120]}", retry=False)
                        f.write(chunk)
            if total == 0:
                raise IOError("empty body")
            if expected is not None and total != expected:
                raise IOError(f"got {total} of {expected} bytes")
            os.replace(tmp, dest)
            return dest
        except StepError:
            tmp.unlink(missing_ok=True)
            raise
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500:   # 4xx is permanent: retrying only wastes time
                tmp.unlink(missing_ok=True)
                raise StepError(step, f"HTTP {e.code} downloading {url[:100]}", retry=False)
            log(f"download HTTP {e.code} - retry {attempt}/{tries}")
            time.sleep(delay)
            delay = min(delay * 2, 60)
        except Exception as e:
            if _is_cert_error(e):
                tmp.unlink(missing_ok=True)
                raise StepError(step, f"certificate error downloading {url[:80]}: {e}", retry=False)
            log(f"download incomplete ({e}) - resume {attempt}/{tries}")
            if attempt >= 4 and tmp.exists() and expected and tmp.stat().st_size == have:
                tmp.unlink(missing_ok=True)   # stuck at the same byte twice (seen live on AI33's CDN): start clean
            time.sleep(delay)
            delay = min(delay * 2, 90)
    tmp.unlink(missing_ok=True)
    raise StepError(step, f"could not download {url[:120]} completely")


def multipart(fields, files=None):
    """Build a multipart/form-data body. fields: {name: str}, files: {name: (filename, bytes, mime)}."""
    boundary = "----mva" + "".join(random.choice("0123456789abcdef") for _ in range(24))
    parts = []
    for k, v in fields.items():
        if v is None:
            continue
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode("utf-8"))
    for k, (fn, data, mime) in (files or {}).items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{fn}"\r\n'
                     f'Content-Type: {mime}\r\n\r\n'.encode("utf-8") + data + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"

"""Find, rank and download one picture or clip for every shot in timeline.json.

  1) python3 fetch_media.py --job <dir> --style <style> --visuals <v> --mode candidates [--per-shot 4]
       -> up to N candidates per shot (videos first), thumbnails only, and contact sheets
          candidates/sheet_NN.jpg (rows = shots with their narration, columns = c1..cN).
          Muse looks at every sheet and writes picks.json (format in references/pipeline.md).
  1b) ... --mode candidates --requery requery.json   (round 2, only when picks has null shots)
       -> requery.json = {shot_id: [new queries]}: new candidates for just those shots, never
          re-offering ones already shown, numbered after them, on sheets candidates/retry_NN.jpg.
          Muse ranks them and updates those shots in picks.json.
  2) python3 fetch_media.py --job <dir> --style <style> --visuals <v> --mode fetch [--picks picks.json]
       -> downloads the picked candidates (checked with ffprobe). Shots with no usable pick,
          or the whole job when there is no picks file, fall back to automatic picking.
          Shots filled that way while a picks file exists are listed in "auto_filled": nobody
          looked at them, so the review checks each one at full size.
  --mode auto = step 2 without picks (no ranking).

Sources (free to use in monetised videos when credited as recorded):
  pexels      Pexels videos + photos      (key: custom.pexels)
  pixabay     Pixabay videos + photos     (key: custom.pixabay)
  wikimedia   Wikimedia Commons photos and videos (720p/1080p): public domain / CC0 / CC BY only
  openverse   Openverse (by WordPress): openly licensed images from Flickr, museums and more: CC0 / PDM / CC BY
              (CC BY-SA is never used anywhere: it would make the whole video share-alike)
  archive     Internet Archive            public-domain-marked films, title must match the query
  nasa        NASA Image and Video Library (public domain; NASA is not endorsing the video)
  own         the user's own or licensed clips (the row's Footage Links), cut into pieces by --mode own
The style decides the order; --visuals narrows it; --sources (the sheet's Sources) sets it exactly.
A source without a key is skipped.

  R) python3 fetch_media.py --job <dir> --style <style> --mode ready [--sources <list>]
       -> a row with a ready Video (ready_video.py prep has run): every shot is cut from that video at the
          same moment of the narration, so the re-edit keeps the footage the user's video maker chose for
          each line. Split / collage shots take their 2nd and 3rd picture from the parts of the video that
          map / chart / timeline / kinetic scenes cover (they show no footage), else from stock when
          --sources allows it, else from the nearest other moment. A black moment (a fade-out) shows a nearby one instead.
          To swap a shot afterwards: delete media/<shot>.* and run --mode auto (stock) or --mode fetch
          (picks.json, own:oN pieces included); valid files already in media/ are kept.

  0) python3 fetch_media.py --job <dir> --style <style> --mode own
       -> cuts every file in <job>/own/ (downloaded by Muse from the row's Footage Links) into
          pieces at scene changes, writes own.json and candidates/own_NN.jpg. In picks.json any
          shot may then use "pick": "own:o7". Each piece is used once.

No clip is used twice in one video: picks that repeat a clip fall back to their backups, and the
candidates offered to neighbouring shots never overlap (found live: 28 clips came back within
15 s because every shot of a scene searched the same words).

Shots whose scene asks for muse_image / muse_video are listed in needs_muse.json for Muse to make.
Writes media.json and CREDITS.md. Safe to re-run: valid files already in media/ are kept.
"""
import argparse
import json
import re
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import creds  # noqa: E402
from common import ASSETS_DIR, StepError, download, http, load_style, log, main_wrap, probe, read_json, run, write_json  # noqa: E402

MIN_W = 1280
GRAPHIC_LAYOUTS = ("map", "chart", "timeline", "kinetic")   # (as in plan.py) drawn, no footage
# public domain, CC0 and CC BY only: CC BY-SA would make the whole video share-alike (CC 4.0 counts
# media synced into a video as an adaptation), which a monetised video can't be
ALLOWED_WIKI = re.compile(r"^(public domain|pd\b|pd-|cc0|cc[ -]by[ -]?\d|cc[ -]by$)", re.I)
CACHE = {}
DISABLED = {}          # source -> time it may be used again (after a rate limit)
SK = {"tries": 2, "fail_fast_429": True, "timeout": 40}
BLOCKED = set()   # sources that did not answer this run (see search)


def key_words(q):
    return [w for w in re.findall(r"[a-z0-9]+", q.lower()) if len(w) >= 4]


# ---------- sources: each returns [{id, kind, url, thumb, page, author, license, w, h, dur, title}] ----------

def s_pexels(q, want_video):
    if not creds.available("custom.pexels"):
        return []
    res = []
    if want_video:
        d = http("https://api.pexels.com/videos/search?" + urllib.parse.urlencode(
            {"query": q, "orientation": "landscape", "per_page": 40}), "fetch", **SK, auth="custom.pexels")
        for v in d.get("videos", []):
            files = [f for f in v.get("video_files", []) if f.get("width") and MIN_W <= f["width"] <= 2560
                     and f.get("file_type") == "video/mp4"]
            if not files:
                continue
            f = min(files, key=lambda f: abs(f["width"] - 1920))
            res.append({"id": f"pexels-v{v['id']}", "kind": "video", "url": f["link"], "thumb": v.get("image"),
                        "page": v.get("url"), "author": (v.get("user") or {}).get("name", ""), "license": "Pexels License",
                        "w": f["width"], "h": f["height"], "dur": v.get("duration", 0),
                        "title": re.sub(r"[-_]+", " ", re.sub(r"-?\d+/?$", "", (v.get("url") or "").rstrip("/").rsplit("/", 1)[-1])).strip()})
    if want_video:
        return res
    d = http("https://api.pexels.com/v1/search?" + urllib.parse.urlencode(
        {"query": q, "orientation": "landscape", "per_page": 40}), "fetch", **SK, auth="custom.pexels")
    for p in d.get("photos", []):
        if p.get("width", 0) >= MIN_W:
            res.append({"id": f"pexels-p{p['id']}", "kind": "image", "url": p["src"].get("large2x") or p["src"]["original"],
                        "thumb": p["src"].get("medium"), "page": p.get("url"), "author": p.get("photographer", ""),
                        "license": "Pexels License", "w": p["width"], "h": p["height"], "dur": 0, "title": p.get("alt", "")})
    return res


def s_pixabay(q, want_video):
    if not creds.available("custom.pixabay"):
        return []
    res = []
    if want_video:
        d = http("https://pixabay.com/api/videos/?" + urllib.parse.urlencode(
            {"q": q[:100], "per_page": 40, "safesearch": "true"}), "fetch", **SK, auth="custom.pixabay")
        for h in d.get("hits", []):
            v = h.get("videos", {})
            f = next((v[k] for k in ("large", "medium") if v.get(k, {}).get("url") and v[k].get("width", 0) >= MIN_W), None)
            if f:
                thumb = f.get("thumbnail") or (v.get("medium") or {}).get("thumbnail") or (v.get("small") or {}).get("thumbnail")
                res.append({"id": f"pixabay-v{h['id']}", "kind": "video", "url": f["url"], "thumb": thumb, "page": h.get("pageURL"),
                            "author": h.get("user", ""), "license": "Pixabay Content License",
                            "w": f["width"], "h": f["height"], "dur": h.get("duration", 0), "title": h.get("tags", "")})
    if want_video:
        return res
    d = http("https://pixabay.com/api/?" + urllib.parse.urlencode(
        {"q": q[:100], "per_page": 40, "image_type": "photo", "orientation": "horizontal", "safesearch": "true"}),
        "fetch", **SK, auth="custom.pixabay")
    for h in d.get("hits", []):
        if h.get("imageWidth", 0) >= MIN_W and h.get("largeImageURL"):
            res.append({"id": f"pixabay-p{h['id']}", "kind": "image", "url": h["largeImageURL"], "thumb": h.get("webformatURL"),
                        "page": h.get("pageURL"), "author": h.get("user", ""), "license": "Pixabay Content License",
                        "w": h.get("imageWidth"), "h": h.get("imageHeight"), "dur": 0, "title": h.get("tags", "")})
    return res


def s_wikimedia(q, want_video):
    if want_video:
        return s_wikimedia_video(q)
    d = http("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "format": "json", "generator": "search", "gsrsearch": q + " filetype:bitmap",
        "gsrnamespace": 6, "gsrlimit": 20, "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1920}), "fetch", **SK)
    res = []
    for p in (d.get("query") or {}).get("pages", {}).values():
        ii = (p.get("imageinfo") or [{}])[0]
        md = ii.get("extmetadata") or {}
        lic = re.sub("<[^>]+>", "", (md.get("LicenseShortName") or {}).get("value", "")).strip()
        if not ALLOWED_WIKI.match(lic) or ii.get("width", 0) < 900 or ii.get("width", 0) < ii.get("height", 1) * 0.9:
            continue
        if ii.get("mime") not in ("image/jpeg", "image/png", "image/webp"):
            continue
        author = re.sub("<[^>]+>", "", (md.get("Artist") or {}).get("value", "")).strip()[:80]
        url = ii.get("thumburl") or ii["url"]
        thumb = re.sub(r"/\d+px-", "/500px-", url) if "/thumb/" in url else url   # only standard widths (330/500/960/1280/1920) work
        res.append({"id": f"wiki-{p['pageid']}", "kind": "image", "url": url, "thumb": thumb,
                    "page": ii.get("descriptionurl"), "author": author or "Wikimedia Commons", "license": lic,
                    "w": ii.get("thumbwidth") or ii["width"], "h": ii.get("thumbheight") or ii["height"], "dur": 0,
                    "title": p.get("title", "")})
    return res


def s_wikimedia_video(q):
    """Commons video (webm, transcoded by Wikimedia to 720p/1080p), licence-filtered like the photos"""
    d = http("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "format": "json", "generator": "search", "gsrsearch": q + " filetype:video",
        "gsrnamespace": 6, "gsrlimit": 15, "prop": "videoinfo",
        "viprop": "url|size|mime|extmetadata|derivatives", "viurlwidth": 500}), "fetch", **SK)
    res = []
    for p in (d.get("query") or {}).get("pages", {}).values():
        v = (p.get("videoinfo") or [{}])[0]
        md = v.get("extmetadata") or {}
        lic = re.sub("<[^>]+>", "", (md.get("LicenseShortName") or {}).get("value", "")).strip()
        if not ALLOWED_WIKI.match(lic) or v.get("width", 0) < v.get("height", 1) * 1.2:
            continue
        derivs = [x for x in v.get("derivatives", []) if str(x.get("type", "")).startswith("video/webm")
                  and MIN_W <= int(x.get("width") or 0) <= 2560 and x.get("src")]
        if not derivs:
            continue
        dv = min(derivs, key=lambda x: abs(int(x["width"]) - 1920))
        author = re.sub("<[^>]+>", "", (md.get("Artist") or {}).get("value", "")).strip()[:80]
        res.append({"id": f"wikiv-{p['pageid']}", "kind": "video", "url": dv["src"], "thumb": v.get("thumburl"),
                    "page": v.get("descriptionurl"), "author": author or "Wikimedia Commons", "license": lic,
                    "w": int(dv["width"]), "h": int(dv.get("height") or 0), "dur": float(v.get("duration") or 0),
                    "title": p.get("title", "")})
    return res


OPENVERSE_LIC = {"cc0": "CC0", "pdm": "Public Domain Mark", "by": "CC BY"}


def s_openverse(q, want_video):
    """Openverse (by WordPress): openly licensed images from Flickr, museums, Wikimedia and more, with the
    licence of each. Only CC0, the Public Domain Mark and CC BY are asked for (see ALLOWED_WIKI)."""
    if want_video:
        return []
    d = http("https://api.openverse.org/v1/images/?" + urllib.parse.urlencode({
        "q": q, "license": "cc0,pdm,by", "aspect_ratio": "wide", "page_size": 20, "mature": "false",
        # only sources whose files come from hosts approved at setup (netcheck.py): a scheduled run
        # can't stop to ask for a new website
        "source": "flickr,wikimedia"}), "fetch", **SK)
    res = []
    for r in d.get("results", []):
        lic = OPENVERSE_LIC.get(str(r.get("license", "")).lower())
        if not lic or int(r.get("width") or 0) < 1000 or not r.get("url"):
            continue
        if lic == "CC BY" and r.get("license_version"):
            lic += " " + str(r["license_version"])
        res.append({"id": f"ov-{r['id']}", "kind": "image", "url": r["url"], "thumb": r.get("thumbnail") or r["url"],
                    "page": r.get("foreign_landing_url") or r.get("detail_url", ""), "author": (r.get("creator") or "")[:80],
                    "license": lic, "w": int(r.get("width") or 0), "h": int(r.get("height") or 0), "dur": 0,
                    "title": r.get("title") or ""})
    return res


def s_archive(q, want_video):
    if not want_video:
        return []
    key = key_words(q)
    if not key:
        return []
    d = http("https://archive.org/advancedsearch.php?" + urllib.parse.urlencode({
        "q": f"title:({q}) AND mediatype:(movies) AND licenseurl:(*publicdomain*)",
        "fl[]": ["identifier", "title", "licenseurl"], "rows": 10, "output": "json"}, doseq=True), "fetch", **SK)
    res = []
    for doc in (d.get("response") or {}).get("docs", []):
        title = str(doc.get("title", "")).lower()
        if sum(w in title for w in key) < max(1, (len(key) + 1) // 2):
            continue
        if len(res) >= 3:
            break
        ident = doc["identifier"]
        try:
            m = http(f"https://archive.org/metadata/{urllib.parse.quote(ident)}", "fetch", tries=2)
        except StepError:
            continue
        files = [f for f in m.get("files", []) if str(f.get("name", "")).lower().endswith(".mp4")]
        if not files:
            continue
        f = max(files, key=lambda f: int(f.get("size") or 0) if int(f.get("size") or 0) < 2e9 else 0)
        res.append({"id": f"ia-{ident}", "kind": "remote_video",
                    "url": f"https://archive.org/download/{urllib.parse.quote(ident)}/{urllib.parse.quote(f['name'])}",
                    "thumb": f"https://archive.org/services/img/{urllib.parse.quote(ident)}",
                    "page": f"https://archive.org/details/{ident}", "author": str(doc.get("title", ident))[:80],
                    "license": "Public Domain", "w": 0, "h": 0, "dur": float(f.get("length") or 0), "title": doc.get("title", "")})
    return res


def s_nasa(q, want_video):
    d = http("https://images-api.nasa.gov/search?" + urllib.parse.urlencode(
        {"q": q, "media_type": "video" if want_video else "image", "page_size": 15}), "fetch", **SK)
    res = []
    key = key_words(q)
    for it in (d.get("collection") or {}).get("items", []):
        dat = (it.get("data") or [{}])[0]
        text = (dat.get("title", "") + " " + " ".join(dat.get("keywords", []) or [])).lower()
        if key and sum(w in text for w in key) < max(1, len(key) // 2):
            continue
        mt = dat.get("media_type")
        if mt not in ("image", "video"):
            continue
        nid = dat.get("nasa_id")
        thumb = next((l.get("href") for l in it.get("links", []) if l.get("rel") == "preview"), None)
        res.append({"id": f"nasa-{nid}", "kind": "nasa_" + mt, "url": None, "nasa_id": nid, "thumb": thumb,
                    "page": f"https://images.nasa.gov/details/{urllib.parse.quote(nid)}", "author": "NASA",
                    "license": "NASA (public domain)", "w": 0, "h": 0, "dur": 0, "title": dat.get("title", "")})
        if len(res) >= 8:
            break
    return res


SOURCES = {"pexels": s_pexels, "pixabay": s_pixabay, "wikimedia": s_wikimedia, "openverse": s_openverse,
           "archive": s_archive, "nasa": s_nasa}


SOURCE_SITE = {"pexels": "pexels.com", "pixabay": "pixabay.com", "wikimedia": "wikimedia.org",
               "openverse": "openverse.org", "archive": "archive.org", "nasa": "nasa.gov"}
PRE_BLOCKED = set()   # sources whose website the run's netcheck found blocked (approval needed)


def skip_unapproved(job):
    """v6.0.3: leave out the search sites the run's netcheck.py --quick found blocked (an approval nobody was
    there to give), so the run doesn't raise a card at night and wait for it"""
    nc = read_json(Path(job).resolve().parent.parent / "netcheck.json", default={})
    if time.time() - float(nc.get("t") or 0) > 12 * 3600:
        return
    for src, site in SOURCE_SITE.items():
        if site in (nc.get("blocked_sites") or []):
            DISABLED[src] = time.time() + 10 ** 9
            PRE_BLOCKED.add(src)
            log(f"{src}: {site} needs a website approval (netcheck): left out of this run")


def search(src, q, want_video):
    if src not in SOURCES:
        return []
    key = (src, q.lower().strip(), want_video)
    if key not in CACHE:
        if DISABLED.get(src, 0) > time.time():
            return []          # resting after a rate limit; other sources carry on
        try:
            CACHE[key] = SOURCES[src](q, want_video)
        except StepError as e:
            log(f"{src} search '{q}' failed: {e.msg}")
            if "HTTP 429" in e.msg:
                DISABLED[src] = time.time() + 1200
                log(f"{src} rate limit reached: skipping it for 20 minutes")
                return []      # not cached: it can be searched again later
            if "network error" in e.msg or "gave up" in e.msg:
                # v6.0.2: a site that doesn't answer (often a website approval nobody is there to give) is
                # switched off for the rest of the run, not tried again for every query (found live: a night
                # run waited hours on archive.org / nasa.gov / wikimedia.org cards)
                DISABLED[src] = time.time() + 10 ** 9
                BLOCKED.add(src)
                log(f"{src} did not answer: skipped for the rest of this run (site down, or an approval needed)")
            CACHE[key] = []
        time.sleep(0.3)
    return CACHE[key]


def nasa_url(c):
    """resolve a NASA candidate to a file URL (largest sensible rendition)"""
    m = http(f"https://images-api.nasa.gov/asset/{urllib.parse.quote(c['nasa_id'])}", "fetch")
    hrefs = [i.get("href", "") for i in (m.get("collection") or {}).get("items", [])]
    if c["kind"] == "nasa_video":
        for suf in ("~medium.mp4", "~orig.mp4", "~large.mp4", "~mobile.mp4"):
            h = next((x for x in hrefs if x.endswith(suf)), None)
            if h:
                return h.replace("http://", "https://")
    else:
        for suf in ("~large.jpg", "~orig.jpg", "~medium.jpg", "~large.png", "~orig.png"):
            h = next((x for x in hrefs if x.endswith(suf)), None)
            if h:
                return h.replace("http://", "https://")
    return None


# ---------- download one candidate ----------

PREFETCH = {}   # url -> a file already downloaded by prefetch()


def prefetch(items, workers=4):
    """v6.0.2: download the picked files 4 at a time before the (ordered, checked) placing loop takes them.
    Found live: V0013's 521 clips came in one after another at about 140 an hour."""
    from concurrent.futures import ThreadPoolExecutor

    def one(it):
        url, p, mb = it
        try:
            PREFETCH[url] = download(url, p, "fetch", max_mb=mb)
        except Exception as e:   # the placing loop downloads it again or takes the next choice
            log(f"  prefetch failed {url[:70]}: {e}")
    if items:
        log(f"prefetching {len(items)} picked files, {workers} at a time")
        with ThreadPoolExecutor(workers) as ex:
            list(ex.map(one, items))


def _take(url, dest):
    import shutil
    p = PREFETCH.pop(url, None)
    if p and Path(p).exists() and Path(p).stat().st_size > 0:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(p), str(dest))
        return dest
    return None


def get_asset(c, dest_base, dur):
    try:
        kind, url = c["kind"], c.get("url")
        if kind.startswith("nasa_"):
            url = nasa_url(c)
            if not url:
                raise StepError("fetch", "no NASA rendition")
            kind = "video" if kind == "nasa_video" else "image"
        if kind == "own":
            p = dest_base.with_suffix(".src.mp4")
            run(["ffmpeg", "-y", "-v", "error", "-ss", f"{c['start']:.3f}", "-i", c["path"], "-t", f"{c['dur']:.3f}", "-an",
                 "-vf", "scale=-2:1080", "-c:v", "libx264", "-preset", c.get("preset", "veryfast"),
                 "-crf", str(c.get("crf", 19)), str(p)], "fetch", timeout=600)
        elif kind == "image":
            ext = ".png" if url.lower().split("?")[0].endswith(".png") else ".jpg"
            p = _take(url, dest_base.with_suffix(ext)) or download(url, dest_base.with_suffix(ext), "fetch", max_mb=40)
        elif kind == "video":
            p = _take(url, dest_base.with_suffix(".src.mp4")) or download(url, dest_base.with_suffix(".src.mp4"), "fetch", max_mb=300)
        else:  # remote_video: cut a piece straight from the URL, never the whole film
            p = dest_base.with_suffix(".src.mp4")
            start = 30 if c.get("dur", 0) > 120 else 0
            run(["ffmpeg", "-y", "-v", "error", "-ss", str(start), "-i", url, "-t", str(min(max(dur + 1, 4), 30)),
                 "-an", "-vf", "scale=-2:1080", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(p)],
                "fetch", timeout=600)
        info = probe(p)
        if not info["has_video"] or info["width"] < 640:
            raise StepError("fetch", "too small or no picture")
        if not info["is_image"] and info["duration"] < 2:
            raise StepError("fetch", "clip shorter than 2 s")
        lum = brightness(p, info)
        if lum is not None and lum < c.get("min_luma", 16):   # (found live: a fully black clip and a black night-train clip)
            raise StepError("fetch", f"too dark to read (brightness {lum:.0f}/255)")
        c["_luma"] = round(lum) if lum is not None else None
        return p
    except StepError as e:
        log(f"  rejected {c['id']}: {e.msg}")
        for x in dest_base.parent.glob(dest_base.name + ".*"):
            if not x.name.endswith(".prep.jpg"):
                x.unlink(missing_ok=True)
        return None


def brightness(p, info):
    """the brightest of 3 sampled frames (mean luma 0-255); None if it can't be measured"""
    times = [0] if info["is_image"] else [info["duration"] * f for f in (0.25, 0.5, 0.75)]
    best = None
    for t in times:
        try:
            raw = subprocess.run(["ffmpeg", "-v", "error", *(["-ss", f"{t:.2f}"] if t else []), "-i", str(p),
                                  "-frames:v", "1", "-vf", "scale=64:36,format=gray", "-f", "rawvideo", "-"],
                                 capture_output=True, timeout=60).stdout
        except Exception:
            continue
        if raw:
            m = sum(raw) / len(raw)
            best = m if best is None else max(best, m)
    return best


def existing(media_dir, shot_id):
    for p in sorted(media_dir.glob(shot_id + ".*")):
        if p.suffix in (".part", ".tmp") or p.name.endswith(".prep.jpg"):
            continue
        try:
            if probe(p)["has_video"]:
                return p
        except StepError:
            p.unlink(missing_ok=True)
    return None


# ---------- shared setup ----------

# ---------- clips used by other videos (the channel's ledger) ----------
# Found in V0009: the same Broadway street-sign clip and the same New York street clip as V0006, two
# videos on related topics searching similar words. Across a channel that reads as reused footage. Every
# finished fetch records its clip ids in <work>/used_clips.json; other videos skip them for LEDGER_DAYS.
LEDGER_DAYS = 120


def ledger_path(job):
    return Path(job).resolve().parent.parent / "used_clips.json"


def ledger_ids(job):
    """clip ids other videos used in the last LEDGER_DAYS days"""
    led = read_json(ledger_path(job), default={})
    now, me = time.time(), Path(job).resolve().name
    return {cid for cid, v in led.items() if v.get("job") != me and now - float(v.get("t", 0)) < LEDGER_DAYS * 86400}


def ledger_record(job, manifest):
    led = read_json(ledger_path(job), default={})
    me, now = Path(job).resolve().name, time.time()
    for v in manifest["shots"].values():
        cid = v.get("id")
        if cid and not str(cid).startswith(("ai33-", "own", "test-")) and not v.get("filled_from"):
            led[cid] = {"job": me, "t": now}
    cut = now - 400 * 86400   # keep the file small
    write_json(ledger_path(job), {k: v for k, v in led.items() if float(v.get("t", 0)) > cut})


SUBJECT_WINDOW_S = 30.0


def subject_runs(shots, picks, main=None):
    """v6: picks.json may tag each pick with `kind` (phone, sunset, window, candle, couple, hands, city, nature,
    object, portrait, crowd, document...). Found in V0006/V0008: ten phone shots, four sunsets in a row, three
    candles in 25 s. -> the shots that make a kind appear 3 times in a row or more than twice in 30 s.
    v6.0.2: the video's own subject (timeline `main_subject`, e.g. "submarine" in a submarine video) may come up
    to 4 times in 30 s, still never 3 in a row (found live: V0013's picks were relabelled to pass the check)."""
    main = str(main or "").strip().lower()
    tagged = [(sh["start"], sh["sid"], str(picks[sh["sid"]]["kind"]).strip().lower()) for sh in shots
              if sh["sid"] in picks and picks[sh["sid"]].get("kind") and picks[sh["sid"]].get("pick")]
    out = []
    for i, (t, sid, k) in enumerate(tagged):
        if k in ("other", "-", ""):
            continue
        within = [x for x in tagged[:i] if x[2] == k and t - x[0] < SUBJECT_WINDOW_S]
        row = i >= 2 and tagged[i - 1][2] == k and tagged[i - 2][2] == k
        if row or len(within) >= (4 if main and k == main else 2):
            out.append(f"{sid} '{k}' ({'third in a row' if row else f'{len(within) + 1} in {SUBJECT_WINDOW_S:.0f} s'})")
    return out


def setup(a):
    job = Path(a.job)
    style = load_style(a.style, a.job)
    tl = read_json(job / "timeline.json")
    order = list(style["sources"])
    if getattr(a, "sources", None):
        want = [x.strip() for x in a.sources.split(",") if x.strip()]
        bad = [x for x in want if x not in SOURCES and x not in ("own", "ai33_image", "muse_image", "muse_video")]
        if bad:
            raise StepError("fetch", f"unknown source(s) {bad}: use pexels, pixabay, wikimedia, openverse, archive, nasa, own", retry=False)
        order = [x for x in want if x in SOURCES]
    if a.visuals == "stock":
        order = [s for s in order if s in ("pexels", "pixabay")]
    elif a.visuals == "archive":
        order = [s for s in order if s in ("wikimedia", "openverse", "archive", "nasa")]
    have_any = [s for s in order if s in ("wikimedia", "openverse", "archive", "nasa") or creds.available(f"custom.{s}")]
    if not have_any and a.visuals not in ("ai33_image", "muse_image", "muse_video") and not (job / "own.json").exists() \
            and getattr(a, "mode", "") != "ready":
        raise StepError("fetch", "no footage source available: add Pexels/Pixabay keys or use visuals=archive", retry=False)
    shots = []
    for sc in tl["scenes"]:
        for j, sh in enumerate(sc["shots"]):
            shots.append({"sid": f"s{int(sc['id']):04d}_{j}", "scene": sc, "j": j, "dur": sh["dur"], "start": sh["start"],
                          "mode": sc.get("visual") or a.visuals, "queries": sh.get("queries") or sc["queries"],
                          "layout": sh.get("layout", "full")})
    return job, style, tl, order, shots


def want_video_for(sh, style):
    return (sh["j"] + int(sh["scene"]["id"])) % 10 < round(style.get("video_share", 0.6) * 10)


def gather(sh, order, style, used, n):
    """up to n distinct candidates for a shot, preferred kind first"""
    wv = want_video_for(sh, style)
    out, seen = [], set()
    for pref in (wv, not wv):
        for q in sh["queries"]:
            for src in order:
                for c in search(src, q, pref):
                    if c["id"] in used or c["id"] in seen:
                        continue
                    is_vid = c["kind"] in ("video", "remote_video", "nasa_video")
                    if is_vid != pref:
                        continue
                    seen.add(c["id"])
                    out.append({**c, "query": q, "source": src})
                    if len(out) >= n:
                        return out
    return out


# ---------- mode: candidates ----------

def contact_sheets(job, rows, per_shot, prefix="sheet"):
    from PIL import Image, ImageDraw, ImageFont
    fdir = ASSETS_DIR / "fonts"
    f_small = ImageFont.truetype(str(fdir / "Inter.ttf"), 18)
    f_big = ImageFont.truetype(str(fdir / "Inter.ttf"), 22)
    TW, TH, LW, RH, PER = 400, 225, 330, 290, 4
    sheets = []
    cdir = job / "candidates"
    for si in range(0, len(rows), PER):
        chunk = rows[si:si + PER]
        img = Image.new("RGB", (LW + per_shot * (TW + 10) + 10, len(chunk) * RH + 10), (24, 24, 28))
        d = ImageDraw.Draw(img)
        for r, (sh, cands) in enumerate(chunk):
            y = 10 + r * RH
            d.text((12, y), sh["sid"], font=f_big, fill=(255, 210, 0))
            words, line, ly = sh["scene"]["text"].split(), "", y + 34
            for w in words:
                if d.textlength(line + " " + w, font=f_small) > LW - 24:
                    d.text((12, ly), line.strip(), font=f_small, fill=(230, 230, 230))
                    ly += 22
                    line = ""
                    if ly > y + RH - 30:
                        break
                line += " " + w
            if ly <= y + RH - 30:
                d.text((12, ly), line.strip(), font=f_small, fill=(230, 230, 230))
            for k, c in enumerate(cands):
                x = LW + k * (TW + 10)
                tp = cdir / "thumbs" / f"{sh['sid']}_{c['cid']}.jpg"
                try:
                    th = Image.open(tp).convert("RGB")
                    th.thumbnail((TW, TH))
                    img.paste(th, (x + (TW - th.width) // 2, y + (TH - th.height) // 2))
                except Exception:
                    d.rectangle([x, y, x + TW, y + TH], outline=(90, 90, 90))
                    d.text((x + 140, y + 100), "no preview", font=f_small, fill=(150, 150, 150))
                kind = "VIDEO" if c["kind"] in ("video", "remote_video", "nasa_video") else "PHOTO"
                d.rectangle([x, y + TH, x + TW, y + TH + 54], fill=(0, 0, 0))
                d.text((x + 6, y + TH + 3), f"{c['cid']}  {kind}  {c['source']}", font=f_small, fill=(255, 210, 0))
                # the clip's own title / tags: where and what it really is (found live: a Ukraine missile strike
                # passed as the Noto earthquake because the thumbnail alone looked right)
                ttl = " ".join(str(c.get("title") or "(no title)").split())
                while ttl and d.textlength(ttl, font=f_small) > TW - 12:
                    ttl = ttl[:-2]
                d.text((x + 6, y + TH + 28), ttl, font=f_small, fill=(200, 200, 200))
        p = cdir / f"{prefix}_{si // PER + 1:02d}.jpg"
        img.save(p, quality=85)
        sheets.append(str(p))
    return sheets


def mode_candidates(a):
    job, style, tl, order, shots = setup(a)
    skip_unapproved(job)
    cdir = job / "candidates"
    (cdir / "thumbs").mkdir(parents=True, exist_ok=True)
    requery = read_json(job / a.requery) if a.requery else None
    table = read_json(job / "candidates.json", default={}) if requery is not None else {}
    used, rows, recent = ledger_ids(job), [], []   # never offer what another video already used
    for sh in shots:
        if sh["mode"] in ("muse_image", "muse_video", "ai33_image") or sh["layout"] in GRAPHIC_LAYOUTS:
            continue
        offered = table.get(sh["sid"], [])
        near = {cid for ids in recent[-6:] for cid in ids}   # the last 6 shots' candidates
        if requery is not None:
            if sh["sid"] not in requery:
                continue
            # second round: new queries from Muse, never re-offer what was already rejected
            qs = [q for q in requery[sh["sid"]] if isinstance(q, str) and q.strip()][:4]
            if not qs:
                raise StepError("fetch", f"{a.requery}: {sh['sid']} has no queries", retry=False)
            # the shot's own queries are what gather() searches (found live: replacing only the scene's
            # queries meant round 2 searched the old words again)
            sh = {**sh, "queries": qs, "scene": {**sh["scene"], "queries": qs}}
            used_here = used | near | {c["id"] for c in offered}
        else:
            used_here = used | near
        cands = gather(sh, order, style, used_here, a.per_shot + {"split": 2, "collage": 4}.get(sh["layout"], 0))
        recent.append([c["id"] for c in cands])
        keep = []
        start = len(offered) if requery is not None else 0
        for k, c in enumerate(cands, start + 1):
            c["cid"] = f"c{k}"
            if c.get("thumb"):
                try:
                    download(c["thumb"], cdir / "thumbs" / f"{sh['sid']}_{c['cid']}.jpg", "thumb", max_mb=5, timeout=60, tries=2)
                except StepError:
                    pass
            keep.append(c)
        for c in keep[:1]:
            used.add(c["id"])   # spread variety: the first candidate is not offered again
        table[sh["sid"]] = offered + keep if requery is not None else keep
        rows.append((sh, keep))
    write_json(job / "candidates.json", table)
    sheets = contact_sheets(job, rows, a.per_shot, prefix="retry" if requery is not None else "sheet")
    empty = [sh["sid"] for sh, c in rows if not c]
    if not any(s in order for s in ("pexels", "pixabay")) or not any(creds.available(f"custom.{s}") for s in ("pexels", "pixabay")):
        log("WARNING: no Pexels / Pixabay key - candidates are photos and archive film only")
    return {"next": "rank", "sheets": sheets, "shots": len(rows), "shots_without_candidates": empty,
            "stock_video": any(creds.available(f"custom.{s}") for s in ("pexels", "pixabay")),
            "blocked_sources": sorted(BLOCKED), "approval_needed": sorted(PRE_BLOCKED), "picks_file": str(job / "picks.json"), "round": 2 if requery is not None else 1}


# ---------- same shoot = same footage to a viewer ----------
# Found live (V0004): two different Pexels clips of the same family at the same table, 2.5 min
# apart. Different ids, so the id check let them through. A clip now also counts as used when its
# thumbnail looks nearly the same as a used one, or it has the same author and a similar title.

def dhash(path):
    try:
        from PIL import Image
        im = Image.open(path).convert("L").resize((9, 8))
        px = list(im.getdata())
        return sum(1 << i for i in range(64) if px[(i // 8) * 9 + i % 8] > px[(i // 8) * 9 + i % 8 + 1])
    except Exception:
        return None


def _title_words(c):
    return {w for w in re.findall(r"[a-z]{4,}", str(c.get("title", "")).lower())}


def same_shoot(c, thumb, seen):
    """seen: [(hash, author, words)] of clips already in the video"""
    h = dhash(thumb) if thumb and Path(thumb).exists() else None
    a, tw = (c.get("author") or "").strip().lower(), _title_words(c)
    for h2, a2, tw2 in seen:
        if h is not None and h2 is not None and bin(h ^ h2).count("1") <= 6:   # near-identical only
            return True, h
        if a and a == a2 and tw and tw2 and len(tw & tw2) / len(tw | tw2) >= 0.5:
            return True, h
    return False, h


def variety_sheets(job, shots, manifest):
    """every chosen picture in story order, 24 per sheet, so Muse can spot two shots from the same
    shoot (same people, room or place) that the automatic checks can't tell apart"""
    from PIL import Image, ImageDraw, ImageFont
    f_ = ImageFont.truetype(str(ASSETS_DIR / "fonts" / "Inter.ttf"), 20)
    media_dir, out_dir = job / "media", job / "candidates"
    out_dir.mkdir(exist_ok=True)
    tiles = []
    for sh in shots:
        v = manifest["shots"].get(sh["sid"])
        if not v:
            continue
        src = media_dir / v["file"]
        tp = out_dir / "thumbs" / f"picked_{sh['sid']}.jpg"
        tp.parent.mkdir(parents=True, exist_ok=True)
        try:
            seek = ["-ss", "0.8"] if src.name.endswith(".mp4") else []   # (-ss on a still gives no frame)
            tp.unlink(missing_ok=True)   # fresh: the media may have changed since the last sheet
            run(["ffmpeg", "-y", "-v", "error", *seek, "-i", str(src), "-frames:v", "1", "-vf", "scale=320:-2", str(tp)],
                "fetch", timeout=120)
            tiles.append((sh["sid"], tp))
        except StepError:
            pass
    sheets = []
    for si in range(0, len(tiles), 24):
        chunk = tiles[si:si + 24]
        img = Image.new("RGB", (6 * 326 + 6, ((len(chunk) + 5) // 6) * 214 + 6), (24, 24, 28))
        d = ImageDraw.Draw(img)
        for i, (sid, tp) in enumerate(chunk):
            x, y = 6 + (i % 6) * 326, 6 + (i // 6) * 214
            try:
                th = Image.open(tp).convert("RGB")
                th.thumbnail((320, 180))
                img.paste(th, (x, y))
            except Exception:
                pass
            d.text((x + 4, y + 184), sid, font=f_, fill=(255, 210, 0))
        p = out_dir / f"picked_{si // 24 + 1:02d}.jpg"
        img.save(p, quality=85)
        sheets.append(str(p))
    return sheets


# ---------- mode: ready (a finished video from the user's video maker, re-edited) ----------

def _ready_piece(src, sid, t, dur, D, tag=""):
    """an own-kind candidate for the moment t..t+dur of the ready video. The piece starts 0.5 s early and runs
    long, so render.video_input (which skips the first 0.5 s of a clip longer than the shot + 1.5 s) shows
    exactly the frames under that part of the narration; get_asset needs 2 s or more."""
    t = max(0.0, min(t, max(0.0, D - max(dur, 2.0))))
    a = max(0.0, t - 0.5) if t >= 0.5 else 0.0
    length = (t - a) + max(dur, 2.0) + (1.6 if a else 1.0)
    length = min(length, max(2.05, D - a))
    return {"kind": "own", "id": f"own-ready-{t:.2f}{tag}", "cid": f"ready:{t:.2f}{tag}", "path": str(src), "start": round(a, 3),
            "dur": round(length, 3), "source": "own", "license": "own (the creator's video)", "author": "", "page": "",
            "t": round(t, 2), "min_luma": 10}   # the creator's own dark shots stay; only black (a fade-out) moves


def mode_ready(a):
    job, style, tl, order, shots = setup(a)
    meta = read_json(job / "ready.json")
    if not meta:
        raise StepError("fetch_ready", "no ready.json: run ready_video.py prep --job <dir> first", retry=False)
    src = Path(meta["path"])
    if not src.exists():
        src = job / "ready" / meta["source"]
    D = probe(src)["duration"]
    media_dir = job / "media"
    media_dir.mkdir(exist_ok=True)
    manifest = read_json(job / "media.json", default={"shots": {}})
    allowed = [x.strip() for x in (a.sources or "").split(",") if x.strip()]
    stock = [s for s in order if s in allowed] if allowed else []
    stock = [s for s in stock if s in ("wikimedia", "openverse", "archive", "nasa") or creds.available(f"custom.{s}")]
    used = {v["id"] for k, v in manifest["shots"].items() if v.get("id") and existing(media_dir, k)}

    # the moments whose footage no shot shows (map / chart / timeline / kinetic scenes): spare pictures
    spare = [[sh["start"], sh["start"] + sh["dur"]] for sh in shots if sh["layout"] in GRAPHIC_LAYOUTS]

    claimed = []   # moments already shown as a 2nd / 3rd picture: never shown twice

    def claim(t, length):
        claimed.append((t, t + length))
        for w in spare:   # a spare window loses the part a 'near' picture took
            if w[0] < t + length and t < w[1]:
                if w[0] >= t:
                    w[0] = min(w[1], t + length)
                else:
                    w[1] = t

    def is_claimed(t, length):
        return any(a0 < t + length and t < a1 for a0, a1 in claimed)

    def take_spare(near, need):
        """(start, length) of unused picture: the whole need, or at least half of it (and 2 s): a split half or a
        collage print may play slowed (render.video_input slows a short clip up to 2x)"""
        least = max(2.0, min(need, need / 2 + 0.01))
        best = None
        for w in spare:
            if w[1] - w[0] >= least and (best is None or abs(w[0] - near) < abs(best[0] - near)):
                best = w
        if not best:
            return None, 0
        t, length = best[0], min(need, best[1] - best[0])
        best[0] += length
        return t, length

    black = [tuple(x) for x in (meta.get("black") or [])]

    def on_black(t, dur):
        """the moment t..t+dur shows black for a second or more (or a third of a short shot)"""
        a0, a1 = max(0.0, t), t + max(dur, 2.0)
        over = sum(max(0.0, min(a1, b1) - max(a0, b0)) for b0, b1 in black)
        return over >= min(1.0, 0.34 * (a1 - a0))

    def place(sid, t, dur, tries_near=True, tag=""):
        """cut the moment t (or, if it is too dark, a nearby one) into media/<sid>; -> (candidate, file) or None"""
        offs = [0.0]
        if tries_near:   # not the next or previous shot's moment (that would play the same picture twice in a row)
            step = max(dur, 2.5)
            offs += [-2 * step, 2 * step, -3 * step, 3 * step, -4 * step, 4 * step, -step, step]
        for k_, off in enumerate(offs):
            if k_ == 1:   # the moment is black: a spare picture (under a map / chart / kinetic scene) comes first
                ts, ls = take_spare(t, dur)
                if ts is not None and not on_black(ts, ls):
                    c = _ready_piece(src, sid, ts, ls, D, tag + "-alt")
                    got = get_asset(c, media_dir / sid, dur)
                    if got:
                        claim(ts, ls)
                        log(f"{sid}: {t:.1f}s is black - used the spare moment {ts:.1f}s")
                        return c, got
            if on_black(t + off, dur):   # (black stretches found by ready_video.py prep)
                continue
            # a moved picture repeats another moment: its own id, so it never takes that moment from its own shot
            # (found in testing: one black shot pushed every later shot one place on, out of sync)
            c = _ready_piece(src, sid, t + off, dur, D, tag + ("-alt" if off else ""))
            if c["id"] in used:
                continue
            got = get_asset(c, media_dir / sid, dur)
            if got:
                if off:
                    log(f"{sid}: {t:.1f}s is black - used {c['t']:.1f}s")
                return c, got
        return None

    placed, moved, extras_from = 0, [], {"spare": 0, "stock": 0, "near": 0}
    failed = []
    for sh in shots:
        sid = sh["sid"]
        if sh["layout"] in GRAPHIC_LAYOUTS:
            continue
        have = existing(media_dir, sid)
        if have:
            manifest["shots"].setdefault(sid, {"file": have.name, "source": "existing"})
            manifest["shots"][sid]["file"] = have.name
        else:
            got = place(sid, sh["start"], sh["dur"])
            if not got:
                failed.append(sid)
                continue
            c, f = got
            used.add(c["id"])
            if abs(c["t"] - sh["start"]) > 0.3:
                moved.append(sid)
            manifest["shots"][sid] = {"file": f.name, "source": "own", "id": c["id"], "page": "", "author": "",
                                      "license": c["license"], "ready_t": c["t"], "luma": c.get("_luma")}
            placed += 1
        extra = {"split": ["b"], "collage": ["b", "c"]}.get(sh["layout"], [])
        for suf in extra:   # the 2nd (3rd) picture of a split screen / collage
            if existing(media_dir, sid + suf):
                continue
            second = None
            t2, len2 = take_spare(sh["start"], sh["dur"])
            if t2 is not None:
                second = place(sid + suf, t2, len2, tries_near=False, tag="-spare")
                extras_from["spare"] += bool(second)
                if second:
                    claim(t2, len2)
            if not second and stock:
                for c2 in gather(sh, stock, style, used, 6):
                    g2 = get_asset(c2, media_dir / (sid + suf), sh["dur"])
                    if g2:
                        second = (c2, g2)
                        extras_from["stock"] += 1
                        break
            if not second:   # a moment just after (and then before) this scene's own footage
                sc_end = sh["scene"]["shots"][-1]["end"] if sh["scene"].get("shots") else sh["start"] + sh["dur"]
                sc_start = sh["scene"]["start"] if "start" in sh["scene"] else sh["start"]
                step = max(sh["dur"], 2.5)
                tries3 = []
                for k in range(1, 40):   # outward from the scene, before it first (already seen, not a preview)
                    tries3 += [sc_start - k * step, sc_end + (k - 1) * step]
                for t3 in tries3:
                    if t3 < 0 or t3 > D - max(sh["dur"], 2.0) or is_claimed(t3, sh["dur"]):
                        continue
                    second = place(sid + suf, t3, sh["dur"], tries_near=False, tag="-" + suf)
                    if second:
                        claim(t3, sh["dur"])
                        extras_from["near"] += 1
                        break
            if second:
                c2, g2 = second
                used.add(c2["id"])
                manifest["shots"][sid + suf] = {"file": g2.name, "source": c2["id"].split("-")[0], "id": c2["id"],
                                                "page": c2.get("page", ""), "author": c2.get("author", ""),
                                                "license": c2.get("license", "")}
        write_json(job / "media.json", manifest)

    if failed:   # (only when the whole neighbourhood is black): a neighbour's picture, as fetch does
        ids = [s["sid"] for s in shots]
        for sid in list(failed):
            i = ids.index(sid)
            donor = next((ids[k] for k in list(range(i - 1, -1, -1)) + list(range(i + 1, len(ids)))
                          if ids[k] in manifest["shots"]), None)
            if donor:
                srcf = media_dir / manifest["shots"][donor]["file"]
                dst = media_dir / (sid + (".src.mp4" if srcf.name.endswith(".src.mp4") else srcf.suffix))
                dst.write_bytes(srcf.read_bytes())
                manifest["shots"][sid] = {**manifest["shots"][donor], "file": dst.name, "filled_from": donor}
                failed.remove(sid)
        write_json(job / "media.json", manifest)
    if failed:
        raise StepError("fetch_ready", f"{len(failed)} shots got no picture from the ready video: {failed[:8]}", retry=False)

    ledger_record(job, manifest)   # (own pieces are not recorded; stock ones are)
    credits, seen = ["# Credits", "", "Footage: the creator's own video."], set()
    for v in manifest["shots"].values():
        if v.get("id") and v["id"] not in seen and v.get("page"):
            if len(credits) == 3:
                credits += ["", "Other footage and images used in this video:", ""]
            seen.add(v["id"])
            credits.append(f"- {v.get('author') or 'Unknown'}, {v.get('license')}: {v['page']}")
    (job / "CREDITS.md").write_text("\n".join(credits) + "\n", encoding="utf-8")
    picked_sheets = variety_sheets(job, shots, manifest)
    n = sum(1 for sh in shots if sh["layout"] not in GRAPHIC_LAYOUTS)
    return {"shots": n, "placed": placed, "moved_from_dark": moved, "second_pictures": extras_from,
            "ready_length_s": round(D, 1), "timeline_s": round(tl.get("duration", 0), 1), "repeated_clips": [],
            "picked_sheets": picked_sheets, "credits": str(job / "CREDITS.md")}


# ---------- mode: own (the user's own / licensed clips) ----------

def mode_own(a):
    """cut every clip in <job>/own/ into pieces at scene changes (max 8 s), thumbnail them, sheet them"""
    job = Path(a.job)
    src_dir = job / "own"
    files = sorted(p for p in src_dir.glob("*") if p.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm", ".m4v", ".ogv", ".avi", ".mpg", ".mpeg", ".flv", ".jpg", ".jpeg", ".png"))
    if not files:
        raise StepError("fetch_own", f"no clips in {src_dir}: download the row's Footage Links there first", retry=False)
    cdir = job / "candidates"
    (cdir / "thumbs").mkdir(parents=True, exist_ok=True)
    pieces, k, low = [], 0, []
    for f in files:
        info = probe(f)
        if not info["has_video"]:
            continue
        if info["width"] < 960:   # upscaled to 1080p it looks soft and cheap: quality first
            low.append(f"{f.name} ({info['width']}x{info['height']})")
            continue
        if info["is_image"]:
            k += 1
            pieces.append({"oid": f"o{k}", "id": f"own-{f.stem}", "kind": "image", "url": f.resolve().as_uri(),
                           "path": str(f.resolve()), "start": 0, "dur": 0, "source": "own", "license": "own / licensed",
                           "author": "", "page": ""})
            continue
        import subprocess
        err = subprocess.run(["ffmpeg", "-v", "info", "-i", str(f), "-an", "-vf", "scale=320:-2,select='gt(scene,0.3)',showinfo",
                              "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace").stderr or ""
        cuts = [0.0] + [float(x) for x in re.findall(r"pts_time:([\d.]+)", err)] + [info["duration"]]
        for t0, t1 in zip(cuts, cuts[1:]):
            t = t0 + 0.3
            while t1 - t >= 2.0:
                d = min(8.0, t1 - t - 0.2)
                k += 1
                pieces.append({"oid": f"o{k}", "id": f"own-{f.stem}-{k}", "kind": "own", "path": str(f.resolve()),
                               "start": round(t, 2), "dur": round(d, 2), "source": "own", "license": "own / licensed",
                               "author": "", "page": ""})
                t += d + 0.2
    if not pieces:
        raise StepError("fetch_own", "the own clips gave no usable pieces (each needs 2 s or more and 960 px wide)"
                                     + (f"; too small: {low}" if low else ""), retry=False)
    for pc in pieces:
        tp = cdir / "thumbs" / f"own_{pc['oid']}.jpg"
        run(["ffmpeg", "-y", "-v", "error", "-ss", str(pc["start"] + min(1.0, pc["dur"] / 2)), "-i", pc["path"],
             "-frames:v", "1", "-vf", "scale=400:-2", str(tp)], "fetch_own", timeout=120)
    write_json(job / "own.json", pieces)
    from PIL import Image, ImageDraw, ImageFont
    f_ = ImageFont.truetype(str(ASSETS_DIR / "fonts" / "Inter.ttf"), 20)
    sheets = []
    for si in range(0, len(pieces), 20):
        chunk = pieces[si:si + 20]
        img = Image.new("RGB", (5 * 410 + 10, ((len(chunk) + 4) // 5) * 262 + 10), (24, 24, 28))
        d = ImageDraw.Draw(img)
        for i, pc in enumerate(chunk):
            x, y = 10 + (i % 5) * 410, 10 + (i // 5) * 262
            try:
                th = Image.open(cdir / "thumbs" / f"own_{pc['oid']}.jpg").convert("RGB")
                th.thumbnail((400, 225))
                img.paste(th, (x, y))
            except Exception:
                pass
            d.text((x + 4, y + 228), f"own:{pc['oid']}  {pc['dur']:.1f}s", font=f_, fill=(255, 210, 0))
        sp = cdir / f"own_{si // 20 + 1:02d}.jpg"
        img.save(sp, quality=85)
        sheets.append(str(sp))
    return {"pieces": len(pieces), "sheets": sheets, "skipped_low_res": low, "next": "use own:oN in picks.json for any shot it fits"}


# ---------- mode: fetch / auto ----------

def mode_fetch(a):
    job, style, tl, order, shots = setup(a)
    skip_unapproved(job)
    media_dir = job / "media"
    media_dir.mkdir(exist_ok=True)
    manifest = read_json(job / "media.json", default={"shots": {}})
    # a shot being fetched again (its file was deleted) no longer holds its old clip
    # (found live: the stale entry made fetch refuse that clip for its own shot)
    used = {v["id"] for k, v in manifest["shots"].items() if v.get("id") and existing(media_dir, k)}
    used |= ledger_ids(job)   # clips other videos of this channel used (a pick of one falls back to its backup)
    picks, table = {}, {}
    own = {o["oid"]: o for o in read_json(job / "own.json", default=[])}
    if a.mode == "fetch" and (job / (a.picks or "picks.json")).exists():
        picks = read_json(job / (a.picks or "picks.json"))
        table = read_json(job / "candidates.json")
        for s_, p_ in picks.items():   # own pieces can be picked for any shot
            for key in ("pick", "pick2"):
                v = str(p_.get(key) or "")
                if v.startswith("own:") and v[4:] in own:
                    table.setdefault(s_, [])
                    if not any(c["cid"] == v for c in table[s_]):
                        table[s_].append({**own[v[4:]], "cid": v})
        bad = [s for s, p in picks.items() for key in ("pick", "pick2", "pick3")
               if p.get(key) and not any(c["cid"] == p[key] for c in table.get(s, []))]
        if bad:
            raise StepError("fetch", f"picks.json names candidates that don't exist: {bad[:8]}", retry=False)
        runs = subject_runs(shots, picks, tl.get("main_subject"))
        if runs:
            raise StepError("fetch", "picks repeat one kind of picture: " + "; ".join(runs[:6]) + ". Pick another "
                                     "candidate (or round 2) for the later shot of each, then fetch again", retry=False)

    pre_dir = media_dir / "_pre"
    todo = []
    for sh in shots:   # the picked stock files of every shot still missing, fetched in parallel first
        if sh["layout"] in GRAPHIC_LAYOUTS or sh["mode"] in ("muse_image", "muse_video", "ai33_image"):
            continue
        p_ = picks.get(sh["sid"]) or {}
        for key, suf in (("pick", ""), ("pick2", "b"), ("pick3", "c")):
            c = next((x for x in table.get(sh["sid"], []) if x["cid"] == p_.get(key)), None)
            if not c or c.get("kind") not in ("image", "video") or not c.get("url") or existing(media_dir, sh["sid"] + suf):
                continue
            ext = ".src.mp4" if c["kind"] == "video" else (".png" if c["url"].lower().split("?")[0].endswith(".png") else ".jpg")
            todo.append((c["url"], pre_dir / f"{sh['sid']}{suf}_{c['cid']}{ext}", 300 if c["kind"] == "video" else 40))
    pre_dir.mkdir(parents=True, exist_ok=True)
    prefetch(todo)

    ai_used = sum(1 for v in manifest["shots"].values() if v.get("source") == "ai33_image")
    seen_shoots = []   # (thumb hash, author, title words) of every clip placed so far
    thumbs_dir = job / "candidates" / "thumbs"
    needs_muse, failed, reused, from_picks, auto_filled, shoot_skips = [], [], 0, 0, [], []
    for sh in shots:
        sid, sc, mode = sh["sid"], sh["scene"], sh["mode"]
        if sh["layout"] in GRAPHIC_LAYOUTS:   # a map / chart / timeline is drawn, not filmed
            continue
        have = existing(media_dir, sid)
        if have:
            manifest["shots"].setdefault(sid, {"file": have.name, "source": "existing"})
            manifest["shots"][sid]["file"] = have.name
            continue
        if mode in ("muse_image", "muse_video"):
            needs_muse.append({"shot": sid, "kind": mode, "dur": sh["dur"], "text": sc["text"][:300], "queries": sc["queries"],
                               "save_as": f"media/{sid}." + ("png" if mode == "muse_image" else "mp4")})
            continue
        if mode == "ai33_image" and ai_used < a.ai_images_max:
            prompt = f"{style['ai_image_prompt']} {sc['queries'][0]}. {sc['text'][:300]}"
            run([sys.executable, str(Path(__file__).parent / "ai33.py"), "image", "--job", str(job),
                 "--prompt", prompt, "--out", f"media/{sid}.png"], "ai_image", timeout=1500)
            manifest["shots"][sid] = {"file": f"{sid}.png", "source": "ai33_image", "id": f"ai33-{sid}",
                                      "license": "AI generated (AI33)", "author": "", "page": ""}
            ai_used += 1
            write_json(job / "media.json", manifest)
            continue

        picked = None
        p = picks.get(sid) or {}
        # a 5 is a weak but seen pick and beats a blind automatic one (found live: V0013's 5s were replaced blind);
        # 4 or less means the picture is wrong (pipeline.md "never pick")
        if p.get("pick") and float(p.get("score", 10)) >= 5:
            # the pick, then its backups; a clip already used elsewhere in this video is skipped
            for n_, cid in enumerate([p["pick"]] + list(p.get("backup", []))):
                c = next((c for c in table.get(sid, []) if c["cid"] == cid), None)
                if not c or c["id"] in used:
                    if c:
                        log(f"{sid}: {c['id']} is already used in this video - next choice")
                    continue
                dup, h = same_shoot(c, thumbs_dir / f"{sid}_{c['cid']}.jpg", seen_shoots)
                if dup:
                    log(f"{sid}: {c['id']} looks like a clip already used (same shoot) - next choice")
                    shoot_skips.append(sid)
                    continue
                got = get_asset(c, media_dir / sid, sh["dur"])
                if got:
                    picked = (c, got)
                    from_picks += n_ == 0
                    seen_shoots.append((h, (c.get("author") or "").strip().lower(), _title_words(c)))
                    break
        allowed = [x.strip() for x in (a.sources or "").split(",")]
        if not picked and picks and "ai33_image" in allowed and ai_used < a.ai_images_max:
            # nothing real fitted, even after round 2: an AI picture of the line beats a wrong clip
            prompt = f"{style['ai_image_prompt']} {sh['queries'][0]}. {sc['text'][:300]}"
            try:
                run([sys.executable, str(Path(__file__).parent / "ai33.py"), "image", "--job", str(job),
                     "--prompt", prompt, "--out", f"media/{sid}.png"], "ai_image", timeout=1500)
                manifest["shots"][sid] = {"file": f"{sid}.png", "source": "ai33_image", "id": f"ai33-{sid}",
                                          "license": "AI generated (AI33)", "author": "", "page": ""}
                ai_used += 1
                write_json(job / "media.json", manifest)
                continue
            except StepError as e:
                log(f"{sid}: AI image failed ({e.msg}) - searching instead")
        if not picked:
            for c in gather(sh, order, style, used, 8):
                got = get_asset(c, media_dir / sid, sh["dur"])
                if got:
                    picked = (c, got)
                    if picks:   # nobody looked at this one: the review must check it at full size
                        auto_filled.append(sid)
                    break
        if not picked:
            failed.append({"shot": sid, "queries": sc["queries"]})
            continue
        c, got = picked
        used.add(c["id"])
        extra = {"split": [("b", "pick2")], "collage": [("b", "pick2"), ("c", "pick3")]}.get(sh["layout"], [])
        for suf, key in extra:   # the second (and third) picture of a split screen / collage
            if existing(media_dir, sid + suf):
                continue
            second = None
            c2 = next((x for x in table.get(sid, []) if x["cid"] == p.get(key)), None)
            if c2 and c2["id"] not in used:
                g2 = get_asset(c2, media_dir / (sid + suf), sh["dur"])
                second = g2 and (c2, g2)
            if not second:
                for c2 in gather(sh, order, style, used, 6):
                    g2 = get_asset(c2, media_dir / (sid + suf), sh["dur"])
                    if g2:
                        second = (c2, g2)
                        break
            if second:
                used.add(second[0]["id"])
                manifest["shots"][sid + suf] = {"file": second[1].name, "source": second[0]["id"].split("-")[0],
                                                "id": second[0]["id"], "page": second[0].get("page", ""),
                                                "author": second[0].get("author", ""), "license": second[0].get("license", "")}
        manifest["shots"][sid] = {"file": got.name, "source": c["id"].split("-")[0], "id": c["id"], "page": c.get("page", ""),
                                  "author": c.get("author", ""), "license": c.get("license", ""),
                                  "score": p.get("score") if p.get("pick") == c.get("cid") else None,
                                  "auto": sid in auto_filled, "luma": c.get("_luma")}
        write_json(job / "media.json", manifest)
        log(f"{sid}: {c['id']}")

    total = len(shots)
    if failed and len(failed) <= max(1, int(total * 0.15)):
        ids = [s["sid"] for s in shots]
        for f in failed:
            i = ids.index(f["shot"])
            donor = next((ids[k] for k in list(range(i - 1, -1, -1)) + list(range(i + 1, len(ids))) if ids[k] in manifest["shots"]), None)
            if donor:
                src = media_dir / manifest["shots"][donor]["file"]
                dst = media_dir / (f["shot"] + (".src.mp4" if src.name.endswith(".src.mp4") else src.suffix))
                dst.write_bytes(src.read_bytes())
                manifest["shots"][f["shot"]] = {**manifest["shots"][donor], "file": dst.name, "filled_from": donor}
                reused += 1
        failed = [f for f in failed if f["shot"] not in manifest["shots"]]

    write_json(job / "media.json", manifest)
    ledger_record(job, manifest)
    ids = [v.get("id") for k, v in manifest["shots"].items() if v.get("id") and not v.get("filled_from")]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        log(f"warning: clips used more than once: {dupes[:10]}")
    credits, seen = ["# Credits", "", "Footage and images used in this video:", ""], set()
    for v in manifest["shots"].values():
        if v.get("id") and v["id"] not in seen and v.get("page"):
            seen.add(v["id"])
            credits.append(f"- {v.get('author') or 'Unknown'}, {v.get('license')}: {v['page']}")
    if any(str(v.get("id", "")).startswith("nasa-") for v in manifest["shots"].values()):
        credits += ["", "NASA material is used under NASA's media guidelines; NASA does not endorse this video."]
    (job / "CREDITS.md").write_text("\n".join(credits) + "\n", encoding="utf-8")

    if needs_muse:
        write_json(job / "needs_muse.json", needs_muse)
        raise StepError("fetch_needs_muse", f"{len(needs_muse)} shots need Muse-made media: make them as listed in "
                                            f"needs_muse.json, then run this again", retry=True)
    if failed:
        write_json(job / "fetch_failed.json", failed)
        raise StepError("fetch", f"{len(failed)}/{total} shots found nothing: rewrite their queries in plan.json "
                                 f"(see fetch_failed.json), rebuild the timeline and run again", retry=True)
    picked_sheets = variety_sheets(job, shots, manifest)
    kinds = {"video": 0, "image": 0}
    for v in manifest["shots"].values():
        kinds["video" if str(v.get("file", "")).endswith(".mp4") else "image"] += 1
    import shutil
    shutil.rmtree(media_dir / "_pre", ignore_errors=True)   # prefetched files no shot took
    return {"shots": total, "from_picks": from_picks, "videos": kinds["video"], "images": kinds["image"],
            "reused_assets": reused, "ai_images": ai_used, "auto_filled": auto_filled, "repeated_clips": dupes, "same_shoot_skips": shoot_skips, "picked_sheets": picked_sheets,
            "credits": str(job / "CREDITS.md")}


def cli():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--style", required=True)
    ap.add_argument("--visuals", default="mixed",
                    choices=["stock", "archive", "mixed", "ai33_image", "muse_image", "muse_video"])
    ap.add_argument("--mode", default="auto", choices=["own", "candidates", "fetch", "auto", "ready"])
    ap.add_argument("--sources", help="comma list from the sheet's Sources (e.g. pexels,pixabay,wikimedia); default: the style's")
    ap.add_argument("--per-shot", type=int, default=4)
    ap.add_argument("--picks", default="picks.json")
    ap.add_argument("--requery", help="candidates round 2: JSON {shot_id: [new queries]} for the shots with no good pick")
    ap.add_argument("--ai-images-max", type=int, default=10)
    a = ap.parse_args()
    if not 2 <= a.per_shot <= 6:
        raise StepError("fetch", "--per-shot must be 2-6", retry=False)
    if a.mode == "own":
        return mode_own(a)
    if a.mode == "ready":
        return mode_ready(a)
    return mode_candidates(a) if a.mode == "candidates" else mode_fetch(a)


if __name__ == "__main__":
    main_wrap(cli)

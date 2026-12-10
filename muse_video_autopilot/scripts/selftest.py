"""Check this computer can run the pipeline, and measure render speed.

  python3 selftest.py            offline: tools, fonts, styles, and a 12-second test render
  python3 selftest.py --live     plus the API connectors (AI33, Pexels, Pixabay, Wikimedia)

Prints one JSON line: {"ok":..., "checks": {...}, "render_speed": seconds of work per second of video}.
ok is false if anything REQUIRED fails. Optional sources that fail are reported but don't fail it.
"""
import argparse
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import creds  # noqa: E402
from common import ASSETS_DIR, STYLES_DIR, StepError, http, main_wrap, run  # noqa: E402

REQ_STYLE_KEYS = {"name", "label", "description", "pace", "video_share", "sources", "grade", "motion", "transitions",
                  "gfx", "kind_map", "sfx_map", "captions_default", "music", "ai_image_prompt", "planner_hint", "layout_hint"}
KNOWN_TRANSITIONS = {"cut", "fade", "flash", "whip", "zoom_punch", "glitch", "light_leak", "film_burn",
                     "iris", "wipe_diag", "bars", "brush", "dip", "blur"}


def style_fonts(s):
    g = s["gfx"]
    fonts = {g["font"], g.get("stamp_font", g["font"])}
    for sub in ("lower_third", "caption", "title_card", "quote"):
        d = g.get(sub) or {}
        for k in ("font", "sub_font", "mark_font"):
            if d.get(k):
                fonts.add(d[k])
    return fonts


def check(name, fn, checks, required=True):
    try:
        checks[name] = {"ok": True, "info": fn()}
    except StepError as e:
        checks[name] = {"ok": False, "required": required, "error": e.msg}
    except Exception as e:
        checks[name] = {"ok": False, "required": required, "error": f"{type(e).__name__}: {e}"}


def tools():
    if sys.version_info < (3, 9):
        raise StepError("python", "Python 3.9+ needed")
    for t in ("ffmpeg", "ffprobe"):
        if not shutil.which(t):
            raise StepError("tools", f"{t} not installed")
    v = run(["ffmpeg", "-hide_banner", "-filters"], "tools")
    missing = [f for f in ("zoompan", "sidechaincompress", "loudnorm", "blackdetect", "vignette", "colorbalance", "gblur",
                           "rgbashift", "overlay", "fade", "amix", "adelay", "aevalsrc", "acrusher", "alimiter")
               if f" {f} " not in v]
    if missing:
        raise StepError("tools", f"ffmpeg lacks filters: {', '.join(missing)}")
    return run(["ffmpeg", "-version"], "tools").splitlines()[0]


def styles():
    names = []
    for p in sorted(STYLES_DIR.glob("*.json")):
        s = json.loads(p.read_text(encoding="utf-8"))
        miss = REQ_STYLE_KEYS - set(s)
        if miss:
            raise StepError("styles", f"{p.name} missing {sorted(miss)}")
        if s["name"] != p.stem:
            raise StepError("styles", f"{p.name}: name must be '{p.stem}'")
        for f in style_fonts(s):
            if not (ASSETS_DIR / "fonts" / f).exists():
                raise StepError("styles", f"{p.name}: font {f} missing")
        for pool in ("scene", "shot"):
            bad = [t for t, _ in s["transitions"][pool] if t not in KNOWN_TRANSITIONS]
            if bad:
                raise StepError("styles", f"{p.name}: unknown transitions {bad}")
        var = s.get("variety", {})   # every recipe a video can draw must be renderable
        for f in var.get("fonts", []):
            if not (ASSETS_DIR / "fonts" / f["display"]).exists():
                raise StepError("styles", f"{p.name}: variety font {f['display']} missing")
        for tp in var.get("type_pairs", []):
            for key in ("accent_font", "body_font"):
                if not (ASSETS_DIR / "fonts" / tp[key]).exists():
                    raise StepError("styles", f"{p.name}: type pair {tp['name']} font {tp[key]} missing")
        import gfx
        for ts in var.get("text_sets", []):
            bad = [e for e in ts["effects"] if e not in gfx.KINDS]
            if bad:
                raise StepError("styles", f"{p.name}: text set {ts['name']} has unknown effects {bad}")
        for tr in var.get("transitions", []):
            bad = [t for pool in ("scene", "shot") for t, _ in tr[pool] if t not in KNOWN_TRANSITIONS]
            if bad:
                raise StepError("styles", f"{p.name}: variety transitions {tr['name']} has unknown {bad}")
        names.append(s["name"])
    if not names:
        raise StepError("styles", "no styles")
    return names


def test_render():
    here = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as d:
        job = Path(d)
        (job / "media").mkdir()
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=200:duration=12", "-c:a", "libmp3lame",
             str(job / "voice.mp3")], "selftest")
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=1", "-frames:v", "1",
             str(job / "media" / "s0001_0.jpg")], "selftest")
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30", "-t", "8",
             "-c:v", "libx264", str(job / "media" / "s0002_0.src.mp4")], "selftest")
        tl = {"duration": 12.0, "timing_source": "test", "style": "documentary", "scenes": [
            {"id": 1, "start": 0, "end": 6, "dur": 6, "text": "one two three four five six", "queries": ["x"], "pop_text": "1,000 tests",
             "text_type": "number", "pop_sub": "", "chapter": "", "visual": "", "shots": [{"start": 0, "end": 6, "dur": 6}]},
            {"id": 2, "start": 6, "end": 12, "dur": 6, "text": "seven eight nine ten eleven twelve", "queries": ["x"],
             "pop_text": "", "text_type": "", "pop_sub": "", "chapter": "", "visual": "",
             "layout": "split", "card": {"left": "Before", "right": "After"}, "pop_t": 6.5,
             "shots": [{"start": 6, "end": 12, "dur": 6, "layout": "split"}]}]}
        tl["scenes"][0]["treatment"] = "kenburns"
        (job / "timeline.json").write_text(json.dumps(tl))
        # a fixed recipe: render_speed must compare like with like (found live: a random light-table
        # recipe made the measured speed jump from 3.1 to 7.4 on the same machine)
        (job / "recipe.json").write_text(json.dumps({"seed": 1, "palettes": "ice", "fonts": "condensed", "grades": "neutral",
                                                     "transitions": "clean", "texture": "light", "text_kinds": "slide",
                                                     "placement": "lower_left", "music_mood": 0, "pacing": "medium",
                                                     "type_pairs": "editorial", "text_sets": "editorial",
                                                     "frame_sets": "print", "split_sets": "dynamic",
                                                     "card_sets": "editorial", "overlays": "none"}))
        (job / "media.json").write_text(json.dumps({"shots": {"s0001_0": {"file": "s0001_0.jpg"},
                                                              "s0002_0": {"file": "s0002_0.src.mp4"},
                                                              "s0002_0b": {"file": "s0001_0.jpg"}}}))
        t0 = time.time()
        out = run([sys.executable, str(here / "render.py"), "--job", str(job), "--style", "documentary",
                   "--captions", "kinetic", "--title", "Self test", "--sfx", "on"], "selftest", timeout=1800)
        took = time.time() - t0
        res = json.loads(out.strip().splitlines()[-1])
        if not res.get("ok"):
            raise StepError("selftest", f"test render failed: {res.get('error')}")
        if (res.get("text_items", 0) < 2 or res.get("caption_pages", 0) < 1 or res.get("sfx_events", 0) < 1
                or res.get("layouts", {}).get("split") != 1):
            raise StepError("selftest", f"test render is missing text, captions or sound effects: {res}")
        return {"seconds": round(took, 1), "render_speed": round(took / 12.0, 2)}


def text_effects():
    """every layered text effect (v5) draws without error, each with a different type pair (kept short: the
    selftest runs before every scheduled run on a slow computer)"""
    import common
    import gfx
    style = common.read_json(STYLES_DIR / "documentary.json")
    var = style.get("variety", {})
    effects = sorted({e for ts in var.get("text_sets", []) for e in ts["effects"]})
    pairs = var.get("type_pairs", []) or [{"name": None}]
    with tempfile.TemporaryDirectory() as d:
        for i, e in enumerate(effects):
            tp = pairs[i % len(pairs)]
            st = common.apply_recipe(style, {"seed": 1, "type_pairs": tp["name"], "text_sets": "editorial",
                                             "fonts": var["fonts"][i % len(var["fonts"])]["name"]})
            gfx.render_item({"kind": e, "text": "Feel it as already true", "emph": "already", "start": 0,
                             "dur": 0.5, "position": ["lower_left", "mid_right", "upper_center"][i % 3]},
                            st["gfx"], Path(d) / e)
        import cards
        import frames
        items = {"chapter": {"text": "A chapter", "number": 2}, "title": {"text": "A title", "sub": "sub"},
                 "stat": {"text": "30", "sub": "years"}, "list_item": {"text": "An item", "number": 1},
                 "lower_third": {"text": "A name", "sub": "a role"}, "quote": {"text": "A short quote.", "sub": "someone"}}
        for i, ck in enumerate(cards.KINDS):   # v6 card designs
            kind, var = ck.split(":")
            g2 = dict(st["gfx"], card_set={kind: var})
            gfx.render_item({"kind": kind, "start": 0, "dur": 0.5, **items[kind]}, g2, Path(d) / f"card_{i}")
        gfx.render_item({"kind": "kinetic", "text": "It is already done.", "emph": "done", "start": 0, "dur": 0.5},
                        st["gfx"], Path(d) / "kinetic")
        for fst in frames.STYLES:   # v6 frame styles and backgrounds (the PNGs; the ffmpeg side runs in the test render)
            frames.frame_kit(fst, 640, 360, st["gfx"], 1, Path(d) / "frames", "New York, 1931")
        for bg in frames.BACKGROUNDS:
            frames.background(bg, st["gfx"], Path(d) / "frames", 1)
    return {"effects": len(effects), "type_pairs": len(pairs), "cards": len(cards.KINDS), "frames": len(frames.STYLES)}


def languages():
    """v6.1: Hindi (Devanagari) and Russian (Cyrillic) text: the fonts are there, and Pillow can shape Devanagari
    (raqm). Without raqm Hindi matras and half letters come out in the wrong place."""
    from PIL import features
    import gfx
    missing = sorted({f for m in gfx.FONT_MAPS.values() for f, _ in m.values()
                      if not (ASSETS_DIR / "fonts" / f).exists()})
    if missing:
        raise StepError("languages", f"fonts missing: {missing}")
    if not features.check("raqm"):
        raise StepError("languages", "Pillow has no raqm text shaping: Hindi text would render broken "
                                     "(pip install --upgrade pillow)")
    return {"scripts": ["latin", "cyrillic", "devanagari"], "raqm": True}


def live(checks):
    check("ai33", lambda: (http("https://api.ai33.pro/v1/health-check", "ai33", auth="custom.ai33"),
                           http("https://api.ai33.pro/v1/credits", "ai33", auth="custom.ai33"))[1], checks, required=True)
    def stock():   # required: without a Pexels or Pixabay key a video gets photos only (found on a new account)
        ok = [k for k in ("pexels", "pixabay") if checks.get(k, {}).get("ok")]
        if not ok:
            raise StepError("stock_video", "no working Pexels or Pixabay key: add the free keys in the Secure Vault "
                                           "(custom.pexels, custom.pixabay); without them videos use photos only")
        return ok
    if creds.available("custom.pexels"):
        check("pexels", lambda: len(http("https://api.pexels.com/videos/search?query=ocean&per_page=1", "pexels",
                                         auth="custom.pexels").get("videos", [])), checks, required=False)
    else:
        checks["pexels"] = {"ok": False, "required": False, "error": "no key (optional)"}
    if creds.available("custom.pixabay"):
        check("pixabay", lambda: http("https://pixabay.com/api/?q=ocean&per_page=3", "pixabay",
                                      auth="custom.pixabay").get("totalHits"), checks, required=False)
        if not checks["pixabay"]["ok"] and "API key" in checks["pixabay"].get("error", ""):
            # found live: the key worked from the skill's own setup, then failed with "Invalid or missing API
            # key" after it was re-entered through a generic Pixabay card (the key must go in the URL as ?key=)
            checks["pixabay"]["fix"] = ("re-create the Secure Vault connector custom.pixabay as the skill's setup "
                                        "does: host pixabay.com, key sent as the query parameter 'key' (not a header)")
    else:
        checks["pixabay"] = {"ok": False, "required": False, "error": "no key (optional)"}
    def motion_check():   # optional: map / chart / timeline graphics (Node + headless Chrome); videos render without it
        import types
        import motion
        return motion.setup(types.SimpleNamespace(work=None))["motion"]
    check("stock_video", stock, checks, required=True)
    check("motion", motion_check, checks, required=False)
    check("openverse", lambda: http("https://api.openverse.org/v1/images/?q=winter&license=cc0,pdm,by&page_size=1",
                                     "openverse").get("result_count", 0) > 0, checks, required=False)
    check("wikimedia", lambda: bool(http("https://commons.wikimedia.org/w/api.php?action=query&format=json&meta=siteinfo",
                                         "wikimedia")), checks, required=False)
    check("internet_archive", lambda: bool(http("https://archive.org/advancedsearch.php?q=title%3Aocean&fl%5B%5D=identifier"
                                                "&rows=1&output=json", "archive")), checks, required=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args()
    checks = {}
    check("tools", tools, checks)
    check("styles", styles, checks)
    check("music_gen", lambda: __import__("numpy").__version__, checks, required=False)   # the free music fallback
    check("hevc", lambda: __import__("fit_size").has_encoder("libx265") or "absent: long videos fit in H.264",
          checks, required=False)
    if checks["tools"]["ok"] and checks["styles"]["ok"]:
        check("render", test_render, checks)
        check("text_effects", text_effects, checks)
        check("languages", languages, checks, required=False)
    if a.live:
        live(checks)
    failed = [k for k, v in checks.items() if not v["ok"] and v.get("required", True)]
    speed = (checks.get("render", {}).get("info") or {}).get("render_speed")
    if failed:
        raise StepError("selftest", "required checks failed: " + "; ".join(f"{k}: {checks[k]['error']}" for k in failed)
                        + " | " + json.dumps(checks)[:1500], retry=False)
    stock_keys = [k for k in ("pexels", "pixabay") if creds.available(f"custom.{k}")]
    res = {"checks": checks, "render_speed": speed, "stock_keys": stock_keys}
    if not stock_keys:
        res["needs_you"] = ("add your free Pexels and Pixabay keys (Secure Vault: custom.pexels, custom.pixabay): "
                            "without them videos use photos only")
    return res


if __name__ == "__main__":
    main_wrap(main)

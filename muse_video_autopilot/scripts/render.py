"""Render the video (v2): shots with motion + grade + transitions, animated text, captions,
light leaks, intro / chapter cards, music + sound effects. Checked at the end.

  python3 render.py --job <dir> --style <style>
        [--music none|music.mp3] [--sfx on|off] [--sfx-source builtin|ai33]
        [--captions none|keywords|kinetic|full|style] [--title "Video title"] [--intro on|off]
        [--chapters on|off] [--no-qc]

Inputs in <job>: timeline.json, media.json + media/, voice.mp3, optional transcript.srt, music file.
Output: <job>/out/video.mp4 (1920x1080, 30 fps, H.264 + AAC, -14 LUFS).

Every shot is its own short ffmpeg run (render/seg_NNNNN.mp4). A segment's .ok marker holds a
hash of exactly how it was made, so a stopped run resumes and a changed shot re-renders alone.
"""
import argparse
import hashlib
import json
import math
import random
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fx  # noqa: E402
import motion  # noqa: E402
import gfx  # noqa: E402
import frames  # noqa: E402
from common import ASSETS_DIR, StepError, load_style, log, main_wrap, need_tool, probe, read_json, run, write_json  # noqa: E402

FPS = 30
W, H = 1920, 1080
# crf 18: at 21, quality visibly "breathed" frame to frame on slow photo moves (measured: motion
# unevenness 0.13 at crf 21 against 0.09 at 18 for the same perfectly smooth move); ~1.6x the file size
ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS), "-g", "60",
       "-maxrate", "16M", "-bufsize", "32M"]
STRONG = {"whip", "zoom_punch", "flash", "glitch", "film_burn", "iris", "wipe_diag", "bars", "brush"}
GRAPHIC_LAYOUTS = ("map", "chart", "timeline", "kinetic")   # full-frame graphics, no footage


# ---------- look ----------

def sepia_mixer(s):
    sep = [[.393, .769, .189], [.349, .686, .168], [.272, .534, .131]]
    m = [[(1 - s) * (1 if i == j else 0) + s * sep[i][j] for j in range(3)] for i in range(3)]
    return "colorchannelmixer=" + ":".join(f"{c}{d}={m[i][j]:.3f}" for i, c in enumerate("rgb") for j, d in enumerate("rgb"))


def look_filters(style):
    g = style["grade"]
    f = [f"eq=contrast={g.get('contrast', 1)}:brightness={g.get('brightness', 0)}:"
         f"saturation={g.get('saturation', 1)}:gamma={g.get('gamma', 1)}"]
    if g.get("sepia"):
        f.append(sepia_mixer(g["sepia"]))
    if g.get("extra"):
        f.append(g["extra"])
    if g.get("vignette"):
        f.append(f"vignette=angle={g['vignette']}")
    if g.get("grain"):
        f.append(f"noise=alls={int(g['grain'])}:allf=t")
    lb = style.get("letterbox", 0)
    if lb:
        f.append(f"drawbox=x=0:y=0:w=iw:h={lb}:color=black:t=fill,drawbox=x=0:y=ih-{lb}:w=iw:h={lb}:color=black:t=fill")
    return f


# ---------- media prep ----------

def prep_image(src, out):
    """Any still -> 2880x1620 (16:9, 1.5x for smooth motion). Portrait / odd shapes get a blurred fill."""
    if out.exists():
        return out
    info = probe(src)
    ar = info["width"] / max(1, info["height"])
    if 1.55 <= ar <= 2.0:
        vf = "scale=2880:1620:force_original_aspect_ratio=increase,crop=2880:1620,setsar=1"
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vf", vf, "-frames:v", "1", "-q:v", "2", str(out)]
    else:
        fc = ("[0:v]split=2[a][b];[a]scale=2880:1620:force_original_aspect_ratio=increase,crop=2880:1620,"
              "gblur=sigma=40,eq=brightness=-0.12:saturation=0.8[bg];"
              "[b]scale=2880:1620:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1")
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-filter_complex", fc, "-frames:v", "1", "-q:v", "2", str(out)]
    run(cmd, "render_prep", timeout=300)
    return out


# ---------- transitions ----------

def pick_transitions(shots, style, seed=0):
    tr = style["transitions"]
    out = []
    prev = None
    for i in range(len(shots) - 1):
        pool = tr["scene"] if shots[i + 1]["scene_start"] else tr["shot"]
        rnd = random.Random(seed * 7919 + 1000 + i)
        names = [n for n, w in pool for _ in range(int(w))]
        t = rnd.choice(names) if names else "cut"
        if t == prev and t in STRONG and len(set(names)) > 1:
            t = rnd.choice([n for n in names if n != t])
        out.append(t)
        prev = t
    return out   # out[i] = transition between shot i and i+1


def _dark(style):
    return style["gfx"].get("stamp_box", {}).get("color", "#0A0A0A").lstrip("#")


def fx_in(t, style):
    d = style["transitions"].get("dur", 0.4)
    return {"fade": [f"fade=t=in:st=0:d={d}"],
            "dip": [f"fade=t=in:st=0:d=0.32:color=0x{_dark(style)}"],
            "blur": ["gblur=sigma=26:enable='lt(t,0.07)'", "gblur=sigma=10:enable='between(t,0.07,0.17)'"],
            "flash": ["fade=t=in:st=0:d=0.3:color=white"],
            "whip": ["gblur=sigma=50:sigmaV=0:enable='lt(t,0.13)'"],
            "glitch": ["rgbashift=rh=-16:bh=16:gv=6:enable='lt(t,0.2)'", "noise=alls=45:allf=t:enable='lt(t,0.12)'"]}.get(t, [])


def fx_out(t, D, style):
    d = style["transitions"].get("dur", 0.4)
    return {"fade": [f"fade=t=out:st={max(0, D - d):.3f}:d={d}"],
            "dip": [f"fade=t=out:st={max(0, D - 0.32):.3f}:d=0.32:color=0x{_dark(style)}"],
            "blur": [f"gblur=sigma=10:enable='between(t,{D - 0.17:.3f},{D - 0.07:.3f})'",
                     f"gblur=sigma=26:enable='gte(t,{D - 0.07:.3f})'"],
            "flash": [f"fade=t=out:st={max(0, D - 0.07):.3f}:d=0.07:color=white"],
            "whip": [f"gblur=sigma=50:sigmaV=0:enable='gte(t,{D - 0.13:.3f})'"],
            "glitch": [f"rgbashift=rh=14:bh=-14:enable='gte(t,{D - 0.1:.3f})'"]}.get(t, [])


# ---------- text items ----------

class EffectRotation:
    """the video's text effects in turn, shuffled, never the same one twice in a row (v5)"""

    def __init__(self, effects, seed):
        self.fx = [e for e in (effects or []) if e in gfx.KINDS] or ["slide_up"]
        self.rnd = random.Random(seed)
        self.last = []

    def next(self):
        pool = [e for e in self.fx if e not in self.last[-2:]] or self.fx
        low = min(self.last.count(e) for e in pool)
        e = self.rnd.choice([e for e in pool if self.last.count(e) == low])   # the least used of the set first
        self.last.append(e)
        return e


def keyword_items(tl, style, captions_on, seed=0):
    items = []
    kmap = style.get("kind_map", {})
    pos_shift = captions_on
    rot = EffectRotation(style.get("text_set"), seed)

    def kind_for(tt):
        k = kmap.get(tt or "keyword", kmap.get("keyword", "pop"))
        return rot.next() if k == "auto" else k
    for sc in tl["scenes"]:
        texts = []
        if sc.get("pop_text") and sc.get("layout") not in ("quote", "stat", "list", *GRAPHIC_LAYOUTS):
            # (a quote, stat or list card already says the scene's point: no second text)
            texts.append((sc.get("pop_t", sc["start"] + 0.25), sc["pop_text"], sc.get("text_type"), sc.get("emph", ""),
                          sc.get("pop_sub", "")))
        for x in sc.get("texts") or []:   # v5: up to 3 more key phrases per scene, each when it is said
            texts.append((x["t"], x["text"], "keyword", x.get("emph", ""), ""))
        texts.sort(key=lambda x: x[0])
        lay_end = sc["shots"][0]["end"] if sc.get("layout", "full") != "full" else sc["start"]
        prev_end = -1.0
        for t, text, tt, emph, sub in texts:
            start = max(t, lay_end + 0.15, prev_end + 0.25)
            if start > sc["end"] - 1.2:
                continue   # the layout card already says it, or no room left in the scene
            kind = kind_for(tt)
            dur = min(style["gfx"].get("show_s", 2.8) + (1.2 if kind == "quote" else 0), max(1.2, sc["end"] - start - 0.1))
            it = {"kind": kind, "text": text, "sub": sub, "start": start, "dur": dur, "emph": emph, "scene": sc["id"],
                  "scene_end": sc["end"],
                  "smart": kind in gfx.typefx.KINDS or kind in ("pop", "slide_up", "highlight")}
            eff = (style["gfx"].get("positions", {}).get(kind) or gfx.DEFAULT_POS.get(kind)
                   or style["gfx"].get("position", "lower_left"))          # same rule gfx.render_item uses
            if pos_shift and eff in ("lower_left", "lower_center", "bottom"):
                it["position"] = "mid_left" if kind in ("lower_third", "typewriter", "date_stamp") else "upper_center"
            items.append(it)
            prev_end = start + dur
    return items


# ---------- where text goes: the quieter part of the picture (v5) ----------
# Found in V0006: almost every text sat lower-left, over faces and busy detail alike. Each key-word text
# now looks at its shot's frame and takes the calmest of the allowed spots, avoiding the spot just used.
SPOTS = {"lower_left": (0.05, 0.60, 0.52, 0.88), "lower_right": (0.48, 0.60, 0.95, 0.88),
         "mid_left": (0.05, 0.42, 0.52, 0.72), "mid_right": (0.48, 0.42, 0.95, 0.72),
         "upper_left": (0.05, 0.10, 0.52, 0.38), "upper_right": (0.48, 0.10, 0.95, 0.38),
         "lower_center": (0.25, 0.62, 0.75, 0.88)}


def _frame_gray(path, t, is_img):
    """a 192x108 grey frame (PIL "L") of the media at t seconds (None if it can't be read). Pillow only:
    numpy is not installed on every Muse computer."""
    try:
        from PIL import Image
        if is_img:
            return Image.open(path).convert("L").resize((192, 108))
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.2f}", "-i", str(path), "-frames:v", "1",
                              "-vf", "scale=192:108:force_original_aspect_ratio=increase,crop=192:108,format=gray",
                              "-f", "rawvideo", "-"], capture_output=True, timeout=60).stdout
        if len(raw) < 192 * 108:
            return None
        return Image.frombytes("L", (192, 108), raw[:192 * 108])
    except Exception:
        return None


BRIGHT_BG = 135   # mean grey (0-255) of a text spot above which the words get a dark backing


def place_text(items, shots, media, job, style, captions_on, cache):
    from PIL import ImageFilter, ImageStat
    default = style["gfx"].get("positions", {}).get("slide_up") or style["gfx"].get("position", "lower_left")
    allowed = [k for k in SPOTS if not (captions_on and k.startswith("lower"))]
    prev, recent = None, []
    for it in items:
        if not it.get("smart"):
            continue
        key = f"{it['scene']}:{it['start']:.2f}:{it['text']}"
        if key in cache:
            it["position"] = prev = cache[key]
            it["bright_bg"] = cache.get(key + ":bright", False)
            continue
        mid = it["start"] + min(1.0, it["dur"] / 2)
        sh = next((x for x in shots if x["t0"] <= mid < x["t1"]), None)
        g = None
        if sh and sh["sid"] in media and sh["layout"] == "full":
            f = job / "media" / media[sh["sid"]]["file"]
            is_img = f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
            g = _frame_gray(f, mid - sh["t0"] + 0.5, is_img)
        if g is None:
            continue
        busy = g.filter(ImageFilter.FIND_EDGES)
        best, best_s, best_l = None, None, 0.0
        for name in allowed:
            x0, y0, x1, y1 = SPOTS[name]
            box = (int(x0 * 192), int(y0 * 108), int(x1 * 192), int(y1 * 108))
            st_ = ImageStat.Stat(g.crop(box))
            score = ImageStat.Stat(busy.crop(box)).mean[0] + 0.15 * st_.stddev[0] + 0.35 * max(0.0, st_.mean[0] - 150)
            score *= (1.18 if name == prev else 1.0) * (1 + 0.1 * recent[-4:].count(name)) * (0.95 if name == default else 1.0)
            if best_s is None or score < best_s:
                best, best_s, best_l = name, score, st_.mean[0]
        it["position"] = cache[key] = prev = best
        # v6.0.1: a bright spot (V0010: orange words on pink walls and pages) gets a soft dark backing behind the words,
        # also when the text runs on over a cut into a brighter shot
        x0, y0, x1, y1 = SPOTS[best]
        box = (int(x0 * 192), int(y0 * 108), int(x1 * 192), int(y1 * 108))
        for sh2 in shots:
            if sh2 is sh or sh2["layout"] != "full" or sh2["sid"] not in media or best_l > BRIGHT_BG:
                continue
            if sh2["t0"] < it["start"] + it["dur"] and sh2["t1"] > it["start"]:
                f2 = job / "media" / media[sh2["sid"]]["file"]
                t2 = max(sh2["t0"], it["start"]) + 0.3 - sh2["t0"]
                g2 = _frame_gray(f2, t2 + 0.5, f2.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))
                if g2 is not None:
                    best_l = max(best_l, ImageStat.Stat(g2.crop(box)).mean[0])
        it["bright_bg"] = cache[key + ":bright"] = best_l > BRIGHT_BG
        recent.append(best)
    return items


def frame_background(style, side):
    seed = int(style.get("recipe", {}).get("seed", 1))
    return frames.BACKGROUNDS[(side + seed) % len(frames.BACKGROUNDS)]


def layout_items(tl):
    """the card each layout scene opens with (v3 story engine)"""
    items, side = [], 0
    for sc in tl["scenes"]:
        lay = sc.get("layout", "full")
        if lay == "full":
            continue
        sh = sc["shots"][0]
        c = sc.get("card") or {}
        start = sh["start"] + 0.15
        # a card reads once and leaves (found live: list cards held 7-9 s); panels belong to their picture
        cap = {"stat": 4.5, "list": 4.5}.get(lay, 99)
        dur = max(1.0, min(sh["end"] - start - 0.1, cap))
        base = {"start": start, "dur": dur, "scene": sc["id"]}
        if lay == "stat":
            items.append({**base, "kind": "stat", "text": str(c["value"]), "sub": c.get("label", "")})
        elif lay == "list":
            items.append({**base, "kind": "list_item", "text": c["title"], "number": c.get("n", 1), "sub": c.get("sub", "")})
        elif lay == "bullets":
            times = [max(0.4, t - start) for t in c.get("times", [])] or None
            items.append({**base, "kind": "bullets", "text": c.get("title", ""), "points": c["points"], "times": times})
        elif lay == "quote":
            items.append({**base, "kind": "quote", "text": c["text"], "sub": c.get("who", ""), "position": "center", "scale": 1.55})
        elif lay == "frame" and (c.get("title") or c.get("kicker")):
            items.append({**base, "kind": "panel", "text": c.get("title", ""), "kicker": c.get("kicker", ""),
                          "sub": c.get("sub", ""), "side": "right" if side % 2 == 0 else "left"})
        elif lay == "split" and (c.get("left") or c.get("right")):
            items.append({**base, "kind": "split_labels", "left": c.get("left", ""), "right": c.get("right", "")})
        elif lay == "kinetic":   # v6: the key sentence set as type on its own background
            items.append({"kind": "kinetic", "text": c["text"], "emph": c.get("emph", ""), "start": sh["start"] + 0.1,
                          "dur": sh["end"] - sh["start"] - 0.1, "scene": sc["id"], "position": "center"})
        elif lay in GRAPHIC_LAYOUTS:   # owns the whole shot, from its first frame
            card = {k: v for k, v in c.items() if k not in ("at", "times")}
            if lay == "timeline" and c.get("times"):
                card["times"] = [round(max(0.3, t - sh["start"]), 3) for t in c["times"]]
            items.append({"kind": "motion", "template": lay, "card": card, "start": sh["start"],
                          "dur": sh["end"] - sh["start"], "scene": sc["id"]})
        if lay == "frame":
            side += 1
    return items


MOTION_FALLBACKS = []


def motion_item(it, g, rdir, work):
    """a map / chart / timeline drawn in the browser; if that can't run here, the same facts as a plain card"""
    theme = {"accent": g.get("accent", "#4CC9F0"), "dark": g.get("stamp_box", {}).get("color", "#0A1A2F"),
             "soft": g.get("lower_third", {}).get("sub_color", "#9BE3FF"), "display": gfx.localize(g.get("font", "Oswald.ttf"))[0],
             "body": gfx.localize("Inter.ttf")[0], "uppercase": g.get("uppercase", True)}
    key = hashlib.md5(json.dumps([it, theme], sort_keys=True, default=str).encode()).hexdigest()[:10]
    d = rdir / "motion" / f"{it['template']}_{key}"
    try:
        lst = motion.render(it["template"], it["card"], theme, it["dur"], d, work)
        return {"list": str(lst), "x": 0, "y": 0, "start": it["start"], "dur": it["dur"]}
    except StepError as e:
        log(f"motion graphic unavailable ({e.msg}) - using a plain card for scene {it['scene']}")
        MOTION_FALLBACKS.append(it["scene"])
        c = it["card"]
        if it["template"] == "map":
            pts = [p["name"] for p in c.get("places", [])] or [c.get("country", "")]
        elif it["template"] == "chart":
            pts = [f"{x['label']}: {x['value']:,}" for x in c.get("items", [])]
        else:
            pts = [f"{x['year']}  {x.get('label', '')}" for x in c.get("events", [])]
        fb = {"kind": "bullets", "text": c.get("title") or c.get("country", ""), "points": [p for p in pts if p][:4],
              "start": it["start"] + 0.15, "dur": max(1.0, it["dur"] - 0.25)}
        return gfx.render_item(fb, g, rdir / "gfx" / f"fallback_{key}")


def word_times(job, tl):
    """[(word, t0, t1)] for the whole voice-over: from transcript.srt cues, else scene timings."""
    cues = []
    srt = job / "transcript.srt"
    if srt.exists():
        for b in re.split(r"\n\s*\n", srt.read_text(encoding="utf-8", errors="replace").strip()):
            m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", b)
            if m:
                g = [int(x) for x in m.groups()]
                s = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
                e = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
                cues.append((s, e, " ".join(b[m.end():].split())))
    if not cues:
        cues = [(sc["start"], sc["end"], sc["text"]) for sc in tl["scenes"]]
    out = []
    for s, e, txt in cues:
        ws = txt.split()
        if not ws:
            continue
        L = sum(len(w) + 1 for w in ws)
        t = s
        for w in ws:
            d = (e - s) * (len(w) + 1) / L
            out.append((w, t, t + d))
            t += d
    return out


def caption_items(words, style, mode):
    cp = dict(style["gfx"].get("caption", {}))
    maxw = cp.get("max_words", 6)
    # sentences first (a page never runs from the end of one sentence into the next: found in V0009,
    # "problems. He would not discuss the"), then each sentence cut into even pages of <= maxw words,
    # breaking after a comma when one is near, and at pauses
    sents, cur = [], []
    for w, t0, t1 in words:
        if cur and t0 - cur[-1][2] > 0.6:
            sents.append(cur)
            cur = []
        cur.append((w, t0, t1))
        if re.search(r"[.!?।॥][\"'”’)]*$", w):
            sents.append(cur)
            cur = []
    if cur:
        sents.append(cur)
    pages = []
    for sn in sents:
        n = -(-len(sn) // maxw)
        size = -(-len(sn) // n)
        i = 0
        while i < len(sn):
            j = min(len(sn), i + size)
            if j < len(sn):   # prefer to end the page right after a comma within one word of the even split
                for k in (j, j - 1, j + 1):
                    if i < k < len(sn) and k - i <= maxw and re.search(r"[,;:][\"'”’)]*$", sn[k - 1][0]):
                        j = k
                        break
            pages.append(sn[i:j])
            i = j
    items = []
    for i, pg in enumerate(pages):
        start = max(0.0, pg[0][1] - 0.06)
        end = pg[-1][2] + 0.25
        if i + 1 < len(pages):
            end = min(end, pages[i + 1][0][1] - 0.06)
        if end - start < 0.4:
            end = start + 0.4
        items.append({"kind": "caption", "text": "", "start": start, "dur": end - start, "mode": mode,
                      "words": [(w, t0 - start, t1 - start) for w, t0, t1 in pg]})
    return items


def card_title(title):
    """the title card shows the video's own title, not the channel suffix or notes ("... | Neville Goddard (v6 test)")"""
    t = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]\s*$", "", str(title)).strip()   # a trailing (note) or [note]
    head = t.split("|")[0].strip()                                         # "... | Channel or series name"
    return head or t


def card_items(tl, style, title, intro, chapters):
    items = []
    title = card_title(title)
    if intro and title:
        items.append({"kind": "title", "text": title, "sub": style.get("intro", {}).get("sub", ""), "start": 0.0,
                      "dur": min(style.get("intro", {}).get("dur", 3.6), tl["duration"] * 0.3)})
    if chapters:
        n = 0
        for sc in tl["scenes"]:
            if sc.get("chapter") and sc["start"] > 2:
                n += 1
                items.append({"kind": "chapter", "text": sc["chapter"], "number": n + 1 if intro else n,
                              "start": sc["start"], "dur": min(style.get("chapter_dur", 2.8), sc["end"] - sc["start"])})
    return items


# ---------- sound effects ----------

TEXT_SFX = {"pop": "pop", "slide_up": "swipe", "highlight": "swipe", "typewriter": "type", "date_stamp": "type",
            "lower_third": "swipe", "counter": "tick", "quote": "paper", "title": "riser", "chapter": "hit_soft",
            "motion": "whoosh_soft"}
TRANS_SFX = {"whip": "whoosh", "zoom_punch": "hit", "flash": "flash", "glitch": "glitch",
             "light_leak": "whoosh_soft", "film_burn": "whoosh_soft", "fade": None, "cut": None,
             "iris": "whoosh_soft", "wipe_diag": "swipe", "bars": "swipe", "brush": "paper", "dip": None, "blur": "whoosh_soft"}


SFX_DENSITY = {   # found live (V0004): 31 sounds in 3:22 felt busy and cheap. Default "low".
    "low": {"gap": 6.0, "scene_only": True, "text": {"title", "chapter", "list_item", "stat", "motion"}},
    "medium": {"gap": 3.0, "scene_only": True, "text": {"title", "chapter", "list_item", "stat", "bullets", "quote",
                                                         "lower_third", "date_stamp", "counter", "panel", "split_labels", "motion"}},
    "high": {"gap": 0.2, "scene_only": False, "text": None},
}


def sfx_events(cuts, items, style, base_db, density="low"):
    """cuts: [(t, transition, starts_a_scene)]"""
    smap = style.get("sfx_map", {})
    dz = SFX_DENSITY.get(density, SFX_DENSITY["low"])
    ev = []
    for t, tr, scene_cut in cuts:
        if dz["scene_only"] and not scene_cut:
            continue
        name, gain = smap.get(tr) or [TRANS_SFX.get(tr), -10]
        if name:
            pre = {"whoosh": 0.25, "whoosh_soft": 0.4, "riser": 1.5}.get(name, 0.0)
            ev.append((max(0.0, t - pre), name, gain + base_db))
            if tr == "zoom_punch":
                ev.append((max(0.0, t - 0.25), "whoosh", gain - 4 + base_db))
    for it in items:
        if it["kind"] == "caption" or (dz["text"] is not None and it["kind"] not in dz["text"]):
            continue
        name, gain = smap.get("text_" + it["kind"]) or [TEXT_SFX.get(it["kind"]), -12]
        if name:
            if it["kind"] == "title":
                ev.append((it["start"], "riser", gain + base_db))
                ev.append((it["start"] + 1.0, "hit", gain - 2 + base_db))
            elif it["kind"] == "chapter":   # v6: a riser leads into every chapter card
                ev.append((max(0.0, it["start"] - 1.4), "riser", gain - 3 + base_db))
                ev.append((it["start"] + 0.05, name, gain + base_db))
            elif it["kind"] == "stat":
                ev.append((it["start"] + 0.05, "hit_soft", gain + base_db))
            else:
                ev.append((it["start"] + 0.05, name, gain + base_db))
    ev.sort()
    # v6: the same sound twice within 10 s reads as a loop: swap it for a related one, or drop it
    ALT = {"whoosh": "whoosh_soft", "whoosh_soft": "swipe", "swipe": "whoosh_soft", "hit": "hit_soft",
           "hit_soft": "hit", "paper": "swipe", "pop": "tick", "type": "paper", "tick": "pop"}
    varied = []
    for e in ev:
        recent = {x[1] for x in varied if e[0] - x[0] < 10.0}
        if e[1] in recent and e[1] not in ("riser", "hit"):
            alt = ALT.get(e[1])
            if not alt or alt in recent:
                continue
            e = (e[0], alt, e[2])
        varied.append(e)
    ev = varied
    out = []
    for e in ev:   # no pile-ups: keep sounds at least `gap` apart (the louder wins); the title's riser+hit stay a pair
        if out and e[0] - out[-1][0] < dz["gap"] and not (out[-1][1] == "riser" and e[1] == "hit"):
            if e[2] > out[-1][2] and e[0] - out[-1][0] < 0.2:
                out[-1] = e
            continue
        out.append(e)
    return out


# ---------- audio mix ----------

def loudness(path, seconds=120):
    """integrated loudness (LUFS) of the first `seconds` of a file, or None"""
    import subprocess
    try:
        err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-t", str(seconds), "-i", str(path), "-map", "0:a:0",
                              "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True, timeout=600).stderr
        m = re.findall(r"I:\s+(-?[\d.]+) LUFS", err or "")
        v = float(m[-1]) if m else None
        return v if v is not None and v > -70 else None
    except Exception:
        return None


MUSIC_GAP_DB = 20.0   # the music bed sits this far under the voice (measured, not guessed: a track's own level varies)
MUSIC_LEVELS = {}


def music_plan(tracks, tl, dur):
    """where each track plays: track 1 from the start, the next ones from the chapter starts nearest to an even split"""
    if len(tracks) == 1:
        return [(tracks[0], 0.0, dur)]
    chapters = [sc["start"] for sc in tl["scenes"] if sc.get("chapter") and sc["start"] > 20]
    starts = [0.0]
    for k in range(1, len(tracks)):
        want = dur * k / len(tracks)
        near = min(chapters, key=lambda c: abs(c - want)) if chapters else want
        starts.append(near if near > starts[-1] + 30 else want)
    ends = starts[1:] + [dur]
    return [(t, a, b) for t, a, b in zip(tracks, starts, ends)]


def mix_audio(job, style, music, sfx_wav, music_db=None, tl=None):
    out = job / "render" / "audio.m4a"
    dur = probe(job / "voice.mp3")["duration"]
    inputs = ["-i", str(job / "voice.mp3")]
    fc = ["[0:a]aresample=48000,aformat=channel_layouts=stereo,asplit=3[v1][v2][v3]"]
    mix = ["[v2]"]
    n = 1
    if music:
        tracks = music if isinstance(music, list) else [music]
        v_lufs = loudness(job / "voice.mp3")
        parts = []
        for k, (trk, a0, a1) in enumerate(music_plan(tracks, tl or {"scenes": []}, dur)):
            if music_db is not None:
                vol = music_db
            else:   # v6: level each track against the voice (was a fixed -20 dB whatever the track's own loudness)
                m_lufs = loudness(trk)
                vol = (v_lufs - MUSIC_GAP_DB - m_lufs) if (v_lufs is not None and m_lufs is not None) \
                    else style["music"].get("volume_db", -20)
                vol = max(-40.0, min(0.0, vol))
                MUSIC_LEVELS[Path(trk).name] = round(vol, 1)
            xf = 2.5 if len(tracks) > 1 else 0
            L = (a1 - a0) + xf
            inputs += ["-stream_loop", "-1", "-i", str(trk)]
            fc.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo,volume={vol:.2f}dB,atrim=0:{L:.3f},"
                      f"afade=t=in:d={2 if k == 0 else xf}"
                      + (f",afade=t=out:st={max(0, L - xf):.3f}:d={xf}" if k < len(tracks) - 1 else "")
                      + f",adelay={int(a0 * 1000)}|{int(a0 * 1000)}[mt{k}]")
            parts.append(f"[mt{k}]")
            n += 1
        if len(parts) > 1:
            fc.append("".join(parts) + f"amix=inputs={len(parts)}:duration=longest:dropout_transition=0:normalize=0[m]")
        else:
            fc.append(f"{parts[0]}anull[m]")
        fc.append("[m][v1]sidechaincompress=threshold=0.04:ratio=5:attack=25:release=500[md]")
        mix.append("[md]")
    else:
        fc.append("[v1]anullsink")
    if sfx_wav:
        inputs += ["-i", str(sfx_wav)]
        # softened (no harsh top end) and pushed under the voice while someone is speaking
        fc.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo,highpass=f=70,lowpass=f=9500[s0]")
        fc.append("[s0][v3]sidechaincompress=threshold=0.05:ratio=3:attack=15:release=350[s]")
        mix.append("[s]")
        n += 1
    else:
        fc.append("[v3]anullsink")
    fc.append("".join(mix) + f"amix=inputs={len(mix)}:duration=first:dropout_transition=0:normalize=0,"
                             f"afade=t=out:st={max(0, dur - 3):.2f}:d=3,loudnorm=I=-14:TP=-1.5:LRA=11[a]")
    run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(fc), "-map", "[a]", "-t", f"{dur:.3f}",
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000", str(out)], "render_audio", timeout=3600)
    return out


# ---------- one shot ----------

def video_input(src, info, D):
    """input args + the clip's timing filters, ending at {FPS} fps.
    A clip shorter than the shot is slowed (up to 2x) and then held, never looped (found live: loops read
    as the same footage twice). Frame rate: a 25 / 24 / 50 fps clip (most stock) or a slowed one, made 30
    with `fps`, repeats a frame every few frames: a visible stutter (measured on V0006: every 6th frame
    identical on 25 fps clips). `framerate` blends neighbouring frames instead, so motion stays even."""
    start = 0.5 if info["duration"] > D + 1.5 else 0
    avail = max(0.1, info["duration"] - start)
    f = min(D / avail, 2.0) if avail < D else 1.0
    src_fps = info.get("fps") or FPS
    eff = src_fps / f
    clean = any(abs(eff - FPS * m) < 0.05 * FPS for m in (1, 2))   # 30 or 60: whole frames line up
    chain = f"setpts={f:.4f}*PTS," if f > 1 else ""
    chain += f"fps={FPS}" if clean else f"framerate=fps={FPS}"
    if f > 1:
        chain += f",tpad=stop_mode=clone:stop_duration={D:.3f}"
    return ["-ss", str(start), "-i", str(src)], chain


KB_W, KB_H = W, H   # photo moves run at the final size: Muse has ~1.5 CPUs, where cubic at 2112 px cost 6x
                    # zoompan per shot; linear at 1080p costs ~2x and is just as smooth (measured 0.03)


def still_frames(N):
    """a single decoded image repeated N frames in memory (an input '-loop 1' decodes the JPEG again for
    every frame: found to triple the time of a photo shot)"""
    return f"loop=loop={N + 4}:size=1:start=0,setpts=N/{FPS}/TB,"


def kenburns(z, cx="0.5", cy="0.5"):
    """a camera move on a still, as filters: z = zoom (>= 1), cx / cy = the window centre (0-1), all
    expressions of `on` (the frame number). Built on `perspective`, which samples at fractional pixel
    positions every frame. (zoompan moves in whole pixels: measured on a slow 7% push-in, frame-to-frame
    motion was 0.45 uneven at our old 1.5x canvas and still 0.22 at 4x; perspective gives 0.03, the same
    as exact sub-pixel resampling, for about twice zoompan's time on one CPU.)"""
    hx, hy = f"0.5/({z})", f"0.5/({z})"
    X0, X1 = f"W*(({cx})-{hx})", f"W*(({cx})+{hx})"
    Y0, Y1 = f"H*(({cy})-{hy})", f"H*(({cy})+{hy})"
    return (f"scale={KB_W}:{KB_H}:force_original_aspect_ratio=increase,crop={KB_W}:{KB_H},setsar=1,"
            f"perspective=x0='{X0}':y0='{Y0}':x1='{X1}':y1='{Y0}':x2='{X0}':y2='{Y1}':x3='{X1}':y3='{Y1}'"
            f":interpolation=linear:eval=frame,setsar=1")


def layout_graph(s, layout, srcs, style, tin, tout):
    """picture treatment for a layout shot -> (inputs, filter chain ending in [b0])"""
    N = s["frames"]
    D = N / FPS
    inputs, labels = [], []
    for idx, (src, info) in enumerate(srcs):
        if info["is_image"]:
            inputs += ["-i", str(src)]
            ch = f"[{idx}:v]" + still_frames(N) + kenburns(f"(1+0.05*on/{N})")
        else:
            inp, slow = video_input(src, info, D)
            inputs += inp
            ch = f"[{idx}:v]{slow},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1"
        labels.append(ch)
    look = ",".join(look_filters(style))
    acc = style["gfx"].get("accent", "#FFFFFF").lstrip("#")
    if layout == "split":   # v6: vertical, diagonal, a wipe that pushes the second picture in, picture-in-picture
        kind = s.get("split_kind") or "vertical"
        two = len(labels) > 1
        if kind == "vertical" or not two:
            a = labels[0] + f",{look},crop={W // 2 - 6}:{H}:{W // 4 + 3}:0[l]"
            b = (labels[1] if two else labels[0]) + (",hflip" if not two else "") + f",{look},crop={W // 2 - 6}:{H}:{W // 4 + 3}:0[r]"
            if not two:   # one picture only: mirror it (better than a black half)
                fc = [labels[0] + f",{look},split=2[x1][x2]", f"[x1]crop={W // 2 - 6}:{H}:{W // 4 + 3}:0[l]",
                      f"[x2]hflip,crop={W // 2 - 6}:{H}:{W // 4 + 3}:0[r]"]
            else:
                fc = [a, b]
            fc.append(f"[l]pad={W // 2 + 6}:{H}:0:0:color=0x{acc}[lp];[lp][r]hstack=inputs=2" + ",".join([""] + fx_in(tin, style) + fx_out(tout, D, style)) + "[b0]")
            return inputs, fc
        fc = [labels[0] + f",{look}[l]", labels[1] + f",{look}[r]"]
        n = len(srcs)
        tail = ",".join([""] + fx_in(tin, style) + fx_out(tout, D, style)) + "[b0]"
        if kind == "diagonal":
            mk, ln = frames.split_assets(style["gfx"], s["fxdir"])
            inputs += ["-i", mk, "-i", ln]
            fc += [f"[{n}:v]{still_frames(N)}format=gray[mk]", f"[{n + 1}:v]{still_frames(N)}format=rgba[ln]",
                   "[r]format=rgba[ra];[ra][mk]alphamerge[rm]", "[l][rm]overlay=0:0:format=auto[d1]",
                   "[d1][ln]overlay=0:0:format=auto" + tail]
        elif kind == "wipe":   # the second picture pushes in from the right and stops at the middle
            e = "pow(1-min(t/0.9,1),3)"
            fc += [f"[r]crop={W // 2}:{H}:{W // 2}:0[rh]",
                   f"[l][rh]overlay=x='{W // 2}+{W // 2}*{e}':y=0:eval=frame[d1]",
                   f"[d1]drawbox=x='{W // 2 - 4}+{W // 2}*{e}':y=0:w=8:h=ih:color=0x{acc}:t=fill" + tail]
        else:   # pip: the second picture in a white-bordered inset, bottom right, sliding in
            iw, ih = 640, 360
            x0, y0 = W - iw - 16 - 90, H - ih - 16 - 170
            e = "pow(1-min(t/0.6,1),3)"
            fc += [f"[r]scale={iw}:{ih},pad={iw + 16}:{ih + 16}:8:8:color=white[ri]",
                   f"[l][ri]overlay=x='{x0}+{W - x0}*{e}':y={y0}:eval=frame" + tail]
        return inputs, fc
    if layout == "collage":   # v6: up to 3 pictures as prints dropping onto paper or the video's dark colour
        seed = int(style.get("recipe", {}).get("seed", 1)) + s.get("side", 0)
        bgk = ("paper", "dark", "gradient")[seed % 3]
        bgp = frames.background(bgk, style["gfx"], s["fxdir"], seed)
        n = len(srcs)
        inputs += ["-i", bgp]
        fc = [f"[{n}:v]{still_frames(N)}scale={W}:{H},setsar=1,format=yuv420p[bg]"]
        n += 1
        slots = [(-3.2, 110, 120), (2.6, 1010, 90), (-1.4, 560, 500)]
        pw, ph = 760, 428
        kit = frames.frame_kit("clean", pw, ph, style["gfx"], seed, s["fxdir"])
        cur = "bg"
        for k_, (ang, x, y) in enumerate(slots[:max(1, len(labels))]):
            lab = labels[k_] if k_ < len(labels) else labels[0]
            inputs += ["-i", kit["back"]]
            fc += [lab + f",{look},scale={pw}:{ph},setsar=1,format=rgba[p{k_}]",
                   f"[{n}:v]{still_frames(N)}format=rgba[bk{k_}]",
                   f"[bk{k_}][p{k_}]overlay={kit['px']}:{kit['py']}:format=auto,"
                   f"rotate={ang * math.pi / 180:.4f}:c=none:ow=iw:oh=ih[cd{k_}]"]
            n += 1
            t0 = 0.02 + 0.4 * k_   # the first print lands at once (V0010: an empty background for a moment)
            e = f"pow(1-min(max(t-{t0},0)/0.55,1),3)"
            fc.append(f"[{cur}][cd{k_}]overlay=x='{x - frames.M}':y='{y - frames.M}-{H}*{e}':eval=frame:format=auto"
                      f":enable='gte(t,{t0})'[cl{k_}]")
            cur = f"cl{k_}"
        fc.append(f"[{cur}]null" + ",".join([""] + fx_in(tin, style) + fx_out(tout, D, style)) + "[b0]")
        return inputs, fc
    if layout == "frame":   # v6: the video's frame styles in turn, each with its own background and entrance
        side = s.get("side", 0)
        fset = style.get("frame_set") or ["clean"]
        fst = s.get("frame_style") or fset[side % len(fset)]
        seed = int(style.get("recipe", {}).get("seed", 1))
        fw, fh = (1100, 620) if fst in ("polaroid", "film", "stack", "taped", "torn") else (1180, 664)
        kit = frames.frame_kit(fst, fw, fh, style["gfx"], seed + side, s["fxdir"], s.get("caption", ""))
        bgk = frame_background(style, side)
        bgp = frames.background(bgk, style["gfx"], s["fxdir"], seed + side)
        entry = frames.ENTRIES[(side * 3 + seed) % len(frames.ENTRIES)]
        left = side % 2 == 0
        x0 = 90 - kit["px"] if left else W - 90 - fw - kit["px"]
        y0 = (H - (kit["ch"] - 2 * frames.M)) // 2 - frames.M - 6
        if s.get("captions_on"):   # the print (and a polaroid's caption) stays above the caption line (V0010)
            y0 = max(24 - frames.M, min(y0, H - 215 - kit["ch"] + frames.M))
        n = len(srcs)
        fc = [labels[0] + f",{look}" + (",split=2[p1][p2]" if not bgp else "[p2]")]
        if bgp:
            inputs += ["-i", bgp]
            fc.append(f"[{n}:v]{still_frames(N)}scale={W}:{H},setsar=1,format=yuv420p[bg]")
            n += 1
        else:
            fc.append("[p1]gblur=sigma=34,eq=brightness=-0.22:saturation=0.75[bg]")
        fc.append(f"[p2]scale={fw}:{fh},setsar=1,format=rgba[pic0]")
        pic = "pic0"
        if kit["mask"]:
            inputs += ["-i", kit["mask"]]
            fc += [f"[{n}:v]{still_frames(N)}format=gray,scale={fw}:{fh}[mk]", "[pic0][mk]alphamerge[pic]"]
            pic, n = "pic", n + 1
        inputs += ["-i", kit["back"]]
        fc += [f"[{n}:v]{still_frames(N)}format=rgba[bk]", f"[bk][{pic}]overlay={kit['px']}:{kit['py']}:format=auto[cd0]"]
        n += 1
        card = "cd0"
        if kit["front"]:
            inputs += ["-i", kit["front"]]
            fc += [f"[{n}:v]{still_frames(N)}format=rgba[fr]", "[cd0][fr]overlay=0:0:format=auto[cd1]"]
            card, n = "cd1", n + 1
        if kit["angle"]:
            a_ = kit["angle"] * math.pi / 180
            fc.append(f"[{card}]rotate={a_:.4f}:c=none:ow=iw:oh=ih[cdr]")
            card = "cdr"
        if entry == "fade":
            fc.append(f"[{card}]fade=t=in:st=0:d=0.5:alpha=1[cdf]")
            card = "cdf"
        xe, ye = frames.entry_xy(entry, x0, y0, 1 if left else -1)
        fc.append(f"[bg][{card}]overlay=x='{xe}':y='{ye}':eval=frame:format=auto"
                  + ",".join([""] + fx_in(tin, style) + fx_out(tout, D, style)) + "[b0]")
        return inputs, fc
    # stat / list / bullets / quote: the picture stays, pushed back so the card reads
    treat = {"stat": "gblur=sigma=16,eq=brightness=-0.20:saturation=0.6",
             "quote": "gblur=sigma=20,eq=brightness=-0.22:saturation=0.5",
             "list": "eq=brightness=-0.06",
             "bullets": "eq=brightness=-0.05"}.get(layout, "null")
    return inputs, [labels[0] + f",{look},{treat}" + ",".join([""] + fx_in(tin, style) + fx_out(tout, D, style)) + "[b0]"]


TREATMENTS = {"still": ("kenburns", "lighttable", "archive_print"), "video": ("plain", "drift", "tilt_shift", "newsreel")}
AERIAL = re.compile(r"\b(aerial|drone|skyline|from above|bird'?s[- ]eye|overhead|cityscape|panorama)\b", re.I)


def pick_treatment(sc, sh, entry, is_image, style, seed, prev):
    """the look of one full-frame shot: Muse's choice (scene.treatment) when it fits the media, else a seeded pick
    from the recipe's pools by what the shot is (a still, an aerial, an archive film, a normal clip)"""
    want = (sc.get("treatment") or "").strip()
    # the same intent on the other kind of media (found live: archive_print asked for shots that became video)
    want = ({"archive_print": "kenburns", "newsreel": "archive_print", "tilt_shift": "kenburns", "drift": "kenburns",
             "plain": "kenburns"} if is_image else
            {"archive_print": "newsreel", "lighttable": "plain", "kenburns": "drift"}).get(want, want)
    if want and want in TREATMENTS["still" if is_image else "video"]:
        return want
    pools = style.get("variety", {}).get("treatments", {})
    if is_image:
        pool = pools.get("still") or [["kenburns", 1]]
    elif entry.get("source") == "archive":
        pool = pools.get("archive_film") or [["newsreel", 1]]
    elif AERIAL.search(" ".join(sh.get("queries") or sc.get("queries") or [])):
        pool = pools.get("aerial_video") or [["tilt_shift", 1], ["plain", 1]]
    else:
        pool = pools.get("video") or [["plain", 1]]
    names = [n for n, w in pool for _ in range(int(w))]
    t = random.Random(seed).choice(names)
    base = "kenburns" if is_image else "plain"
    return base if t == prev and t not in ("kenburns", "plain", "newsreel") else t


def bake_still(src, out, t, k):
    """light table / archive print drawn once onto a 2880x1620 still (a per-frame build cost 3x a Ken Burns shot)"""
    if out.exists():
        return out
    if t == "lighttable":   # a print on a dark desk: white border, slight tilt, soft shadow
        ang = (-0.035, 0.028, -0.02, 0.04)[k % 4]
        fc = (f"color=c=0x17130f:s=2880x1620:d=1,noise=alls=10:allf=u,vignette=PI/3.2[desk];"
              f"[0:v]scale=2070:1230:force_original_aspect_ratio=decrease,format=rgba,pad=iw+48:ih+48:24:24:color=0xF2EEE6,"
              f"rotate=a={ang}:c=none:ow=rotw({ang}):oh=roth({ang}),split=2[ph][ps];"
              f"[ps]colorchannelmixer=rr=0:gg=0:bb=0:aa=0.55,boxblur=27:2[sh];"
              f"[desk][sh]overlay=(W-w)/2+33:(H-h)/2+45[d1];[d1][ph]overlay=(W-w)/2:(H-h)/2,setsar=1")
    else:                   # archive print: sepia, contrast, vignette (grain stays live in the shot)
        fc = f"[0:v]scale=2880:1620,hue=s=0,{sepia_mixer(0.6)},eq=contrast=1.1,vignette=PI/4,setsar=1"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-filter_complex", fc, "-frames:v", "1", "-q:v", "2", str(out)],
        "render_prep", timeout=300)
    return out


def treatment_filters(t):
    """filters added after the picture is built (before the grade)"""
    if t == "archive_print":   # the rest is baked into the still
        return ["noise=alls=12:allf=t"]
    if t == "newsreel":
        return ["hue=s=0", "eq=contrast=1.18:brightness='0.025*sin(n*2.3)':eval=frame", "noise=alls=22:allf=t+u",
                "drawbox=x='mod(t*1597,iw)':y=0:w=2:h=ih:color=white@0.35:t=fill:enable='lt(mod(t*30,5),2)'",
                "drawbox=x='mod(t*911+700,iw)':y=0:w=1:h=ih:color=black@0.4:t=fill:enable='lt(mod(t*30,7),2)'",
                "vignette=PI/3.6"]
    return []


def shot_graph(s, src, info, style, tin, tout, overlays, srcs=None):
    """-> (input args, filter_complex). s: {frames, k, layout, treatment}. overlays: [(list, x, y, offset, scale_leak)]"""
    N = s["frames"]
    D = N / FPS
    mo = style["motion"]
    if s.get("layout") in GRAPHIC_LAYOUTS:
        inp, cur = [], "b0"
        fc = [f"color=c=0x0a0a0c:s={W}x{H}:r={FPS}:d={D + 0.2:.3f},setsar=1[b0]"]
        if s["layout"] == "kinetic":
            bgp = frames.background(s.get("kinetic_bg", "dark"), style["gfx"], s["fxdir"], s["k"])
            inp = ["-i", bgp]
            fc = [f"[0:v]{still_frames(N)}scale={W}:{H},setsar=1,format=yuv420p[b0]"]
            for i, (lst, x, y, off, is_leak) in enumerate(overlays, 1):
                inp += ["-f", "concat", "-safe", "0", "-i", str(lst)]
                sc = f",scale={W}:{H}" if is_leak else ""
                fc.append(f"[{i}:v]format=rgba{sc},setpts=PTS-STARTPTS+({off:.4f})/TB[o{i}]")
                fc.append(f"[{cur}][o{i}]overlay=x={x}:y={y}:eof_action=pass:format=auto[c{i}]")
                cur = f"c{i}"
            fc.append(f"[{cur}]" + ",".join(["null"] + fx_in(tin, style) + fx_out(tout, D, style)) + ",format=yuv420p[v]")
            return inp, ";".join(fc)
        for i, (lst, x, y, off, is_leak) in enumerate(overlays):
            inp += ["-f", "concat", "-safe", "0", "-i", str(lst)]
            sc = f",scale={W}:{H}" if is_leak else ""
            fc.append(f"[{i}:v]format=rgba{sc},setpts=PTS-STARTPTS+({off:.4f})/TB[o{i}]")
            fc.append(f"[{cur}][o{i}]overlay=x={x}:y={y}:eof_action=pass:format=auto[c{i}]")
            cur = f"c{i}"
        fc.append(f"[{cur}]" + ",".join(["null"] + fx_in(tin, style) + fx_out(tout, D, style)) + ",format=yuv420p[v]")
        return inp, ";".join(fc)
    still = info["is_image"] or not info["duration"]
    punch = tin == "zoom_punch"
    if s.get("layout", "full") != "full":
        inp, fc = layout_graph(s, s["layout"], srcs or [(src, info)], style, tin, tout)
        cur, n_in = "b0", inp.count("-i")
        for i, (lst, x, y, off, is_leak) in enumerate(overlays):
            k = n_in + i
            inp += ["-f", "concat", "-safe", "0", "-i", str(lst)]
            sc = f",scale={W}:{H}" if is_leak else ""
            fc.append(f"[{k}:v]format=rgba{sc},setpts=PTS-STARTPTS+({off:.4f})/TB[o{k}]")
            fc.append(f"[{cur}][o{k}]overlay=x={x}:y={y}:eof_action=pass:format=auto[c{k}]")
            cur = f"c{k}"
        fc.append(f"[{cur}]format=yuv420p[v]")
        return inp, ";".join(fc)
    if still:
        z = mo.get("zoom", 0.06)
        k = s["k"] % 5
        P = "*(1+0.16*pow(max(0,1-on/9),2))" if punch else ""
        u = f"(on/{N})"
        m = 0.5 / (1 + z)            # half the window, as a fraction of the picture, at the pans' zoom
        cx, cy = "0.5", "0.5"
        if k in (0, 3):      # push in
            zx = f"(1+{z}*{u}){P}"
        elif k == 1:         # pull out
            zx = f"({1 + z}-{z}*{u}){P}"
        elif k == 2 and mo.get("pan", True):   # pan left -> right
            zx, cx = f"({1 + z}){P}", f"({m}+{1 - 2 * m}*{u})"
        elif mo.get("pan", True):              # pan right -> left, slight rise
            zx, cx, cy = f"({1 + z}){P}", f"({1 - m}-{1 - 2 * m}*{u})", f"(0.5+{0.5 - m}*(0.2-0.4*{u}))"
        else:
            zx = f"(1+{z}*{u}){P}"
        if s.get("treatment") == "lighttable":   # (baked still) a slow push in on the print, no pan
            zx, cx, cy = f"(1+0.05*{u}){P}", "0.5", "0.5"
        inp = ["-i", str(src)]
        base = "[0:v]" + still_frames(N) + kenburns(zx, cx, cy)
        base += "".join("," + f for f in treatment_filters(s.get("treatment")))
    else:
        inp, slow = video_input(src, info, D)
        ar = info["width"] / max(1, info["height"])
        if ar < 1.5:   # vertical / square clip: blurred fill behind it
            base = (f"[0:v]{slow},split=2[va][vb];[va]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                    f"gblur=sigma=30,eq=brightness=-0.12[vbg];[vb]scale=-2:{H}[vfg];[vbg][vfg]overlay=(W-w)/2:0,setsar=1")
        elif s.get("treatment") == "drift" and not punch:   # slow drift across a slightly larger frame
            dx = 1 if (s["k"] // 3) % 2 == 0 else -1
            base = (f"[0:v]{slow},scale={int(W * 1.08)}:{int(H * 1.08)}:force_original_aspect_ratio=increase,"
                    f"crop={W}:{H}:x='(iw-ow)*({0.5 - 0.5 * dx}+{dx}*t/{D:.3f})':y='(ih-oh)/2',setsar=1")
        else:
            base = f"[0:v]{slow},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1"
        if punch:
            base += "," + kenburns("(1+0.16*pow(max(0,1-on/9),2))")
        if s.get("treatment") == "tilt_shift":   # miniature look for aerials: soft top and bottom, punchier colour
            base += (f",split=3[tA][tB][tC];[tB]scale={W // 2}:{H // 2},gblur=sigma=2.5,scale={W}:{H}[tBb];"
                     f"[tC]scale={W // 2}:{H // 2},gblur=sigma=6,scale={W}:{H}[tCb];"
                     f"[tA]crop={W}:{int(H * 0.3)}:0:{int(H * 0.35)}[tAm];[tBb]crop={W}:{int(H * 0.52)}:0:{int(H * 0.24)}[tBm];"
                     f"[tCb][tBm]overlay=0:{int(H * 0.24)}[tCB];[tCB][tAm]overlay=0:{int(H * 0.35)},eq=saturation=1.28:contrast=1.05")
        base += "".join("," + f for f in treatment_filters(s.get("treatment")))
    lift = []
    if s.get("luma") is not None and s["luma"] < 48:   # a dark clip: lift the shadows so it reads (V0009: 17% of
        g_ = 1.45 if s["luma"] < 32 else 1.25          # the video under 40/255), never past what the clip holds
        lift = [f"eq=gamma={g_}:brightness=0.02:contrast=1.04"]
    lb = []
    if s.get("letterbox"):   # a dramatic line: cinema bars for this shot
        lb = [f"drawbox=x=0:y=0:w=iw:h=132:color=black:t=fill,drawbox=x=0:y=ih-132:w=iw:h=132:color=black:t=fill"]
    chain = [base] + lift + look_filters(style) + lb + fx_in(tin, style) + fx_out(tout, D, style)
    fc = [",".join(chain) + "[b0]"]
    cur = "b0"
    if style.get("overlay") == "halation":   # a soft glow around the highlights, made at half size
        # in RGB: a screen blend on YUV planes lifts U and V too and turned V0010 magenta from end to end
        fc.append(f"[b0]format=gbrp,split[h1][h2];[h2]scale={W // 2}:{H // 2},curves=all='0/0 0.62/0 1/1',gblur=sigma=14,"
                  f"scale={W}:{H}[hb];[h1][hb]blend=all_mode=screen:all_opacity=0.32[b0h]")
        cur = "b0h"
    for i, (lst, x, y, off, is_leak) in enumerate(overlays, 1):
        inp += ["-f", "concat", "-safe", "0", "-i", str(lst)]
        sc = f",scale={W}:{H}" if is_leak else ""
        fc.append(f"[{i}:v]format=rgba{sc},setpts=PTS-STARTPTS+({off:.4f})/TB[o{i}]")
        fc.append(f"[{cur}][o{i}]overlay=x={x}:y={y}:eof_action=pass:format=auto[b{i}]")
        cur = f"b{i}"
    fc.append(f"[{cur}]format=yuv420p[v]")
    return inp, ";".join(fc)


# ---------- main ----------

def main(a):
    need_tool("ffmpeg"); need_tool("ffprobe")
    job = Path(a.job).resolve()
    work = job.parent.parent
    style = load_style(a.style, job)
    tl = read_json(job / "timeline.json")
    media = read_json(job / "media.json")["shots"]
    # v6.1: the narration's script (Latin / Cyrillic / Devanagari) picks fonts that have its letters (gfx.localize)
    words_ = (job / "script.txt").read_text(encoding="utf-8", errors="replace") if (job / "script.txt").exists() \
        else " ".join(sc.get("text", "") for sc in tl["scenes"])
    import os
    os.environ["VA_SCRIPT"] = gfx.detect_script(words_)
    gfx.font.cache_clear()
    if os.environ["VA_SCRIPT"] != "latin":
        log(f"text script: {os.environ['VA_SCRIPT']} (fonts swapped to ones that have its letters)")
    rdir = job / "render"
    rdir.mkdir(parents=True, exist_ok=True)
    t_start = time.time()

    captions = a.captions if a.captions != "style" else style.get("captions_default", "keywords")
    gstyle = dict(style["gfx"])

    # shots, frame-exact
    shots, k = [], 0
    for sc in tl["scenes"]:
        for j, sh in enumerate(sc["shots"]):
            sid = f"s{int(sc['id']):04d}_{j}"
            if sid not in media and sh.get("layout", "full") not in GRAPHIC_LAYOUTS:
                raise StepError("render", f"no media for shot {sid}: run fetch_media.py first", retry=False)
            f0, f1 = round(sh["start"] * FPS), round(sh["end"] * FPS)
            lay_ = sh.get("layout", "full")
            card_ = sc.get("card") or {}
            shots.append({"sid": sid, "frames": f1 - f0, "k": k, "t0": f0 / FPS, "t1": f1 / FPS, "scene_start": j == 0,
                          "layout": lay_, "side": sum(1 for x in shots if x.get("layout") == lay_),
                          "caption": card_.get("caption") or card_.get("kicker") or "",
                          "frame_style": card_.get("frame") if card_.get("frame") in frames.STYLES else None,
                          "fxdir": str(rdir / "frames"), "letterbox": bool(sc.get("letterbox")),
                          "captions_on": captions in ("kinetic", "full"),
                          "kinetic_bg": ("dark", "paper", "gradient")[(k + int(style.get("recipe", {}).get("seed", 0))) % 3]})
            if lay_ == "split":
                ks = style.get("split_set") or list(frames.SPLITS)
                shots[-1]["split_kind"] = card_.get("split") if card_.get("split") in frames.SPLITS else ks[shots[-1]["side"] % len(ks)]
            k += 1
    total_frames = round(tl["duration"] * FPS)
    if abs(sum(s["frames"] for s in shots) - total_frames) > 2:
        raise StepError("render", "shot frames != voice frames: rebuild the timeline", retry=False)
    if any(s["frames"] <= 0 for s in shots):
        raise StepError("render", "a shot has no frames: rebuild the timeline", retry=False)

    seed = int(hashlib.md5(job.name.encode()).hexdigest()[:6], 16)   # each video its own pattern
    prev_t = None
    for s in shots:
        if s["layout"] != "full":
            s["treatment"] = None
            continue
        sc_id = int(s["sid"][1:5])
        sc = next(x for x in tl["scenes"] if int(x["id"]) == sc_id)
        sh = sc["shots"][int(s["sid"].split("_")[1])]
        entry = media.get(s["sid"], {})
        is_img = str(entry.get("file", "")).lower().endswith((".jpg", ".jpeg", ".png", ".webp"))
        s["treatment"] = pick_treatment(sc, sh, entry, is_img, style, seed * 131 + s["k"], prev_t)
        s["luma"] = entry.get("luma")
        prev_t = s["treatment"]
    trans = pick_transitions(shots, style, seed)
    for i, s in enumerate(shots):   # strong transitions into / out of a held card distract: soften them
        if s["layout"] != "full":
            if i > 0 and trans[i - 1] in ("glitch", "flash"):
                trans[i - 1] = "fade"

    # text + cards + captions. Cards (title, chapters) own the screen: keyword text waits until they end.
    cards = card_items(tl, style, a.title, a.intro == "on", a.chapters == "on")
    lay_items = layout_items(tl) if captions != "none" else []
    items = []
    if captions != "none":
        for it in keyword_items(tl, style, captions in ("kinetic", "full"), seed):
            # (found in v5 testing: the end was looked up by "scene start + 0.25", so a text that began
            # earlier, e.g. under the title card, got a negative length and was silently dropped)
            end_scene = it.pop("scene_end")
            for c in cards + lay_items:
                if it["start"] < c["start"] + c["dur"] and it["start"] + it["dur"] > c["start"]:
                    it["start"] = c["start"] + c["dur"] + 0.15
            it["dur"] = min(it["dur"], end_scene - it["start"] - 0.1)
            if it["dur"] >= 1.2:
                items.append(it)
    # a chapter card on a layout shot would cover the layout card: the layout waits for the chapter
    for li in lay_items:
        for c in cards:
            if li["start"] < c["start"] + c["dur"] and li["start"] + li["dur"] > c["start"]:
                shot_end = li["start"] + li["dur"] if li["kind"] in ("panel", "split_labels") else None
                sc = next(x for x in tl["scenes"] if x["id"] == li["scene"])
                end = sc["shots"][0]["end"] - 0.1
                old_start = li["start"]
                li["start"] = c["start"] + c["dur"] + 0.1
                if li.get("times"):   # v6.1: bullet points keep landing on their words (they are relative to the start;
                    # found in testing: a chapter on a bullets scene pushed points 2 and 3 past the card's end)
                    li["times"] = [max(0.4, t - (li["start"] - old_start)) for t in li["times"]]
                # keep the card's full time when the shot allows (found in testing: it was shortened to nothing)
                cap = {"stat": 4.5, "list_item": 4.5}.get(li["kind"], 99)
                li["dur"] = min(cap, end - li["start"]) if shot_end is None else end - li["start"]
    for li in lay_items:   # kinetic type: dark ink on a paper background
        if li["kind"] == "split_labels" and captions in ("kinetic", "full"):
            li["top"] = True    # V0010: the labels sat on the caption line
        if li["kind"] == "panel":   # V0010: white title on a paper background
            sh_ = next((x for x in shots if x["layout"] == "frame" and int(x["sid"][1:5]) == int(li["scene"])), None)
            if sh_ and frame_background(style, sh_.get("side", 0)) == "paper":
                li["ink"] = "paper"
        if li["kind"] == "kinetic":
            sh_ = next((x for x in shots if x["layout"] == "kinetic" and int(x["sid"][1:5]) == int(li["scene"])), None)
            li["ink"] = "paper" if sh_ and sh_.get("kinetic_bg") == "paper" else "dark"
    pcache_p = rdir / "text_positions.json"
    pcache = read_json(pcache_p, default={})
    place_text(items, shots, media, job, style, captions in ("kinetic", "full"), pcache)
    write_json(pcache_p, pcache)
    items += [li for li in lay_items if li["dur"] >= 1.5]
    items += cards
    if captions in ("kinetic", "full"):   # captions pause while a full-screen card is on screen
        busy = [(c["start"], c["start"] + c["dur"]) for c in cards + lay_items if c["kind"] not in ("panel", "split_labels")]
        words = [w for w in word_times(job, tl) if not any(s - 0.1 <= w[1] < e for s, e in busy)]
        items += caption_items(words, style, captions)
    rendered = []
    for i, it in enumerate(items):
        g2 = gstyle
        if it["kind"] == "caption" and it.get("mode") == "full":
            g2 = dict(gstyle)
            g2["caption"] = {**gstyle.get("caption", {}), "hl_color": gstyle.get("caption", {}).get("color", "#FFFFFF"),
                             "hl_box": None, "dim_future": False}
        if it["kind"] == "motion":
            rendered.append(motion_item(it, gstyle, rdir, work))
            continue
        key = hashlib.md5(json.dumps([it, g2], sort_keys=True, default=str).encode()).hexdigest()[:10]
        d = rdir / "gfx" / f"{i:04d}_{it['kind']}_{key}"
        if (d / "list.ffconcat").exists() and (d / "pos.json").exists():   # drawn in an earlier run
            r = read_json(d / "pos.json")
        else:
            r = gfx.render_item(it, g2, d)
            write_json(d / "pos.json", r)
        rendered.append(r)

    # light leaks / burns (drawn once per job)
    leak_lists = {}
    for t in ("light_leak", "film_burn"):
        if t in trans:   # v6: three variants of each, used in turn (was one drawing per video)
            leak_lists[t] = [fx.leak_frames(rdir / "fx" / f"{t}_{v}", t, seconds=0.9 if t == "light_leak" else 1.1,
                                            palette=[tuple(c) for c in style.get("leak_palette", [])] or None,
                                            seed=seed % 97 + 7 * v) for v in range(3)]
    dark_rgb = tuple(int(_dark(style)[i:i + 2], 16) for i in (0, 2, 4))
    shape_lists = {}
    for t in fx.SHAPES:
        if t in trans:
            for half in ("in", "out"):
                shape_lists[(t, half)] = fx.shape_frames(rdir / "fx" / f"{t}_{half}", t, dark_rgb, half, seed=seed % 89)
    texture = None
    if style.get("overlay") == "dust":
        texture = fx.dust_frames(rdir / "fx" / "dust", seed=seed % 83)
    elif style.get("overlay") == "paper":
        texture = fx.paper_overlay(rdir / "fx" / "paper", seed=seed % 79)

    # segments
    seg_list, t0 = [], time.time()
    done_now = 0
    for i, s in enumerate(shots):
        tin = trans[i - 1] if i > 0 else ("fade" if not a.title else "cut")
        tout = trans[i] if i < len(shots) - 1 else "fade"
        if s["layout"] in GRAPHIC_LAYOUTS:
            src, info = None, None
        else:
            src = (job / "media" / media[s["sid"]]["file"]).resolve()
            info = probe(src)
        if info and (info["is_image"] or not info["duration"]):
            src = prep_image(src, job / "media" / f"{s['sid']}.prep.jpg")
            if s.get("treatment") in ("lighttable", "archive_print"):
                src = bake_still(src, job / "media" / f"{s['sid']}.{s['treatment']}.jpg", s["treatment"], s["k"])
            info = probe(src)
            info["is_image"] = True
        overlays = []
        if texture and s["layout"] not in GRAPHIC_LAYOUTS:
            overlays.append((texture, 0, 0, 0.0, True))
        for tname, half in (("in", tin), ("out", tout)):
            if half in leak_lists:
                L = 0.9 if half == "light_leak" else 1.1
                off = -L / 2 if tname == "in" else s["frames"] / FPS - L / 2
                cut_i = i if tname == "in" else i + 1
                overlays.append((leak_lists[half][cut_i % 3], 0, 0, off, True))
        for r in rendered:
            if r["start"] < s["t1"] and r["start"] + r["dur"] > s["t0"]:
                overlays.append((r["list"], r["x"], r["y"], r["start"] - s["t0"], False))
        for tname, half in (("in", tin), ("out", tout)):   # shape transitions go over everything, text included
            if (half, tname) in shape_lists:
                off = 0.0 if tname == "in" else s["frames"] / FPS - 0.36
                overlays.append((shape_lists[(half, tname)], 0, 0, off, True))
        srcs = None
        if s["layout"] != "full" and s["layout"] not in GRAPHIC_LAYOUTS:
            srcs = [(src, info)]
            for suf in (("b",) if s["layout"] == "split" else ("b", "c") if s["layout"] == "collage" else ()):
                if (s["sid"] + suf) in media:
                    src_b = (job / "media" / media[s["sid"] + suf]["file"]).resolve()
                    info_b = probe(src_b)
                    if info_b["is_image"] or not info_b["duration"]:
                        src_b = prep_image(src_b, job / "media" / f"{s['sid']}{suf}.prep.jpg")
                        info_b = probe(src_b)
                        info_b["is_image"] = True
                    srcs.append((src_b, info_b))
        inp, fcg = shot_graph(s, src, info, style, tin, tout, overlays, srcs)
        seg = rdir / f"seg_{i:05d}.mp4"
        seg_list.append(seg)
        cmd = ["ffmpeg", "-y", "-v", "error", *inp, "-filter_complex", fcg, "-map", "[v]", "-frames:v", str(s["frames"]),
               "-an", "-dn", "-sn", "-map_metadata", "-1", *ENC, str(seg)]
        st = src.stat() if src else None
        h = hashlib.md5(json.dumps([cmd, st.st_size if st else 0, int(st.st_mtime) if st else 0]).encode()).hexdigest()
        ok = Path(str(seg) + ".ok")
        if ok.exists() and seg.exists() and ok.read_text().strip() == h:
            continue
        run(cmd, "render_shot", timeout=1800)
        got = probe(seg)
        if not got["has_video"] or abs(got["vduration"] - s["frames"] / FPS) > 0.1:
            raise StepError("render_shot", f"{seg.name} is {got['vduration']:.2f}s, expected {s['frames'] / FPS:.2f}s")
        ok.write_text(h)
        done_now += 1
        if done_now % 10 == 0 or i == len(shots) - 1:
            per = (time.time() - t0) / done_now
            left = len(shots) - i - 1
            write_json(job / "state" / "render_progress.json", {"done": i + 1, "total": len(shots), "eta_min": round(per * left / 60, 1)})
            log(f"render {i + 1}/{len(shots)}  ~{per * left / 60:.0f} min left")

    (rdir / "concat.txt").write_text("".join(f"file '{p.name}'\n" for p in seg_list), encoding="utf-8")
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(rdir / "concat.txt"), "-c", "copy",
         str(rdir / "video_noaudio.mp4")], "render_join", timeout=3600)

    # sound
    music = None
    if a.music and a.music != "none":   # one file, or several (comma-separated) that change at chapters
        music = []
        for m_ in [x.strip() for x in a.music.split(",") if x.strip()]:
            mp = Path(m_) if Path(m_).is_absolute() else job / m_
            if not mp.exists() or not probe(mp)["has_audio"]:
                raise StepError("render_audio", f"music file not usable: {mp}", retry=False)
            music.append(mp)
    sfx_wav, n_ev = None, 0
    if a.sfx == "on":
        lib = fx.sfx_library(work, a.sfx_source)
        cuts = [(shots[i + 1]["t0"], t, shots[i + 1]["scene_start"]) for i, t in enumerate(trans)]
        ev = sfx_events(cuts, items, style, style.get("sfx_base_db", 0) + a.sfx_volume_db, a.sfx_density)
        n_ev = len(ev)
        if ev:
            sfx_wav = fx.build_sfx_track(ev, lib, tl["duration"], rdir / "sfx.wav", rdir / "sfx_tmp")
    audio = mix_audio(job, style, music, sfx_wav, a.music_db, tl)

    out = job / "out"
    out.mkdir(exist_ok=True)
    final = out / "video.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(rdir / "video_noaudio.mp4"), "-i", str(audio), "-map", "0:v:0",
         "-map", "1:a:0", "-c", "copy", "-movflags", "+faststart", "-shortest", str(final)], "render_mux", timeout=3600)
    # full quality by default: the upload step tries the full file first and makes a smaller copy with
    # fit_size.py only when Drive's upload keeps failing (SKILL.md step 9); --max-mb fits it here instead
    size_fit = None
    (rdir / "video_full.mp4").unlink(missing_ok=True)   # a full-size copy from an earlier render is stale now
    if a.max_mb:
        import fit_size
        size_fit = fit_size.fit(final, a.max_mb, rdir / "video_full.mp4")

    # checks
    p = probe(final)
    voice = probe(job / "voice.mp3")["duration"]
    problems = []
    if not p["has_video"] or not p["has_audio"]:
        problems.append("missing video or audio stream")
    if (p["width"], p["height"]) != (W, H):
        problems.append(f"size {p['width']}x{p['height']}")
    if abs(p["duration"] - voice) > 1.0:
        problems.append(f"length {p['duration']:.1f}s vs voice {voice:.1f}s")
    if not a.no_qc:
        import subprocess
        err = subprocess.run(["ffmpeg", "-v", "info", "-i", str(final), "-an", "-vf",
                              "scale=320:-2,blackdetect=d=2:pix_th=0.06", "-f", "null", "-"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=7200).stderr or ""
        black = re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", err)
        if black:
            problems.append(f"black picture over 2 s at {', '.join(f'{float(x):.0f}s' for x, _ in black[:5])}")
    if problems:
        raise StepError("render_qc", "; ".join(problems), retry=False)
    counts = {}
    for t in trans:
        counts[t] = counts.get(t, 0) + 1
    res = {"video": str(final), "duration": round(p["duration"], 2), "size_mb": round(final.stat().st_size / 1e6, 1),
            "shots": len(shots), "transitions": counts, "text_items": sum(1 for it in items if it["kind"] != "caption"),
            "layouts": {k: sum(1 for s in shots if s["layout"] == k) for k in sorted({s["layout"] for s in shots})},
            "motion_fallbacks": MOTION_FALLBACKS, "pacing": tl.get("pacing", ""),
            "music_tracks": len(music or []), "music_levels_db": MUSIC_LEVELS,
            "text_effects": {k: sum(1 for it in items if it["kind"] == k) for k in sorted({it["kind"] for it in items})
                             if k not in ("caption", "title", "chapter")},
            "text_positions": {k: sum(1 for it in items if it.get("smart") and it.get("position") == k)
                               for k in sorted({it.get("position") for it in items if it.get("smart") and it.get("position")})},
            "text_on_screen": round(len({int(f) for it in items if it["kind"] != "caption"
                                         for f in range(int(it["start"] * 2), int((it["start"] + it["dur"]) * 2))})
                                    / max(1, p["duration"] * 2), 2),
            "treatments": {k: sum(1 for s in shots if s.get("treatment") == k) for k in sorted({s.get("treatment") or "-" for s in shots}) if k != "-"},
            "recipe": {k: v for k, v in (style.get("recipe") or {}).items() if k != "seed"},
            "caption_pages": sum(1 for it in items if it["kind"] == "caption"), "sfx_events": n_ev,
            "render_min": round((time.time() - t_start) / 60, 1), "size_fit": size_fit,
            "text_sequence": [it["kind"] for it in sorted(items, key=lambda x: x["start"]) if it.get("smart")],
            "frame_styles": [s.get("frame_style") or (style.get("frame_set") or ["clean"])[s["side"] % len(style.get("frame_set") or ["clean"])]
                             for s in shots if s["layout"] == "frame"],
            "split_kinds": [s.get("split_kind") for s in shots if s["layout"] == "split"],
            "overlay": style.get("overlay", "none"), "text_script": os.environ.get("VA_SCRIPT", "latin")}
    write_json(rdir / "report.json", res)   # qc.py reads it
    return res


def cli():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--style", required=True)
    ap.add_argument("--music", default="none")
    ap.add_argument("--music-db", type=float, default=None)
    ap.add_argument("--sfx", default="on", choices=["on", "off"])
    ap.add_argument("--sfx-source", default="builtin", choices=["builtin", "ai33"])
    ap.add_argument("--sfx-volume-db", type=float, default=-6.0, help="offset on every sound effect (sheet: sfx_volume_db)")
    ap.add_argument("--sfx-density", default="low", choices=["low", "medium", "high"], help="sheet: sfx_density")
    ap.add_argument("--captions", default="style", choices=["none", "keywords", "kinetic", "full", "style"])
    ap.add_argument("--title", default="")
    ap.add_argument("--intro", default="on", choices=["on", "off"])
    ap.add_argument("--chapters", default="on", choices=["on", "off"])
    ap.add_argument("--no-qc", action="store_true")
    ap.add_argument("--max-mb", type=int, default=None, help="fit the final file under this size (default: keep full quality)")
    return main(ap.parse_args())


if __name__ == "__main__":
    main_wrap(cli)

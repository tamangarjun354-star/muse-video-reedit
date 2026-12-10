"""Check the script and the scene plan, then time every scene to the voice-over.

  python3 plan.py check-script --job <dir> [--minutes 10]
  python3 plan.py timeline     --job <dir> --style <style>

check-script: script.txt is plain narration (no headings, markdown, stage directions, URLs)
and, when --minutes is given, within +-15% (+-10% from 5 min) of minutes x the voice's pace in words per minute:
the pace ai33.py tts learned for --voice/--speed (voice_pace.json in the work folder), else 150.

timeline: plan.json (written by Muse, format in references/pipeline.md) must cover the whole
script in order. Each scene gets start/end from the voice-over: from the AI33 transcript
when there is one, else spread by word count over the real audio length. Long scenes are
split into shots so the picture keeps changing at the style's pace. Writes timeline.json.
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (FINGERPRINT_KEEP, StepError, fingerprints, load_style, main_wrap, probe, read_json,  # noqa: E402
                    record_fingerprint, write_json)

WPM = 150
TEXT_TYPES = ("year", "date", "place", "name", "number", "keyword", "fact", "quote")
# scene layouts (v3 "story engine"): how the scene is shown, not just what footage plays
LAYOUTS = {"full": None, "frame": 5.5, "split": 5.5, "stat": 4.5, "list": 4.5, "bullets": 12.0, "quote": 7.0,
           "map": 6.5, "chart": 7.0, "timeline": 9.0,   # map / chart / timeline: drawn by motion.py (headless browser)
           "kinetic": 6.0, "collage": 5.5}               # v6: a key sentence set as type; 3 pictures as prints
GRAPHIC_LAYOUTS = ("map", "chart", "timeline", "kinetic")   # full-frame graphics: no footage needed
# v6.0.1: the shortest scene each layout can play in (its animation plus reading time)
LAYOUT_MIN = {"map": 5.0, "chart": 4.5, "timeline": 5.0, "bullets": 4.5, "quote": 3.5, "kinetic": 3.0,
              "collage": 3.5, "frame": 3.0, "split": 3.0, "stat": 2.8, "list": 2.8}
CARD_KEYS = {"stat": ("value", "label"), "list": ("n", "title"), "bullets": ("points",), "quote": ("text",),
             "frame": (), "split": (), "full": (), "map": (), "chart": ("title", "items", "source"), "timeline": ("events",),
             "kinetic": ("text",), "collage": ()}
MAX_PLAIN_S = 20.0   # longest stretch with no text, card or layout (found live: 34 text items in 16 min felt empty;
                     # V0006 had 30-60 s gaps, text on screen only ~25% of the time)
# pacing (v5): how long a shot stays. Measured on V0006: shots were split evenly at <= 5.5 s, cut mid-phrase,
# and layout holds ran 9-16 s, so 19 of 119 shots ran over 8 s (30% of the video) with a flat rhythm.
# Now: a target length per pacing, lengths varied shot to shot, cuts on word / phrase boundaries,
# plain footage capped, and montage scenes cut fast.
PACING = {"calm": {"target": 5.0, "max_plain": 6.5, "min": 2.4, "montage": 1.7},
          "medium": {"target": 4.0, "max_plain": 5.5, "min": 2.0, "montage": 1.4},
          "punchy": {"target": 3.0, "max_plain": 4.5, "min": 1.5, "montage": 1.1}}
RHYTHM = (0.72, 0.85, 1.0, 1.0, 1.15, 1.3)   # shot-to-shot variation around the target
# v6: the shape of the whole video (references/pipeline.md "Structures"); recorded with each video's fingerprint
STRUCTURES = ("story", "countdown", "myth_vs_fact", "question_answer", "case_study", "then_and_now", "letter",
              "investigation")
SIMILAR_MAX = 0.8   # layout-sequence similarity (difflib ratio) above which, with the same structure, a plan is a copy
BAD_PATTERNS = [
    (r"^\s{0,3}#{1,6}\s", "markdown heading"),
    (r"\*\*|__", "markdown bold"),
    (r"^\s*[-*•]\s+", "bullet list"),
    (r"\[[^\]]{0,60}\]", "[bracketed] direction"),
    (r"\((?:music|sfx|sound|pause|beat|cut|scene|b-?roll|visual|on screen|narrator)[^)]*\)", "(stage) direction"),
    (r"^\s*(narrator|host|voice ?over|vo|speaker)\s*:", "speaker label"),
    (r"https?://", "URL"),
    (r"^\s*(scene|shot|segment|chapter)\s*\d+\s*[:.-]", "scene label"),
]


def words(s):
    return re.findall(r"[\w\u0300-\u036f\u0483-\u0489\u0900-\u0963\u0966-\u097f'’-]+", s.lower())   # (marks: Hindi matras are not \w)


def check_script(a):
    p = Path(a.job) / "script.txt"
    if not p.exists():
        raise StepError("script", "script.txt missing", retry=False)
    text = p.read_text(encoding="utf-8")
    problems = []
    for line_no, line in enumerate(text.splitlines(), 1):
        for pat, what in BAD_PATTERNS:
            if re.search(pat, line, re.I):
                problems.append(f"line {line_no}: {what}: {line.strip()[:70]}")
    n = len(words(text))
    if n < 60:
        problems.append(f"only {n} words")
    wpm, pace_source = WPM, "default"
    if a.voice:
        pace = read_json(Path(a.job).resolve().parent.parent / "voice_pace.json", default={})
        rec = pace.get(f"{a.voice}@{float(a.speed):g}")
        if rec and rec.get("words", 0) >= 200 and 110 <= rec.get("wpm", 0) <= 210:
            wpm, pace_source = rec["wpm"], "learned"
    res = {"words": n, "est_minutes": round(n / wpm, 1), "wpm": wpm, "pace_source": pace_source}
    if a.minutes:
        target = round(a.minutes * wpm)
        tol = 0.15 if a.minutes < 5 else 0.10   # long videos: +-10% keeps 20 min within 18-22
        lo, hi = int(target * (1 - tol)), int(target * (1 + tol))
        res.update(target_words=target, allowed=[lo, hi])
        if not lo <= n <= hi:
            problems.append(f"{n} words, needs {lo}-{hi} for {a.minutes} min")
    if problems:
        raise StepError("script_check", "; ".join(problems[:12]), retry=False)
    return res


# ---------- timeline ----------

def parse_srt(path):
    cues = []
    blocks = re.split(r"\n\s*\n", path.read_text(encoding="utf-8", errors="replace").strip())
    ts = r"(\d+):(\d+):(\d+)[,.](\d+)"
    for b in blocks:
        m = re.search(ts + r"\s*-->\s*" + ts, b)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        start = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        end = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        txt = b[m.end():]
        cues.append((start, end, len(words(txt))))
    return cues


def parse_json_words(path):
    """Accepts [{word|text, start, end}] or {words:[...]} or {segments:[{start,end,text}]}."""
    d = json.loads(path.read_text(encoding="utf-8"))
    items = d.get("words") or d.get("segments") or d.get("alignment") if isinstance(d, dict) else d
    cues = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        st = next((it[k] for k in ("start", "start_time", "from", "begin") if k in it), None)
        if st is None:
            continue
        en = next((it[k] for k in ("end", "end_time", "to", "stop") if k in it), st)
        st, en = float(st), float(en)
        if st > 10000:   # milliseconds
            st, en = st / 1000, en / 1000
        txt = it.get("word") or it.get("text") or it.get("value") or ""
        cues.append((st, en, max(1, len(words(txt)))))
    return cues


def tokens_with_breaks(text):
    """per word of the scene: how strong a cut point follows it (2 after . ? !, 1 after , ; : and dashes)"""
    toks = [t for t in str(text).split() if re.search(r"\w", t)]
    if len(toks) != len(words(text)):
        return None
    return [2 if re.search(r"[.?!।॥][\"'”’)]*$", t) else 1 if re.search(r"[,;:—–][\"'”’)]*$", t) else 0
            for t in toks]


def split_region(a, b, cands, target, max_len, min_len, rnd):
    """cut times inside [a, b): about one shot per `target` seconds, lengths varied, each cut moved to the
    nearest word start (preferring a sentence or phrase end), no piece longer than max_len.
    cands = [(time, strength)] of word starts inside the scene."""
    span = b - a
    if span < 2 * min_len:
        return [a]
    n = max(1, round(span / target))
    n = max(n, math.ceil(span / max_len))
    n = min(n, int(span // min_len))
    if n <= 1:
        return [a]
    wts = [rnd.choice(RHYTHM) for _ in range(n)]
    tot = sum(wts)
    cuts, acc = [a], 0.0
    for k in range(n - 1):
        acc += wts[k]
        ideal = a + span * acc / tot
        lo, hi = cuts[-1] + min_len, b - min_len
        best, best_score = None, None
        for t, st in cands:
            if lo <= t <= hi and abs(t - ideal) <= 0.55 * target:
                score = abs(t - ideal) - st * 0.3 * target
                if best_score is None or score < best_score:
                    best, best_score = t, score
        if best is None and lo <= hi:
            best = min(max(ideal, lo), hi)
        if best is not None and best - cuts[-1] >= min_len and b - best >= min_len:
            cuts.append(best)
    # nothing longer than max_len (a long pause, or no word start near the ideal cut)
    k = 0
    while k < len(cuts):
        end = cuts[k + 1] if k + 1 < len(cuts) else b
        if end - cuts[k] > max_len and end - cuts[k] >= 2 * min_len:
            mid = (cuts[k] + end) / 2
            near = [t for t, _ in cands if cuts[k] + min_len <= t <= end - min_len]
            cuts.insert(k + 1, min(near, key=lambda t: abs(t - mid)) if near else mid)
            continue
        k += 1
    return cuts


def time_points(job, total_words, duration):
    """[(word_index, seconds)] anchor points; linear between them."""
    for name, parser in (("transcript.srt", parse_srt), ("transcript.json", parse_json_words)):
        p = job / name
        if p.exists():
            try:
                cues = parser(p)
            except Exception:
                cues = []
            tw = sum(c[2] for c in cues)
            if cues and tw and abs(tw - total_words) / total_words < 0.15:
                k = total_words / tw
                pts, cum = [(0, 0.0)], 0
                for s, e, n in cues:
                    pts.append((cum * k, s))
                    cum += n
                    pts.append((cum * k, e))
                pts.append((total_words, duration))
                return pts, name
    return [(0, 0.0), (total_words, duration)], "word_count"


def phrase_index(ws, phrase):
    """word offset of phrase inside ws (exact word run, case-insensitive) or None"""
    p = words(phrase)
    if not p:
        return None
    for i in range(len(ws) - len(p) + 1):
        if ws[i:i + len(p)] == p:
            return i
    return None


def anchor_offset(scene_text, s):
    """where on-screen text should land: the 'at' phrase, else the pop_text / card words when
    they are spoken, else the scene start. Text lands on the word, not 0.25 s into the scene."""
    ws = words(scene_text)
    for ph in (s.get("at"), s.get("pop_text"), (s.get("card") or {}).get("value"), (s.get("card") or {}).get("title")):
        if ph:
            i = phrase_index(ws, str(ph))
            if i is not None:
                return i
    return 0


def at(pts, w):
    for (w0, t0), (w1, t1) in zip(pts, pts[1:]):
        if w0 <= w <= w1:
            return t0 if w1 == w0 else t0 + (t1 - t0) * (w - w0) / (w1 - w0)
    return pts[-1][1]


def timeline(a):
    job = Path(a.job)
    style = load_style(a.style, a.job)
    plan = read_json(job / "plan.json")
    pacing = (plan.get("pacing") if isinstance(plan, dict) else None) or style.get("recipe", {}).get("pacing") or "medium"
    if pacing not in PACING:
        raise StepError("plan_check", f"plan.json pacing must be one of {', '.join(PACING)}", retry=False)
    P = PACING[pacing]
    rnd = __import__("random").Random(int(style.get("recipe", {}).get("seed", 7)) * 7 + 3)
    scenes = plan.get("scenes") if isinstance(plan, dict) else None
    if not scenes:
        raise StepError("plan", "plan.json has no scenes", retry=False)
    structure = plan.get("structure")
    if structure not in STRUCTURES:
        raise StepError("plan_check", f"plan.json needs a top-level structure: one of {', '.join(STRUCTURES)} "
                                      f"(see references/pipeline.md, Structures)", retry=False)
    script_words = words((job / "script.txt").read_text(encoding="utf-8"))
    voice = probe(job / "voice.mp3")
    dur = voice["duration"]

    problems, plan_words, seen = [], [], set()
    for i, s in enumerate(scenes):
        sid = s.get("id", i + 1)
        if sid in seen:
            problems.append(f"scene {sid}: duplicate id")
        seen.add(sid)
        if not str(s.get("text", "")).strip():
            problems.append(f"scene {sid}: empty text")
        q = s.get("queries")
        if not isinstance(q, list) or not 1 <= len(q) <= 4 or not all(isinstance(x, str) and x.strip() for x in q):
            problems.append(f"scene {sid}: queries must be 1-4 non-empty strings")
        pt = s.get("pop_text")
        limit = (24, 160) if s.get("text_type") == "quote" else (6, 42)
        if pt and (len(str(pt).split()) > limit[0] or len(str(pt)) > limit[1]):
            problems.append(f"scene {sid}: pop_text longer than {limit[0]} words / {limit[1]} chars")
        if s.get("visual") not in (None, "", "stock", "archive", "ai33_image", "muse_image", "muse_video"):
            problems.append(f"scene {sid}: unknown visual '{s.get('visual')}'")
        if s.get("text_type") not in (None, "", *TEXT_TYPES):
            problems.append(f"scene {sid}: text_type must be one of {', '.join(TEXT_TYPES)}")
        if s.get("text_type") and not pt:
            problems.append(f"scene {sid}: text_type set but pop_text empty")
        if s.get("pop_sub") and len(str(s["pop_sub"])) > 48:
            problems.append(f"scene {sid}: pop_sub longer than 48 chars")
        if s.get("chapter") and len(str(s["chapter"])) > 40:
            problems.append(f"scene {sid}: chapter title longer than 40 chars")
        if s.get("treatment") not in (None, "", "kenburns", "lighttable", "archive_print", "plain", "drift", "tilt_shift", "newsreel"):
            problems.append(f"scene {sid}: treatment must be kenburns, lighttable, archive_print (photos) or plain, drift, tilt_shift, newsreel (video)")
        sq = s.get("shot_queries")
        if sq is not None and (not isinstance(sq, list) or not all(isinstance(x, str) and x.strip() for x in sq)):
            problems.append(f"scene {sid}: shot_queries must be a list of strings (one per shot)")
        lay = s.get("layout") or "full"
        if lay not in LAYOUTS:
            problems.append(f"scene {sid}: layout must be one of {', '.join(LAYOUTS)}")
        else:
            card = s.get("card") or {}
            if not isinstance(card, dict):
                problems.append(f"scene {sid}: card must be an object")
                card = {}
            miss = [k for k in CARD_KEYS[lay] if not card.get(k)]
            if miss:
                problems.append(f"scene {sid}: layout {lay} needs card.{', card.'.join(miss)}")
            if lay == "bullets" and not (isinstance(card.get("points"), list) and 2 <= len(card["points"]) <= 4
                                         and all(len(str(x)) <= 48 for x in card["points"])):
                problems.append(f"scene {sid}: bullets needs 2-4 points of at most 48 chars")
            if lay == "stat" and (len(str(card.get("value", ""))) > 14 or len(str(card.get("label", ""))) > 40):
                problems.append(f"scene {sid}: stat value max 14 chars, label max 40")
            if lay == "list" and len(str(card.get("title", ""))) > 26:
                problems.append(f"scene {sid}: list title max 26 chars")
            if lay == "map":
                pl = card.get("places") or []
                ok = isinstance(pl, list) and len(pl) <= 6 and all(
                    isinstance(x, dict) and x.get("name") and isinstance(x.get("lat"), (int, float)) and isinstance(x.get("lon"), (int, float))
                    and -90 <= x["lat"] <= 90 and -180 <= x["lon"] <= 180 for x in pl)
                if not ok or not (pl or card.get("country")):
                    problems.append(f"scene {sid}: map needs card.country (e.g. 'Japan') and/or card.places = up to 6 "
                                    f"{{name, lat, lon}} with real coordinates")
            if lay == "chart":
                it = card.get("items") or []
                if not (isinstance(it, list) and 2 <= len(it) <= 6 and all(isinstance(x, dict) and x.get("label") and
                                                                        isinstance(x.get("value"), (int, float)) for x in it)):
                    problems.append(f"scene {sid}: chart needs 2-6 items of {{label, value (a number)}}")
            if lay == "timeline":
                ev = card.get("events") or []
                if not (isinstance(ev, list) and 2 <= len(ev) <= 6 and all(isinstance(x, dict) and x.get("year") for x in ev)):
                    problems.append(f"scene {sid}: timeline needs 2-6 events of {{year, label}}")
                if card.get("at") and (not isinstance(card["at"], list) or len(card["at"]) != len(ev)):
                    problems.append(f"scene {sid}: timeline card.at needs one phrase per event")
            if lay == "kinetic" and len(str(card.get("text", ""))) > 110:
                problems.append(f"scene {sid}: kinetic text max 110 chars (one key sentence)")
            if lay == "quote" and len(str(card.get("text", ""))) > 160:
                problems.append(f"scene {sid}: quote max 160 chars")
        if s.get("montage") not in (None, False, True):
            problems.append(f"scene {sid}: montage must be true or false")
        ex = s.get("texts")
        if ex is not None:
            if not (isinstance(ex, list) and len(ex) <= 3 and all(
                    isinstance(x, dict) and str(x.get("text", "")).strip() and len(str(x["text"]).split()) <= 6
                    and len(str(x["text"])) <= 42 and x.get("at") for x in ex)):
                problems.append(f"scene {sid}: texts must be up to 3 {{text (max 6 words / 42 chars), at, emph?}}")
            else:
                for x in ex:
                    if phrase_index(words(str(s.get("text", ""))), str(x["at"])) is None:
                        problems.append(f"scene {sid}: texts at '{x['at']}' is not in the scene's text")
        if s.get("emph") and s.get("pop_text") and phrase_index(words(str(s["pop_text"])), str(s["emph"])) is None:
            problems.append(f"scene {sid}: emph '{s['emph']}' must be words of its pop_text")
        if s.get("at") and not phrase_index(words(str(s.get("text", ""))), str(s["at"])) is not None:
            problems.append(f"scene {sid}: at '{s['at']}' is not in the scene's text")
        plan_words += words(str(s.get("text", "")))

    # the scenes must be the script, in order (small wording slips allowed)
    sm = __import__("difflib").SequenceMatcher(None, script_words, plan_words, autojunk=False)
    cover = sum(b.size for b in sm.get_matching_blocks()) / max(1, len(script_words))
    if cover < 0.97:
        problems.append(f"scene texts cover only {cover:.0%} of the script in order (need 97%)")
    if problems:
        raise StepError("plan_check", "; ".join(problems[:12]), retry=False)

    pts, source = time_points(job, len(plan_words), dur)
    out, w, n_shots = [], 0, 0
    for i, s in enumerate(scenes):
        n = len(words(s["text"]))
        start = at(pts, w)
        end = dur if i == len(scenes) - 1 else at(pts, w + n)
        w += n
        d = max(0.0, end - start)
        lay = s.get("layout") or "full"
        pop_t = at(pts, w - n + anchor_offset(s["text"], s))
        # a layout scene opens with one held shot (the card needs time to read); the rest is cut normally
        hold = LAYOUTS[lay]
        if lay in ("bullets", "timeline"):   # until the last point / event has been said and read, no longer
            sw = words(s["text"])
            idx = [phrase_index(sw, str(ph)) for ph in ((s.get("card") or {}).get("at") or [])]
            idx = [i for i in idx if i is not None]
            last = at(pts, w - n + max(idx)) - start if idx else 0.0
            n_items = len((s.get("card") or {}).get("points" if lay == "bullets" else "events") or [])
            hold = min(12.0, max(5.0, last + 2.5)) if idx else (8.0 if lay == "bullets" else min(10.0, 2.4 + 0.9 * n_items))
        if lay == "chart":
            hold = min(8.0, 3.2 + 0.35 * len((s.get("card") or {}).get("items") or []))
        if lay == "kinetic":   # the words land one by one: reading time plus a beat to hold
            hold = min(8.0, max(3.5, len(str((s.get("card") or {}).get("text", "")).split()) / 2.6 + 1.6))
        if lay == "quote":     # reading time: about 3 words a second, plus the attribution
            hold = min(9.0, max(4.0, len(str((s.get("card") or {}).get("text", "")).split()) / 3 + 2.0))
        if hold and s.get("chapter"):   # a chapter card plays first: the layout's card comes after it
            hold += float(style.get("chapter_dur", 3.0)) + 0.2

        # cut points: every word start in the scene, marked by how strong a break comes before it; a
        # transcript cue start (a pause in the voice) counts as a sentence end
        brk = tokens_with_breaks(s["text"]) or [0] * n
        cue_starts = {round(t, 2) for _, t in pts}
        cands = []
        for j in range(1, n):
            t = at(pts, w - n + j)
            cands.append((t - 0.04, 2 if round(t, 2) in cue_starts else brk[j - 1]))
        mont = bool(s.get("montage"))
        tgt = P["montage"] if mont else P["target"]
        mx = P["montage"] * 1.6 if mont else P["max_plain"]
        mn = 0.9 if mont else P["min"]

        def split(a, b):
            return split_region(a, b, cands, tgt, mx, mn, rnd)
        if not hold:
            cuts = split(start, end)
        elif d > hold + P["min"]:   # the rest of the scene continues as normal footage
            cuts = [start] + split(start + hold, end)
        else:
            cuts = [start]           # the whole scene is the layout shot
        cuts.append(end)
        shots = [{"start": round(cuts[j], 3), "end": round(cuts[j + 1], 3)} for j in range(len(cuts) - 1)]
        if s.get("treatment") not in (None, "", "kenburns", "lighttable", "archive_print", "plain", "drift", "tilt_shift", "newsreel"):
            problems.append(f"scene {sid}: treatment must be kenburns, lighttable, archive_print (photos) or plain, drift, tilt_shift, newsreel (video)")
        sq = s.get("shot_queries") or []
        for j, sh in enumerate(shots):
            sh["dur"] = round(sh["end"] - sh["start"], 3)
            sh["layout"] = lay if j == 0 else "full"
            # each shot searches its own subject first, so neighbours don't get the same clips
            sh["queries"] = ([sq[j]] if j < len(sq) else []) + s["queries"][j % len(s["queries"]):] + s["queries"][:j % len(s["queries"])]
        n_shots += len(shots)
        out.append({"id": s.get("id", i + 1), "start": round(start, 3), "end": round(end, 3), "dur": round(d, 3),
                    "text": s["text"], "queries": s["queries"], "pop_text": s.get("pop_text") or "",
                    "text_type": s.get("text_type") or ("keyword" if s.get("pop_text") else ""),
                    "pop_sub": s.get("pop_sub") or "", "chapter": s.get("chapter") or "",
                    "visual": s.get("visual") or "", "treatment": s.get("treatment") or "", "layout": lay, "card": s.get("card") or {},
                    "pop_t": round(min(max(pop_t, start), end - 0.8), 3), "shots": shots,
                    "emph": s.get("emph") or "", "montage": mont,
                    "texts": [{"text": x["text"], "emph": x.get("emph", ""),
                               "t": round(at(pts, w - n + phrase_index(words(s["text"]), str(x["at"]))), 3)}
                              for x in (s.get("texts") or [])]})
        card = out[-1]["card"]
        if lay in ("bullets", "timeline") and isinstance(card.get("at"), list):   # each point appears when it is said
            sw = words(s["text"])
            card["times"] = [round(at(pts, w - n + phrase_index(sw, ph)), 3) if phrase_index(sw, str(ph)) is not None
                             else None for ph in card["at"]]
            if None in card["times"]:
                raise StepError("plan_check", f"scene {out[-1]['id']}: a card.at phrase is not in the scene's text", retry=False)

    short = [o["id"] for o in out if o["dur"] < 1.2]
    if short:
        raise StepError("plan_check", f"scenes shorter than 1.2 s: {short[:10]} - merge them with a neighbour", retry=False)
    # v6.0.1: a card needs its time (V0010: a map scene of 2 s showed the map and a pin, never the route)
    tight = [f"scene {o['id']} ({o['layout']}, {o['dur']:.1f} s, needs {LAYOUT_MIN[o['layout']]} s)" for o in out
             if o["dur"] < LAYOUT_MIN.get(o["layout"], 0)]
    if tight:
        raise StepError("plan_check", "layout scenes too short to read: " + "; ".join(tight[:8]) + ". Give the scene "
                                      "more of the narration (merge with the next scene) or use another layout", retry=False)
    # rhythm: no long stretch of plain footage with nothing on screen
    marks = [0.0]
    for o in out:
        if o["pop_text"] or o["layout"] != "full" or o["chapter"]:
            marks.append(o["pop_t"] if o["layout"] == "full" else o["start"])
        marks += [x["t"] for x in o["texts"]]
    marks.sort()
    marks.append(dur)
    gaps = [(marks[k], marks[k + 1]) for k in range(len(marks) - 1) if marks[k + 1] - marks[k] > MAX_PLAIN_S]
    if gaps and dur > 90:
        where = ", ".join(f"{int(a // 60)}:{int(a % 60):02d}-{int(b // 60)}:{int(b % 60):02d}" for a, b in gaps[:8])
        raise StepError("plan_check", f"{len(gaps)} stretches over {MAX_PLAIN_S:.0f} s with no text, card or layout ({where}): "
                                      f"add pop_text or a layout to a scene in each", retry=False)
    avg = dur / n_shots
    lens = [sh["dur"] for o in out for sh in o["shots"]]
    plain_long = [o["id"] for o in out for sh in o["shots"] if sh["layout"] == "full" and sh["dur"] > P["max_plain"] + 0.3]
    starts = [sh["start"] for o in out for sh in o["shots"]]
    per_min = [sum(1 for t in starts if m * 60 <= t < m * 60 + 60) for m in range(int(dur // 60))]
    # v6: not a copy of a recent video's plan (same structure and nearly the same run of layouts)
    seq = [o["layout"] for o in out if o["layout"] != "full"]
    me = job.resolve().name
    import difflib
    for other, fp in sorted(fingerprints(job).items(), key=lambda kv: -kv[1].get("t", 0))[:FINGERPRINT_KEEP]:
        if other == me or fp.get("structure") != structure or len(seq) < 4:
            continue
        r_ = difflib.SequenceMatcher(None, seq, fp.get("layouts") or []).ratio()
        if r_ > SIMILAR_MAX and not __import__("os").environ.get("VA_DEV"):   # dev/ test jobs reuse one plan
            raise StepError("plan_check", f"this plan is {r_:.0%} the same as {other}'s ({structure}, layouts "
                                          f"{' > '.join(seq[:8])}): change the structure or reorder / change layouts",
                            retry=False)
    record_fingerprint(job, {"structure": structure, "layouts": seq, "recipe": {k: v for k, v in style.get("recipe", {}).items()
                                                                                  if k != "seed"}})
    write_json(job / "timeline.json", {"duration": dur, "timing_source": source, "style": a.style, "pacing": pacing,
                                       "structure": structure, "main_subject": str(plan.get("main_subject") or "").strip().lower(),
                                       "scenes": out})
    return {"scenes": len(out), "shots": n_shots, "avg_shot_s": round(avg, 2), "duration": round(dur, 2),
            "pacing": pacing, "longest_shot_s": round(max(lens), 1),
            "share_over_6s": round(sum(x for x in lens if x > 6) / dur, 3),
            "fewest_cuts_in_a_minute": min(per_min) if per_min else None,
            "montage_scenes": sum(1 for o in out if o["montage"]), "plain_shots_over_cap": plain_long,
            "text_items": sum(bool(o["pop_text"]) + len(o["texts"]) for o in out),
            "timing_source": source, "coverage": round(cover, 3)}


def cli():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    x = sp.add_parser("check-script"); x.add_argument("--job", required=True); x.add_argument("--minutes", type=float)
    x.add_argument("--voice"); x.add_argument("--speed", type=float, default=1.0)
    x = sp.add_parser("timeline"); x.add_argument("--job", required=True); x.add_argument("--style", required=True)
    a = ap.parse_args()
    return check_script(a) if a.cmd == "check-script" else timeline(a)


if __name__ == "__main__":
    main_wrap(cli)

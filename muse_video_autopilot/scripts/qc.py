"""Quality report for a finished video (v6), run after render and the visual review, before upload.

  python3 qc.py --job <dir>     -> {"pass": bool, "score": 0-100, "fails": [...], "warnings": [...], "measures": {...}}

Measures what the reviews of V0006-V0009 found by hand, so every video is checked the same way:
  pacing         plain shots over the pacing's cap, the minute with the fewest cuts
  text           share of the video with text on screen (aim 0.35-0.5), the same text effect 3 times in a row
  footage        a kind of picture 3 times in a row or more than twice in 30 s (picks.json `kind` tags)
  picture        repeated frames inside motion (stutter), black runs, the share of very dark seconds, a colour cast
  sound          loudness of the final mix (-14 LUFS)
A hard fail costs 20 points, a warning 5; the video passes with no hard fail and a score of at least 80.
Writes <job>/qc.json. Muse makes one fix round for a failing video, runs qc.py again, and writes the score to the
row's Quality column either way.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import StepError, main_wrap, probe, read_json, write_json  # noqa: E402

PASS_SCORE = 80
TEXT_RANGE = (0.30, 0.62)
MIN_CUTS = {"calm": 6, "medium": 8, "punchy": 10}
CAST_WARN, CAST_FAIL = 9.0, 15.0


def picture_scan(video):
    """one pass over a 160x90 grey copy: repeated frames inside motion, black runs, dark seconds"""
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf", "scale=160:90,format=gray", "-f", "rawvideo", "-"],
                       capture_output=True, timeout=7200)
    raw, fs = p.stdout, 160 * 90
    n = len(raw) // fs
    try:   # numpy when the computer has it (fast); plain Python otherwise
        import numpy as np
        a_ = np.frombuffer(raw[:n * fs], np.uint8).reshape(n, fs).astype(np.int16)
        means = a_.mean(1).tolist()
        maxes = a_.max(1).tolist()
        diffs = np.abs(np.diff(a_[:, ::7], axis=0)).mean(1).tolist()
    except ImportError:
        means, maxes, diffs, prev = [], [], [], None
        for i in range(n):
            fr = raw[i * fs:(i + 1) * fs]
            means.append(sum(fr) / fs)
            maxes.append(max(fr))
            if prev is not None:   # a coarse difference on every 7th pixel: enough to tell "identical" from "moving"
                diffs.append(sum(abs(fr[j] - prev[j]) for j in range(0, fs, 7)) / (fs / 7))
            prev = fr
    rep_at = [(i + 1) / 30 for i in range(1, len(diffs) - 1) if diffs[i] < 0.05 and diffs[i - 1] > 0.6 and diffs[i + 1] > 0.6]
    black, run_ = [], 0
    for i, m in enumerate(means):
        if m < 6 and maxes[i] < 40:   # black = nothing visible at all (a card on a dark frame is not black)
            run_ += 1
        else:
            if run_ >= 15 and 30 < i - run_ and i < n - 30:   # 0.5 s or more, not the fade-in / fade-out
                black.append(round((i - run_) / 30, 1))
            run_ = 0
    secs = [sum(means[k:k + 30]) / max(1, len(means[k:k + 30])) for k in range(0, n, 30)]
    return {"frames": n, "repeated_at": rep_at, "black_runs_at": black,
            "dark_share": round(sum(1 for v in secs if v < 40) / max(1, len(secs)), 3)}


def colour_cast(video):
    """mean of (R+B)/2 - G over one small frame a second: about 0 for normal footage, a grade or a warm palette
    included (V0008/V0009: -1); V0010's YUV highlight glow made it +33 (everything magenta), a green cast goes negative"""
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf", "fps=1,scale=32:18,format=rgb24", "-f",
                        "rawvideo", "-"], capture_output=True, timeout=3600)
    d = p.stdout
    n = len(d) // 3
    if not n:
        return None
    r, g, b = (sum(d[k::3]) / n for k in range(3))
    return round((r + b) / 2 - g, 1)


def lufs(video):
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(video), "-map", "0:a:0", "-af", "ebur128",
                          "-f", "null", "-"], capture_output=True, text=True, timeout=3600).stderr or ""
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", err)
    return float(m[-1]) if m else None


def run_of_three(seq):
    return [i for i in range(2, len(seq)) if seq[i] == seq[i - 1] == seq[i - 2]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    a = ap.parse_args()
    job = Path(a.job)
    video = job / "out" / "video.mp4"
    if not video.exists():
        raise StepError("qc", "out/video.mp4 missing: render first", retry=False)
    tl = read_json(job / "timeline.json")
    rep = read_json(job / "render" / "report.json", default={})
    fails, warns, m = [], [], {}
    import plan as P
    pacing = tl.get("pacing", "medium")
    cap = P.PACING.get(pacing, P.PACING["medium"])["max_plain"]
    shots = [sh for sc in tl["scenes"] for sh in sc["shots"]]
    over = [round(sh["start"], 1) for sh in shots if sh.get("layout", "full") == "full" and sh["dur"] > cap + 0.3]
    dur = tl["duration"]
    per_min = [sum(1 for sh in shots if k * 60 <= sh["start"] < k * 60 + 60) for k in range(int(dur // 60))]
    m.update(pacing=pacing, plain_over_cap=over, fewest_cuts_in_a_minute=min(per_min) if per_min else None,
             avg_shot_s=round(dur / max(1, len(shots)), 2))
    if over:
        fails.append(f"{len(over)} plain shots longer than {cap} s (at {over[:5]})")
    if per_min and min(per_min) < MIN_CUTS.get(pacing, 8):
        warns.append(f"a minute with only {min(per_min)} cuts (minute {per_min.index(min(per_min)) + 1})")

    tos = rep.get("text_on_screen")
    m["text_on_screen"] = tos
    if tos is not None and not TEXT_RANGE[0] <= tos <= TEXT_RANGE[1]:
        (fails if tos < 0.2 or tos > 0.75 else warns).append(f"text on screen {tos:.0%} (aim {TEXT_RANGE[0]:.0%}-{TEXT_RANGE[1]:.0%})")
    seq = rep.get("text_sequence") or []
    r3 = run_of_three(seq)
    m["text_effects_used"] = len(set(seq))
    if r3:
        warns.append(f"the same text effect 3 times in a row ({seq[r3[0]]})")
    if seq and len(set(seq)) < 4 and len(seq) >= 8:
        warns.append(f"only {len(set(seq))} text effects in {len(seq)} texts")

    picks = read_json(job / "picks.json", default={})
    if picks:
        import fetch_media as F
        fsh = [{"sid": f"s{int(sc['id']):04d}_{j}", "start": sh["start"]} for sc in tl["scenes"] for j, sh in enumerate(sc["shots"])]
        runs = F.subject_runs(fsh, picks, tl.get("main_subject"))
        m["subject_runs"] = runs
        tagged = sum(1 for p_ in picks.values() if p_.get("kind"))
        m["subject_tagged"] = f"{tagged}/{len(picks)}"
        if runs:
            warns.append("one kind of picture repeated: " + "; ".join(runs[:3]))
        if tagged < 0.8 * len(picks):
            warns.append(f"only {tagged} of {len(picks)} picks have a subject kind")

    pic = picture_scan(video)
    # stutter counts only inside full-frame footage shots: on cards, collages and kinetic type most of the frame is
    # still by design, and a nearly-still frame there is not a repeated one (found testing v6)
    full = [(sh["start"] + 0.2, sh["end"] - 0.2) for sh in shots if sh.get("layout", "full") == "full"]
    reps = [t for t in pic.pop("repeated_at") if any(a_ <= t < b_ for a_, b_ in full)]
    full_min = sum(b_ - a_ for a_, b_ in full) / 60
    pic["repeated_per_min"] = round(len(reps) / max(1e-6, full_min), 1)
    pic["repeated_at"] = [round(t, 1) for t in reps[:10]]
    m.update(pic)
    if pic["repeated_per_min"] > 6:
        fails.append(f"stutter: {pic['repeated_per_min']} repeated frames a minute")
    if pic["black_runs_at"]:
        fails.append(f"black picture at {pic['black_runs_at'][:5]} s")
    if pic["dark_share"] > 0.15:
        warns.append(f"{pic['dark_share']:.0%} of the video is very dark")

    cast = colour_cast(video)
    m["colour_cast"] = cast
    if cast is not None and abs(cast) > CAST_FAIL:
        fails.append(f"colour cast {cast:+.0f} ({'magenta' if cast > 0 else 'green'}): the picture is tinted from end to end")
    elif cast is not None and abs(cast) > CAST_WARN:
        warns.append(f"colour cast {cast:+.0f} ({'magenta' if cast > 0 else 'green'})")

    loud = lufs(video)
    m["lufs"] = loud
    if loud is None or abs(loud + 14) > 1.0:
        fails.append(f"loudness {loud} LUFS (needs -14 +-1)")
    info = probe(video)
    if abs(info["duration"] - dur) > 1.0:
        fails.append(f"length {info['duration']:.1f} s vs voice {dur:.1f} s")

    score = max(0, 100 - 20 * len(fails) - 5 * len(warns))
    res = {"pass": not fails and score >= PASS_SCORE, "score": score, "fails": fails, "warnings": warns, "measures": m}
    write_json(job / "qc.json", res)
    return res


if __name__ == "__main__":
    main_wrap(main)

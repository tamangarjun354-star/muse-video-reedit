"""AI33 (api.ai33.pro): preflight, text-to-speech, speech-to-text, AI image, music.

  python3 ai33.py preflight --voice <prefixed voice id>
  python3 ai33.py tts   --job <job dir> --voice <id> [--speed 1]
  python3 ai33.py stt   --job <job dir>                 (voice.mp3 -> script.txt, for audio-only rows)
  python3 ai33.py image --job <job dir> --prompt "..." --out media/s012.png
  python3 ai33.py music --job <job dir> --prompt "..."  (-> music.mp3, instrumental)
  python3 ai33.py sfx-library --work <WORK dir>          (AI33 sound effects, made once per account)

Every create call stores its task_id in <job>/state/ before polling, so a run that restarts
polls the same task again instead of paying for a new one. The raw task JSON is saved
next to it (state/*_task.json): the first live run is how the result field names get verified.
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import StepError, download, http, log, main_wrap, multipart, probe, read_json, write_json  # noqa: E402

API = "https://api.ai33.pro"
AUTH = "custom.ai33"
PREFIXES = ("elevenlabs_", "minimax_", "clone_", "edge_", "kokoro_", "vbee_", "fishaudio_")


def api(path, step, **kw):
    return http(API + path, step, auth=AUTH, **kw)


def unwrap(resp):
    if isinstance(resp, dict) and isinstance(resp.get("data"), dict) and "status" in resp["data"]:
        return resp["data"]
    return resp


def find_url(obj, *want):
    """First http(s) URL in obj whose key contains one of `want` (searches nested dicts/lists)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str) and v.startswith("http") and any(w in k.lower() for w in want):
                return v
        for v in obj.values():
            u = find_url(v, *want)
            if u:
                return u
    elif isinstance(obj, list):
        for v in obj:
            u = find_url(v, *want)
            if u:
                return u
    return None


def poll(task_id, step, v3=False, max_minutes=120, every=6):
    path = f"/v3/task/{task_id}" if v3 else f"/v1/task/{task_id}"
    t0 = time.time()
    last_progress = None
    while True:
        t = unwrap(api(path, step))
        status = (t or {}).get("status")
        if status == "done":
            return t
        if status == "error":
            raise StepError(step, f"AI33 task {task_id} failed: {t.get('error_message') or 'no message'}")
        if t.get("progress") != last_progress:
            last_progress = t.get("progress")
            log(f"{step}: task {task_id[:8]} {status} {last_progress}%")
        if time.time() - t0 > max_minutes * 60:
            raise StepError(step, f"AI33 task {task_id} still '{status}' after {max_minutes} min")
        time.sleep(every)


def submit_once(job, kind, create):
    """Return a task_id for `kind`, re-using a stored one (no double charge after a restart)."""
    st = Path(job) / "state" / f"ai33_{kind}.json"
    saved = read_json(st, default={})
    if saved.get("task_id") and time.time() - saved.get("at", 0) < 48 * 3600:
        log(f"{kind}: re-using task {saved['task_id']}")
        return saved["task_id"]
    resp = create()
    tid = (resp or {}).get("task_id") or ((resp or {}).get("data") or {}).get("task_id")
    if not (resp or {}).get("success", True) or not tid:
        raise StepError(kind, f"AI33 did not accept the request: {json.dumps(resp)[:300]}")
    write_json(st, {"task_id": tid, "at": time.time()})
    return tid


def forget(job, kind):
    (Path(job) / "state" / f"ai33_{kind}.json").unlink(missing_ok=True)


# ---------- commands ----------

def norm_voice(v):
    """the voice ID as AI33 wants it. A bare ElevenLabs ID (20 letters/digits, as copied from
    ElevenLabs) gets its elevenlabs_ prefix, so a row with just the ID still works."""
    v = (v or "").strip()
    if re.fullmatch(r"[A-Za-z0-9]{20}", v):
        return "elevenlabs_" + v
    return v


def preflight(a):
    if not a.voice or not a.voice.startswith(PREFIXES):
        raise StepError("voice", f"voice id '{a.voice}' must start with one of: {', '.join(PREFIXES)}", retry=False)
    api("/v1/health-check", "health")
    credits = api("/v1/credits", "credits")
    provider = a.voice.split("_", 1)[0]
    bare = a.voice.split("_", 1)[1]
    found = False
    try:
        res = api(f"/v3/voices?provider={provider}&search={bare}&page_size=100", "voice")
        found = any(v.get("voice_id") == a.voice for v in (res or {}).get("data", []))
    except StepError as e:
        log(f"voice lookup failed ({e.msg}), will rely on the TTS call")
    return {"credits": credits, "voice": a.voice, "voice_found": found,
            "note": "" if found else "voice not found by search: TTS will confirm it (a wrong id fails there)"}


def remember_pace(job, voice, speed, wpm, words):
    """Learn how fast this voice really reads (seen live: George read 151-171 wpm, not the 150
    the planner assumed, so a 20-minute script came out at 16 minutes). plan.py check-script
    --voice uses it to size the next script. Weighted by words, so long scripts count more."""
    p = job.parent.parent / "voice_pace.json"
    data = read_json(p, default={})
    k = f"{voice}@{float(speed):g}"
    old = data.get(k, {"wpm": 0, "words": 0})
    total = old["words"] + words
    data[k] = {"wpm": round((old["wpm"] * old["words"] + wpm * words) / total, 1), "words": total}
    write_json(p, data)
    return data[k]["wpm"]


def tts(a):
    job = Path(a.job)
    text = (job / "script.txt").read_text(encoding="utf-8").strip()
    if len(text.split()) < 20:
        raise StepError("tts", "script.txt has fewer than 20 words", retry=False)

    def create():
        body, ctype = multipart({"text": text, "voice_id": a.voice, "speed": str(a.speed),
                                 "with_transcript": "true", "file_name": job.name + "_voice"})
        return api("/v3/text-to-speech", "tts", method="POST", data=body, headers={"Content-Type": ctype}, timeout=180)

    tid = submit_once(job, "tts", create)
    task = poll(tid, "tts", max_minutes=max(30, len(text) // 2000))
    write_json(job / "state" / "ai33_tts_task.json", task)
    md = task.get("metadata") or {}
    # verified on the first live run (2026-11-28): metadata.audio_url = audio, metadata.srt_url / json_url = transcript
    url = md.get("audio_url") or task.get("output_uri")
    if not url:
        raise StepError("tts", "task done but no metadata.audio_url (see state/ai33_tts_task.json)", retry=False)
    download(url, job / "voice.mp3", "tts")
    p = probe(job / "voice.mp3")
    if not p["has_audio"] or p["duration"] < 5:
        forget(job, "tts")
        raise StepError("tts", f"voice.mp3 is not valid audio (duration {p['duration']:.1f}s)")
    tr = md.get("srt_url") or md.get("json_url")
    tr_file = None
    if tr:
        ext = ".srt" if tr == md.get("srt_url") else ".json"
        try:
            tr_file = str(download(tr, job / f"transcript{ext}", "tts"))
        except StepError as e:
            log(f"transcript download failed, timing falls back to word counts: {e.msg}")
    words = len(text.split())
    wpm = words / (p["duration"] / 60)
    pace = remember_pace(job, a.voice, a.speed, wpm, words)
    return {"pace_learned": pace, "audio": str(job / "voice.mp3"), "duration": round(p["duration"], 2), "words": words,
            "words_per_minute": round(wpm), "transcript": tr_file, "credit_cost": task.get("credit_cost")}


def _words(t):
    import re
    return re.findall(r"[\w\u0300-\u036f\u0483-\u0489\u0900-\u0963\u0966-\u097f'’]+", str(t).lower())


def script_match(script, heard):
    """share of the script's words that the voice says, in order (0-1)"""
    import difflib
    a, b = _words(script), _words(heard)
    if not a or not b:
        return 0.0
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return sum(m.size for m in sm.get_matching_blocks()) / max(len(a), len(b))


def stt(a):
    job = Path(a.job)
    audio = job / "voice.mp3"
    p = probe(audio)
    if not p["has_audio"]:
        raise StepError("stt", "voice.mp3 has no audio stream", retry=False)

    def create():
        body, ctype = multipart({}, {"file": ("voice.mp3", audio.read_bytes(), "audio/mpeg")})
        return api("/v1/task/speech-to-text", "stt", method="POST", data=body, headers={"Content-Type": ctype}, timeout=600)

    tid = submit_once(job, "stt", create)
    task = poll(tid, "stt", max_minutes=60)
    write_json(job / "state" / "ai33_stt_task.json", task)
    md = task.get("metadata") or {}
    cand = md.get("text") or task.get("text")
    text = cand if isinstance(cand, str) else None
    if task.get("text_truncated"):
        text = (api(f"/v1/task/{tid}/full", "stt") or {}).get("text") or text
    if not text:
        u = find_url(md, "text", "transcript", "json", "srt", "output")
        if u:
            raw = http(u, "stt", want="bytes").decode("utf-8", "replace")
            try:
                j = json.loads(raw)
                text = j.get("text") if isinstance(j, dict) else None
            except ValueError:
                text = "\n".join(l for l in raw.splitlines() if l.strip() and not l.strip().isdigit() and "-->" not in l)
    # timings, so on-screen text lands on the spoken word with the user's own audio too
    timing = None
    for key, name in (("srt_url", "transcript.srt"), ("json_url", "transcript.json")):
        if md.get(key) and not timing:
            try:
                download(md[key], job / name, "stt")
                timing = name
            except StepError as e:
                log(f"stt {key} download failed: {e.msg}")
    if not timing:
        for holder in (md, task):
            for key in ("words", "segments", "chunks", "alignment"):
                if isinstance(holder.get(key), list) and holder[key] and isinstance(holder[key][0], dict):
                    write_json(job / "transcript.json", {"segments" if key == "segments" else "words": holder[key]})
                    timing = "transcript.json"
                    break
            if timing:
                break
    keep = a.keep_script and (job / "script.txt").exists()
    match = None
    if keep and text and len(text.split()) >= 20:
        # v6.1: the given script must be what the voice says, or every text and caption lands at the wrong moment
        match = script_match((job / "script.txt").read_text(encoding="utf-8", errors="replace"), text)
        if match < 0.75:
            log(f"the row's Script matches only {match:.0%} of what the voice says: using the voice's own words")
            (job / "script_given.txt").write_text((job / "script.txt").read_text(encoding="utf-8"), encoding="utf-8")
            keep = False
    if not keep:
        if not text or len(text.split()) < 20:
            raise StepError("stt", "speech-to-text returned no usable text (see state/ai33_stt_task.json)", retry=False)
        (job / "script.txt").write_text(text.strip() + "\n", encoding="utf-8")
    return {"script": str(job / "script.txt"), "kept_user_script": bool(keep),
            "script_match": None if match is None else round(match, 3),
            "script_mismatch": match is not None and match < 0.75,
            "words": len((job / "script.txt").read_text(encoding="utf-8").split()), "duration": round(p["duration"], 2),
            "timing": timing or "none (scenes will be timed by word count)", "stt_fields": sorted(md.keys())}


def image(a):
    job = Path(a.job)
    out = job / a.out
    if out.exists():
        return {"image": str(out), "reused": True}
    kind = "img_" + out.stem

    def create():
        body = json.dumps({"prompt": a.prompt[:4900], "resolution": "1K", "aspect_ratio": "16:9",
                           "generations_count": 1}).encode()
        return api("/v3/image", "ai_image", method="POST", data=body, headers={"Content-Type": "application/json"})

    tid = submit_once(job, kind, create)
    task = poll(tid, "ai_image", v3=True, max_minutes=20, every=5)
    imgs = ((task.get("metadata") or {}).get("result_images") or [])
    if not imgs or not imgs[0].get("imageUrl"):
        raise StepError("ai_image", f"image task done without result_images: {json.dumps(task)[:300]}")
    download(imgs[0]["imageUrl"], out, "ai_image")
    probe(out)
    return {"image": str(out)}


def music(a):
    job = Path(a.job)
    out = job / "music.mp3"
    if out.exists():
        return {"music": str(out), "reused": True}

    def create():
        body = json.dumps({"create_mode": "simple", "gpt_description_prompt": a.prompt[:500],
                           "make_instrumental": True}).encode()
        return api("/v1s/task/music-generation", "music", method="POST", data=body, headers={"Content-Type": "application/json"})

    tid = submit_once(job, "music", create)
    task = poll(tid, "music", max_minutes=20, every=8)
    write_json(job / "state" / "ai33_music_task.json", task)
    url = (task.get("metadata") or {}).get("audio_url") or task.get("output_uri")
    if not url:
        raise StepError("music", "music task done without audio_url", retry=False)
    download(url, out, "music")
    p = probe(out)
    if not p["has_audio"]:
        raise StepError("music", "music.mp3 has no audio")
    return {"music": str(out), "duration": round(p["duration"], 1)}


def sfx_library(a):
    """Make the AI33 versions of the sound-effect library once (WORK/sfx_ai33/<name>.mp3).
    Existing valid files are kept; a failed sound is skipped (the built-in one is used instead)."""
    from fx import AI33_PROMPTS, BUILTIN
    out_dir = Path(a.work) / "sfx_ai33"
    out_dir.mkdir(parents=True, exist_ok=True)
    made, kept, failed = [], [], {}
    for name, prompt in AI33_PROMPTS.items():
        dest = out_dir / f"{name}.mp3"
        if dest.exists():
            try:
                if probe(dest)["has_audio"]:
                    kept.append(name)
                    continue
            except StepError:
                pass
        secs = max(0.5, min(3.0, BUILTIN[name][0]))
        try:
            def create():
                body = json.dumps({"text": prompt, "duration_seconds": secs, "prompt_influence": 0.5,
                                   "model_id": "eleven_text_to_sound_v2"}).encode()
                return api("/v1/task/sound-effect", "sfx", method="POST", data=body, headers={"Content-Type": "application/json"})
            tid = submit_once(out_dir, f"sfx_{name}", create)
            task = poll(tid, "sfx", max_minutes=10, every=5)
            write_json(out_dir / "state" / f"sfx_{name}_task.json", task)
            url = (task.get("metadata") or {}).get("audio_url") or task.get("output_uri")
            if not url:
                raise StepError("sfx", "no audio_url in result (see state/)")
            download(url, dest, "sfx", max_mb=10)
            if not probe(dest)["has_audio"]:
                raise StepError("sfx", "not audio")
            made.append(name)
        except StepError as e:
            dest.unlink(missing_ok=True)
            failed[name] = e.msg
    return {"made": made, "kept": kept, "failed": failed, "dir": str(out_dir)}


def cli():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    x = sp.add_parser("sfx-library"); x.add_argument("--work", required=True)
    x = sp.add_parser("preflight"); x.add_argument("--voice", required=True)
    x = sp.add_parser("tts"); x.add_argument("--job", required=True); x.add_argument("--voice", required=True)
    x.add_argument("--speed", type=float, default=1.0)
    x = sp.add_parser("stt"); x.add_argument("--job", required=True)
    x.add_argument("--keep-script", action="store_true", help="the user gave the script: only get timings, keep script.txt")
    x = sp.add_parser("image"); x.add_argument("--job", required=True); x.add_argument("--prompt", required=True)
    x.add_argument("--out", required=True)
    x = sp.add_parser("music"); x.add_argument("--job", required=True); x.add_argument("--prompt", required=True)
    a = ap.parse_args()
    if getattr(a, "voice", None):
        a.voice = norm_voice(a.voice)
    if a.cmd == "tts" and not 0.5 <= a.speed <= 1.5:
        raise StepError("tts", "speed must be 0.5-1.5", retry=False)
    return {"preflight": preflight, "tts": tts, "stt": stt, "image": image, "music": music,
            "sfx-library": sfx_library}[a.cmd](a)


if __name__ == "__main__":
    main_wrap(cli)

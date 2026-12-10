"""Make a background music bed with no service and no internet (v6.0.3): the last music fallback, so a video
whose row asks for music never comes out silent.

  python3 music_gen.py --job <dir> [--mood 0-4] [--seconds N] [--out music.mp3]
      -> {"file", "mood", "key", "bpm", "seconds"}

Found live: rows with Music = muse got no music at all (Muse has no music tool), and an AI33 music failure left
a video silent. Order of preference (pipeline.md "Music"): the user's music folder, AI33, then this.

It is a soft documentary underscore, built note by note from a seeded chord progression: a pad (detuned
additive voices, slow attack), a bass, a plucked arpeggio and, for the pulse moods, a soft kick and tick. Every
8 bars the arrangement changes (layers in and out, arpeggio density, a pad-only breakdown), so a 30-minute video
doesn't loop one phrase. render.py levels it 20 dB under the voice like any other track. The seed is the job
name, so a re-render keeps the same music; the mood follows the video's recipe (music_mood) unless --mood.
"""
import argparse
import hashlib
import random
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import StepError, log, main_wrap, probe, read_json, run  # noqa: E402

SR = 32000
RELEASE = 3.0   # seconds a chord rings into the next one

# progressions as scale degrees (0 = tonic) of a major or minor key; chord = degree, degree+2, degree+4
MOODS = [
    {"name": "warm", "scale": "major", "bpm": 72, "prog": [[0, 4, 5, 3], [0, 5, 3, 4], [3, 0, 4, 5]],
     "layers": {"pad": 1.0, "bass": 0.7, "arp": 0.5, "kick": 0.0}, "arp_div": 2},
    {"name": "pulse", "scale": "minor", "bpm": 90, "prog": [[5, 3, 0, 4], [0, 5, 2, 6], [5, 6, 0, 0]],
     "layers": {"pad": 0.8, "bass": 0.8, "arp": 0.55, "kick": 0.45}, "arp_div": 2},
    {"name": "atmospheric", "scale": "minor", "bpm": 60, "prog": [[0, 5, 2, 6], [0, 3, 5, 4], [5, 3, 0, 6]],
     "layers": {"pad": 1.0, "bass": 0.6, "arp": 0.3, "kick": 0.0}, "arp_div": 1},
    {"name": "investigative", "scale": "minor", "bpm": 84, "prog": [[0, 3, 5, 4], [0, 6, 5, 4], [0, 3, 0, 4]],
     "layers": {"pad": 0.6, "bass": 0.8, "arp": 0.7, "kick": 0.3}, "arp_div": 2},
    {"name": "gentle", "scale": "major", "bpm": 66, "prog": [[0, 3, 5, 4], [0, 4, 3, 3], [5, 3, 0, 4]],
     "layers": {"pad": 0.9, "bass": 0.6, "arp": 0.6, "kick": 0.0}, "arp_div": 1},
]
SCALES = {"major": [0, 2, 4, 5, 7, 9, 11], "minor": [0, 2, 3, 5, 7, 8, 10]}
KEYS = {"C": 48, "D": 50, "Eb": 51, "E": 52, "F": 53, "G": 55, "A": 57, "Bb": 58}   # MIDI note of the bass tonic


def midi_hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def chord_notes(root_midi, scale, degree):
    sc = SCALES[scale]
    out = []
    for step in (0, 2, 4):
        d = degree + step
        out.append(root_midi + 12 * (d // 7) + sc[d % 7])
    return out


def main():
    try:
        import numpy as np
    except ImportError:
        raise StepError("music_gen", "numpy is not installed (pip install numpy)", retry=False)

    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--mood", type=int, default=None)
    ap.add_argument("--seconds", type=float, default=None)
    ap.add_argument("--out", default="music.mp3")
    a = ap.parse_args()
    job = Path(a.job)
    seconds = a.seconds or probe(job / "voice.mp3")["duration"] + 4
    seed = int(hashlib.md5(job.resolve().name.encode()).hexdigest()[:8], 16)
    rnd = random.Random(seed)
    mood_i = a.mood if a.mood is not None else (read_json(job / "recipe.json", default={}).get("music_mood"))
    if not isinstance(mood_i, int):
        mood_i = rnd.randrange(len(MOODS))
    mood = MOODS[mood_i % len(MOODS)]
    key = rnd.choice(sorted(KEYS))
    root = KEYS[key]
    bpm = mood["bpm"] + rnd.choice([-4, -2, 0, 2, 4])
    beat = 60.0 / bpm
    bar = 4 * beat
    nr = int(RELEASE * SR)

    def additive(f, n, harmonics, decay=None, detune=0.0):
        t = np.arange(n) / SR
        sig = np.zeros(n)
        for h in range(1, harmonics + 1):
            amp = 1.0 / h ** 1.6
            env = np.exp(-t * decay * h) if decay else 1.0
            sig += amp * env * np.sin(2 * np.pi * f * h * (1 + detune) * t + rnd.random() * 6.28)
        return sig

    def adsr(n, attack, release_from):
        e = np.ones(n)
        na = max(1, int(attack * SR))
        e[:na] = np.linspace(0, 1, na) ** 2
        rf = int(release_from * SR)
        if rf < n:
            e[rf:] *= np.linspace(1, 0, n - rf) ** 2
        return e

    tmp = job / "render" / "music_gen.wav"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    carry = np.zeros((nr, 2))
    t_done, bar_i = 0.0, 0
    prog = rnd.choice(mood["prog"])
    section = {}
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        while t_done < seconds:
            if bar_i % 8 == 0:   # a new section: change the arrangement, sometimes the progression
                if bar_i and rnd.random() < 0.35:
                    prog = rnd.choice(mood["prog"])
                breakdown = bar_i > 0 and rnd.random() < 0.18
                section = {k: (v if not breakdown or k == "pad" else 0.0) * rnd.uniform(0.75, 1.0)
                           for k, v in mood["layers"].items()}
                if not breakdown and rnd.random() < 0.3:
                    section["arp"] = 0.0
                arp_div = mood["arp_div"] * (2 if rnd.random() < 0.3 else 1)
                if bar_i == 0:   # the opening: pad and bass only, the rest comes in at bar 8
                    section["arp"] = section["kick"] = 0.0
            n_bar = int(bar * SR)
            buf = np.zeros((n_bar + nr, 2))
            deg = prog[bar_i % len(prog)]
            notes = chord_notes(root + 12, mood["scale"], deg)
            # pad: three notes, two slightly detuned voices each, panned apart
            if section["pad"]:
                for m in notes:
                    for ch, det in ((0, -0.0025), (1, 0.0025)):
                        v = additive(midi_hz(m), n_bar + nr, 5, detune=det) * adsr(n_bar + nr, 1.2, bar)
                        buf[:, ch] += 0.09 * section["pad"] * v
            # bass: the chord's root, an octave down
            if section["bass"]:
                b = additive(midi_hz(notes[0] - 12), n_bar + nr, 3) * adsr(n_bar + nr, 0.08, bar - 0.2)
                buf += (0.16 * section["bass"] * b)[:, None]
            # arpeggio: chord notes an octave up, plucked
            if section["arp"]:
                step = beat / arp_div
                pattern = [0, 1, 2, 1] if rnd.random() < 0.5 else [0, 2, 1, 2]
                k = 0
                while k * step < bar - 0.01:
                    m = notes[pattern[k % 4]] + 12
                    s0 = int(k * step * SR)
                    ln = min(int(1.6 * SR), n_bar + nr - s0)
                    v = additive(midi_hz(m), ln, 4, decay=2.2) * adsr(ln, 0.005, ln / SR)
                    pan = 0.35 if k % 2 else 0.65
                    buf[s0:s0 + ln, 0] += 0.07 * section["arp"] * v * (1 - pan) * 2
                    buf[s0:s0 + ln, 1] += 0.07 * section["arp"] * v * pan * 2
                    k += 1
            # a soft kick on beats 1 and 3 and a quiet tick on the off-beats
            if section["kick"]:
                for bt in range(4):
                    s0 = int(bt * beat * SR)
                    if bt % 2 == 0:
                        ln = int(0.35 * SR)
                        t = np.arange(ln) / SR
                        kick = np.sin(2 * np.pi * (45 + 70 * np.exp(-t * 25)) * t) * np.exp(-t * 9)
                        buf[s0:s0 + ln] += (0.22 * section["kick"] * kick)[:, None]
                    s1 = int((bt + 0.5) * beat * SR)
                    ln = int(0.05 * SR)
                    tick = np.random.default_rng(seed + bar_i * 4 + bt).standard_normal(ln) * np.exp(-np.arange(ln) / SR * 90)
                    tick = np.diff(tick, prepend=0)   # crude high-pass: a tick, not a hiss
                    buf[s1:s1 + ln] += (0.025 * section["kick"] * tick)[:, None]
            buf[:nr] += carry
            out = buf[:n_bar]
            carry = buf[n_bar:n_bar + nr].copy()
            pcm = np.clip(out * 32767 * 0.9, -32767, 32767).astype("<i2")
            w.writeframes(pcm.tobytes())
            t_done += bar
            bar_i += 1
    dest = job / a.out
    fade_out = max(0.0, seconds - 5)
    run(["ffmpeg", "-y", "-v", "error", "-i", str(tmp), "-t", f"{seconds:.2f}", "-af",
         f"aecho=0.8:0.6:70|130:0.22|0.15,lowpass=f=9500,afade=t=in:d=3,afade=t=out:st={fade_out:.2f}:d=5,"
         "aresample=44100", "-c:a", "libmp3lame", "-b:a", "192k", str(dest)], "music_gen", timeout=3600)
    tmp.unlink(missing_ok=True)
    log(f"music_gen: {mood['name']} in {key}, {bpm} bpm, {seconds:.0f} s")
    return {"file": str(dest), "mood": mood["name"], "key": key, "bpm": bpm, "seconds": round(seconds, 1)}


if __name__ == "__main__":
    main_wrap(main)

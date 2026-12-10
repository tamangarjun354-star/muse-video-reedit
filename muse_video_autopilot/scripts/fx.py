"""Effects that are not text: light leaks / film burns, the sound-effect library, the SFX track.

Light leaks and burns are drawn procedurally (warm moving blobs) and overlaid across cuts.
Sound effects: a built-in library synthesised with ffmpeg (always available, no API), or
AI33-made versions when Settings.sfx_source = ai33 (made once, cached in $WORK/sfx_ai33/).
"""
import math
import random
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import StepError, log, probe, run  # noqa: E402

FPS = 30

# ---------- light leak / film burn ----------

def leak_frames(out_dir, kind="light_leak", seconds=0.9, palette=None, seed=7):
    """Writes RGBA frames + list.ffconcat; returns the list path. Cached by folder."""
    out_dir = Path(out_dir)
    lst = out_dir / "list.ffconcat"
    if lst.exists():
        return lst
    out_dir.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(seed)
    pal = palette or ([(255, 150, 40), (255, 90, 30), (255, 210, 120)] if kind == "light_leak"
                      else [(255, 120, 20), (255, 60, 10), (255, 240, 200)])
    n = int(seconds * FPS)
    blobs = [(rnd.uniform(-0.3, 0.6), rnd.uniform(0.1, 0.9), rnd.uniform(0.25, 0.55), rnd.choice(pal), rnd.uniform(0.6, 1.4))
             for _ in range(4 if kind == "light_leak" else 6)]
    sw, sh = 96, 54
    lines = ["ffconcat version 1.0"]
    for i in range(n):
        p = i / max(1, n - 1)
        env = math.sin(math.pi * p) ** (1.2 if kind == "light_leak" else 0.8)
        peak = 0.75 if kind == "light_leak" else 0.95
        img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        px = img.load()
        for y in range(sh):
            for x in range(sw):
                r = g = b = a = 0.0
                for bx, by, rad, col, spd in blobs:
                    cx = (bx + p * 0.5 * spd) * sw
                    cy = by * sh
                    d2 = ((x - cx) / (rad * sw)) ** 2 + ((y - cy) / (rad * sh * 1.6)) ** 2
                    w = math.exp(-d2 * 2.2)
                    r += col[0] * w; g += col[1] * w; b += col[2] * w; a += w
                if a > 0.001:
                    al = min(1.0, a) * env * peak
                    px[x, y] = (min(255, int(r / a)), min(255, int(g / a)), min(255, int(b / a)), int(255 * al))
        img = img.resize((960, 540), Image.BICUBIC).filter(ImageFilter.GaussianBlur(6))
        fn = f"l{i:03d}.png"
        img.save(out_dir / fn, compress_level=1)
        lines += [f"file '{fn}'", f"duration {1 / FPS:.6f}"]
    lines.append(f"file 'l{n - 1:03d}.png'")
    lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lst


# ---------- sound effects ----------

# name -> (seconds, aevalsrc expression, extra filters)
BUILTIN = {
    "whoosh": (0.5, "(random(0)*2-1)*pow(sin(PI*t/0.5),3)", "highpass=f=400,lowpass=f=5000,volume=1.6"),
    "whoosh_soft": (0.8, "(random(0)*2-1)*pow(sin(PI*t/0.8),2)", "lowpass=f=1800,highpass=f=150,volume=1.1"),
    "swipe": (0.3, "(random(0)*2-1)*pow(sin(PI*t/0.3),2)", "highpass=f=1200,lowpass=f=7000,volume=0.9"),
    "hit": (1.1, "0.95*sin(2*PI*52*t)*exp(-5*t)+0.5*(random(0)*2-1)*exp(-28*t)", "lowpass=f=2500,volume=1.4"),
    "hit_soft": (0.7, "0.8*sin(2*PI*68*t)*exp(-8*t)+0.2*(random(0)*2-1)*exp(-35*t)", "lowpass=f=1500"),
    "pop": (0.18, "0.8*sin(2*PI*(500+1800*t)*t)*exp(-22*t)", "highpass=f=200"),
    "tick": (0.8, "if(lt(mod(t,0.055),0.004),(random(0)*2-1)*0.8,0)*(1-t/0.8)", "highpass=f=2500"),
    "type": (0.7, "if(lt(mod(t*13+0.4*sin(t*31),1),0.06),(random(0)*2-1)*0.7,0)", "bandpass=f=3000:width_type=h:w=3000"),
    "glitch": (0.28, "(random(0)*2-1)*if(lt(mod(floor(t*70),3),1),0.9,0.15)", "acrusher=bits=6:samples=12,highpass=f=300"),
    "flash": (0.4, "(random(0)*2-1)*exp(-14*t)*0.7+0.25*sin(2*PI*2600*t)*exp(-9*t)", "highpass=f=1800"),
    "riser": (1.6, "((random(0)*2-1)*0.5+0.5*sin(2*PI*(180+700*t/1.6)*t))*pow(t/1.6,2)", "highpass=f=150,lowpass=f=6000"),
    "paper": (0.3, "(random(0)*2-1)*pow(sin(PI*t/0.3),2)*(0.6+0.4*sin(2*PI*45*t))", "bandpass=f=4000:width_type=h:w=4000"),
}

AI33_PROMPTS = {
    "whoosh": "fast cinematic whoosh transition, clean, short",
    "whoosh_soft": "soft airy whoosh transition, gentle, cinematic",
    "swipe": "quick subtle UI swipe swoosh",
    "hit": "deep cinematic impact hit with sub boom",
    "hit_soft": "soft low cinematic thump",
    "pop": "soft clean UI pop",
    "tick": "fast mechanical counter ticking clicks",
    "type": "old typewriter typing a short burst",
    "glitch": "short digital glitch stutter",
    "flash": "camera flash pop with a bright shimmer",
    "riser": "short cinematic tension riser swell",
    "paper": "paper page swish",
}


def builtin_sfx(dest_dir):
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    for name, (secs, expr, filt) in BUILTIN.items():
        out = dest / f"{name}.wav"
        if out.exists():
            continue
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=48000:d={secs}",
             "-af", f"{filt},afade=t=out:st={max(0, secs - 0.05)}:d=0.05,alimiter=limit=0.9", "-ac", "1", str(out)],
            "sfx_builtin", timeout=120)
    return dest


def sfx_library(work_dir, source="builtin"):
    """-> {name: path}. ai33 sounds are used where they exist, built-in ones fill the gaps."""
    lib = {p.stem: p for p in builtin_sfx(Path(work_dir) / "sfx_builtin").glob("*.wav")}
    if source == "ai33":
        for p in (Path(work_dir) / "sfx_ai33").glob("*.mp3"):
            try:
                if probe(p)["has_audio"]:
                    lib[p.stem] = p
            except StepError:
                pass
    return lib


def build_sfx_track(events, lib, duration, out_wav, tmp_dir):
    """events: [(t, name, gain_db)]. Mixed in 60 s windows, assembled as two interleaved
    tracks (even/odd windows) so sounds crossing a window edge are never cut."""
    tmp = Path(tmp_dir)
    tmp.mkdir(parents=True, exist_ok=True)
    WIN, TAIL = 60.0, 3.0
    nwin = max(1, math.ceil(duration / WIN))
    chunks = []
    for k in range(nwin):
        evs = [e for e in events if k * WIN <= e[0] < (k + 1) * WIN and e[1] in lib]
        out = tmp / f"w{k:04d}.wav"
        length = WIN + TAIL
        if not evs:
            run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=mono", "-t", str(length), str(out)],
                "sfx_track", timeout=120)
        else:
            cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=mono:d={length}"]
            fc, labels = [], ["[0:a]"]
            for i, (t, name, gain) in enumerate(evs[:120], 1):
                cmd += ["-i", str(lib[name])]
                ms = int((t - k * WIN) * 1000)
                rv = random.Random(int(t * 1000))   # v6: the same sound never plays exactly the same way twice
                rate, dv = rv.uniform(0.92, 1.08), rv.uniform(-1.5, 1.0)
                fc.append(f"[{i}:a]aresample=48000,asetrate={int(48000 * rate)},aresample=48000,"
                          f"aformat=channel_layouts=mono,volume={gain + dv:.2f}dB,adelay={ms}[e{i}]")
                labels.append(f"[e{i}]")
            fc.append("".join(labels) + f"amix=inputs={len(labels)}:duration=first:dropout_transition=0:normalize=0,"
                                        f"atrim=0:{length}[m]")
            cmd += ["-filter_complex", ";".join(fc), "-map", "[m]", "-ac", "1", str(out)]
            run(cmd, "sfx_track", timeout=600)
        chunks.append(out)

    def track(parity, name):
        lst = tmp / f"{name}.txt"
        lines = []
        if parity == 1:
            lines.append(f"file '{_silence(tmp, WIN).name}'")
        for k in range(parity, nwin, 2):
            lines.append(f"file '{chunks[k].name}'")
            lines.append(f"file '{_silence(tmp, WIN - TAIL).name}'")   # pad the slot to 2 windows
        lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
        o = tmp / f"{name}.wav"
        run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(o)], "sfx_track", timeout=600)
        return o

    even = track(0, "even")
    if nwin > 1:
        odd = track(1, "odd")
        run(["ffmpeg", "-y", "-v", "error", "-i", str(even), "-i", str(odd), "-filter_complex",
             f"amix=inputs=2:duration=longest:normalize=0,atrim=0:{duration:.3f}", "-ac", "1", str(out_wav)], "sfx_track", timeout=900)
    else:
        run(["ffmpeg", "-y", "-v", "error", "-i", str(even), "-af", f"atrim=0:{duration:.3f}", str(out_wav)], "sfx_track", timeout=300)
    return Path(out_wav)


def _silence(tmp, secs):
    p = Path(tmp) / f"sil_{int(secs * 1000)}.wav"
    if not p.exists():
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", f"{secs:.3f}", str(p)],
            "sfx_track", timeout=60)
    return p


# ---------- v6: shape transitions and overlays ----------
# Until v5 every cut was a cut, fade, flash, whip, zoom punch, glitch, light leak or film burn, always drawn the
# same way. Shape transitions close the outgoing shot into the video's dark colour and open the next one out of
# it (each shot is rendered on its own, so the two halves meet at the cut). Drawn once per job, 960x540, scaled up.

SHAPES = ("iris", "wipe_diag", "bars", "brush")


def shape_frames(out_dir, kind, color, half, seconds=0.36, seed=3):
    """half 'out': the picture is covered by the end; 'in': it is uncovered from the start. -> list.ffconcat"""
    out_dir = Path(out_dir)
    lst = out_dir / "list.ffconcat"
    if lst.exists():
        return lst
    out_dir.mkdir(parents=True, exist_ok=True)
    from PIL import ImageDraw
    sw, sh = 960, 540
    n = max(2, int(seconds * FPS))
    rnd = random.Random(seed)
    edge = [rnd.uniform(-18, 18) for _ in range(40)]
    col = tuple(color) + (255,)
    lines = ["ffconcat version 1.0"]
    for i in range(n):
        p = (i + 1) / n if half == "out" else 1 - i / n     # coverage 0..1
        p = p * p * (3 - 2 * p)
        img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        if kind == "iris":
            r = (1 - p) * math.hypot(sw, sh) / 2
            d.rectangle([0, 0, sw, sh], fill=col)
            if r > 1:
                d.ellipse([sw / 2 - r, sh / 2 - r, sw / 2 + r, sh / 2 + r], fill=(0, 0, 0, 0))
        elif kind == "wipe_diag":
            x = -sh + (sw + 2 * sh) * p
            d.polygon([(-sh, 0), (x, 0), (x - sh * 0.6, sh), (-sh, sh)], fill=col)
        elif kind == "bars":
            k = 6
            for b in range(k):
                q = min(1.0, max(0.0, p * 1.6 - b * 0.12))
                y0 = b * sh / k
                d.rectangle([0, y0, sw * q if b % 2 == 0 else sw, y0 + sh / k + 1] if b % 2 == 0 else
                            [sw * (1 - q), y0, sw, y0 + sh / k + 1], fill=col)
        else:   # brush: a rough stroke sweeping across, wide enough to cover
            x = -200 + (sw + 400) * p
            top = [(xx, -10 + edge[j % 40]) for j, xx in enumerate(range(-220, int(x) + 1, 24))]
            bot = [(xx - 60, sh + 10 + edge[(j + 7) % 40]) for j, xx in reversed(list(enumerate(range(-220, int(x) + 1, 24))))]
            if len(top) >= 2:
                d.polygon(top + [(x + edge[3], sh * 0.5)] + bot, fill=col)
        fn = f"s{i:03d}.png"
        img.save(out_dir / fn, compress_level=1)
        lines += [f"file '{fn}'", f"duration {1 / FPS:.6f}"]
    lines.append(f"file 's{n - 1:03d}.png'")
    lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lst


def dust_frames(out_dir, seconds=2.0, seed=11, cover_s=40.0):
    """film dust and the odd scratch, looping (the list repeats to cover `cover_s` seconds)"""
    out_dir = Path(out_dir)
    lst = out_dir / "list.ffconcat"
    if lst.exists():
        return lst
    out_dir.mkdir(parents=True, exist_ok=True)
    from PIL import ImageDraw
    rnd = random.Random(seed)
    sw, sh = 960, 540
    n = int(seconds * 12)   # 12 distinct frames a second is how dust reads; each shown for 1/12 s
    names = []
    for i in range(n):
        img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        for _ in range(rnd.randint(3, 9)):
            x, y, r = rnd.uniform(0, sw), rnd.uniform(0, sh), rnd.uniform(0.6, 2.2)
            c = rnd.choice([(250, 245, 235), (20, 18, 15)])
            d.ellipse([x - r, y - r, x + r, y + r], fill=c + (rnd.randint(90, 170),))
        if rnd.random() < 0.18:
            x = rnd.uniform(0, sw)
            d.line([(x, 0), (x + rnd.uniform(-6, 6), sh)], fill=(240, 235, 225, rnd.randint(40, 90)), width=1)
        if rnd.random() < 0.1:
            x, y = rnd.uniform(0, sw), rnd.uniform(0, sh)
            d.arc([x, y, x + rnd.uniform(10, 40), y + rnd.uniform(4, 18)], 0, rnd.uniform(90, 250),
                  fill=(235, 230, 220, 110), width=1)
        fn = f"d{i:03d}.png"
        img.save(out_dir / fn, compress_level=1)
        names.append(fn)
    lines = ["ffconcat version 1.0"]
    for _ in range(int(cover_s / seconds) + 1):
        for fn in names:
            lines += [f"file '{fn}'", f"duration {1 / 12:.6f}"]
    lines.append(f"file '{names[-1]}'")
    lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lst


def paper_overlay(out_dir, seed=5, cover_s=40.0):
    """a faint paper / fibre texture laid over the picture (one still, held)"""
    out_dir = Path(out_dir)
    lst = out_dir / "list.ffconcat"
    if lst.exists():
        return lst
    out_dir.mkdir(parents=True, exist_ok=True)
    from PIL import ImageDraw
    rnd = random.Random(seed)
    sw, sh = 960, 540
    img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    px = img.load()
    for y in range(sh):
        for x in range(sw):
            v = rnd.randint(0, 255)
            if v > 236:
                px[x, y] = (255, 250, 238, rnd.randint(14, 30))
            elif v < 14:
                px[x, y] = (30, 26, 20, rnd.randint(14, 28))
    d = ImageDraw.Draw(img)
    for _ in range(90):   # fibres
        x, y = rnd.uniform(0, sw), rnd.uniform(0, sh)
        a = rnd.uniform(0, math.pi)
        L = rnd.uniform(6, 26)
        d.line([(x, y), (x + L * math.cos(a), y + L * math.sin(a))], fill=(250, 245, 232, 26), width=1)
    img = img.filter(ImageFilter.GaussianBlur(0.4))
    img.save(out_dir / "p.png", compress_level=1)
    lst.write_text(f"ffconcat version 1.0\nfile 'p.png'\nduration {cover_s:.3f}\nfile 'p.png'\n", encoding="utf-8")
    return lst

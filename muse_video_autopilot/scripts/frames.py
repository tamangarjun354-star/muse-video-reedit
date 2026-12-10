"""Picture frames and backgrounds for `frame` / `split` / `collage` shots (v6), drawn once per job as PNGs.

Found in V0006-V0009: every framed picture was the same thin white border on the same blurred copy of the
picture. A frame is now one of 8 styles, the recipe's frame set picks 4 of them for the video, and each frame
shot also varies what is behind it and how it comes in (render.py).

  clean     thin white border, soft shadow
  polaroid  thick bottom margin with a handwritten caption, slight tilt
  card      no border, rounded corners, a long soft shadow
  outline   an accent-colour outline offset behind the picture
  torn      ragged paper edge around the picture, paper-coloured
  film      a 35 mm strip with sprocket holes
  taped     a white-bordered print with two pieces of tape, tilted
  stack     the print on top of two more prints, each turned differently

frame_kit() -> {back, mask, front, cw, ch, px, py, angle}: `back` is drawn under the picture (border, paper,
shadow), `mask` cuts the picture's shape (rounded, torn), `front` goes over it (tape, sprockets), (px, py) is
where the picture sits inside the card, `angle` the card's tilt in degrees.
"""
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

import gfx as G

STYLES = ("clean", "polaroid", "card", "outline", "torn", "film", "taped", "stack")
BACKGROUNDS = ("blur", "dark", "paper", "gradient")
M = 70          # room around the card for shadows, tape and tilt
PAPER = (242, 238, 230)


def _shadow(size, box, radius=0, blur=22, alpha=0.55, offset=(14, 22)):
    sh = Image.new("L", size, 0)
    d = ImageDraw.Draw(sh)
    x0, y0, x1, y1 = box
    d.rounded_rectangle([x0 + offset[0], y0 + offset[1], x1 + offset[0], y1 + offset[1]], radius=radius, fill=int(255 * alpha))
    sh = sh.filter(ImageFilter.GaussianBlur(blur))
    out = Image.new("RGBA", size, (0, 0, 0, 0))
    out.putalpha(sh)
    return out


def _torn_poly(x0, y0, x1, y1, rnd, amp=9, step=14):
    pts = []
    for x in range(int(x0), int(x1), step):
        pts.append((x, y0 + rnd.uniform(-amp, amp * 0.4)))
    for y in range(int(y0), int(y1), step):
        pts.append((x1 + rnd.uniform(-amp * 0.4, amp), y))
    for x in range(int(x1), int(x0), -step):
        pts.append((x, y1 + rnd.uniform(-amp * 0.4, amp)))
    for y in range(int(y1), int(y0), -step):
        pts.append((x0 + rnd.uniform(-amp, amp * 0.4), y))
    return pts


def frame_kit(style, fw, fh, g, seed, out_dir, caption=""):
    """draw (once) the PNGs for one frame style at one picture size"""
    out_dir = Path(out_dir)
    key = f"{style}_{fw}x{fh}_{seed % 1000}"
    out_dir.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(seed)
    acc = G.rgba(g.get("accent", "#FFD400"))
    b = {"clean": 10, "polaroid": 30, "card": 0, "outline": 0, "torn": 26, "film": 0, "taped": 16, "stack": 16}[style]
    bottom = 120 if style == "polaroid" else b
    side_film = 0
    top_film = 64 if style == "film" else 0
    cw = fw + 2 * b + 2 * M + side_film
    ch = fh + b + bottom + 2 * M + 2 * top_film
    px, py = M + b + side_film, M + b + top_film
    box = (M, M, M + fw + 2 * b + side_film, M + fh + b + bottom + 2 * top_film)
    angle = {"polaroid": rnd.choice((-2.2, 1.8, -1.4)), "taped": rnd.choice((-1.6, 1.3, 2.0)),
             "stack": rnd.choice((-0.8, 0.9)), "torn": rnd.choice((-1.0, 0.8))}.get(style, 0.0)
    back = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    mask, front = None, None
    if style in ("clean", "polaroid", "taped", "stack"):
        if style == "stack":   # two more prints underneath, turned
            for ang, off in ((-4.5, (-26, 10)), (3.2, (22, -8))):
                layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
                layer.alpha_composite(_shadow((cw, ch), box, blur=18, alpha=0.4))
                ImageDraw.Draw(layer).rectangle(box, fill=(228, 224, 214, 255))
                layer = layer.rotate(ang, resample=Image.BICUBIC, center=(cw / 2, ch / 2), translate=off)
                back.alpha_composite(layer)
        back.alpha_composite(_shadow((cw, ch), box))
        ImageDraw.Draw(back).rectangle(box, fill=(255, 255, 255, 255) if style == "clean" else PAPER + (255,))
        if style == "polaroid" and caption:
            tp = g.get("type_pair") or {}
            f = G.font(tp.get("accent_font", "Caveat.ttf"), 64, tp.get("accent_weight"))
            txt = caption.strip()[:34]
            while f.getlength(txt) > fw - 40 and f.size > 30:
                f = G.font(tp.get("accent_font", "Caveat.ttf"), f.size - 4, tp.get("accent_weight"))
            ImageDraw.Draw(back).text((M + b + 18, M + b + fh + bottom * 0.52), txt, font=f, fill=(40, 36, 32, 235),
                                      anchor="lm")
        if style == "taped":
            front = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            for cx, ang in ((box[0] + 60, -32), (box[2] - 60, 28)):
                tape = Image.new("RGBA", (190, 54), (238, 228, 196, 170))
                tape = tape.rotate(ang, expand=True, resample=Image.BICUBIC)
                front.alpha_composite(tape, (int(cx - tape.width / 2), int(box[1] - tape.height / 2 + 6)))
    elif style == "card":
        back.alpha_composite(_shadow((cw, ch), box, radius=26, blur=34, alpha=0.65, offset=(0, 30)))
        mask = Image.new("L", (fw, fh), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, fw - 1, fh - 1], radius=26, fill=255)
    elif style == "outline":
        back.alpha_composite(_shadow((cw, ch), box, blur=20, alpha=0.45))
        o = 24
        ImageDraw.Draw(back).rectangle([box[0] + o, box[1] + o, box[2] + o, box[3] + o], outline=acc, width=5)
    elif style == "torn":
        poly = _torn_poly(*box, rnd)
        sh = Image.new("L", (cw, ch), 0)
        ImageDraw.Draw(sh).polygon([(x + 12, y + 18) for x, y in poly], fill=140)
        back.putalpha(sh.filter(ImageFilter.GaussianBlur(16)))
        back = Image.merge("RGBA", (*Image.new("RGB", (cw, ch), (0, 0, 0)).split(), back.split()[3]))
        ImageDraw.Draw(back).polygon(poly, fill=PAPER + (255,))
        mask = Image.new("L", (fw, fh), 0)
        inner = _torn_poly(0, 0, fw - 1, fh - 1, rnd, amp=6, step=12)
        ImageDraw.Draw(mask).polygon(inner, fill=255)
    elif style == "film":
        back.alpha_composite(_shadow((cw, ch), box, blur=20, alpha=0.5))
        d = ImageDraw.Draw(back)
        d.rectangle(box, fill=(14, 13, 12, 255))
        hw, hh, gap = 30, 22, 58
        for yy in (box[1] + top_film / 2, box[3] - top_film / 2):
            x = box[0] + 22
            while x + hw < box[2] - 10:
                d.rounded_rectangle([x, yy - hh / 2, x + hw, yy + hh / 2], radius=5, fill=(225, 220, 205, 255))
                x += gap
    paths = {}
    for name, img in (("back", back), ("mask", mask), ("front", front)):
        if img is not None:
            p = out_dir / f"{key}_{name}.png"
            if not p.exists():
                img.save(p, compress_level=1)
            paths[name] = str(p)
    return {"back": paths.get("back"), "mask": paths.get("mask"), "front": paths.get("front"), "cw": cw, "ch": ch,
            "px": px, "py": py, "angle": angle}


def background(kind, g, out_dir, seed=1):
    """a full-frame still behind a frame / collage: the video's dark colour with grain and a soft light,
    a paper texture, or a gradient in the palette. None for 'blur' (the picture itself, blurred)."""
    if kind == "blur":
        return None
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / f"bg_{kind}_{g.get('accent', '').lstrip('#')}_{seed % 7}.png"
    if p.exists():
        return str(p)
    W, H = G.W, G.H
    rnd = random.Random(seed)
    dark = G.rgba(g.get("stamp_box", {}).get("color", "#111111"))[:3]
    acc = G.rgba(g.get("accent", "#FFD400"))[:3]
    if kind == "paper":
        base = Image.new("RGB", (W // 4, H // 4), (228, 221, 206))
        px = base.load()
        for y in range(base.height):
            for x in range(base.width):
                n = rnd.randint(-10, 10)
                c = px[x, y]
                px[x, y] = (c[0] + n, c[1] + n, c[2] + n - 2)
        img = base.resize((W, H), Image.BICUBIC).filter(ImageFilter.GaussianBlur(1.2))
        vign = Image.new("L", (W, H), 0)
        ImageDraw.Draw(vign).ellipse([-W * 0.25, -H * 0.3, W * 1.25, H * 1.3], fill=255)
        vign = vign.filter(ImageFilter.GaussianBlur(160))
        img = Image.composite(img, Image.new("RGB", (W, H), (168, 158, 138)), vign)
    else:
        img = Image.new("RGB", (W, H), dark)
        glow = Image.new("L", (W, H), 0)
        cx, cy = (W * 0.3, H * 0.35) if seed % 2 else (W * 0.7, H * 0.4)
        r = W * (0.45 if kind == "gradient" else 0.32)
        ImageDraw.Draw(glow).ellipse([cx - r, cy - r, cx + r, cy + r], fill=110 if kind == "gradient" else 60)
        glow = glow.filter(ImageFilter.GaussianBlur(220))
        tint = tuple(int(dark[i] * 0.4 + acc[i] * 0.6) for i in range(3)) if kind == "gradient" else (90, 90, 96)
        img = Image.composite(Image.new("RGB", (W, H), tint), img, glow)
    img.save(p, compress_level=1)
    return str(p)


def entry_xy(kind, x0, y0, side_sign=1, dur=0.6):
    """overlay x / y expressions (of t) for how a card comes in, then a slow drift"""
    e = f"pow(1-min(t/{dur},1),3)"
    drift = f"+{side_sign * 10}*t"
    if kind == "drop":
        return f"{x0}{drift}", f"{y0}-{int(G.H * 0.75)}*{e}"
    if kind == "rise":
        return f"{x0}{drift}", f"{y0}+{int(G.H * 0.7)}*{e}"
    if kind == "slide":
        return f"{x0}+{side_sign * -int(G.W * 0.7)}*{e}{drift}", f"{y0}"
    return f"{x0}{drift}", f"{y0}"


ENTRIES = ("drop", "slide", "rise", "fade")


def split_assets(g, out_dir):
    """a diagonal split: the mask that shows the right-hand picture, and the accent line along the cut"""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    W, H = G.W, G.H
    mp, lp = out_dir / "split_diag_mask.png", out_dir / f"split_diag_line_{g.get('accent', '').lstrip('#')}.png"
    top, bot = W * 0.58, W * 0.42
    if not mp.exists():
        m = Image.new("L", (W, H), 0)
        ImageDraw.Draw(m).polygon([(top, 0), (W, 0), (W, H), (bot, H)], fill=255)
        m.save(mp)
    if not lp.exists():
        ln = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(ln).line([(top, -10), (bot, H + 10)], fill=G.rgba(g.get("accent", "#FFD400")), width=8)
        ln.save(lp)
    return str(mp), str(lp)


SPLITS = ("vertical", "diagonal", "wipe", "pip")

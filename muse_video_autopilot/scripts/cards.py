"""More designs for the full-screen and name cards (v6). Until v5 each card type had one design (gfx.py: k_card,
k_stat, k_list_item, k_lower_third, k_quote), so every video's chapters, stats and lists looked the same.
A video's recipe now draws a card set (styles/documentary.json, variety.card_sets) that names one design per card
type; one video keeps one set, so its cards belong together, and the next video gets another.

  chapter:number   a big outlined chapter number, the title beside it
  chapter:band     an accent band sweeps across, the title sits on it
  title:words      the title's words land one by one, left-aligned
  title:side       a dark panel slides in from the left with the title on it
  stat:ring        the number counts up inside a ring that fills
  stat:bar         the number on the left, a long bar grows under it
  stat:stamp       the number stamped into a tilted box
  list_item:circle the number in a filled circle, the name beside it
  list_item:tab    an accent tab from the edge holds the number, the name on a dark band
  lower_third:line the name, a thin accent line, the role under it
  lower_third:tag  a small accent tag with the role, the name under it
  quote:editorial  the quote large in the accent font over a dimmed frame, a giant faint quote mark behind
"""
import math

from PIL import Image, ImageDraw

import gfx as G

W, H, FPS = G.W, G.H, G.FPS
E, EB, EI = G.ease_out_cubic, G.ease_out_back, G.ease_in_cubic


def _r(x, k=2):
    return round(max(0.0, min(1.0, x)), k)


def _num(raw, t, dur=1.3):
    m_ = G.NUM_RE.search(raw)
    if not m_:
        return raw
    num = m_.group(1)
    target = float(num.replace(",", ""))
    dec = len(num.split(".")[1]) if "." in num else 0
    v = target * E(t / dur)
    sv = f"{v:,.{dec}f}" if "," in num else f"{v:.{dec}f}"
    return raw[:m_.start()] + sv + raw[m_.end():]


def _dim(a):
    return Image.new("RGBA", (W, H), (0, 0, 0, int(255 * a)))


def _accent_font(g, size):
    tp = g.get("type_pair") or {}
    return G.font(tp.get("accent_font", g["font"]), size, tp.get("accent_weight"))


def _loop(item, fr, state, make, anim_in=(0.7, 0.4)):
    n = max(1, round(item["dur"] * FPS))
    for i in range(n):
        t = i / FPS if item.get("anim_in", True) else 10.0
        pin, pout = G.envelope(i / FPS, item["dur"], anim_in[0], anim_in[1], item.get("anim_in", True), item.get("anim_out", True))
        st = state(t, pin, _r(EI(pout)))
        fr.add(st, lambda st=st: make(*st))


# ---------- chapter ----------

def chapter_number(item, g, fr):
    acc = g.get("accent", "#FFD400")
    fn = G._lf(g, "display", 380)
    ft = G._lf(g, "display", 120)
    fk = G._lf(g, "body", 38, "Bold")
    num = f"{int(item.get('number') or 1):02d}"
    title = G._style_text(g, item["text"])
    lines = G.wrap(title, ft, W * 0.48)

    def state(t, pin, out):
        return (_r(E(pin / 0.4)), _r(E((t - 0.05) / 0.5)), _r(E((t - 0.35) / 0.5)), out)

    def make(dim, na, ta, out):
        c = _dim(0.82 * dim * (1 - out))
        d = ImageDraw.Draw(c)
        nw, nh = G.text_size(fn, num)
        if na:
            d.text((140 - int(80 * (1 - na)), (H - nh) // 2 - 30), num, font=fn, fill=(0, 0, 0, 0), stroke_width=5,
                   stroke_fill=G.rgba(acc, na * (1 - out)))
        x0 = 140 + nw + 70
        lh = G.text_size(ft, "Hg")[1]
        y = (H - lh * len(lines)) // 2
        if ta:
            G.draw_text(d, (x0, y - 64), "CHAPTER", fk, G.rgba(acc, ta * (1 - out)), 8)
            for ln in lines:
                G.draw_text(d, (x0 + int(40 * (1 - ta)), y), ln, ft, G.rgba("#FFFFFF", ta * (1 - out)))
                y += lh
        return c
    _loop(item, fr, state, make)
    return W, H, 0


def chapter_band(item, g, fr):
    acc = g.get("accent", "#FFD400")
    dark = g.get("stamp_box", {}).get("color", "#111111")
    ft = G._lf(g, "display", 118)
    fk = G._lf(g, "body", 36, "Bold")
    title = G._style_text(g, item["text"])
    lines = G.wrap(title, ft, W * 0.8)
    lh = G.text_size(ft, "Hg")[1]
    bh = lh * len(lines) + 70
    over = f"CHAPTER {item.get('number')}" if item.get("number") else ""

    def state(t, pin, out):
        return (_r(E(pin / 0.3)), _r(E((t - 0.05) / 0.45)), _r(E((t - 0.4) / 0.4)), out)

    def make(dim, band, ta, out):
        c = _dim(0.55 * dim * (1 - out))
        d = ImageDraw.Draw(c)
        y0 = (H - bh) // 2
        bw = int(W * band)
        if bw:
            d.rectangle([0, y0, bw, y0 + bh], fill=G.rgba(acc, 0.95 * (1 - out)))
        if ta:
            if over:
                ow, oh = G.text_size(fk, over, 8)
                G.draw_text(d, ((W - ow) // 2, y0 - oh - 26), over, fk, G.rgba("#FFFFFF", ta * (1 - out)), 8)
            y = y0 + 35
            for ln in lines:
                lw, _ = G.text_size(ft, ln)
                G.draw_text(d, ((W - lw) // 2, y), ln, ft, G.rgba(dark, ta * (1 - out)))
                y += lh
        return c
    _loop(item, fr, state, make)
    return W, H, 0


# ---------- title ----------

def title_words(item, g, fr):
    acc = g.get("accent", "#FFD400")
    ft = G._lf(g, "display", 124)
    fs = G._lf(g, "body", 40, "Medium")
    title = G._style_text(g, item["text"])
    lines = G.wrap(title, ft, W * 0.7)
    words = [(li, w) for li, ln in enumerate(lines) for w in ln.split()]
    lh = G.text_size(ft, "Hg")[1]
    step = min(0.16, 1.4 / max(1, len(words)))

    def state(t, pin, out):
        return (_r(E(pin / 0.4)),) + tuple(_r(E((t - 0.2 - k * step) / 0.3)) for k in range(len(words))) + \
               (_r(E((t - 0.3 - len(words) * step) / 0.4)), out)

    def make(*st):
        dim, ws, ln_a, out = st[0], st[1:-2], st[-2], st[-1]
        c = _dim(0.6 * dim * (1 - out))
        d = ImageDraw.Draw(c)
        y0 = (H - lh * len(lines)) // 2
        xs = {}
        for (li, w), a in zip(words, ws):
            x = xs.get(li, 150)
            if a:
                G.draw_text(d, (x, y0 + li * lh + int(36 * (1 - a))), w, ft, G.rgba("#FFFFFF", a * (1 - out)))
            xs[li] = x + G.text_size(ft, w + " ")[0]
        if ln_a:
            y = y0 + lh * len(lines) + 20
            d.rectangle([150, y, 150 + int(220 * ln_a), y + 8], fill=G.rgba(acc, 1 - out))
            if item.get("sub"):
                d.text((150, y + 30), item["sub"], font=fs, fill=G.rgba("#EEEEEE", ln_a * (1 - out)))
        return c
    _loop(item, fr, state, make, (0.9, 0.45))
    return W, H, 0


def title_side(item, g, fr):
    acc = g.get("accent", "#FFD400")
    dark = g.get("stamp_box", {}).get("color", "#111111")
    pw = int(W * 0.46)
    ft = G._lf(g, "display", 104)
    fs = G._lf(g, "body", 38, "Medium")
    title = G._style_text(g, item["text"])
    lines = G.wrap(title, ft, pw - 220)
    lh = G.text_size(ft, "Hg")[1]

    def state(t, pin, out):
        return (_r(E(pin / 0.45)), _r(E((t - 0.35) / 0.5)), out)

    def make(p, ta, out):
        c = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(c)
        x1 = int(pw * p)
        if x1:
            d.rectangle([0, 0, x1, H], fill=G.rgba(dark, 0.93 * (1 - out)))
            d.rectangle([max(0, x1 - 10), 0, x1, H], fill=G.rgba(acc, 1 - out))
        if ta:
            y = (H - lh * len(lines)) // 2
            for ln in lines:
                G.draw_text(d, (110 + int(40 * (1 - ta)), y), ln, ft, G.rgba("#FFFFFF", ta * (1 - out)))
                y += lh
            if item.get("sub"):
                d.text((110, y + 24), item["sub"], font=fs, fill=G.rgba(acc, ta * (1 - out)))
        return c
    _loop(item, fr, state, make, (0.9, 0.45))
    return W, H, 0


# ---------- stat ----------

def _stat_label(d, label, fl, y, a, out, x=None):
    for ln in G.wrap(label, fl, W * 0.62, 3):
        lw, lh = G.text_size(fl, ln, 3)
        G.draw_text(d, ((W - lw) // 2 if x is None else x, y), ln, fl, G.rgba("#FFFFFF", a * (1 - out)), 3)
        y += lh + 6


def stat_ring(item, g, fr):
    acc = g.get("accent", "#FFD400")
    raw = str(item["text"])
    fv = G._lf(g, "display", 190 if len(raw) <= 5 else 130)
    fl = G._lf(g, "body", 50)
    label = G._style_text(g, item.get("sub", ""))
    R, cx, cy = 255, W // 2, int(H * 0.43)

    def state(t, pin, out):
        return (_num(raw, t), _r(E(pin / 0.3)), _r(E(t / 1.3), 3), _r(E((t - 0.6) / 0.5)), out)

    def make(txt, dim, arc, la, out):
        c = _dim(0.5 * dim * (1 - out))
        d = ImageDraw.Draw(c)
        d.ellipse([cx - R, cy - R, cx + R, cy + R], outline=G.rgba("#FFFFFF", 0.18 * (1 - out)), width=14)
        if arc > 0:
            d.arc([cx - R, cy - R, cx + R, cy + R], -90, -90 + 360 * arc, fill=G.rgba(acc, 1 - out), width=14)
        tw, th = G.text_size(fv, txt)
        G.draw_text(d, (cx - tw // 2, cy - th // 2 - 10), txt, fv, G.rgba("#FFFFFF", dim * (1 - out)))
        if label and la:
            _stat_label(d, label, fl, cy + R + 40, la, out)
        return c
    _loop(item, fr, state, make, (0.5, 0.35))
    return W, H, 0


def stat_bar(item, g, fr):
    acc = g.get("accent", "#FFD400")
    raw = str(item["text"])
    fv = G._lf(g, "display", 230 if len(raw) <= 6 else 160)
    fl = G._lf(g, "body", 52)
    label = G._style_text(g, item.get("sub", ""))
    grad = G._gradient(int(W * 0.8), H, "#000000", 0.8, 0.0)

    def state(t, pin, out):
        return (_num(raw, t), _r(E(pin / 0.4)), _r(E((t - 0.2) / 1.1), 3), _r(E((t - 0.5) / 0.5)), out)

    def make(txt, ga, bar, la, out):
        c = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        c.alpha_composite(G._fade_layer(grad, ga * (1 - out)))
        d = ImageDraw.Draw(c)
        tw, th = G.text_size(fv, txt)
        y = int(H * 0.30)
        G.draw_text(d, (150, y), txt, fv, G.rgba("#FFFFFF", ga * (1 - out)))
        by = y + th + 30
        d.rectangle([150, by, 150 + int(W * 0.55), by + 16], fill=G.rgba("#FFFFFF", 0.15 * (1 - out)))
        if bar:
            d.rectangle([150, by, 150 + int(W * 0.55 * bar), by + 16], fill=G.rgba(acc, 1 - out))
        if label and la:
            _stat_label(d, label, fl, by + 50, la, out, x=150)
        return c
    _loop(item, fr, state, make, (0.5, 0.35))
    return W, H, 0


def stat_stamp(item, g, fr):
    acc = g.get("accent", "#FFD400")
    raw = str(item["text"])
    fv = G._lf(g, "display", 210 if len(raw) <= 6 else 150)
    fl = G._lf(g, "body", 50)
    label = G._style_text(g, item.get("sub", ""))
    tw, th = G.text_size(fv, raw)
    bw, bh = tw + 140, th + 90
    box = Image.new("RGBA", (bw + 40, bh + 40), (0, 0, 0, 0))
    ImageDraw.Draw(box).rectangle([20, 20, 20 + bw, 20 + bh], outline=G.rgba(acc), width=12)

    def state(t, pin, out):
        s = 1.0 if t > 0.32 else round(1.55 - 0.55 * E(t / 0.32), 3)
        return (s, _r(E(pin / 0.25)), _r(E((t - 0.45) / 0.45)), out)

    def make(s, a, la, out):
        c = _dim(0.5 * a * (1 - out))
        stamp = box.copy()
        ImageDraw.Draw(stamp).text((stamp.width // 2, stamp.height // 2 - 6), raw, font=fv, anchor="mm",
                                   fill=G.rgba("#FFFFFF"))
        stamp = stamp.rotate(-4, resample=Image.BICUBIC, expand=True)
        if s != 1:
            stamp = stamp.resize((int(stamp.width * s), int(stamp.height * s)), Image.LANCZOS)
        c.alpha_composite(G._fade_layer(stamp, a * (1 - out)), ((W - stamp.width) // 2, int(H * 0.42) - stamp.height // 2))
        if label and la:
            _stat_label(ImageDraw.Draw(c), label, fl, int(H * 0.42) + bh // 2 + 70, la, out)
        return c
    _loop(item, fr, state, make, (0.5, 0.35))
    return W, H, 0


# ---------- list item ----------

def list_circle(item, g, fr):
    acc = g.get("accent", "#FFD400")
    dark = g.get("stamp_box", {}).get("color", "#111111")
    fn = G._lf(g, "display", 150)
    ft = G._lf(g, "display", 130)
    fs = G._lf(g, "body", 56, "Medium")
    num = str(int(item.get("number") or 1))
    lines = G.wrap(G._style_text(g, item["text"]), ft, W * 0.55)
    grad = G._gradient(int(W * 0.75), H, "#000000", 0.78, 0.0)
    R, cx = 140, 150 + 140

    def state(t, pin, out):
        return (_r(E(pin / 0.4)), round(EB(min(1.0, max(0.0, (t - 0.05) / 0.4))), 3), _r(E((t - 0.3) / 0.45)), out)

    def make(ga, cs, ta, out):
        c = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        c.alpha_composite(G._fade_layer(grad, ga * (1 - out)))
        d = ImageDraw.Draw(c)
        r = int(R * max(0.0, cs))
        if r > 2:
            d.ellipse([cx - r, H // 2 - r, cx + r, H // 2 + r], fill=G.rgba(acc, 1 - out))
            if cs > 0.6:
                d.text((cx, H // 2 - 8), num, font=fn, anchor="mm", fill=G.rgba(dark, 1 - out))
        lh = G.text_size(ft, "Hg")[1]
        y = H // 2 - lh * len(lines) // 2 - (28 if item.get("sub") else 0)
        if ta:
            for ln in lines:
                G.draw_text(d, (cx + R + 60 + int(60 * (1 - ta)), y), ln, ft, G.rgba("#FFFFFF", ta * (1 - out)))
                y += lh
            if item.get("sub"):
                d.text((cx + R + 64, y + 10), item["sub"], font=fs, fill=G.rgba("#DDDDDD", ta * (1 - out)))
        return c
    _loop(item, fr, state, make)
    return W, H, 0


def list_tab(item, g, fr):
    acc = g.get("accent", "#FFD400")
    dark = g.get("stamp_box", {}).get("color", "#111111")
    fn = G._lf(g, "display", 170)
    ft = G._lf(g, "display", 110)
    fs = G._lf(g, "body", 50, "Medium")
    num = f"{int(item.get('number') or 1):02d}"
    lines = G.wrap(G._style_text(g, item["text"]), ft, W * 0.58)
    lh = G.text_size(ft, "Hg")[1]
    bh = lh * len(lines) + (80 if item.get("sub") else 40) + 60
    tabw = 300

    def state(t, pin, out):
        return (_r(E(pin / 0.35)), _r(E((t - 0.2) / 0.45)), _r(E((t - 0.4) / 0.45)), out)

    def make(tb, band, ta, out):
        c = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(c)
        y0 = (H - bh) // 2
        if band:
            d.rectangle([0, y0, int((tabw + 60 + W * 0.62) * band), y0 + bh], fill=G.rgba(dark, 0.88 * (1 - out)))
        x1 = int(tabw * tb)
        if x1:
            d.rectangle([0, y0, x1, y0 + bh], fill=G.rgba(acc, 1 - out))
            if tb > 0.7:
                d.text((x1 - tabw // 2, y0 + bh // 2 - 6), num, font=fn, anchor="mm", fill=G.rgba(dark, 1 - out))
        if ta:
            y = y0 + 30
            for ln in lines:
                G.draw_text(d, (tabw + 60 + int(40 * (1 - ta)), y), ln, ft, G.rgba("#FFFFFF", ta * (1 - out)))
                y += lh
            if item.get("sub"):
                d.text((tabw + 64, y + 8), item["sub"], font=fs, fill=G.rgba("#DDDDDD", ta * (1 - out)))
        return c
    _loop(item, fr, state, make)
    return W, H, 0


# ---------- lower thirds ----------

def lower_line(item, g, fr):
    acc = g.get("accent", "#FFD400")
    fn = G._lf(g, "display", 76)
    fs = G._lf(g, "body", 34, "Medium")
    name = G._style_text(g, item["text"])
    sub = item.get("sub") or ""
    nw, nh = G.text_size(fn, name)
    sw, sh = G.text_size(fs, sub) if sub else (0, 0)
    cw, ch = max(nw, sw) + 120, nh + sh + 110

    def state(t, pin, out):
        return (_r(E(pin / 0.4)), _r(E((t - 0.15) / 0.45)), _r(E((t - 0.4) / 0.4)), out)

    def make(ln_, na, sa, out):
        c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        lay = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        if na:
            G.draw_text(d, (40, 30 + int(30 * (1 - na))), name, fn, G.rgba("#FFFFFF", na * (1 - out)))
        lw = int((max(nw, sw) + 20) * ln_)
        if lw:
            d.rectangle([40, 30 + nh + 14, 40 + lw, 30 + nh + 19], fill=G.rgba(acc, 1 - out))
        if sub and sa:
            d.text((40, 30 + nh + 34), sub, font=fs, fill=G.rgba("#EEEEEE", sa * (1 - out)))
        lay, sm = G.with_shadow(lay, {"blur": 10, "offset": [0, 3], "alpha": 0.6})
        c.alpha_composite(lay.crop((sm, sm, sm + cw, sm + ch)))
        return c
    _loop(item, fr, state, make, (0.6, 0.25))
    return cw, ch, 40


def lower_tag(item, g, fr):
    acc = g.get("accent", "#FFD400")
    dark = g.get("stamp_box", {}).get("color", "#111111")
    fn = G._lf(g, "display", 80)
    fs = G._lf(g, "body", 30, "Bold")
    name = G._style_text(g, item["text"])
    sub = (item.get("sub") or "").upper()
    nw, nh = G.text_size(fn, name)
    sw, sh = G.text_size(fs, sub, 4) if sub else (0, 0)
    cw, ch = max(nw, sw + 40) + 100, nh + sh + 120

    def state(t, pin, out):
        return (_r(E(pin / 0.35)), _r(E((t - 0.2) / 0.45)), out)

    def make(ta_, na, out):
        c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(c)
        y = 30
        if sub:
            w_ = int((sw + 40) * ta_)
            if w_:
                d.rectangle([30, y, 30 + w_, y + sh + 20], fill=G.rgba(acc, 1 - out))
                if ta_ > 0.8:
                    G.draw_text(d, (50, y + 9), sub, fs, G.rgba(dark, 1 - out), 4)
            y += sh + 34
        if na:
            layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            G.draw_text(ImageDraw.Draw(layer), (30, y + int(24 * (1 - na))), name, fn, G.rgba("#FFFFFF", na * (1 - out)))
            layer, sm = G.with_shadow(layer, {"blur": 10, "offset": [0, 3], "alpha": 0.6})
            c.alpha_composite(layer.crop((sm, sm, sm + cw, sm + ch)))
        return c
    _loop(item, fr, state, make, (0.6, 0.25))
    return cw, ch, 30


# ---------- quote ----------

def quote_editorial(item, g, fr):
    acc = g.get("accent", "#FFD400")
    fq = _accent_font(g, 92)
    fm = G._lf(g, "display", 520)
    fs = G._lf(g, "body", 38, "SemiBold")
    lines = G.wrap(item["text"].strip('"“”'), fq, W * 0.7)
    lh = G.text_size(fq, "Hg")[1]

    def state(t, pin, out):
        return (_r(E(pin / 0.4)),) + tuple(_r(E((t - 0.25 - 0.3 * k) / 0.4)) for k in range(len(lines))) + \
               (_r(E((t - 0.35 - 0.3 * len(lines)) / 0.4)), out)

    def make(*st):
        dim, la, sa, out = st[0], st[1:-2], st[-2], st[-1]
        c = _dim(0.62 * dim * (1 - out))
        d = ImageDraw.Draw(c)
        d.text((W // 2, int(H * 0.36)), "“", font=fm, anchor="mm", fill=G.rgba(acc, 0.22 * dim * (1 - out)))
        y = (H - lh * len(lines)) // 2 - 20
        for ln, a in zip(lines, la):
            if a:
                lw, _ = G.text_size(fq, ln)
                G.draw_text(d, ((W - lw) // 2, y + int(20 * (1 - a))), ln, fq, G.rgba("#FFFFFF", a * (1 - out)))
            y += int(lh * 1.08)
        if item.get("sub") and sa:
            s_ = "— " + item["sub"]
            sw, _ = G.text_size(fs, s_)
            d.text(((W - sw) // 2, y + 30), s_, font=fs, fill=G.rgba(acc, sa * (1 - out)))
        return c
    _loop(item, fr, state, make, (0.4, 0.3))
    return W, H, 0


KINDS = {"chapter:number": chapter_number, "chapter:band": chapter_band, "title:words": title_words,
         "title:side": title_side, "stat:ring": stat_ring, "stat:bar": stat_bar, "stat:stamp": stat_stamp,
         "list_item:circle": list_circle, "list_item:tab": list_tab, "lower_third:line": lower_line,
         "lower_third:tag": lower_tag, "quote:editorial": quote_editorial}
FULL = {"chapter:number", "chapter:band", "title:words", "title:side", "stat:ring", "stat:bar", "stat:stamp",
        "list_item:circle", "list_item:tab", "quote:editorial"}

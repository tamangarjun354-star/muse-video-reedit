"""Layered text effects (v5): the key words and facts of a video, drawn with more than one layer.

Each video's recipe picks a type pair (the display font plus an accent font for the emphasised word and
a body font for small labels) and a set of 6 of these effects; render.py rotates through the set so the
same effect never shows twice in a row. Found in V0006: every text was one flat layer (condensed capitals
+ a shadow) in the same corner, which reads as a template over many videos.

Kinds (all take item = {text, emph?, dur, position, anim_in?, anim_out?}):
  word_stagger   words rise in one after another; the emphasised word in the accent font and colour
  mask_rise      each line rises from behind an invisible edge while a thin rule draws under it
  tracking_in    letters close in from wide spacing while fading up (cinematic title feel)
  bar_reveal     a dark bar wipes in with an accent edge and the words are revealed with it
  outline_stack  filled words with two outline echoes that slide out behind them
  underline_draw words fade up, then a hand-drawn line draws under the emphasised word
  circle_draw    words fade up, then a hand-drawn loop circles the emphasised word
  glow_type      letters appear in turn with a soft accent glow
  big_small      a small spaced label line over the emphasised words set large
  box_stack      each line on its own box, the emphasised word's box in the accent colour
  brush_marker   a rough marker stroke sweeps behind the emphasised word

The emphasised word comes from plan.json (`emph`), else the longest word that is not a filler word.
"""
import math
import random
import re

from PIL import Image, ImageChops, ImageDraw, ImageFilter

import gfx as G

STOP = set("a an the of to in on at and or but is are was were be been being it its this that these those with for "
           "from by as so not no your you we our they their he she his her i me my do does did has have had just "
           "than then there here what when who how why which into onto out up down over very can will would".split())
M = 70   # margin around the content for movement


def _norm(w):
    return re.sub(r"[^\w\u0300-\u036f\u0483-\u0489\u0900-\u0963\u0966-\u097f']", "", w.lower())


def emph_indices(ws, emph):
    if emph:
        e = [_norm(x) for x in str(emph).split() if _norm(x)]
        n = [_norm(x) for x in ws]
        for i in range(len(n) - len(e) + 1):
            if e and n[i:i + len(e)] == e:
                return set(range(i, i + len(e)))
    cand = [i for i, w in enumerate(ws) if _norm(w) not in STOP and len(_norm(w)) >= 4]
    if not cand:
        return set()
    return {max(cand, key=lambda i: (len(_norm(ws[i])), i))}


def type_pair(g):
    return g.get("type_pair") or {"accent_font": g["font"], "accent_weight": g.get("weight"), "accent_k": 1.0,
                                  "accent_case": "as_is", "body_font": "Inter.ttf", "body_weight": "SemiBold"}


def _case(w, mode):
    return w.lower() if mode == "lower" else w.upper() if mode == "upper" else w


def fonts(g, scale=1.0):
    tp = type_pair(g)
    disp = G.font(g["font"], g["size"] * scale, g.get("weight"))
    acc = G.font(tp["accent_font"], g["size"] * scale * tp.get("accent_k", 1.0), tp.get("accent_weight"))
    return disp, acc, tp


def layout(item, g, scale=1.0, max_w=None, accent_emph=True, tracking=0.0):
    """words -> lines of runs {t, f, e, x, w}; baselines; total size. Runs are drawn with anchor 'ls'."""
    disp, acc, tp = fonts(g, scale)
    ws = str(item["text"]).split()
    E = emph_indices(ws, item.get("emph"))
    runs = []
    for i, w in enumerate(ws):
        e = i in E
        f = acc if (e and accent_emph) else disp
        t = _case(w, tp.get("accent_case", "as_is")) if (e and accent_emph) else (w.upper() if g.get("uppercase") else w)
        width = sum(f.getlength(ch) for ch in G.clusters(t)) + tracking * max(0, len(G.clusters(t)) - 1) if tracking else f.getlength(t)
        runs.append({"t": t, "f": f, "e": e, "w": width})
    space = disp.getlength(" ") + tracking
    max_w = max_w or G.W * 0.6
    def wrap_at(mw):
        ls, cur, cw = [], [], 0.0
        for r in runs:
            add = r["w"] + (space if cur else 0)
            if cur and cw + add > mw:
                ls.append(cur)
                cur, cw = [r], r["w"]
            else:
                cur.append(r)
                cw += add
        if cur:
            ls.append(cur)
        return ls
    lines = wrap_at(max_w)
    total = sum(r["w"] for r in runs) + space * max(0, len(runs) - 1)
    if len(lines) > 1:   # balanced lines (no lone word on the last line), never more lines than needed
        for k in (1.08, 1.18, 1.3):
            bal = wrap_at(min(max_w, total / len(lines) * k))
            if len(bal) == len(lines):
                lines = bal
                break
    out, y = [], 0
    gap = int(disp.size * 0.10)
    for ln in lines:
        asc = max(r["f"].getmetrics()[0] for r in ln)
        desc = max(r["f"].getmetrics()[1] for r in ln)
        x = 0.0
        for k, r in enumerate(ln):
            r["x"] = x
            # an italic or script accent word leans past its box: give it air on both sides
            extra = space * 0.35 if (r["e"] and accent_emph) or (k + 1 < len(ln) and ln[k + 1]["e"] and accent_emph) else 0
            x += r["w"] + space + extra
        lw = x - space - (space * 0.35 if ln[-1]["e"] and accent_emph else 0)
        out.append({"runs": ln, "w": lw, "asc": asc, "desc": desc, "base": y + asc})
        y += asc + desc + gap
    tw = int(max(l["w"] for l in out)) + 2
    th = int(y - gap) + 2
    return out, tw, th, space


def align_of(item):
    p = item.get("position", "")
    return "center" if p in ("center", "lower_center", "upper_center", "bottom") else "right" if p.endswith("right") else "left"


def line_x(line, tw, align):
    return (tw - line["w"]) / 2 if align == "center" else (tw - line["w"]) if align == "right" else 0


def draw_run(d, x, base, r, fill, tracking=0.0, stroke=0, stroke_fill=None):
    if not tracking:
        d.text((x, base), r["t"], font=r["f"], fill=fill, anchor="ls", stroke_width=stroke, stroke_fill=stroke_fill)
        return
    for ch in G.clusters(r["t"]):
        d.text((x, base), ch, font=r["f"], fill=fill, anchor="ls", stroke_width=stroke, stroke_fill=stroke_fill)
        x += r["f"].getlength(ch) + tracking


def fade(img, a):
    if a >= 0.999:
        return img
    img = img.copy()
    img.putalpha(img.split()[3].point(lambda v: int(v * max(0.0, a))))
    return img


def timing(item, g, t):
    """(pin-ish time since start, out fade 0..1 multiplier)"""
    dur = item["dur"]
    out_s = g.get("out_s", 0.25)
    if not item.get("anim_in", True):
        t = 10.0
    a_out = 1.0
    if item.get("anim_out", True) and t > dur - out_s:
        a_out = 1 - G.ease_in_cubic((t - (dur - out_s)) / out_s)
    return t, a_out


def frames(item, g, fr, size, draw, key_of):
    """drive the frame loop: draw(t) -> RGBA of `size`, key_of(t) -> hashable state; with a soft shadow"""
    n = max(1, round(item["dur"] * G.FPS))
    sh = g.get("shadow")
    sm = 0
    if sh:
        sm = sh.get("blur", 12) * 2 + max(abs(sh.get("offset", [0, 4])[0]), abs(sh.get("offset", [0, 4])[1]))
    for i in range(n):
        tt = i / G.FPS
        t, a_out = timing(item, g, tt)
        key = (key_of(t), round(a_out, 2))

        def make(t=t, a_out=a_out):
            img = draw(t)
            img, _ = G.with_shadow(img, sh)
            return fade(img, a_out)
        fr.add(key, make)
    return size[0] + 2 * sm, size[1] + 2 * sm, M + sm


def ease(x):
    return G.ease_out_cubic(x)


def q(x, k=24):
    return round(max(0.0, min(1.0, x)) * k) / k


# ---------- the effects ----------

def k_word_stagger(item, g, fr):
    lines, tw, th, _ = layout(item, g)
    al = align_of(item)
    allr = [(li, r) for li, l in enumerate(lines) for r in l["runs"]]
    cw, ch = tw + 2 * M, th + 2 * M
    step = min(0.09, 0.7 / max(1, len(allr)))

    def ps(t):
        return tuple(q((t - k * step) / 0.38) for k in range(len(allr)))

    def draw(t):
        c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        for k, (li, r) in enumerate(allr):
            p = ease(ps(t)[k])
            if p <= 0:
                continue
            l = lines[li]
            lay = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            col = G.rgba(g["accent"] if r["e"] else g["color"])
            draw_run(ImageDraw.Draw(lay), M + line_x(l, tw, al) + r["x"], M + l["base"] + int(30 * (1 - p)), r, col)
            c.alpha_composite(fade(lay, p))
        return c
    return frames(item, g, fr, (cw, ch), draw, ps)


def k_mask_rise(item, g, fr):
    lines, tw, th, _ = layout(item, g)
    al = align_of(item)
    cw, ch = tw + 2 * M, th + 2 * M + 24

    def ps(t):
        return (q(t / 0.3),) + tuple(q((t - 0.12 - 0.12 * k) / 0.45) for k in range(len(lines)))

    def draw(t):
        p = ps(t)
        c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        for k, l in enumerate(lines):
            e = ease(p[k + 1])
            if e <= 0:
                continue
            top = M + l["base"] - l["asc"]
            hgt = l["asc"] + l["desc"]
            lay = Image.new("RGBA", (cw, hgt + 4), (0, 0, 0, 0))
            d = ImageDraw.Draw(lay)
            for r in l["runs"]:
                draw_run(d, M + line_x(l, tw, al) + r["x"], l["asc"] + int(hgt * (1 - e)),
                         r, G.rgba(g["accent"] if r["e"] else g["color"]))
            c.alpha_composite(lay, (0, top))
        rw = ease(p[0]) * tw
        y = M + th + 14
        x0 = M + (tw - rw) / 2 if al == "center" else M + tw - rw if al == "right" else M
        if rw > 1:
            ImageDraw.Draw(c).rectangle([x0, y, x0 + rw, y + 5], fill=G.rgba(g["accent"]))
        return c
    return frames(item, g, fr, (cw, ch), draw, ps)


def k_tracking_in(item, g, fr):
    """letters close in from wide spacing; the line breaks are fixed first so nothing re-wraps mid-move"""
    disp = G.font(g["font"], g["size"])
    TR = disp.size * 0.3
    lines, tw, th, _ = layout(item, g)
    texts = [" ".join(r["t"] for r in l["runs"]) for l in lines]
    al = align_of(item)

    def line_runs(l, tr):
        x, out = 0.0, []
        sp = disp.getlength(" ") + tr
        for r in l["runs"]:
            w = sum(r["f"].getlength(ch) for ch in G.clusters(r["t"])) + tr * max(0, len(G.clusters(r["t"])) - 1)
            out.append((x, r, w))
            x += w + sp + (sp * 0.35 if r["e"] else 0)
        return out, x - sp
    wide = max(line_runs(l, TR)[1] for l in lines)
    cw, ch = int(wide) + 2 * M, th + 2 * M

    def ps(t):
        return (q(t / 1.0, 30),)

    def draw(t):
        p = ease(ps(t)[0])
        tr = TR * (1 - p)
        c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(c)
        for l in lines:
            runs, lw = line_runs(l, tr)
            x0 = (wide - lw) / 2 if al == "center" else (wide - lw) if al == "right" else 0
            for x, r, _ in runs:
                draw_run(d, M + x0 + x, M + l["base"], r, G.rgba(g["accent"] if r["e"] else g["color"]), tracking=tr)
        c = fade(c, min(1.0, p * 1.6))
        if p < 0.5:
            c = c.filter(ImageFilter.GaussianBlur(4 * (1 - 2 * p)))
        return c
    return frames(item, g, fr, (cw, ch), draw, ps)


def k_bar_reveal(item, g, fr):
    lines, tw, th, _ = layout(item, g, scale=0.9)
    al = align_of(item)
    px, py = 34, 20
    bw, bh = tw + 2 * px + 12, th + 2 * py
    cw, ch = bw + 2 * M, bh + 2 * M
    dark = g.get("stamp_box", {}).get("color", "#0A0A0A")

    def ps(t):
        return (q(t / 0.32), q((t - 0.12) / 0.4))

    def draw(t):
        pb, pt = (ease(x) for x in ps(t))
        c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(c)
        if pb > 0:
            d.rectangle([M, M, M + bw * pb, M + bh], fill=G.rgba(dark, 0.9))
            d.rectangle([M, M, M + 10, M + bh * min(1, pb * 1.5)], fill=G.rgba(g["accent"]))
        if pt > 0:
            lay = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            dl = ImageDraw.Draw(lay)
            for l in lines:
                for r in l["runs"]:
                    draw_run(dl, M + px + 12 + line_x(l, tw, al) + r["x"], M + py + l["base"], r,
                             G.rgba(g["accent"] if r["e"] else g["color"]))
            lay = lay.crop((0, 0, int(M + px + 12 + tw * pt) + 2, ch))
            c.alpha_composite(lay)
        return c
    item = dict(item)
    return frames(item, {**g, "shadow": None}, fr, (cw, ch), draw, ps)


def _mask_of(lines, tw, al, size, stroke=0):
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    for l in lines:
        for r in l["runs"]:
            draw_run(d, M + line_x(l, tw, al) + r["x"], M + l["base"], r, 255, stroke=stroke, stroke_fill=255)
    return m


def k_outline_stack(item, g, fr):
    """the words filled, with two outline copies stacked above them that rise out of the line and fade
    (one line); a longer text gets one outline copy offset behind it"""
    lines, tw, th, _ = layout(item, g, accent_emph=False)
    al = align_of(item)
    one = len(lines) == 1
    step = int((lines[0]["asc"] + lines[0]["desc"]) * 0.82) if one else 12
    top = 2 * step if one else 0
    cw, ch = tw + 2 * M + (0 if one else 30), th + 2 * M + top + (0 if one else 30)
    fill = _mask_of(lines, tw, al, (cw, ch))
    ring = ImageChops.subtract(_mask_of(lines, tw, al, (cw, ch), stroke=2), fill)
    acc = Image.new("RGBA", (cw, ch), G.rgba(g["accent"]))
    white = Image.new("RGBA", (cw, ch), G.rgba(g["color"]))
    copies = ((2, 0.3), (1, 0.6)) if one else ((1, 0.55),)

    def ps(t):
        return (q(t / 0.3), q((t - 0.2) / 0.55))

    def draw(t):
        pf, po = (ease(x) for x in ps(t))
        c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        if po > 0:
            lay = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            lay.paste(acc, (0, 0), ring)
            for k, a in copies:
                o = int(step * k * po)
                if one:   # stacked above: the copy moves up from the line
                    c.alpha_composite(fade(lay.crop((0, o, cw, ch)), a * po), (0, top - o) if top - o >= 0 else (0, 0))
                else:
                    c.alpha_composite(fade(lay.crop((0, 0, cw - o, ch - o)), a * po), (o, o))
        lay = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        lay.paste(white, (0, 0), fill)
        dy = int(24 * (1 - pf))
        c.alpha_composite(fade(lay.crop((0, 0, cw, ch - top - dy)), pf), (0, top + dy))
        return c
    return frames(item, g, fr, (cw, ch), draw, ps)


def _emph_box(lines, tw, al):
    """(x0, y0, x1, y1) of the emphasised words on their line (inside the content box), else the last line"""
    for l in lines:
        es = [r for r in l["runs"] if r["e"]]
        if es:
            lx = line_x(l, tw, al)
            return lx + es[0]["x"], l["base"] - l["asc"], lx + es[-1]["x"] + es[-1]["w"], l["base"] + l["desc"]
    l = lines[-1]
    lx = line_x(l, tw, al)
    return lx, l["base"] - l["asc"], lx + l["w"], l["base"] + l["desc"]


def _plain_in(item, g, lines, tw, al, c, p, accent_word=True):
    lay = Image.new("RGBA", c.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for l in lines:
        for r in l["runs"]:
            draw_run(d, M + line_x(l, tw, al) + r["x"], M + l["base"] + int(22 * (1 - p)), r,
                     G.rgba(g["accent"] if (r["e"] and accent_word) else g["color"]))
    c.alpha_composite(fade(lay, p))


def _stroke(d, pts, width, col):
    if len(pts) < 2:
        return
    d.line(pts, fill=col, width=width, joint="curve")
    r = width / 2
    for x, y in (pts[0], pts[-1]):
        d.ellipse([x - r, y - r, x + r, y + r], fill=col)


def k_underline_draw(item, g, fr):
    lines, tw, th, _ = layout(item, g)
    al = align_of(item)
    cw, ch = tw + 2 * M, th + 2 * M + 30
    x0, _, x1, y1 = _emph_box(lines, tw, al)
    rnd = random.Random(len(item["text"]))
    ph = rnd.random() * 6

    def ps(t):
        return (q(t / 0.35), q((t - 0.38) / 0.42))

    def draw(t):
        pt, pu = (ease(x) for x in ps(t))
        c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        _plain_in(item, g, lines, tw, al, c, pt)
        if pu > 0:
            n = 40
            pts = [(M + x0 - 6 + (x1 - x0 + 12) * k / n * pu,
                    M + y1 + 6 + 4 * math.sin(ph + 7 * k / n) - 3 * k / n) for k in range(n + 1)]
            _stroke(ImageDraw.Draw(c), pts, max(6, int(g["size"] * 0.075)), G.rgba(g["accent"]))
        return c
    return frames(item, g, fr, (cw, ch), draw, ps)


def k_circle_draw(item, g, fr):
    lines, tw, th, _ = layout(item, g)
    al = align_of(item)
    cw, ch = tw + 2 * M + 40, th + 2 * M + 40
    x0, y0, x1, y1 = _emph_box(lines, tw, al)
    cx, cy = M + (x0 + x1) / 2, M + (y0 + y1) / 2 + 4
    rx, ry = (x1 - x0) / 2 + 26, (y1 - y0) / 2 + 16

    def ps(t):
        return (q(t / 0.35), q((t - 0.4) / 0.55))

    def draw(t):
        pt, pc = (ease(x) for x in ps(t))
        c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        _plain_in(item, g, lines, tw, al, c, pt, accent_word=False)
        if pc > 0:
            n = 70
            turn = 2 * math.pi * 1.1 * pc
            pts = []
            for k in range(n + 1):
                a = -1.9 + turn * k / n
                wob = 1 + 0.05 * math.sin(3 * a) + 0.03 * k / n
                pts.append((cx + rx * wob * math.cos(a), cy + ry * wob * math.sin(a)))
            _stroke(ImageDraw.Draw(c), pts, max(5, int(g["size"] * 0.06)), G.rgba(g["accent"]))
        return c
    return frames(item, g, fr, (cw, ch), draw, ps)


def k_glow_type(item, g, fr):
    lines, tw, th, _ = layout(item, g)
    al = align_of(item)
    cw, ch = tw + 2 * M, th + 2 * M
    total = sum(len(r["t"]) for l in lines for r in l["runs"])
    type_s = min(1.0, 0.035 * total + 0.2)

    def ps(t):
        return (min(total, int(total * max(0.0, t) / type_s)), q((t - type_s * 0.6) / 0.6, 12))

    def draw(t):
        k, pg = ps(t)
        c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(c)
        left = k
        for l in lines:
            for r in l["runs"]:
                if left <= 0:
                    break
                rr = dict(r, t=r["t"][:left])
                left -= len(r["t"])
                draw_run(d, M + line_x(l, tw, al) + r["x"], M + l["base"], rr,
                         G.rgba(g["color"]))
        a = 0.55 + 0.35 * math.sin(math.pi * min(1.0, pg)) if pg > 0 else 0.4
        glow = c.filter(ImageFilter.GaussianBlur(14))
        tint = Image.new("RGBA", c.size, G.rgba(g["accent"]))
        tint.putalpha(glow.split()[3].point(lambda v: int(v * a)))
        out = Image.new("RGBA", c.size, (0, 0, 0, 0))
        out.alpha_composite(tint)
        out.alpha_composite(c)
        return out
    return frames(item, {**g, "shadow": {"blur": 10, "offset": [0, 3], "alpha": 0.5}}, fr, (cw, ch), draw, ps)


def k_big_small(item, g, fr):
    """the emphasised word(s) big, the words before it small above and the words after it small below, so the line
    still reads in order (V0010: "from one man" read "FROM MAN / ONE", "why stay for years?" read "WHY FOR YEARS? / STAY")"""
    ws = str(item["text"]).split()
    E = emph_indices(ws, item.get("emph"))
    if not E or len(E) == len(ws):
        E = {len(ws) - 1}
    i0, i1 = min(E), max(E)
    pre_t, big_t, post_t = " ".join(ws[:i0]).upper(), " ".join(ws[i0:i1 + 1]), " ".join(ws[i1 + 1:]).upper()
    tp = type_pair(g)
    sf = G.font(tp.get("body_font", "Inter.ttf"), g["size"] * 0.44, tp.get("body_weight"))
    TR = sf.size * 0.14
    big_item = {"text": big_t, "emph": big_t, "position": item.get("position")}
    blines, btw, bth, _ = layout(big_item, g, scale=1.35, max_w=G.W * 0.7)

    def sw_of(t):
        return int(sum(sf.getlength(ch) for ch in G.clusters(t)) + TR * max(0, len(G.clusters(t)) - 1)) + 2 if t else 0
    sh_, gap = sum(sf.getmetrics()), 10
    top = sh_ + gap if pre_t else 0
    bot = gap + sh_ if post_t else 0
    tw = max(btw, sw_of(pre_t), sw_of(post_t))
    cw, ch = tw + 2 * M, top + bth + bot + 2 * M
    al = align_of(item)

    def ps(t):
        return (q(t / 0.35), q((t - 0.15) / 0.45), q((t - 0.4) / 0.4))

    def small(c, t, y, p):
        if p <= 0 or not t:
            return
        w = sw_of(t)
        lay = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        sx = (tw - w) / 2 if al == "center" else (tw - w) if al == "right" else 0
        draw_run(ImageDraw.Draw(lay), M + sx - 40 * (1 - p), y + sf.getmetrics()[0], {"t": t, "f": sf},
                 G.rgba(g["color"]), tracking=TR)
        c.alpha_composite(fade(lay, p))

    def draw(t):
        p1, p2, p3 = (ease(x) for x in ps(t))
        c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        small(c, pre_t, M, p1)
        if p2 > 0:
            s = 0.86 + 0.14 * p2
            lay = Image.new("RGBA", (btw + 4, bth + 4), (0, 0, 0, 0))
            d = ImageDraw.Draw(lay)
            for l in blines:
                for r in l["runs"]:
                    draw_run(d, line_x(l, btw, al) + r["x"], l["base"], r, G.rgba(g["color"]))
            if s < 0.999:
                lay = lay.resize((max(1, int(lay.width * s)), max(1, int(lay.height * s))), Image.LANCZOS)
            bx = (tw - lay.width) / 2 if al == "center" else (tw - lay.width) if al == "right" else 0
            c.alpha_composite(fade(lay, p2), (int(M + bx), int(M + top)))
        small(c, post_t, M + top + bth + gap, p3)
        return c
    return frames(item, g, fr, (cw, ch), draw, ps)


def k_box_stack(item, g, fr):
    lines, tw, th, _ = layout(item, g, scale=0.86, max_w=G.W * 0.5)
    al = align_of(item)
    px, py, gap = 24, 10, 10
    dark = g.get("stamp_box", {}).get("color", "#0A0A0A")
    boxes, y = [], 0
    for l in lines:
        h = l["asc"] + l["desc"] + 2 * py
        boxes.append((l, y, h))
        y += h + gap
    bh = y - gap
    cw, ch = int(tw + 2 * px) + 2 * M + 60, bh + 2 * M

    def ps(t):
        return tuple(q((t - 0.1 * k) / 0.35) for k in range(len(boxes)))

    def draw(t):
        c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        for k, (l, y0, h) in enumerate(boxes):
            p = ease(ps(t)[k])
            if p <= 0:
                continue
            lay = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            d = ImageDraw.Draw(lay)
            wbox = l["w"] + 2 * px
            bx = (tw + 2 * px - wbox) / 2 if al == "center" else (tw + 2 * px - wbox) if al == "right" else 0
            x = M + bx - 50 * (1 - p)
            d.rectangle([x, M + y0, x + wbox, M + y0 + h], fill=G.rgba(dark, 0.9))
            es = [r for r in l["runs"] if r["e"]]
            if es:   # neighbouring emphasised words share one accent box
                d.rectangle([x + px + es[0]["x"] - 8, M + y0 + 4, x + px + es[-1]["x"] + es[-1]["w"] + 8, M + y0 + h - 4],
                            fill=G.rgba(g["accent"]))
            for r in l["runs"]:
                draw_run(d, x + px + r["x"], M + y0 + py + l["asc"], r,
                         G.rgba(dark if r["e"] else g["color"]))
            c.alpha_composite(fade(lay, p))
        return c
    return frames(item, {**g, "shadow": None}, fr, (cw, ch), draw, ps)


def k_brush_marker(item, g, fr):
    lines, tw, th, _ = layout(item, g, accent_emph=False)
    al = align_of(item)
    cw, ch = tw + 2 * M + 20, th + 2 * M
    x0, y0, x1, y1 = _emph_box(lines, tw, al)
    rnd = random.Random(sum(map(ord, item["text"])))
    top = [rnd.uniform(-5, 5) for _ in range(30)]
    bot = [rnd.uniform(-5, 5) for _ in range(30)]
    dark = g.get("stamp_box", {}).get("color", "#111111")

    def ps(t):
        return (q(t / 0.3), q((t - 0.3) / 0.26))

    def draw(t):
        pt, pm = (ease(x) for x in ps(t))
        c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        if pm > 0:
            ya, yb = M + y0 + (y1 - y0) * 0.12, M + y1 - (y1 - y0) * 0.05
            xa, xb = M + x0 - 14, M + x0 - 14 + (x1 - x0 + 28) * pm
            n = len(top) - 1
            poly = [(xa + (xb - xa) * k / n, ya + top[k]) for k in range(n + 1)] + \
                   [(xa + (xb - xa) * k / n, yb + bot[k]) for k in range(n, -1, -1)]
            ImageDraw.Draw(c).polygon(poly, fill=G.rgba(g["accent"], 0.92))
        lay = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        for l in lines:
            for r in l["runs"]:
                col = G.rgba(dark) if (r["e"] and pm >= 0.98) else G.rgba(g["color"])
                draw_run(d, M + line_x(l, tw, al) + r["x"], M + l["base"], r, col)
        c.alpha_composite(fade(lay, pt))
        return c
    return frames(item, g, fr, (cw, ch), draw, ps)


KINDS = {"word_stagger": k_word_stagger, "mask_rise": k_mask_rise, "tracking_in": k_tracking_in,
         "bar_reveal": k_bar_reveal, "outline_stack": k_outline_stack, "underline_draw": k_underline_draw,
         "circle_draw": k_circle_draw, "glow_type": k_glow_type, "big_small": k_big_small, "box_stack": k_box_stack,
         "brush_marker": k_brush_marker}


def k_kinetic(item, g, fr):
    """v6 `kinetic` scene: one key sentence set large, its words landing one by one, the emphasised word in the
    accent font and colour; dark ink when the scene's background is paper"""
    on_paper = item.get("ink") == "paper"
    ink = "#1C1A17" if on_paper else g["color"]
    acc = g.get("stamp_box", {}).get("color", "#111111") if on_paper and g.get("accent", "").upper() in ("#F2E8CF",) \
        else g["accent"]
    n_ch = len(str(item["text"]))
    scale = 1.45 if n_ch < 30 else 1.2 if n_ch < 60 else 0.95
    lines, tw, th, _ = layout(dict(item, position="center"), g, scale=scale, max_w=G.W * 0.78)
    allr = [(li, r) for li, l in enumerate(lines) for r in l["runs"]]
    span = max(0.6, min(item["dur"] * 0.55, 0.32 * len(allr)))
    step = span / max(1, len(allr))
    ox, oy = (G.W - tw) // 2, (G.H - th) // 2

    def ps(t):
        return tuple(q((t - k * step) / 0.35) for k in range(len(allr)))

    def draw(t):
        c = Image.new("RGBA", (G.W, G.H), (0, 0, 0, 0))
        for k, (li, r) in enumerate(allr):
            p = ease(ps(t)[k])
            if p <= 0:
                continue
            l = lines[li]
            lay = Image.new("RGBA", (G.W, G.H), (0, 0, 0, 0))
            draw_run(ImageDraw.Draw(lay), ox + line_x(l, tw, "center") + r["x"], oy + l["base"] + int(40 * (1 - p)), r,
                     G.rgba(acc if r["e"] else ink))
            c.alpha_composite(fade(lay, p))
        return c
    n = max(1, round(item["dur"] * G.FPS))
    for i in range(n):
        tt = i / G.FPS
        t, a_out = timing(item, g, tt)
        key = (ps(t), round(a_out, 2))
        fr.add(key, lambda t=t, a_out=a_out: fade(draw(t), a_out))
    return G.W, G.H, 0


KINDS["kinetic"] = k_kinetic

#!/usr/bin/env python3
"""Grampone "Stone Match" reel renderer.

    python3 render.py episodes/01.json            # full render (mp4 + cover)
    python3 render.py episodes/01.json --still 9  # one frame as PNG
    python3 render.py episodes/01.json --safe     # draw the safe-zone overlay

Everything episode-specific lives in the episode JSON. Layout and timing
that stay the same across the series live in the constants below.
"""
import argparse, json, math, os, subprocess, sys
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.abspath(__file__))
W, H, FPS = 1080, 1920, 30
DUR = 11.5

# ---- timeline (seconds) ------------------------------------------------
T_STONE_IN = (1.2, 1.65)      # slab slides in next to the cabinet swatch
T_ANSWER = (1.55, 2.1)        # "here's your stone." writes in
T_TO_ROW = (2.6, 3.0)         # swatches shrink to the label row
T_SKETCH = (2.6, 5.5)         # pencil draws the kitchen
T_FILL = (4.5, 7.2)           # stone, then cabinets, then hardware
T_HARDWARE = (6.85, 7.15)     # "+ brass" label
T_SETTLE = (7.05, 7.55)       # kitchen eases down to make room for the tagline
T_TAGLINE = (7.4, 8.3)
T_LOGO = (8.35, 8.6)
T_LOOP = (DUR - 0.3, DUR)     # ease back to the opening frame

# ---- layout (pixels on the 1080x1920 canvas) -----------------------------
SAFE_TOP, SAFE_BOTTOM, SAFE_RIGHT = 220, 1500, 940   # right limit applies below y=960
INK = (46, 44, 42)
HOOK_SIZE, LABEL_SIZE, SUB_SIZE, TAG_SIZE, EP_SIZE = 161, 86, 67, 87, 46
KITCHEN_DRAW = dict(scale=0.96, top=470)   # while it is drawn and filled
KITCHEN_END = dict(scale=0.86, top=762)    # after the tagline band opens
ROW_Y = 382                                # centre line of the label row
PENCIL_TIP = (31.0, 25.5)
PENCIL_ANGLE = 51.6


def ease(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def prog(t, span):
    return ease((t - span[0]) / (span[1] - span[0]))


def lerp(a, b, k):
    return a + (b - a) * k


def load(path, flags=cv2.IMREAD_UNCHANGED):
    img = cv2.imread(os.path.join(ROOT, path), flags)
    if img is None:
        sys.exit(f"missing asset: {path}")
    return img


class Text:
    """Handwritten text rendered once to an ink mask; can be written in left to right."""
    cache = {}

    def __init__(self, font_path, text, size, stroke=1):
        key = (text, size, stroke)
        if key not in Text.cache:
            font = ImageFont.truetype(font_path, size)
            l, t, r, b = font.getbbox(text, stroke_width=stroke)
            pad = 6
            im = Image.new("L", (r - l + 2 * pad, b - t + 2 * pad), 0)
            ImageDraw.Draw(im).text((pad - l, pad - t), text, font=font, fill=255,
                                    stroke_width=stroke, stroke_fill=255)
            Text.cache[key] = np.asarray(im, np.float32) / 255.0
        self.mask = Text.cache[key]
        self.h, self.w = self.mask.shape

    def draw(self, canvas, x, y, opacity=1.0, written=1.0, color=INK, boxes=None):
        """x, y = top-left. written 0..1 wipes the text in from the left."""
        if opacity <= 0 or written <= 0:
            return
        m = self.mask
        if written < 1:
            edge = written * (self.w + 30) - 15
            ramp = np.clip((edge - np.arange(self.w)) / 14.0, 0, 1)
            m = m * ramp[None, :]
        x, y = int(round(x)), int(round(y))
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(W, x + self.w), min(H, y + self.h)
        if x1 <= x0 or y1 <= y0:
            return
        a = (m[y0 - y:y1 - y, x0 - x:x1 - x] * opacity)[..., None]
        canvas[y0:y1, x0:x1] = canvas[y0:y1, x0:x1] * (1 - a) + np.array(color, np.float32) * a
        if boxes is not None and opacity * written > 0.5:
            boxes.append((x + 6, y + 6, x + self.w - 6, y + self.h - 6))


def over(canvas, rgb, alpha, x, y):
    """Composite an RGB float image with alpha (HxW) at top-left x, y."""
    h, w = alpha.shape
    x, y = int(round(x)), int(round(y))
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0:
        return
    a = alpha[y0 - y:y1 - y, x0 - x:x1 - x][..., None]
    src = rgb[y0 - y:y1 - y, x0 - x:x1 - x] if rgb.ndim == 3 else rgb
    canvas[y0:y1, x0:x1] = canvas[y0:y1, x0:x1] * (1 - a) + src * a


def tape_sprite(w, h):
    """Strip of masking tape: translucent cream with fine ridges."""
    rng = np.random.default_rng(7)
    ridges = 1 + 0.035 * np.sin(np.arange(w) * 1.9) + rng.normal(0, 0.012, w)
    rgb = np.array([226, 214, 178], np.float32)[None, None, :] * ridges[None, :, None]
    rgb = np.repeat(rgb, h, axis=0)
    a = np.full((h, w), 0.86, np.float32)
    a[:, :2] *= 0.6
    a[:, -2:] *= 0.6
    return rgb, a


class Swatch:
    """A photo taped to the paper. Drawn at any centre / width / rotation."""

    def __init__(self, path):
        img = load(path, cv2.IMREAD_COLOR)
        self.img = img[..., ::-1].astype(np.float32)
        self.aspect = img.shape[0] / img.shape[1]
        self.cache = {}

    def build(self, width):
        width = max(8, int(round(width)))
        if width in self.cache:
            return self.cache[width]
        h = int(round(width * self.aspect))
        src_w = self.img.shape[1]
        interp = cv2.INTER_AREA if width < src_w else cv2.INTER_CUBIC
        body = cv2.resize(self.img, (width, h), interpolation=interp)
        if width > src_w * 1.15:      # enlarged: restore a little bite
            blur = cv2.GaussianBlur(body, (0, 0), 2.0)
            body = np.clip(body + 0.6 * (body - blur), 0, 255)
        tw = int(np.clip(0.30 * width, 46, 240))
        th = int(np.clip(0.14 * tw, 16, 34))
        over_top = th // 2
        pad = 24
        ch, cw = h + over_top + 2 * pad, width + 2 * pad
        rgba = np.zeros((ch, cw, 4), np.float32)
        rgba[pad + over_top:pad + over_top + h, pad:pad + width, :3] = body
        rgba[pad + over_top:pad + over_top + h, pad:pad + width, 3] = 1
        trgb, ta = tape_sprite(tw, th)
        tx = pad + (width - tw) // 2 - int(0.04 * width)
        ty = pad
        reg = rgba[ty:ty + th, tx:tx + tw]
        a = ta[..., None]
        reg[..., :3] = reg[..., :3] * (1 - a) + trgb * a
        reg[..., 3] = np.maximum(reg[..., 3], ta)
        if len(self.cache) > 40:
            self.cache.clear()
        self.cache[width] = (rgba, pad, over_top, h)
        return self.cache[width]

    def draw(self, canvas, cx, cy, width, rot=0.0, opacity=1.0):
        rgba, pad, over_top, h = self.build(width)
        ch, cw = rgba.shape[:2]
        # rotate about the photo centre, onto a canvas-sized layer region
        size = int(math.hypot(ch, cw)) + 8
        M = cv2.getRotationMatrix2D((cw / 2, pad + over_top + h / 2), -rot, 1.0)
        M[0, 2] += size / 2 - cw / 2
        M[1, 2] += size / 2 - (pad + over_top + h / 2)
        lay = cv2.warpAffine(rgba, M, (size, size), flags=cv2.INTER_LINEAR)
        a = lay[..., 3] * opacity
        x, y = cx - size / 2, cy - size / 2
        sh = cv2.GaussianBlur(a, (0, 0), max(2.0, width * 0.012)) * 0.34
        over(canvas, np.array([40, 34, 28], np.float32), sh, x + 3, y + max(3, width * 0.012))
        over(canvas, lay[..., :3], a, x, y)


class Kitchen:
    """Line sketch that gets drawn, then filled with the finished render."""

    def __init__(self, cfg, paper):
        self.render = load(cfg["kitchenRender"], cv2.IMREAD_COLOR)[..., ::-1].astype(np.float32)
        h, w = self.render.shape[:2]
        self.h, self.w = h, w
        sk = load(cfg["kitchenSketch"], cv2.IMREAD_GRAYSCALE).astype(np.float32) / 255.0
        d = 1.0 - sk                                   # darkness of the pencil line
        line = d > 0.05
        # reveal time of each line pixel, 0..1 across the sketch
        if cfg.get("lineTiming"):
            raw = load(cfg["lineTiming"]).astype(np.float32)
            tl = np.where(raw >= 65535, 9.0, raw / 65000.0)
        else:
            tl = auto_line_timing(line)
        tl = np.where(line, tl, 9.0).astype(np.float32)
        # thicker, darker strokes (about 2x) so they read on a phone
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        self.line = np.clip(cv2.dilate(d, k) * 1.55, 0, 0.9)
        self.line[self.line < 0.08] = 0
        self.tl = cv2.erode(tl, k)
        # filled areas
        if cfg.get("kitchenFillMask"):
            a = load(cfg["kitchenFillMask"], cv2.IMREAD_GRAYSCALE).astype(np.float32) / 255.0
        else:
            a = auto_fill_mask(self.render)
        self.fill = a
        if cfg.get("fillTiming"):
            raw = load(cfg["fillTiming"]).astype(np.float32)
            tf = np.where(raw >= 65535, 9.0, raw / 65000.0).astype(np.float32)
            tf = cv2.medianBlur(tf, 5)
        else:
            tf = auto_fill_timing(a)
        self.tf = np.where(a > 0.04, np.minimum(tf, 1.0), 9.0).astype(np.float32)
        self.line_rgb = np.array([38, 38, 40], np.float32)

    def pencil_path(self, n_frames):
        """Where the pencil tip is (kitchen pixels) for each output frame, or None."""
        ys, xs = np.where(self.tl <= 1.0)
        ts = self.tl[ys, xs]
        pts = []
        cur = None
        for f in range(n_frames):
            t = f / FPS
            k1 = (t - T_SKETCH[0]) / (T_SKETCH[1] - T_SKETCH[0])
            k0 = k1 - (2.0 / FPS) / (T_SKETCH[1] - T_SKETCH[0])
            sel = (ts > k0) & (ts <= k1)
            if sel.sum() > 6:
                target = np.array([np.median(xs[sel]), np.median(ys[sel])], np.float32)
                cur = target if cur is None else cur + (target - cur) * 0.45
            pts.append(None if cur is None or k1 > 1.02 else cur.copy())
        return pts

    def activity(self, n_frames):
        """Share of the sketch drawn in each frame (drives the pencil sound)."""
        ts = self.tl[self.tl <= 1.0]
        edges = [((f / FPS) - T_SKETCH[0]) / (T_SKETCH[1] - T_SKETCH[0]) for f in range(n_frames + 1)]
        hist, _ = np.histogram(ts, bins=edges)
        return hist / max(1, hist.max())

    def layer(self, t):
        """Premultiplied colour and alpha at native size for time t."""
        kl = (t - T_SKETCH[0]) / (T_SKETCH[1] - T_SKETCH[0])
        kf = (t - T_FILL[0]) / (T_FILL[1] - T_FILL[0])
        la = self.line * np.clip((kl - self.tl) / 0.02 + 1, 0, 1)
        fa = self.fill * np.clip((kf - self.tf) / 0.035, 0, 1)
        alpha = la * (1 - fa) + fa
        pm = (self.line_rgb * (la * (1 - fa))[..., None]) + self.render * fa[..., None]
        return pm, alpha

    def place(self, t):
        k = prog(t, T_SETTLE)
        s = lerp(KITCHEN_DRAW["scale"], KITCHEN_END["scale"], k)
        top = lerp(KITCHEN_DRAW["top"], KITCHEN_END["top"], k)
        x0 = (W - self.w * s) / 2
        return s, x0, top

    def draw(self, canvas, t):
        if t < T_SKETCH[0]:
            return
        pm, alpha = self.layer(t)
        s, x0, top = self.place(t)
        M = np.array([[s, 0, x0], [0, s, top]], np.float32)
        pm = cv2.warpAffine(pm, M, (W, H), flags=cv2.INTER_AREA)
        al = cv2.warpAffine(alpha, M, (W, H), flags=cv2.INTER_AREA)
        canvas *= (1 - al[..., None])
        canvas += pm


def auto_line_timing(line):
    """No timing map supplied: draw connected strokes one after another, top-left first."""
    n, lab, st, cen = cv2.connectedComponentsWithStats(line.astype(np.uint8), 8)
    order = np.argsort([cen[i][1] * 0.6 + cen[i][0] * 0.4 if i else -1 for i in range(n)])
    rank = np.zeros(n, np.float32)
    total = float(max(1, st[1:, 4].sum()))
    acc = 0.0
    for i in order:
        if i == 0:
            continue
        rank[i] = acc / total
        acc += st[i, 4]
    return rank[lab]


def auto_fill_mask(render):
    """No fill mask supplied: anything clearly coloured or darker than paper is 'filled'."""
    f = render
    sat = f.max(2) - f.min(2)
    dark = 235 - f.mean(2)
    a = np.clip((np.maximum(sat, dark) - 22) / 30.0, 0, 1)
    a = cv2.morphologyEx(a, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    return cv2.GaussianBlur(a, (5, 5), 0)


def auto_fill_timing(a):
    """No timing map supplied: fill each region in turn, as a soft wipe from its centre."""
    n, lab, st, cen = cv2.connectedComponentsWithStats((a > 0.3).astype(np.uint8), 8)
    big = [i for i in range(1, n) if st[i, 4] > 1500]
    big.sort(key=lambda i: cen[i][1])
    tf = np.full(a.shape, 1.0, np.float32)
    yy, xx = np.mgrid[0:a.shape[0], 0:a.shape[1]].astype(np.float32)
    for j, i in enumerate(big):
        m = lab == i
        d = np.hypot(xx - cen[i][0], yy - cen[i][1])
        d = d / max(1.0, d[m].max())
        tf[m] = (j + 0.9 * d[m]) / len(big)
    return cv2.GaussianBlur(tf, (0, 0), 3)


class Reel:
    def __init__(self, cfg, safe=False):
        self.cfg, self.safe = cfg, safe
        self.paper = load("assets/common/paper.png", cv2.IMREAD_COLOR)[..., ::-1].astype(np.float32)
        self.font = os.path.join(ROOT, "assets/fonts/ReenieBeanie.ttf")
        self.cab = Swatch(cfg["cabinetSwatch"])
        self.stone = Swatch(cfg["stoneImage"])
        self.kitchen = Kitchen(cfg, self.paper)
        self.n = int(round(DUR * FPS))
        self.pencil_pts = self.kitchen.pencil_path(self.n)
        pen = load("assets/common/pencil.png")
        self.pencil = pen[..., [2, 1, 0, 3]].astype(np.float32)
        self.pencil[..., 3] /= 255.0
        wm = load("assets/common/wordmark.png")
        self.wm_a = wm[..., 3].astype(np.float32) / 255.0
        self.wm_rgb = wm[..., [2, 1, 0]].astype(np.float32)
        self.text_boxes = []
        self.first = None

    def T(self, text, size, stroke=1):
        return Text(self.font, text, size, stroke)

    # -- swatch positions over time ---------------------------------------
    def swatches(self, c, t):
        cab_big = (540, 985, 640, -1.2)
        cab_mid = (806, 1262, 404, 3.4)
        cab_row = (768, ROW_Y, 104, 2.0)
        st_out = (-560, 930, 860, -9.0)
        st_mid = (505, 868, 860, -1.4)
        st_row = (200, ROW_Y, 272, -1.2)
        k1, k2 = prog(t, T_STONE_IN), prog(t, T_TO_ROW)
        cab = [lerp(lerp(a, b, k1), r, k2) for a, b, r in zip(cab_big, cab_mid, cab_row)]
        st = [lerp(lerp(a, b, k1), r, k2) for a, b, r in zip(st_out, st_mid, st_row)]
        if t >= T_STONE_IN[0]:
            self.stone.draw(c, *st)
        self.cab.draw(c, *cab)

    def labels(self, c, t):
        cfg = self.cfg
        row = prog(t, (T_TO_ROW[0] + 0.15, T_TO_ROW[1] + 0.15))
        b = self.text_boxes
        self.T(cfg["stoneName"], LABEL_SIZE).draw(c, 352, ROW_Y - 78, opacity=row, boxes=b)
        self.T(cfg["stoneType"], SUB_SIZE).draw(c, 356, ROW_Y + 4, opacity=row * 0.82, boxes=b)
        self.T(cfg["cabinetName"], LABEL_SIZE).draw(c, 838, ROW_Y - 78, opacity=row, boxes=b)
        hw = (t - T_HARDWARE[0]) / (T_HARDWARE[1] - T_HARDWARE[0])
        self.T("+ " + cfg["hardware"], SUB_SIZE).draw(c, 842, ROW_Y + 4, opacity=0.82,
                                                     written=min(1, max(0, hw)), boxes=b)
        self.T(f"Stone Match No. {cfg['episode']}", EP_SIZE, 0).draw(c, 66, 242, opacity=0.62, boxes=b)

    def hook(self, c, t):
        cfg = self.cfg
        out = 1 - prog(t, (T_TO_ROW[0], T_TO_ROW[0] + 0.25))
        if out <= 0:
            return
        b = self.text_boxes
        hk = self.T(cfg["hookText"], HOOK_SIZE, 2)
        y = lerp(318, 348, prog(t, T_STONE_IN))
        hk.draw(c, (W - hk.w) / 2, y, opacity=out, boxes=b)
        if t >= T_ANSWER[0]:
            words = cfg["answerText"].split(" ")
            cut = max(1, len(words) - 1)
            lines = [" ".join(words[:cut]), " ".join(words[cut:])]
            span = T_ANSWER[1] - T_ANSWER[0]
            total = sum(len(s) for s in lines)
            start, y = T_ANSWER[0], 1150
            for s in lines:
                if not s:
                    continue
                dur = span * len(s) / total
                tx = self.T(s, 118, 2)
                tx.draw(c, 96, y, opacity=out, written=min(1, max(0, (t - start) / dur)), boxes=b)
                start += dur
                y += 112
            nm = self.T(f"{cfg['stoneName']} {cfg['stoneType']}", SUB_SIZE)
            nm.draw(c, 100, y + 14, opacity=out * 0.82 * prog(t, (T_ANSWER[1], T_ANSWER[1] + 0.2)), boxes=b)

    def tagline(self, c, t):
        cfg = self.cfg
        b = self.text_boxes
        parts = cfg["tagline"].split(", ", 1)
        lines = [parts[0] + ","] + parts[1:] if len(parts) == 2 else [cfg["tagline"]]
        span = T_TAGLINE[1] - T_TAGLINE[0]
        total = sum(len(s) for s in lines)
        start, y = T_TAGLINE[0], 484
        for s in lines:
            dur = span * len(s) / total
            tx = self.T(s, TAG_SIZE, 1)
            tx.draw(c, (W - tx.w) / 2, y, written=min(1, max(0, (t - start) / dur)), boxes=b)
            start += dur
            y += 88
        k = prog(t, T_LOGO)
        if k > 0:
            sc = lerp(1.06, 0.92, k)
            a = cv2.resize(self.wm_a, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA)
            h, w = a.shape
            cx, cy = W / 2, 708
            over(c, np.array([22, 22, 22], np.float32), a * k, cx - w / 2, cy - h / 2)
            if k > 0.5:
                b.append((int(cx - w / 2), int(cy - h / 2), int(cx + w / 2), int(cy + h / 2)))

    def draw_pencil(self, c, t, f):
        p = self.pencil_pts[f] if f < len(self.pencil_pts) else None
        s, x0, top = self.kitchen.place(t)
        enter = prog(t, (T_SKETCH[0] - 0.15, T_SKETCH[0] + 0.2))
        leave = prog(t, (T_SKETCH[1], T_SKETCH[1] + 0.45))
        if enter <= 0 or leave >= 1:
            return
        if p is None:
            pts = [q for q in self.pencil_pts if q is not None]
            p = pts[0] if t < T_SKETCH[1] else pts[-1]
        tip = np.array([x0 + p[0] * s, top + p[1] * s], np.float32)
        off = np.array([760.0, 900.0], np.float32)
        tip = tip + off * (1 - enter) + off * leave
        ang = PENCIL_ANGLE + 3.0 * math.sin(t * 9.0)
        ph, pw = self.pencil.shape[:2]
        M = cv2.getRotationMatrix2D(PENCIL_TIP, -ang, 1.0)
        M[0, 2] += tip[0] - PENCIL_TIP[0]
        M[1, 2] += tip[1] - PENCIL_TIP[1]
        lay = cv2.warpAffine(self.pencil, M, (W, H), flags=cv2.INTER_LINEAR)
        a = lay[..., 3]
        sh = cv2.GaussianBlur(a, (0, 0), 7) * 0.30
        sh = np.roll(np.roll(sh, 16, axis=0), -10, axis=1)
        c *= (1 - sh[..., None] * 0.9)
        c *= (1 - a[..., None])
        c += lay[..., :3] * a[..., None]

    def safe_overlay(self, c):
        red = np.array([230, 40, 40], np.float32)
        for (x0, y0, x1, y1) in [(0, 0, W, SAFE_TOP), (0, SAFE_BOTTOM, W, H), (SAFE_RIGHT, H // 2, W, SAFE_BOTTOM)]:
            c[y0:y1, x0:x1] = c[y0:y1, x0:x1] * 0.72 + red * 0.28
        cy0, cy1 = (H - 1440) // 2, (H + 1440) // 2
        c[cy0:cy0 + 3] = (40, 90, 230)
        c[cy1 - 3:cy1] = (40, 90, 230)
        for (x0, y0, x1, y1) in self.text_boxes:
            x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W - 1, x1), min(H - 1, y1)
            c[y0:y0 + 2, x0:x1] = (20, 160, 60)
            c[y1 - 2:y1, x0:x1] = (20, 160, 60)
            c[y0:y1, x0:x0 + 2] = (20, 160, 60)
            c[y0:y1, x1 - 2:x1] = (20, 160, 60)

    def frame(self, f, loop=True):
        t = f / FPS
        c = self.paper.copy()
        self.text_boxes = []
        self.kitchen.draw(c, t)
        self.swatches(c, t)
        self.hook(c, t)
        self.labels(c, t)
        if t >= T_TAGLINE[0]:
            self.tagline(c, t)
        self.draw_pencil(c, t, f)
        if loop and t > T_LOOP[0]:
            if self.first is None:
                self.first = self.frame(0, loop=False).astype(np.float32)
            k = prog(t, (T_LOOP[0], T_LOOP[1] + 1.0 / FPS))
            c = c * (1 - k) + self.first * k
        if self.safe:
            self.safe_overlay(c)
        return np.clip(c, 0, 255).astype(np.uint8)

    def violations(self):
        bad = []
        for (x0, y0, x1, y1) in self.text_boxes:
            if y0 < SAFE_TOP or y1 > SAFE_BOTTOM or (x1 > SAFE_RIGHT and y1 > H // 2):
                bad.append((x0, y0, x1, y1))
        return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("episode")
    ap.add_argument("--still", type=float, action="append", help="render one frame at this time (s)")
    ap.add_argument("--safe", action="store_true", help="draw the safe-zone overlay")
    ap.add_argument("--no-loop", action="store_true")
    ap.add_argument("--out", default=os.path.join(ROOT, "out"))
    args = ap.parse_args()
    cfg = json.load(open(args.episode))
    os.makedirs(args.out, exist_ok=True)
    reel = Reel(cfg, safe=args.safe)
    name = cfg.get("output", f"grampone_stone_match_{cfg['episode']}")

    if args.still:
        for t in args.still:
            img = reel.frame(int(round(t * FPS)), loop=not args.no_loop)
            p = os.path.join(args.out, f"still_{t:04.1f}{'_safe' if args.safe else ''}.png")
            cv2.imwrite(p, img[..., ::-1])
            print(p, "text outside safe zones:", reel.violations())
        return

    # cover: finished frame, before the loop fade
    cover = reel.frame(int(round((T_LOOP[0] - 0.2) * FPS)), loop=False)
    cv2.imwrite(os.path.join(args.out, name + "_cover.png"), cover[..., ::-1])

    import make_audio
    wav = os.path.join(args.out, name + "_mix.wav")
    make_audio.mix(os.path.join(ROOT, cfg["music"]), wav, DUR, dict(
        tape=[T_STONE_IN[1] - 0.05, T_TO_ROW[1] - 0.03],
        sketch=T_SKETCH, activity=reel.kitchen.activity(reel.n).tolist(), fps=FPS,
        writing=[T_ANSWER, T_TAGLINE], fills=[T_FILL[0], T_FILL[0] + 0.75, T_FILL[0] + 1.75],
        hardware=T_HARDWARE[0], settle=T_SETTLE[0], chime=T_LOGO[0] + 0.12))

    mp4 = os.path.join(args.out, name + ".mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-i", wav,
           "-c:v", "libx264", "-preset", "slow", "-pix_fmt", "yuv420p", "-profile:v", "high",
           "-b:v", "13M", "-minrate", "13M", "-maxrate", "13M", "-bufsize", "13M",
           "-x264-params", "nal-hrd=cbr:force-cfr=1", "-r", str(FPS),
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
           "-shortest", "-movflags", "+faststart", mp4]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for f in range(reel.n):
        enc.stdin.write(reel.frame(f, loop=not args.no_loop).tobytes())
        if f % 60 == 0:
            print(f"frame {f}/{reel.n}", flush=True)
    enc.stdin.close()
    enc.wait()
    os.remove(wav)
    print("wrote", mp4)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Grampone "Stone Match" scene reel: one illustrated scene, pencilled in,
then washed with colour (cabinets first, stone second), with small living
touches (steam, candle flicker, a sleeping dog breathing).

    python3 scene_reel.py episodes/02.json            # mp4 + cover
    python3 scene_reel.py episodes/02.json --still 5  # one frame as PNG
"""
import argparse, json, math, os, subprocess
import numpy as np, cv2
from render import W, H, FPS, ROOT, PENCIL_TIP, PENCIL_ANGLE, Text, ease, prog, load, over

DUR = 12.0
INK = (92, 62, 44)                 # warm brown for handwriting and wordmark
T_LINES = (0.2, 1.7)               # pencil firms up the ghost sketch
T_WOOD = (1.5, 3.5)                # walnut washes in
T_HOOK_OUT = (2.9, 3.3)
T_ANSWER = (3.3, 4.0)
T_STONE = (4.0, 6.5)               # stone washes in
T_REST = (6.2, 6.9)                # oranges, candles, soft shading
T_ANSWER_OUT = (7.3, 7.7)
T_TAG = (7.8, 9.3)
T_LOGO = (9.4, 9.9)
T_LOOP = (DUR - 0.3, DUR)
ZOOM = (1.0, 1.05)                 # slow push-in, done by T_TAG
ZOOM_C = (560.0, 1040.0)


def noise(shape, sigma, seed):
    n = np.random.default_rng(seed).random(shape).astype(np.float32)
    n = cv2.GaussianBlur(n, (0, 0), sigma)
    return (n - n.min()) / (n.max() - n.min())


class SceneReel:
    def __init__(self, cfg):
        self.cfg = cfg
        self.n = int(DUR * FPS)
        self.font = os.path.join(ROOT, "assets/fonts/ReenieBeanie.ttf")
        img = cv2.resize(load(cfg["scene"], cv2.IMREAD_COLOR), (W, H), interpolation=cv2.INTER_AREA)
        self.full = img[..., ::-1].astype(np.float32)
        full = self.full
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.float32)
        hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
        self.paper = np.median(full[40:200].reshape(-1, 3), axis=0)

        # coloured areas -> pencil-only version (paper + line work)
        col = cv2.GaussianBlur((np.clip((sat - 55) / 40, 0, 1)), (0, 0), 3)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) + 1
        dodge = np.clip(gray / cv2.GaussianBlur(gray, (0, 0), 9), 0, 1) ** 1.6
        d = (1 - dodge)[..., None]
        pencil = self.paper * (1 - d) + np.array(INK, np.float32) * d
        self.lines = full * (1 - col[..., None]) + pencil * col[..., None]
        self.darkness = 1 - np.clip(cv2.cvtColor(self.lines.astype(np.uint8), cv2.COLOR_RGB2GRAY) / self.paper.mean(), 0, 1)

        wood = ((hue < 22) & (sat > 95) & (val < 185)).astype(np.float32)
        wood = cv2.morphologyEx(wood, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
        wood = cv2.morphologyEx(wood, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
        self.wood = cv2.GaussianBlur(wood, (0, 0), 2.5)

        xx, yy = np.meshgrid(np.linspace(0, 1, W, dtype=np.float32), np.linspace(0, 1, H, dtype=np.float32))
        self.tm_lines = 0.75 * xx + 0.25 * yy + 0.10 * noise((H, W), 60, 1)
        self.tm_wood = 0.8 * xx + 0.2 * (1 - yy) + 0.16 * noise((H, W), 45, 2)
        self.tm_stone = 0.55 * (1 - xx) + 0.45 * yy + 0.16 * noise((H, W), 45, 3)
        for k in ("tm_lines", "tm_wood", "tm_stone"):
            m = getattr(self, k)
            setattr(self, k, (m - m.min()) / (m.max() - m.min()))

        self.pencil = load("assets/common/pencil.png").astype(np.float32) / 255.0
        self.pencil[..., :3] = self.pencil[..., 2::-1]
        wm = load("assets/common/wordmark.png")
        self.wordmark = (wm[..., 3] if wm.ndim == 3 and wm.shape[2] == 4 else wm).astype(np.float32) / 255.0
        self.sx, self.sy = W / 1152.0, H / 2048.0   # scene coordinates were measured on the 1152x2048 original
        self.boxes = []

    # -- helpers ---------------------------------------------------------
    def T(self, text, size):
        return Text(self.font, text, size, 1)

    def wash(self, t, span, tm, soft=0.10):
        p = prog(t, span)
        return np.clip((p * (1 + soft) - tm) / soft, 0, 1)

    def zoom(self, t):
        return ZOOM[0] + (ZOOM[1] - ZOOM[0]) * ease(t / T_TAG[0])

    def pt(self, x, y, z):
        """scene point (original 1152x2048 pixels) -> canvas after zoom."""
        x, y = x * self.sx, y * self.sy
        return ZOOM_C[0] + (x - ZOOM_C[0]) * z, ZOOM_C[1] + (y - ZOOM_C[1]) * z

    # -- layers ----------------------------------------------------------
    def scene(self, t):
        a_l = 0.38 + 0.62 * self.wash(t, T_LINES, self.tm_lines)
        c = self.paper + (self.lines - self.paper) * a_l[..., None]
        a_w = (self.wash(t, T_WOOD, self.tm_wood) * self.wood)[..., None]
        c = c * (1 - a_w) + self.full * a_w
        a_s = self.wash(t, T_STONE, self.tm_stone)
        a_s = np.maximum(a_s * (1 - self.wood), 0)[..., None]
        c = c * (1 - a_s) + self.full * a_s
        r = prog(t, T_REST)
        c = c * (1 - r) + self.full * r
        return c

    def breathe(self, c, t):
        """the sleeping dog's back rises a pixel or two."""
        x0, y0, x1, y1 = int(830 * self.sx), int(1430 * self.sy), int(1140 * self.sx), int(1625 * self.sy)
        reg = c[y0:y1, x0:x1]
        h, w = reg.shape[:2]
        k = 1 + 0.018 * (0.5 + 0.5 * math.sin(t * 2 * math.pi / 3.0))
        big = cv2.resize(reg, (w, int(round(h * k))), interpolation=cv2.INTER_LINEAR)[-h:]
        m = np.zeros((h, w), np.float32)
        cv2.ellipse(m, (w // 2, h // 2), (int(w * 0.36), int(h * 0.34)), 0, 0, 360, 1, -1)
        m = cv2.GaussianBlur(m, (0, 0), 18)[..., None]
        c[y0:y1, x0:x1] = reg * (1 - m) + big * m

    def candles(self, c, t, strength):
        for i, (x, y) in enumerate([(258, 1062), (300, 1132)]):
            x, y = x * self.sx, y * self.sy
            fl = 0.75 + 0.15 * math.sin(t * 11 + i * 2) + 0.10 * math.sin(t * 23.7 + i)
            r = 46
            yy, xx = np.mgrid[-r:r + 1, -r:r + 1].astype(np.float32)
            g = np.exp(-(xx ** 2 + yy ** 2) / (2 * (r / 2.6) ** 2)) * 0.30 * fl * strength
            over(c, np.array([255, 176, 84], np.float32), g, x - r, y - r)

    def steam(self, c, t, strength):
        if strength <= 0:
            return
        lay = np.zeros((300, 200), np.float32)
        for i in range(3):
            ph = (t / 3.2 + i / 3.0) % 1.0
            ys = np.linspace(0, 1, 40)
            y = 285 - (ph * 150 + ys * 110)
            x = 100 + (i - 1) * 16 + 13 * np.sin(ys * 5.5 + t * 1.6 + i * 2.1) * (0.4 + ys)
            a = math.sin(math.pi * ph) ** 1.2
            pts = np.stack([x, y], 1).astype(np.int32).reshape(-1, 1, 2)
            tmp = np.zeros_like(lay)
            cv2.polylines(tmp, [pts], False, 1.0, 3, cv2.LINE_AA)
            fade = np.clip((np.arange(300, dtype=np.float32) - 10) / 120, 0, 1)[:, None]
            lay = np.maximum(lay, tmp * a * fade)
        lay = cv2.GaussianBlur(lay, (0, 0), 2.2) * 0.42 * strength
        mx, my = 420 * self.sx, 1040 * self.sy       # just above the mug
        over(c, np.array(INK, np.float32), lay, mx - 100, my - 285)

    def draw_pencil(self, c, t):
        enter = prog(t, (T_LINES[0] - 0.2, T_LINES[0] + 0.15))
        leave = prog(t, (T_LINES[1] - 0.1, T_LINES[1] + 0.4))
        if enter <= 0 or leave >= 1:
            return
        p = prog(t, T_LINES)
        tip = np.array([80 + 920 * p, 1000 + 330 * math.sin(t * 7.5) + 60 * math.sin(t * 19)], np.float32)
        off = np.array([760.0, 900.0], np.float32)
        tip = tip + off * (1 - enter) + off * leave
        ang = PENCIL_ANGLE + 3.0 * math.sin(t * 9.0)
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

    def text(self, c, t):
        b = self.boxes
        cfg = self.cfg
        hook = self.T(cfg["hookText"], 150)
        hook.draw(c, (W - hook.w) / 2, 232, opacity=1 - prog(t, T_HOOK_OUT), color=INK, boxes=b)
        ans = self.T(cfg["answerText"], 118)
        ans.draw(c, (W - ans.w) / 2, 250, opacity=1 - prog(t, T_ANSWER_OUT),
                 written=prog(t, T_ANSWER), color=INK, boxes=b)
        lines = cfg["tagline"]
        span = (T_TAG[1] - T_TAG[0]) / len(lines)
        for i, s in enumerate(lines):
            tx = self.T(s, 92)
            tx.draw(c, (W - tx.w) / 2, 226 + 76 * i,
                    written=prog(t, (T_TAG[0] + i * span, T_TAG[0] + (i + 1) * span)), color=INK, boxes=b)
        k = prog(t, T_LOGO)
        if k > 0:                                   # wordmark sits on the plaster hood
            z = self.zoom(t)
            cx, cy = self.pt(738, 610, z)
            w = int(270 * z)
            a = cv2.resize(self.wordmark, (w, int(self.wordmark.shape[0] * w / self.wordmark.shape[1])),
                           interpolation=cv2.INTER_AREA)
            over(c, np.array(INK, np.float32), a * k * 0.88, cx - w / 2, cy - a.shape[0] / 2)
            if k > 0.5:
                b.append((int(cx - w / 2), int(cy - a.shape[0] / 2), int(cx + w / 2), int(cy + a.shape[0] / 2)))

    # -- frame -----------------------------------------------------------
    def compose(self, t):
        c = self.scene(t)
        live = prog(t, (T_LINES[1] - 0.4, T_LINES[1] + 0.4))
        self.breathe(c, t)
        self.candles(c, t, 0.35 * live + 0.65 * prog(t, T_REST))
        self.steam(c, t, live)
        z = self.zoom(t)
        if z > 1.0005:
            M = np.float32([[z, 0, ZOOM_C[0] * (1 - z)], [0, z, ZOOM_C[1] * (1 - z)]])
            c = cv2.warpAffine(c, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        self.draw_pencil(c, t)
        self.boxes = []
        self.text(c, t)
        return c

    def frame(self, f, loop=True):
        t = f / FPS
        c = self.compose(t)
        k = prog(t, T_LOOP) if loop else 0
        if k > 0:
            c = c * (1 - k) + self.compose(0.0) * k
        return np.clip(c, 0, 255).astype(np.uint8)

    def activity(self):
        return [1.0 if T_LINES[0] <= f / FPS <= T_LINES[1] else 0.0 for f in range(self.n)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("episode")
    ap.add_argument("--still", type=float, action="append")
    ap.add_argument("--no-loop", action="store_true")
    ap.add_argument("--out", default=os.path.join(ROOT, "out"))
    args = ap.parse_args()
    cfg = json.load(open(args.episode))
    os.makedirs(args.out, exist_ok=True)
    reel = SceneReel(cfg)
    name = cfg["output"]
    if args.still:
        for t in args.still:
            p = os.path.join(args.out, f"scene_still_{t:04.1f}.png")
            cv2.imwrite(p, reel.frame(int(round(t * FPS)), loop=not args.no_loop)[..., ::-1])
            print(p)
        return
    cover = reel.frame(int(round((T_LOOP[0] - 0.2) * FPS)), loop=False)
    cv2.imwrite(os.path.join(args.out, name + "_cover.png"), cover[..., ::-1])

    import make_audio
    wav = os.path.join(args.out, name + "_mix.wav")
    make_audio.mix(os.path.join(ROOT, cfg["music"]), wav, DUR, dict(
        sketch=T_LINES, activity=reel.activity(), fps=FPS,
        writing=[T_ANSWER, T_TAG], fills=[T_WOOD[0], T_STONE[0], T_STONE[0] + 1.1],
        chime=T_LOGO[0] + 0.1))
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
    enc.stdin.close()
    enc.wait()
    os.remove(wav)
    print("wrote", mp4)


if __name__ == "__main__":
    main()

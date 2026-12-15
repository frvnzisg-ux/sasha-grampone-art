#!/usr/bin/env python3
"""Checks for a rendered episode.

    python3 verify.py episodes/01.json

Writes stills, a 2 fps contact sheet and a safe-zone frame to out/check/,
and prints: empty-background share per still, safe-zone result, ffprobe
facts and loudness.
"""
import json, os, subprocess, sys
import numpy as np, cv2
import render, make_audio

TIMES = [0.0, 1.0, 2.0, 3.0, 4.0, 5.5, 7.5, 9.0, 11.0]


def main():
    cfg = json.load(open(sys.argv[1]))
    name = cfg.get("output", f"grampone_stone_match_{cfg['episode']}")
    mp4 = os.path.join(render.ROOT, "out", name + ".mp4")
    chk = os.path.join(render.ROOT, "out", "check")
    os.makedirs(chk, exist_ok=True)
    paper = cv2.imread(os.path.join(render.ROOT, "assets/common/paper.png")).astype(np.int16)

    def bg_share(img):
        # a pixel is "background" when every channel is within 12 levels of the bare paper
        return float((np.abs(img.astype(np.int16) - paper).max(2) < 12).mean())

    print("still   empty background")
    worst = 0
    for t in TIMES:
        p = os.path.join(chk, f"still_{t:04.1f}.png")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", mp4, "-vf", f"select=eq(n\\,{int(round(t * 30))})",
                        "-frames:v", "1", p], check=True)
        s = bg_share(cv2.imread(p))
        worst = max(worst, s)
        print(f"{t:5.1f}s  {s * 100:5.1f}%  {'OK' if s <= 0.70 else 'over 70%'}")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", mp4, "-vf", "fps=2,scale=270:-1,tile=8x3",
                    "-frames:v", "1", os.path.join(chk, "contact_sheet.png")], check=True)

    # every frame, not just the stills
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", mp4, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                       capture_output=True)
    fr = np.frombuffer(p.stdout, np.uint8).reshape(-1, 1920, 1080, 3)
    shares = [bg_share(f) for f in fr]
    over = [i / 30 for i, s in enumerate(shares) if s > 0.70]
    if over:
        print(f"frames over 70% empty: {over[0]:.2f}s to {over[-1]:.2f}s ({len(over)} frames), peak {max(shares) * 100:.1f}%")
    else:
        print("no frame is over 70% empty")

    reel = render.Reel(cfg, safe=True)
    f = int(round((render.T_LOOP[0] - 0.2) * render.FPS))
    img = reel.frame(f, loop=False)
    cv2.imwrite(os.path.join(chk, "final_safe_zones.png"), img[..., ::-1])
    bad = set()
    for g in range(0, reel.n):
        reel.safe = False
        reel.frame(g, loop=False)
        bad.update(reel.violations())
    print("text/logo boxes outside the safe zones (all frames):", sorted(bad) or "none")

    pr = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                         "stream=codec_type,codec_name,width,height,r_frame_rate,pix_fmt,sample_rate,channels,bit_rate:format=duration",
                         "-of", "default=nw=1", mp4], capture_output=True, text=True)
    print(pr.stdout.strip())
    print("integrated loudness:", make_audio.lufs(mp4), "LUFS")


if __name__ == "__main__":
    main()

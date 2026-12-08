"""The animated figures in the README (assets/hero.gif, assets/seam.gif, assets/race.gif).
Drawn with Pillow at 2x and scaled down, so curves stay smooth. race.gif replays a real run of
the simulator (emulator/sim.py) on its virtual clock; the other two are explanatory drawings."""
import math, pathlib, random, subprocess, sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "assets"
S = 2                                    # supersampling
BG = (13, 17, 23)
INK = (239, 239, 239)
SOFT = (156, 156, 156)
FAINT = (70, 76, 84)
COL = [(51, 140, 237), (231, 102, 36), (0, 168, 136), (210, 142, 5), (226, 77, 139), (152, 135, 239)]
RED = (235, 98, 99)
FONT = "/usr/share/fonts/opentype/inter/Inter-{}.otf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"


def font(px, w="Regular"):
    return ImageFont.truetype(FONT.format(w), px * S)


def mono(px):
    return ImageFont.truetype(MONO, px * S)


def canvas(w, h):
    im = Image.new("RGB", (w * S, h * S), BG)
    return im, ImageDraw.Draw(im)


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def write_gif(frames, name, fps, hold_last=0):
    frames = [f.resize((f.width // S, f.height // S), Image.LANCZOS) for f in frames]
    frames += [frames[-1]] * hold_last
    tmp = pathlib.Path("/tmp/anim")
    tmp.mkdir(exist_ok=True)
    for p in tmp.glob("*.png"):
        p.unlink()
    for i, f in enumerate(frames):
        f.save(tmp / f"{i:04d}.png")
    pal = tmp / "pal.png"
    src = ["-framerate", str(fps), "-i", str(tmp / "%04d.png")]
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *src, "-vf", "palettegen=max_colors=200:stats_mode=full", str(pal)], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *src, "-i", str(pal), "-lavfi", "paletteuse=dither=sierra2_4a", str(OUT / name)], check=True)
    print(name, round((OUT / name).stat().st_size / 1e6, 2), "MB")


# ----------------------------------------------------------------------------------- hero
def bezier(p0, p1, p2, p3, t):
    u = 1 - t
    return (u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
            u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1])


def hero():
    W, H = 1200, 440
    names = ["Groq", "Gemini", "OpenRouter", "Claude"]
    why = ["quota used up", "output limit", "rate-limited", "done"]
    parts = ["The answer keeps streaming after the first model",
             " runs out of quota; the next one picks it up at",
             " the exact word, without repeating a thing, and",
             " the reader gets one clean reply."]
    # a smooth wave through the four relay stations
    xs = [150, 450, 750, 1050]
    ys = [205, 150, 215, 150]
    pts = []
    for i in range(3):
        a, b = (xs[i], ys[i]), (xs[i + 1], ys[i + 1])
        c1, c2 = (a[0] + 150, a[1]), (b[0] - 150, b[1])
        for k in range(120):
            pts.append(bezier(a, c1, c2, b, k / 120))
    pts.append((xs[3], ys[3]))
    seg_len = 120
    frames = []
    N = 168
    for f in range(N):
        im, d = canvas(W, H)
        g = Image.new("RGB", im.size, BG)
        gd = ImageDraw.Draw(g)
        T = f / (N - 24)                       # 0..1 progress, then a hold
        prog = min(1.0, ease(T) * 1.0)
        pos = prog * (len(pts) - 1)
        # base path
        d.line([(x * S, y * S) for x, y in pts], fill=FAINT, width=3 * S, joint="curve")
        # travelled path, coloured by the station that is writing
        upto = int(pos)
        for i in range(3):
            lo, hi = i * seg_len, min(upto, (i + 1) * seg_len)
            if hi > lo:
                seg = [(x * S, y * S) for x, y in pts[lo:hi + 1]]
                d.line(seg, fill=COL[i], width=5 * S, joint="curve")
                gd.line(seg, fill=COL[i], width=14 * S, joint="curve")
        # glowing baton
        if prog < 1:
            bx, by = pts[min(upto, len(pts) - 1)]
            ci = min(2, upto // seg_len)
            gd.ellipse([(bx - 16) * S, (by - 16) * S, (bx + 16) * S, (by + 16) * S], fill=COL[ci])
        g = g.filter(ImageFilter.GaussianBlur(9 * S))
        im = Image.blend(im, g, 0.0)
        im = Image.composite(im, im, Image.new("L", im.size, 255))
        base = Image.new("RGB", im.size, BG)
        im = Image.blend(base, g, 0.55)
        im = Image.composite(im, im, Image.new("L", im.size, 255))
        d = ImageDraw.Draw(im)
        d.line([(x * S, y * S) for x, y in pts], fill=FAINT, width=3 * S, joint="curve")
        for i in range(3):
            lo, hi = i * seg_len, min(upto, (i + 1) * seg_len)
            if hi > lo:
                d.line([(x * S, y * S) for x, y in pts[lo:hi + 1]], fill=COL[i], width=5 * S, joint="curve")
        if prog < 1:
            bx, by = pts[min(upto, len(pts) - 1)]
            d.ellipse([(bx - 7) * S, (by - 7) * S, (bx + 7) * S, (by + 7) * S], fill=(255, 255, 255))
        active = min(3, int(pos // seg_len)) if prog < 1 else 3
        for i, (x, y) in enumerate(zip(xs, ys)):
            reached = pos >= i * seg_len - 1
            c = COL[i] if reached else FAINT
            r = 13
            d.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], fill=BG, outline=c, width=3 * S)
            if reached:
                d.ellipse([(x - 6) * S, (y - 6) * S, (x + 6) * S, (y + 6) * S], fill=c)
            lab = font(17, "SemiBold")
            tw = d.textlength(names[i], font=lab)
            ly = y - 52 if y < 180 else y + 26
            d.text((x * S - tw / 2, ly * S), names[i], fill=INK if reached else SOFT, font=lab)
            sub = font(12.5)
            st = why[i] if (pos >= (i + 1) * seg_len - 2 or (i == 3 and prog >= 1)) else ("writing…" if active == i else "")
            sw = d.textlength(st, font=sub)
            d.text((x * S - sw / 2, (ly + 23) * S), st, fill=COL[i] if st and st != "writing…" else SOFT, font=sub)
        # title
        d.text((40 * S, 30 * S), "Baton", fill=INK, font=font(34, "Bold"))
        d.text((152 * S, 44 * S), "a $5 ESP32-S3 that hands an unfinished answer to the next model", fill=SOFT, font=font(16))
        # the sentence, coloured by who wrote it
        tf = font(19)
        x0, y0 = 40, 300
        shown = pos / seg_len                        # 0..3 (+1 for the last station)
        x, y = x0 * S, y0 * S
        maxw = (W - 80) * S
        for i, ptxt in enumerate(parts):
            frac = 1.0 if prog >= 1 else max(0.0, min(1.0, shown - i)) if i < 3 else (1.0 if prog >= 1 else 0.0)
            if i == 3 and prog < 1:
                frac = 0.0
            n = int(len(ptxt) * frac)
            if i == 3 and prog >= 1:
                n = int(len(ptxt) * min(1.0, (f - (N - 24)) / 12))
            ws = ptxt[:n].split(" ")
            for j, w in enumerate(ws):
                tok = w + (" " if j < len(ws) - 1 else "")
                tw = d.textlength(tok, font=tf)
                if x + tw > (x0 * S + maxw):
                    x, y = x0 * S, y + 32 * S
                d.text((x, y), tok, fill=COL[i], font=tf)
                x += tw
            if n == len(ptxt) and i < 3:
                d.ellipse([x + 3 * S, y + 12 * S, x + 9 * S, y + 18 * S], fill=SOFT)
                x += 11 * S
        d.text((40 * S, 398 * S), "Groq · Gemini · OpenRouter · Claude · OpenAI · Mistral · DeepSeek · Cerebras · Ollama · any OpenAI-compatible API",
               fill=FAINT, font=font(13))
        frames.append(im)
    write_gif(frames, "hero.gif", 25, hold_last=40)


# ----------------------------------------------------------------------------------- seam
def seam():
    W, H = 1100, 430
    A = "…keeps the unfinished answer and hands it to the next model, which"
    pre = "Sure, continuing from where I left off: "
    echo = "hands it to the next model, which"
    rest = " continues from the exact word."
    B = pre + echo + rest
    f1, f2 = font(19), font(14, "Medium")
    frames = []
    N = 190

    def text_w(d, s):
        return d.textlength(s, font=f1)

    for f in range(N):
        im, d = canvas(W, H)
        d.text((40 * S, 26 * S), "What happens at a seam", fill=INK, font=font(24, "Bold"))
        d.text((40 * S, 62 * S), "the stitcher on the ESP32 holds the first characters back until it can line them up", fill=SOFT, font=font(14.5))
        # model A box
        d.rounded_rectangle([40 * S, 100 * S, (W - 40) * S, 168 * S], radius=12 * S, outline=FAINT, width=2 * S)
        d.text((58 * S, 108 * S), "Groq  ·  stopped: quota used up", fill=COL[0], font=f2)
        d.text((58 * S, 132 * S), A, fill=INK, font=f1)
        ax_end = 58 * S + text_w(d, A)
        # model B raw reply types in
        tB = min(1.0, max(0.0, (f - 10) / 50))
        nB = int(len(B) * tB)
        d.rounded_rectangle([40 * S, 196 * S, (W - 40) * S, 264 * S], radius=12 * S, outline=FAINT, width=2 * S)
        d.text((58 * S, 204 * S), "Gemini  ·  raw reply, as it arrives", fill=COL[1], font=f2)
        x = 58 * S
        y = 228 * S
        k_mark = max(0.0, min(1.0, (f - 70) / 18))        # highlight phase
        k_fade = max(0.0, min(1.0, (f - 100) / 16))       # fade out the removed parts
        k_move = ease((f - 118) / 26)                      # slide the rest up
        segs = [(pre, RED, "preamble"), (echo, COL[3], "repeated anchor"), (rest, INK, "")]
        written = 0
        for s, c, lab in segs:
            vis = s[:max(0, nB - written)]
            written += len(s)
            if not vis:
                continue
            w = text_w(d, vis)
            if lab:
                if k_mark > 0:
                    hl = mix(BG, c, 0.25 * k_mark * (1 - k_fade))
                    d.rounded_rectangle([x - 3 * S, y - 3 * S, x + w + 3 * S, y + 27 * S], radius=6 * S, fill=hl)
                colr = mix(INK, c, k_mark)
                colr = mix(colr, BG, k_fade * 0.85)
                d.text((x, y), vis, fill=colr, font=f1)
                if k_mark > 0 and k_fade < 1:
                    d.line([x, y + 13 * S, x + w * k_mark, y + 13 * S], fill=mix(c, BG, k_fade), width=2 * S)
                    lf = font(12.5, "SemiBold")
                    d.text((x, y + 34 * S), lab, fill=mix(c, BG, k_fade), font=lf)
            else:
                if k_move <= 0:
                    d.text((x, y), vis, fill=INK, font=f1)
                else:
                    tx = x + (ax_end - x) * k_move
                    ty = y + (132 * S - y) * k_move
                    d.text((tx, ty), vis, fill=mix(INK, COL[1], 0.55), font=f1)
            x += w
        if k_move >= 1:
            d.ellipse([ax_end - 1 * S, 141 * S, ax_end + 5 * S, 147 * S], fill=COL[2])
        # verdict
        if f > 150:
            t = ease((f - 150) / 14)
            msg = "What the reader sees:"
            d.text((40 * S, 300 * S), msg, fill=mix(BG, SOFT, t), font=font(14.5))
            final = "…hands it to the next model, which continues from the exact word."
            d.text((40 * S, 326 * S), final, fill=mix(BG, INK, t), font=font(20, "Medium"))
            d.text((40 * S, 368 * S), f"dropped {len(pre) + len(echo)} characters from the reply  ·  0 characters wrong in the answer", fill=mix(BG, COL[2], t), font=font(14, "SemiBold"))
        frames.append(im)
    write_gif(frames, "seam.gif", 25, hold_last=60)


# ----------------------------------------------------------------------------------- race
def race_data(seed=1, doc=17):
    from experiments.run_relay import SPEEDS, CHAIN
    from emulator.sim import corpus, SimProvider, Clock, Behaviour, tokenize
    from baton.relay import relay
    G = corpus()[doc][1]
    out = {}
    for strat in ("restart", "naive", "baton"):
        clk = Clock()
        rng = random.Random(seed)
        ntok = len(tokenize(G, random.Random(seed + 7)))
        provs = []
        for j in range(3):
            b = max(8, int(ntok * rng.uniform(0.22, 0.4)))
            provs.append(SimProvider(CHAIN[j], clk, G, SPEEDS[CHAIN[j]], Behaviour(), budget=b, seed=seed * 31 + j))
        provs.append(SimProvider("sonnet-class", clk, G, SPEEDS["sonnet-class"], Behaviour(), seed=seed * 31 + 99))
        text, tl, hand = "", [(0.0, 0, 0)], []
        for ev, d in relay([{"role": "user", "content": "q"}], provs, strategy=strat):
            if ev == "text":
                text += d
            elif ev == "reset":
                text = ""
            elif ev == "handoff":
                hand.append((clk.t, d["reason"]))
            if ev in ("text", "reset"):
                k = 0
                m = min(len(text), len(G))
                while k < m and text[k] == G[k]:
                    k += 1
                tl.append((clk.t, k, len(text)))
        out[strat] = {"tl": tl, "hand": hand, "end": clk.t, "exact": text == G}
    return G, out


def race():
    G, R = race_data()
    W, H = 1100, 470
    names = {"restart": "Restart with the next model", "naive": "\"Continue.\" and append", "baton": "Baton"}
    cols = {"restart": COL[1], "naive": COL[2], "baton": COL[0]}
    tmax = max(r["end"] for r in R.values())
    fps, dur = 20, 14.0
    N = int(fps * dur)
    frames = []
    shown = {k: 0.0 for k in R}
    for f in range(N):
        t = tmax * f / (N - 1)
        im, d = canvas(W, H)
        d.text((40 * S, 26 * S), "Same question, same models, three ways to survive a cut", fill=INK, font=font(23, "Bold"))
        d.text((40 * S, 60 * S), f"replay of one simulated answer ({len(G):,} characters, 3 cuts) · ring = share of the right answer on screen", fill=SOFT, font=font(14))
        d.text(((W - 170) * S, 26 * S), f"t = {t:5.1f} s", fill=INK, font=mono(20))
        for i, k in enumerate(("restart", "naive", "baton")):
            r = R[k]
            cx, cy, rad = 190 + i * 360, 250, 96
            # state at time t
            cur = [p for p in r["tl"] if p[0] <= t][-1]
            target = cur[1] / len(G)
            shown[k] += (target - shown[k]) * 0.35
            if t >= r["end"]:
                shown[k] = target
            frac = shown[k]
            box = [(cx - rad) * S, (cy - rad) * S, (cx + rad) * S, (cy + rad) * S]
            d.arc(box, 0, 360, fill=FAINT, width=14 * S)
            if frac > 0.002:
                d.arc(box, -90, -90 + 360 * frac, fill=cols[k], width=14 * S)
            pct = f"{100 * frac:.0f}%"
            pw = d.textlength(pct, font=font(30, "Bold"))
            d.text((cx * S - pw / 2, (cy - 26) * S), pct, fill=INK, font=font(30, "Bold"))
            extra = cur[2] - cur[1]
            sub = "of the answer" if extra <= 0 else f"+{extra:,} chars off"
            sw = d.textlength(sub, font=font(12.5))
            d.text((cx * S - sw / 2, (cy + 12) * S), sub, fill=SOFT if extra <= 0 else RED, font=font(12.5))
            nw = d.textlength(names[k], font=font(16, "SemiBold"))
            d.text((cx * S - nw / 2, (cy + rad + 24) * S), names[k], fill=INK, font=font(16, "SemiBold"))
            recent = [h for h in r["hand"] if h[0] <= t and t - h[0] < tmax * 0.07]
            if t >= r["end"]:
                msg = f"finished at {r['end']:.1f} s · " + ("exact" if r["exact"] else "wrong")
                mc = COL[2] if r["exact"] else RED
            elif recent:
                msg = f"hand-off ({recent[-1][1]})" + (" · starting over" if k == "restart" else "")
                mc = COL[3]
            else:
                msg = "streaming…"
                mc = SOFT
            mw = d.textlength(msg, font=font(13.5))
            d.text((cx * S - mw / 2, (cy + rad + 50) * S), msg, fill=mc, font=font(13.5))
        frames.append(im)
    write_gif(frames, "race.gif", fps, hold_last=50)
    return {k: (round(v["end"], 1), v["exact"], len(v["hand"])) for k, v in R.items()}


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    if which in ("hero", "all"):
        hero()
    if which in ("seam", "all"):
        seam()
    if which in ("race", "all"):
        print(race())


# ----------------------------------------------------------------------------------- curves
def curves():
    """The time-to-complete densities from E1, drawn as they grow (results/relay.json)."""
    import json
    import numpy as np
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from scipy.stats import gaussian_kde
    R = json.loads((ROOT / "results" / "relay.json").read_text())["e1"]["rows"]
    hexc = {"baton": "#338ced", "naive": "#00a888", "restart": "#e76624"}
    lab = {"baton": "Baton", "naive": "\"Continue.\" + append", "restart": "Restart (gateway fallback)"}
    xs = np.linspace(0, 100, 500)
    D = {k: gaussian_kde([r["t_done"] for r in R[k]], bw_method=0.18)(xs) for k in hexc}
    med = {k: float(np.median([r["t_done"] for r in R[k]])) for k in hexc}
    ymax = max(d.max() for d in D.values()) * 1.12
    frames = []
    N = 70
    for f in range(N):
        g = ease(f / (N - 1))
        fig, ax = plt.subplots(figsize=(9, 4.2), dpi=110)
        fig.patch.set_facecolor("#0d1117")
        ax.set_facecolor("#0d1117")
        for k, c in hexc.items():
            m = xs <= 100 * g
            ax.plot(xs[m], D[k][m] * g ** 0.3, color=c, lw=2.6, label=f"{lab[k]} · median {med[k]:.1f} s")
            ax.fill_between(xs[m], D[k][m] * g ** 0.3, color=c, alpha=0.12, lw=0)
        ax.set_xlim(0, 100)
        ax.set_ylim(0, ymax)
        ax.set_yticks([])
        for sp in ("top", "right", "left"):
            ax.spines[sp].set_visible(False)
        ax.spines["bottom"].set_color("#3a3f46")
        ax.tick_params(colors="#9c9c9c", length=0, labelsize=10)
        ax.set_xlabel("seconds until the answer is complete (400 simulated answers)", color="#9c9c9c", fontsize=10.5)
        lg = ax.legend(frameon=False, fontsize=10, loc="upper right")
        for t in lg.get_texts():
            t.set_color("#efefef")
        fig.text(0.02, 0.95, "When the first free model runs out", color="#efefef", fontsize=14, weight="bold", va="top")
        fig.subplots_adjust(top=0.84, left=0.04, right=0.98, bottom=0.16)
        fig.canvas.draw()
        im = Image.frombuffer("RGBA", fig.canvas.get_width_height(), fig.canvas.buffer_rgba()).convert("RGB")
        plt.close(fig)
        frames.append(im.resize((im.width * S, im.height * S)))
    write_gif(frames, "curves.gif", 20, hold_last=50)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "curves":
    curves()

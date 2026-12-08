"""All README figures, drawn only as curves: smoothed CDFs, kernel densities, kernel-regression
trends, monotone splines through measured points and closed spline radars. Every figure is made
twice, for GitHub's light and dark themes (figures/*-light.png, figures/*-dark.png).
Reads results/relay.json and results/perf.json."""
import json, pathlib
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.interpolate import PchipInterpolator, CubicSpline
from scipy.stats import gaussian_kde

ROOT = pathlib.Path(__file__).resolve().parents[1]
FIG = ROOT / "figures"
FIG.mkdir(exist_ok=True)
R = json.loads((ROOT / "results" / "relay.json").read_text())
P = json.loads((ROOT / "results" / "perf.json").read_text())

THEMES = {
    "light": {"bg": "#ffffff", "ink": "#191919", "soft": "#666666", "axis": "#d0d0d0",
              "s": ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2"]},
    "dark": {"bg": "#0d1117", "ink": "#efefef", "soft": "#9c9c9c", "axis": "#3a3f46",
             "s": ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef"]},
}
# a strategy keeps its colour in every figure
SLOT = {"baton": 0, "restart": 1, "naive": 2, "anchor-raw": 3, "baton+pf": 4}
LABEL = {"baton": "Baton (echo + stitcher)", "restart": "Restart (gateway fallback)", "naive": '"Continue." + append',
         "anchor-raw": "Echo, no stitcher (ablation)", "baton+pf": "Baton + prefill models"}


def style(ax, T, xlabel, ylabel):
    ax.set_facecolor(T["bg"])
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(T["axis"])
    ax.tick_params(colors=T["soft"], labelsize=9.5, length=0, pad=6)
    ax.set_xlabel(xlabel, color=T["soft"], fontsize=10.5, labelpad=8)
    ax.set_ylabel(ylabel, color=T["soft"], fontsize=10.5, labelpad=8)


def fig(T, w=8.6, h=4.6):
    f, ax = plt.subplots(figsize=(w, h), dpi=150)
    f.patch.set_facecolor(T["bg"])
    return f, ax


def title(f, T, t, sub):
    f.text(0.012, 0.975, t, color=T["ink"], fontsize=13.5, weight="bold", va="top")
    f.text(0.012, 0.915, sub, color=T["soft"], fontsize=10, va="top")


def legend(ax, T, loc="best", ncol=1):
    lg = ax.legend(frameon=False, fontsize=9.5, loc=loc, ncol=ncol, handlelength=2.2)
    for t in lg.get_texts():
        t.set_color(T["ink"])


def save(f, name, theme):
    f.savefig(FIG / f"{name}-{theme}.png", facecolor=f.get_facecolor(), bbox_inches="tight", pad_inches=0.25)
    plt.close(f)


def smooth(x, y, n=300, mono=True):
    x, y = np.asarray(x, float), np.asarray(y, float)
    xs = np.linspace(x.min(), x.max(), n)
    return xs, (PchipInterpolator(x, y) if mono else CubicSpline(x, y))(xs)


def kreg(x, y, xs, bw):
    """Gaussian kernel regression: a smooth trend through a cloud of points."""
    x, y = np.asarray(x), np.asarray(y)
    w = np.exp(-0.5 * ((xs[:, None] - x[None, :]) / bw) ** 2)
    return (w * y).sum(1) / w.sum(1)


def kcdf(v, xs, bw=None):
    """Smoothed empirical CDF: average of normal CDFs around each sample (no steps)."""
    from scipy.special import ndtr
    v = np.asarray(v, float)
    bw = bw or max(1e-3, 1.06 * v.std() * len(v) ** -0.2)
    return ndtr((xs[:, None] - v[None, :]) / bw).mean(1)


# ------------------------------------------------------------------ E1: errors per answer
def f_errors(theme):
    T = THEMES[theme]
    f, ax = fig(T)
    rows = R["e1"]["rows"]
    xs = np.linspace(0, 3.2, 500)
    for s in ("baton+pf", "baton", "anchor-raw", "naive"):
        v = np.log10(1 + np.array([r["edit"] for r in rows[s]]))
        ax.plot(10 ** xs - 1, kcdf(v, xs, 0.06) * 100, color=T["s"][SLOT[s]], lw=2.2, label=LABEL[s], solid_capstyle="round")
    ax.set_xscale("symlog", linthresh=1)
    ax.set_xlim(0, 10 ** 3.2)
    ax.set_ylim(0, 102)
    style(ax, T, "characters wrong in the finished answer (0 = identical to the right answer)", "answers, cumulative %")
    legend(ax, T, "lower right")
    title(f, T, "How many characters each strategy gets wrong", "400 answers, ~2.7 hand-offs each. Restart is not drawn: it is always exact, because it throws the partial answer away.")
    f.subplots_adjust(top=0.84)
    save(f, "e1-errors", theme)


# ------------------------------------------------------------------ E1: time to a complete answer
def f_time(theme):
    T = THEMES[theme]
    f, ax = fig(T)
    rows = R["e1"]["rows"]
    xs = np.linspace(0, 110, 600)
    for s in ("baton", "naive", "restart"):
        v = np.array([r["t_done"] for r in rows[s]])
        d = gaussian_kde(v, bw_method=0.18)(xs)
        c = T["s"][SLOT[s]]
        ax.plot(xs, d, color=c, lw=2.2, label=f"{LABEL[s]} · median {np.median(v):.1f} s")
        ax.fill_between(xs, d, color=c, alpha=0.10, lw=0)
    ax.set_xlim(0, 110)
    ax.set_ylim(bottom=0)
    ax.set_yticks([])
    style(ax, T, "seconds until the answer is complete", "how often (density)")
    legend(ax, T, "upper right")
    title(f, T, "Starting over costs three times the wait", "Same 400 answers and the same chain of free-tier-like models; speeds from published API measurements.")
    f.subplots_adjust(top=0.84)
    save(f, "e1-time", theme)


# ------------------------------------------------------------------ E1: tokens generated
def f_waste(theme):
    T = THEMES[theme]
    f, ax = fig(T)
    rows = R["e1"]["rows"]
    xs = np.linspace(0.9, 4.2, 600)
    for s in ("baton", "naive", "restart"):
        v = np.array([r["out_tokens"] / r["answer_tokens"] for r in rows[s]])
        d = gaussian_kde(v, bw_method=0.2)(xs)
        c = T["s"][SLOT[s]]
        ax.plot(xs, d, color=c, lw=2.2, label=f"{LABEL[s]} · mean {v.mean():.2f}×")
        ax.fill_between(xs, d, color=c, alpha=0.10, lw=0)
    ax.set_ylim(bottom=0)
    ax.set_yticks([])
    style(ax, T, "tokens generated ÷ tokens in the answer (1.0 = nothing wasted)", "how often (density)")
    legend(ax, T, "upper right")
    title(f, T, "Tokens burnt per answer", "Every restart pays again for everything already written; Baton pays for the six-word echo only.")
    f.subplots_adjust(top=0.84)
    save(f, "e1-waste", theme)


# ------------------------------------------------------------------ E2: obedience sweep
def f_compliance(theme):
    T = THEMES[theme]
    f, ax = fig(T)
    E = R["e2"]["compliance"]
    x = np.array(E["compliance"]) * 100
    y = np.array([e["exact"] for e in E["baton"]]) * 100
    xs, ys = smooth(x, y)
    c = T["s"][SLOT["baton"]]
    ax.plot(xs, ys, color=c, lw=2.6)
    ax.fill_between(xs, ys, 60, color=c, alpha=0.08, lw=0)
    ax.scatter(x, y, s=38, color=c, edgecolor=T["bg"], linewidth=2, zorder=3)
    for i in (0, len(x) - 1):
        ax.annotate(f"{y[i]:.0f}%", (x[i], y[i]), xytext=(0, 10), textcoords="offset points", ha="center", color=T["ink"], fontsize=10)
    ax.set_ylim(60, 100)
    style(ax, T, "how often a model repeats the six words when asked (%)", "answers reproduced exactly (%)")
    nv = np.mean([e["exact"] for e in E["naive"]]) * 100
    title(f, T, "Baton does not depend on models obeying",
          f"Baton only. Models that never echo still get stitched right {y[0]:.0f}% of the time. \"Continue.\" + append stays near {nv:.0f}% at every level.")
    f.subplots_adjust(top=0.84)
    save(f, "e2-compliance", theme)


# ------------------------------------------------------------------ E2: number of seams
def f_seams(theme):
    T = THEMES[theme]
    f, ax = fig(T)
    E = R["e2"]["seams"]
    for s in ("baton", "naive", "anchor-raw"):
        x = np.array([e["seams"] for e in E[s]])
        y = np.array([e["exact"] for e in E[s]]) * 100
        o = np.argsort(x)
        xs, ys = smooth(x[o], y[o])
        c = T["s"][SLOT[s]]
        ax.plot(xs, ys, color=c, lw=2.4, label=LABEL[s])
        ax.scatter(x, y, s=34, color=c, edgecolor=T["bg"], linewidth=2, zorder=3)
    # fit y = p^seams to Baton's points: what one seam costs if seams fail independently
    bx = np.array([e["seams"] for e in E["baton"]]); by = np.array([e["exact"] for e in E["baton"]])
    pfit = float(np.exp((bx * np.log(by)).sum() / (bx * bx).sum()))
    xs = np.linspace(0.7, 8, 200)
    ax.plot(xs, 100 * pfit ** xs, color=T["soft"], lw=1.4, ls=(0, (4, 3)), label=f"fit: each seam {100 * pfit:.1f}% right, independently")
    ax.set_ylim(-3, 103)
    style(ax, T, "hand-offs in one answer", "answers reproduced exactly (%)")
    legend(ax, T, "center right")
    title(f, T, "Eight models in a row, one answer", "Each extra free model adds a seam. Exactness decays slowly; most remaining errors are 1 to 7 characters long.")
    f.subplots_adjust(top=0.84)
    save(f, "e2-seams", theme)


# ------------------------------------------------------------------ E3: where the first cut lands
def f_gap(theme):
    T = THEMES[theme]
    f, ax = fig(T)
    rows = R["e1"]["rows"]
    xs = np.linspace(0, 6, 600)
    for s in ("restart", "naive", "baton"):
        v = np.array([r["max_gap"] for r in rows[s]])
        d = gaussian_kde(v, bw_method=0.22)(xs)
        c = T["s"][SLOT[s]]
        ax.plot(xs, d, color=c, lw=2.2, label=f"{LABEL[s]} · median {np.median(v):.2f} s")
        ax.fill_between(xs, d, color=c, alpha=0.10, lw=0)
    ax.set_ylim(bottom=0)
    ax.set_yticks([])
    style(ax, T, "longest pause the reader sees while the answer streams (s)", "how often (density)")
    legend(ax, T, "upper right")
    title(f, T, "The price of holding the seam back", "Baton waits for ~48 characters of the next model before showing them, so its longest pause is a little longer.")
    f.subplots_adjust(top=0.84)
    save(f, "e1-stall", theme)


def f_cut(theme):
    T = THEMES[theme]
    f, ax = fig(T)
    rows = R["e3"]
    xs = np.linspace(0.05, 0.95, 200)
    for s in ("restart", "naive", "baton"):
        pts = [(r["cut"], r["waste"] * 100) for r in rows if r["strategy"] == s]
        x, y = np.array(pts).T
        c = T["s"][SLOT[s]]
        ax.scatter(x * 100, y, s=7, color=c, alpha=0.22, lw=0)
        ax.plot(xs * 100, kreg(x, y, xs, 0.05), color=c, lw=2.6, label=LABEL[s])
    ax.set_xlim(3, 97)
    style(ax, T, "where the first model stopped (% of the answer already written)", "extra tokens generated (%)")
    legend(ax, T, "upper left")
    title(f, T, "The later the cut, the more a restart wastes", "300 answers, one cut each. Dots are single answers, curves are kernel-smoothed trends.")
    f.subplots_adjust(top=0.84)
    save(f, "e3-cut", theme)


# ------------------------------------------------------------------ radar helper
def radar(ax, T, labels, series, rmax=1.0):
    n = len(labels)
    ang = np.linspace(0, 2 * np.pi, n, endpoint=False)
    ax.set_facecolor(T["bg"])
    ax.set_theta_offset(np.pi / 2)
    ax.set_theta_direction(-1)
    ax.set_xticks(ang)
    ax.set_xticklabels(labels, color=T["ink"], fontsize=9.5)
    ax.set_ylim(0, rmax)
    ax.set_yticks([0.25, 0.5, 0.75, 1.0])
    ax.set_yticklabels(["25%", "50%", "75%", "100%"], color=T["soft"], fontsize=8)
    ax.grid(color=T["axis"], lw=0.7)
    ax.spines["polar"].set_visible(False)
    for name, vals, c in series:
        a = np.r_[ang, 2 * np.pi]
        v = np.r_[vals, vals[0]]
        cs = CubicSpline(a, v, bc_type="periodic")
        aa = np.linspace(0, 2 * np.pi, 400)
        vv = np.clip(cs(aa), 0, rmax)
        ax.plot(aa, vv, color=c, lw=2.2, label=name)
        ax.fill(aa, vv, color=c, alpha=0.10)
        ax.scatter(ang, vals, s=26, color=c, edgecolor=T["bg"], linewidth=1.6, zorder=3)


def f_personalities(theme):
    T = THEMES[theme]
    f = plt.figure(figsize=(8.6, 6.4), dpi=150)
    f.patch.set_facecolor(T["bg"])
    ax = f.add_subplot(111, polar=True)
    E = R["e5"]
    names = list(E)
    radar(ax, T, [n.replace(" (", "\n(") for n in names],
          [(LABEL[s], np.array([E[n][s]["exact"] for n in names]), T["s"][SLOT[s]]) for s in ("baton", "naive")])
    legend(ax, T, "lower center", 2)
    ax.legend_.set_bbox_to_anchor((0.5, -0.16))
    title(f, T, "Five kinds of model behaviour", "Share of answers reproduced exactly, per behaviour profile (chatty, restarts, sloppy spacing ...).")
    f.subplots_adjust(top=0.82, bottom=0.14)
    save(f, "e5-personalities", theme)


def f_behaviours(theme):
    T = THEMES[theme]
    f = plt.figure(figsize=(8.6, 6.6), dpi=150)
    f.patch.set_facecolor(T["bg"])
    ax = f.add_subplot(111, polar=True)
    A = R["e4"]["accuracy"]
    names = list(A)
    radar(ax, T, names, [("Seams joined exactly", np.array([A[k] for k in names]), T["s"][SLOT["baton"]])])
    title(f, T, "What the next model does, and how often the stitcher repairs it", "4,000 seams built on purpose, 400 per behaviour.")
    f.subplots_adjust(top=0.84, bottom=0.06)
    save(f, "e4-behaviours", theme)


# ------------------------------------------------------------------ E6: cost of a seam
def f_perf(theme):
    T = THEMES[theme]
    f, ax = fig(T)
    L = np.array(P["lens"])
    spec = [("python", "echo", 0, "Python · model echoed the anchor"), ("python", "restart", 1, "Python · model started over"),
            ("cpp", "echo", 2, "C++ (firmware code) · echoed"), ("cpp", "restart", 4, "C++ (firmware code) · started over")]
    for impl, kind, slot, lab in spec:
        y = np.array(P[impl][kind])
        xs, ys = smooth(np.log10(L), np.log10(y))
        c = T["s"][slot]
        ax.plot(10 ** xs, 10 ** ys, color=c, lw=2.4, label=lab, ls="-" if impl == "cpp" else (0, (5, 2)))
        ax.scatter(L, y, s=30, color=c, edgecolor=T["bg"], linewidth=1.8, zorder=3)
    ax.set_xscale("log")
    ax.set_yscale("log")
    style(ax, T, "length of the answer before the seam (characters)", "time for one stitch (µs, PC)")
    legend(ax, T, "upper left")
    title(f, T, "A seam costs microseconds", "Measured on a PC. The echo case only looks at the last 800 characters; a restart has to scan the whole answer.")
    f.subplots_adjust(top=0.84)
    save(f, "e6-stitch-cost", theme)


if __name__ == "__main__":
    for th in THEMES:
        for fn in (f_errors, f_time, f_waste, f_gap, f_compliance, f_seams, f_personalities, f_behaviours):
            fn(th)
    print(sorted(p.name for p in FIG.glob("*.png")))

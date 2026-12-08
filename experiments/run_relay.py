"""Relay experiments on simulated providers with known right answers (see emulator/sim.py).

E1  five ways to survive a model that stops mid-answer, on 400 answers, each relayed through a
    chain of free-tier-like providers that run out after a random share of the answer:
      restart     (what LLM gateways do on failure: same request, next model, from scratch)
      naive       ("Continue." and append)
      anchor-raw  (Baton's echo prompt, appended without stitching: ablation)
      baton       (echo prompt + seam stitcher)
      baton+pf    (Baton where half of the providers can prefill, like the Anthropic API)
    Measured: exact reproduction of the right answer, characters wrong per seam, time until the
    answer is complete, longest stall the reader sees, output tokens generated, input sent.
E2  sensitivity: exactness vs how often a model obeys the echo request; vs number of seams.
E3  cost of the cut position: completion time and wasted tokens vs where the first cut happens.
E4  per-behaviour accuracy of the stitcher (what the next model does -> did we repair it).
E5  model "personalities": instruction-faithful, chatty, stubborn, sloppy-spacing.
Speed profiles are parameterised from published API measurements (README, "Sources")."""
import json, math, pathlib, random, statistics, sys, time
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from rapidfuzz.distance import Levenshtein                      # noqa: E402
from emulator.sim import corpus, SimProvider, Clock, Speed, Behaviour, tokenize  # noqa: E402
from baton.relay import relay                                   # noqa: E402
from baton.stitch import stitch, tail_anchor                    # noqa: E402

RES = ROOT / "results"
RES.mkdir(exist_ok=True)
DOCS = corpus()
# speed classes (TTFT s, tokens/s) — see README Sources
SPEEDS = {
    "groq-70b": Speed(0.30, 275.0, 0.3),        # Groq llama-3.3-70b-versatile: ~275 tok/s (Groq model docs), ~0.3 s TTFT (Groq, Llama 3 70B launch)
    "flash-class": Speed(0.45, 204.5, 0.3),     # Gemini 2.5 Flash: ~450 ms TTFT, 204.5 tok/s (Ganglani 2026)
    "sonnet-class": Speed(0.90, 53.0, 0.3),     # Claude Sonnet 4: ~900 ms, ~53 tok/s (Ganglani 2026)
    "mini-class": Speed(2.40, 94.5, 0.3),       # GPT-4.1 Mini: ~2,400 ms, 94.5 tok/s (Ganglani 2026)
}
CHAIN = ["groq-70b", "flash-class", "mini-class", "sonnet-class"]
STRATS = ["restart", "naive", "anchor-raw", "baton", "baton+pf"]


def run_one(G, strat, seed, n_free=4, budget_frac=(0.15, 0.5), behaviour=Behaviour(), first_cut=None):
    clk = Clock()
    rng = random.Random(seed)
    ntok = len(tokenize(G, random.Random(seed + 7)))
    provs = []
    for j in range(n_free):
        b = max(8, int(ntok * rng.uniform(*budget_frac)))
        if j == 0 and first_cut is not None:
            b = max(8, int(ntok * first_cut))
        sp = SPEEDS[CHAIN[j % len(CHAIN)]]
        provs.append(SimProvider(f"free{j}:{CHAIN[j % len(CHAIN)]}", clk, G, sp, behaviour, budget=b,
                                 prefill=(strat == "baton+pf" and j % 2 == 1), seed=seed * 31 + j))
    provs.append(SimProvider("paid:sonnet-class", clk, G, SPEEDS["sonnet-class"], behaviour,
                             prefill=(strat == "baton+pf"), seed=seed * 31 + 99))
    s = "baton" if strat == "baton+pf" else strat
    out, last_t, max_gap, t_first = "", 0.0, 0.0, None
    seams = 0
    for ev, d in relay([{"role": "user", "content": "question"}], provs, strategy=s):
        if ev == "text":
            if t_first is None:
                t_first = clk.t
            else:
                max_gap = max(max_gap, clk.t - last_t)
            last_t = clk.t
            out += d
        elif ev == "reset":
            out = ""
        elif ev == "handoff":
            seams += 1
        elif ev == "end":
            fin = d
    err = Levenshtein.distance(out, G)
    return {"exact": err == 0, "edit": err, "seams": max(0, len(fin["segments"]) - 1), "t_done": clk.t,
            "t_first": t_first or 0.0, "max_gap": max_gap, "out_tokens": sum(p.out_tokens for p in provs),
            "in_chars": sum(p.in_chars for p in provs), "answer_tokens": len(tokenize(G, random.Random(1))),
            "answer_chars": len(G), "complete": fin["complete"]}


def e1(n=400):
    rows = {s: [] for s in STRATS}
    for i in range(n):
        name, G = DOCS[i % len(DOCS)]
        for s in STRATS:
            rows[s].append(run_one(G, s, seed=i))
    summ = {}
    for s, R in rows.items():
        seams = sum(r["seams"] for r in R)
        summ[s] = {"exact_rate": sum(r["exact"] for r in R) / len(R),
                   "edit_per_seam": sum(r["edit"] for r in R) / max(1, seams),
                   "edit_median": statistics.median(r["edit"] for r in R),
                   "t_done_median": statistics.median(r["t_done"] for r in R),
                   "t_done_p90": sorted(r["t_done"] for r in R)[int(0.9 * len(R))],
                   "max_gap_median": statistics.median(r["max_gap"] for r in R),
                   "waste_ratio": sum(r["out_tokens"] for r in R) / sum(r["answer_tokens"] for r in R),
                   "in_chars_per_answer": sum(r["in_chars"] for r in R) / len(R),
                   "seams_mean": seams / len(R)}
        print(f"E1 {s:10s} exact {summ[s]['exact_rate']:.3f}  edit/seam {summ[s]['edit_per_seam']:7.2f}  "
              f"t50 {summ[s]['t_done_median']:6.2f}s  gap50 {summ[s]['max_gap_median']:5.2f}s  "
              f"out/answer {summ[s]['waste_ratio']:.2f}", flush=True)
    return {"summary": summ, "rows": {s: [{k: r[k] for k in ("exact", "edit", "seams", "t_done", "max_gap", "out_tokens",
                                                            "answer_tokens", "in_chars")} for r in R] for s, R in rows.items()}}


def e2(n=160):
    comp = [0.0, 0.2, 0.4, 0.6, 0.7, 0.8, 0.9, 0.95, 1.0]
    out = {"compliance": comp, "baton": [], "anchor-raw": [], "naive": []}
    for c in comp:
        rest = 1 - c
        beh = Behaviour(anchor_comply=c, anchor_partial=rest * 0.3, anchor_preamble=rest * 0.25, anchor_restart=rest * 0.15)
        for s in ("baton", "anchor-raw", "naive"):
            R = [run_one(DOCS[i % len(DOCS)][1], s, seed=1000 + i, behaviour=beh) for i in range(n)]
            seams = sum(r["seams"] for r in R)
            out[s].append({"exact": sum(r["exact"] for r in R) / n, "edit_per_seam": sum(r["edit"] for r in R) / max(1, seams)})
        print(f"E2 compliance {c:.2f}: baton {out['baton'][-1]['exact']:.3f}  raw {out['anchor-raw'][-1]['exact']:.3f}"
              f"  naive {out['naive'][-1]['exact']:.3f}", flush=True)
    # exactness vs number of seams (each extra free provider adds one)
    seams = {"n_free": list(range(1, 9)), "baton": [], "naive": [], "anchor-raw": []}
    for k in seams["n_free"]:
        for s in ("baton", "naive", "anchor-raw"):
            R = [run_one(DOCS[i % len(DOCS)][1], s, seed=5000 + i, n_free=k, budget_frac=(0.6 / k, 1.2 / k)) for i in range(n)]
            seams[s].append({"exact": sum(r["exact"] for r in R) / n, "seams": sum(r["seams"] for r in R) / n})
        print(f"E2 {k} free providers: baton {seams['baton'][-1]['exact']:.3f} ({seams['baton'][-1]['seams']:.1f} seams)", flush=True)
    return {"compliance": out, "seams": seams}


def e3(n=300):
    rows = []
    rng = random.Random(9)
    for i in range(n):
        G = DOCS[i % len(DOCS)][1]
        f = rng.uniform(0.03, 0.97)
        for s in ("restart", "naive", "baton"):
            r = run_one(G, s, seed=7000 + i, n_free=1, first_cut=f)
            rows.append({"strategy": s, "cut": f, "t_done": r["t_done"], "waste": r["out_tokens"] / r["answer_tokens"] - 1,
                         "max_gap": r["max_gap"], "edit": r["edit"]})
    print("E3 done", flush=True)
    return rows


def e4(n=4000):
    """Per behaviour: craft the continuation directly and check the stitch."""
    from emulator.sim import PREAMBLES
    rng = random.Random(11)
    kinds = ["clean+space", "clean-nospace", "echo-exact", "echo-partial", "repeat-clause", "preamble+echo",
             "preamble-only", "restart", "fence-reopen", "midword-retype"]
    res = {k: [0, 0] for k in kinds}
    for i in range(n):
        G = DOCS[rng.randrange(len(DOCS))][1]
        toks = tokenize(G, random.Random(i))
        k = rng.randint(10, len(toks) - 40)
        P = "".join(toks[:k])
        rest = "".join(toks[k:])
        a = tail_anchor(P)
        kind = kinds[i % len(kinds)]
        words = P.rstrip().split()
        if kind == "clean+space":
            C = rest
        elif kind == "clean-nospace":
            C = rest.lstrip(" ")
        elif kind == "echo-exact":
            C = a + rest
        elif kind == "echo-partial":
            C = " ".join(words[-rng.randint(1, 3):]) + rest
        elif kind == "repeat-clause":
            C = " ".join(words[-rng.randint(4, 14):]) + rest
        elif kind == "preamble+echo":
            C = rng.choice(PREAMBLES) + a + rest
        elif kind == "preamble-only":
            C = rng.choice(PREAMBLES) + rest.lstrip(" ")
        elif kind == "restart":
            C = G
        elif kind == "fence-reopen":
            if P.count("```") % 2 == 0:
                # find a cut inside a code block
                j = G.find("```python\n", rng.randint(0, len(G) // 2))
                if j < 0:
                    continue
                P = G[:j + 10 + rng.randint(5, 40)]
                if P.count("```") % 2 == 0:          # the block closed again before the cut
                    continue
                rest = G[len(P):]
                a = tail_anchor(P)
            C = "```python\n" + a + rest
        elif kind == "midword-retype":
            m = [t for t in range(10, len(toks) - 40) if toks[t][:1].isalpha() and toks[t - 1][-1:].isalpha()]
            if not m:
                continue
            k = rng.choice(m)
            P = "".join(toks[:k])
            rest = "".join(toks[k:])
            frag = P.split()[-1]
            C = frag + rest
            a = tail_anchor(P)
        s = stitch(P, C, a if kind not in ("clean+space", "clean-nospace", "repeat-clause", "preamble-only", "midword-retype") else None)
        ok = (P + s.text) == (P + rest)[:len(P) + len(s.text)] and len(s.text) >= len(rest) - 2
        res[kind][0] += ok
        res[kind][1] += 1
    acc = {k: v[0] / max(1, v[1]) for k, v in res.items()}
    print("E4", {k: round(v, 3) for k, v in acc.items()}, flush=True)
    return {"accuracy": acc, "counts": {k: v[1] for k, v in res.items()}}


def e5(n=200):
    personalities = {
        "instruction-faithful": Behaviour(0.95, 0.03, 0.01, 0.01, 0.10, 0.05, 0.03, 0.4),
        "chatty": Behaviour(0.55, 0.05, 0.35, 0.02, 0.15, 0.45, 0.05, 0.2),
        "stubborn (restarts)": Behaviour(0.50, 0.05, 0.05, 0.35, 0.15, 0.10, 0.40, 0.3),
        "sloppy spacing": Behaviour(0.30, 0.10, 0.05, 0.02, 0.10, 0.05, 0.05, 0.0),
        "typical (default)": Behaviour(),
    }
    out = {}
    for name, beh in personalities.items():
        out[name] = {}
        for s in ("naive", "anchor-raw", "baton"):
            R = [run_one(DOCS[i % len(DOCS)][1], s, seed=9000 + i, behaviour=beh) for i in range(n)]
            seams = sum(r["seams"] for r in R)
            out[name][s] = {"exact": sum(r["exact"] for r in R) / n, "edit_per_seam": sum(r["edit"] for r in R) / max(1, seams)}
        print("E5", name, {s: round(v["exact"], 3) for s, v in out[name].items()}, flush=True)
    return out


if __name__ == "__main__":
    t0 = time.time()
    R = {"docs": len(DOCS), "speeds": {k: vars(v) for k, v in SPEEDS.items()}, "chain": CHAIN}
    R["e1"] = e1()
    R["e2"] = e2()
    R["e3"] = e3()
    R["e4"] = e4()
    R["e5"] = e5()
    R["seconds"] = time.time() - t0
    (RES / "relay.json").write_text(json.dumps(R))
    print(f"written results/relay.json in {R['seconds']:.0f} s")

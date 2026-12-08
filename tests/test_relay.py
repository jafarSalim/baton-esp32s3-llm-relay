"""The relay on simulated providers with a known right answer."""
import random
from emulator.sim import corpus, SimProvider, Clock, Speed, Behaviour, tokenize
from baton.relay import relay

DOCS = corpus()


def run(strategy, seed, behaviour=Behaviour(anchor_comply=1.0, anchor_partial=0, anchor_preamble=0, anchor_restart=0)):
    G = DOCS[seed % len(DOCS)][1]
    clk = Clock()
    n = len(tokenize(G, random.Random(seed + 7)))
    provs = [SimProvider(f"p{j}", clk, G, Speed(0.1, 200, 0), behaviour, budget=max(8, n // 4), seed=seed * 10 + j) for j in range(3)]
    provs.append(SimProvider("last", clk, G, Speed(0.1, 200, 0), behaviour, seed=seed * 10 + 9))
    out, events = "", []
    for ev, d in relay([{"role": "user", "content": "q"}], provs, strategy=strategy):
        events.append(ev)
        if ev == "text":
            out += d
        elif ev == "reset":
            out = ""
        elif ev == "end":
            fin = d
    return G, out, fin, events


def test_restart_reproduces_but_resets():
    G, out, fin, ev = run("restart", 1)
    assert out == G and fin["complete"] and "reset" in ev


def test_baton_continues_across_three_seams():
    ok = 0
    for s in range(20):
        G, out, fin, ev = run("baton", s)
        assert fin["complete"] and ev.count("handoff") == 3
        ok += out == G
    assert ok >= 17


def test_everyone_runs_out():
    G = DOCS[0][1]
    clk = Clock()
    provs = [SimProvider("a", clk, G, Speed(0.1, 200, 0), budget=20, seed=1)]
    *_, last = relay([{"role": "user", "content": "q"}], provs)
    assert last[0] == "end" and not last[1]["complete"]

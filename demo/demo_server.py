"""The PC server with mock providers that stream scripted answers in real time. Used to record
the README GIFs; nothing here talks to a real model.

    python3 demo/demo_server.py --port 8090

Each mock model has a speed (time to first token, tokens per second) and a budget after which it
stops with a chosen status (quota, length, rate). When it is asked to continue, it does what real
models often do: it adds a short preamble and repeats the last words before carrying on, so the
stitcher has real work to do at every seam."""
import argparse, pathlib, random, re, sys, time
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from baton.server import App, Store, serve
from baton.providers import End
from baton.stitch import tail_anchor
from demo.answers import YAGI_Q, YAGI, LIFI_Q, LIFI, LIFI_SOURCES, BATON

TOK = re.compile(r" ?[A-Za-z]{1,7}|[A-Za-z]{1,7}| ?\d{1,3}| ?[^\sA-Za-z\d]|\s+")


class Mock:
    def __init__(self, name, ttft, tps, budget, stop="quota", preamble="", prefill=False):
        self.name, self.ttft, self.tps, self.budget, self.stop, self.preamble, self.prefill = name, ttft, tps, budget, stop, preamble, prefill

    def answer_for(self, messages):
        user = next(m["content"] for m in messages if m["role"] == "user")
        if "Sources:" in user or "802.11bb" in user:
            return LIFI
        return BATON if "runs out" in user else YAGI

    def stream(self, system, messages):
        G = self.answer_for(messages)
        partial = ""
        if messages[-1]["role"] == "assistant":
            partial = messages[-1]["content"]
            start = len(partial)
            text = G[start:]
            if partial.endswith(" ") is False and text.startswith(" "):
                pass
        elif len(messages) >= 2 and messages[-2]["role"] == "assistant":
            partial = messages[-2]["content"]
            text = self.preamble + tail_anchor(partial) + G[len(partial):]
        else:
            text = G
        toks = TOK.findall(text)
        time.sleep(self.ttft)
        rng = random.Random(len(partial))
        for i, t in enumerate(toks):
            if self.budget is not None and i >= self.budget:
                yield End(self.stop, {"quota": "HTTP 429 insufficient_quota", "length": "max_tokens reached",
                                      "rate": "HTTP 429 rate limit"}.get(self.stop, ""))
                return
            time.sleep(rng.uniform(0.5, 1.5) / self.tps)
            yield t
        yield End("done")


def mock_search(query, say):
    say("Searching the web…"); time.sleep(0.9)
    for s in LIFI_SOURCES[:4]:
        say(f"Reading {s['url'].split('/')[2]}…"); time.sleep(0.55)
    return [dict(s, text="") for s in LIFI_SOURCES]


def build(chain, scale=1.0):
    provs = {
        "Groq": Mock("Groq · llama-3.3-70b", 0.25, 70, int(190 * scale), "quota"),
        "Gemini": Mock("Gemini · 2.5-flash", 0.6, 55, int(230 * scale), "length", "Sure, continuing from where it stopped: "),
        "OpenRouter": Mock("OpenRouter · free", 0.7, 45, None, "done", "Continuing: "),
        "Claude": Mock("Claude · haiku", 0.5, 60, None, "done", prefill=True),
    }
    store = Store(initial={"providers": [{"name": provs[k].name, "format": "anthropic" if k == "Claude" else ("gemini" if k == "Gemini" else "openai"),
                                          "base_url": "mock", "model": "mock", "key": "x", "enabled": True} for k in chain],
                           "search": {"kind": "google", "key": "x", "extra": "mock"}, "strategy": "baton"})
    by = {p.name: p for p in provs.values()}
    spare = Mock("spare", 0.5, 50, None, "done")
    return App(store, make_provider=lambda p: by.get(p["name"], spare), searcher=mock_search,
               device={"name": "baton.local · demo", "ip": "mock models"})


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--chain", default="Groq,Gemini,OpenRouter")
    ap.add_argument("--scale", type=float, default=1.0)
    a = ap.parse_args()
    srv = serve(build(a.chain.split(","), a.scale), "127.0.0.1", a.port)
    print(f"demo on http://127.0.0.1:{a.port}/", flush=True)
    srv.serve_forever()

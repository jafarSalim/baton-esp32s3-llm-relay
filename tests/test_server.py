"""The HTTP API that the web app (and the ESP32 firmware) speak."""
import json, threading, urllib.request
from baton.server import App, Store, serve
from emulator.sim import corpus, SimProvider, Clock, Speed, Behaviour

G = corpus()[3][1]


def start():
    store = Store(initial={"providers": [{"name": "a", "format": "openai", "base_url": "x", "model": "m", "key": "secret", "enabled": True},
                                         {"name": "b", "format": "openai", "base_url": "y", "model": "m", "key": "", "enabled": True}]})
    clk = Clock()
    beh = Behaviour(anchor_comply=1.0, anchor_partial=0, anchor_preamble=0, anchor_restart=0)
    budget = {"a": 60, "b": None}
    app = App(store, make_provider=lambda p: SimProvider(p["name"], clk, G, Speed(0, 1e6, 0), beh, budget=budget[p["name"]], seed=5))
    srv = serve(app, "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def test_state_hides_keys():
    srv, base = start()
    st = json.load(urllib.request.urlopen(base + "/api/state"))
    assert st["providers"][0]["has_key"] and "key" not in st["providers"][0] and "Groq" in st["presets"]
    srv.shutdown()


def test_chat_streams_and_hands_off():
    srv, base = start()
    req = urllib.request.Request(base + "/api/chat", json.dumps({"messages": [{"role": "user", "content": "q"}]}).encode(),
                                 {"content-type": "application/json"})
    raw = urllib.request.urlopen(req).read().decode()
    events = [(b.split("\n")[0][7:], json.loads(b.split("\n")[1][6:])) for b in raw.strip().split("\n\n")]
    text = "".join(d["t"] for e, d in events if e == "token")
    kinds = [e for e, _ in events]
    assert "handoff" in kinds and kinds[-1] == "done" and text == G
    srv.shutdown()

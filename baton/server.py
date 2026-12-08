"""Baton on a PC: the same web app and HTTP API as the ESP32-S3 firmware, in Python.
Useful for trying Baton without the board, for development, and for the demos in this repo.

    python3 -m baton serve --port 8080         # settings in ~/.baton/settings.json

API (identical on the board):
  GET  /                 the web app
  GET  /api/state        device info, providers (without keys), search settings
  POST /api/settings     {providers:[{name, format, base_url, model, key, enabled}], search:{kind,key,extra}, strategy}
  POST /api/chat         {messages:[{role, content}], mode: "chat"|"research"}  ->  text/event-stream:
                         token {t} · handoff {from,to,reason,at_char} · reset · status {text}
                         sources [{title,url}] · done {segments, seams, complete, ms} · error {message}
"""
import json
import os
import pathlib
import socket
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from .providers import ProviderConfig, HTTPProvider, PRESETS
from .relay import relay
from . import research

WEB = pathlib.Path(__file__).resolve().parents[1] / "web" / "index.html"
SYSTEM = ("You are Baton, a helpful assistant. Answer clearly and accurately. Use Markdown for structure "
          "(headings, lists, tables, fenced code) when it helps; keep simple answers short.")


class Store:
    def __init__(self, path=None, initial=None):
        self.path = pathlib.Path(path) if path else None
        self.data = {"providers": [], "search": {"kind": "google", "key": "", "extra": ""}, "strategy": "baton"}
        if self.path and self.path.exists():
            self.data.update(json.loads(self.path.read_text()))
        if initial:
            self.data.update(initial)

    def save(self):
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, indent=1))
            os.chmod(self.path, 0o600)

    def public(self):
        return {"providers": [{k: v for k, v in p.items() if k != "key"} | {"has_key": bool(p.get("key"))} for p in self.data["providers"]],
                "search": {"kind": self.data["search"].get("kind"), "extra": self.data["search"].get("extra", ""),
                           "has_key": bool(self.data["search"].get("key"))},
                "strategy": self.data["strategy"]}

    def update(self, body):
        old = {(p["name"], p["base_url"]): p.get("key", "") for p in self.data["providers"]}
        provs = []
        for p in body.get("providers", []):
            key = p.get("key") or old.get((p.get("name"), p.get("base_url")), "")
            provs.append({"name": p["name"], "format": p["format"], "base_url": p["base_url"], "model": p["model"],
                          "key": key, "enabled": bool(p.get("enabled", True))})
        self.data["providers"] = provs
        s = body.get("search") or {}
        self.data["search"] = {"kind": s.get("kind", "google"), "extra": s.get("extra", ""),
                               "key": s.get("key") or self.data["search"].get("key", "")}
        self.data["strategy"] = body.get("strategy", "baton")
        self.save()


class App:
    def __init__(self, store, make_provider=None, searcher=None, device=None):
        self.store = store
        self.make_provider = make_provider or (lambda p: HTTPProvider(ProviderConfig(p["name"], p["format"], p["base_url"], p["model"], p.get("key", ""))))
        self.searcher = searcher
        self.t0 = time.time()
        self.device = device or {"name": socket.gethostname(), "chip": "PC (Python)"}

    def providers(self):
        return [self.make_provider(p) for p in self.store.data["providers"] if p.get("enabled", True)]


def make_handler(app):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            b = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("content-type", ctype)
            self.send_header("content-length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                return self._send(200, WEB.read_bytes(), "text/html; charset=utf-8")
            if self.path == "/api/state":
                st = app.store.public()
                st["presets"] = {k: list(v) for k, v in PRESETS.items()}
                st["device"] = {**app.device, "uptime_s": int(time.time() - app.t0)}
                return self._send(200, st)
            self._send(404, {"error": "not found"})

        def do_POST(self):
            n = int(self.headers.get("content-length") or 0)
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except json.JSONDecodeError:
                return self._send(400, {"error": "bad json"})
            if self.path == "/api/settings":
                app.store.update(body)
                return self._send(200, {"ok": True})
            if self.path == "/api/chat":
                return self.chat(body)
            self._send(404, {"error": "not found"})

        def ev(self, name, data):
            self.wfile.write(f"event: {name}\ndata: {json.dumps(data)}\n\n".encode())
            self.wfile.flush()

        def chat(self, body):
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.send_header("cache-control", "no-cache")
            self.send_header("connection", "close")
            self.end_headers()
            t0 = time.time()
            conv = [{"role": m["role"], "content": m["content"]} for m in body.get("messages", []) if m.get("content")]
            system = SYSTEM
            try:
                provs = app.providers()
                if not provs:
                    self.ev("error", {"message": "No model is set up yet. Open Settings and add one."})
                    return
                if body.get("mode") == "research":
                    s = app.store.data["search"]
                    get = app.searcher or (lambda q, say: research.gather(q, s["kind"], s.get("key", ""), s.get("extra", ""), on_status=say))
                    sources = get(conv[-1]["content"], lambda txt: self.ev("status", {"text": txt}))
                    self.ev("sources", [{"title": x["title"], "url": x["url"]} for x in sources])
                    self.ev("status", {"text": "Writing the report…"})
                    conv = research.research_messages(conv, sources)
                    system = research.SYSTEM
                for kind, d in relay(conv, provs, system=system, strategy=app.store.data.get("strategy", "baton")):
                    if kind == "text":
                        self.ev("token", {"t": d})
                    elif kind == "handoff":
                        self.ev("handoff", d)
                    elif kind == "reset":
                        self.ev("reset", {})
                    elif kind == "end":
                        self.ev("done", {"segments": d["segments"], "seams": d["seams"], "complete": d["complete"],
                                         "ms": int(1000 * (time.time() - t0))})
                        if not d["complete"]:
                            self.ev("error", {"message": "Every model in the list ran out before the answer was finished."})
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as e:
                try:
                    self.ev("error", {"message": str(e)})
                except Exception:
                    pass
            self.close_connection = True
    return H


def serve(app, host="0.0.0.0", port=8080):
    srv = ThreadingHTTPServer((host, port), make_handler(app))
    srv.daemon_threads = True
    return srv

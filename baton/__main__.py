"""python3 -m baton serve [--port 8080] [--settings ~/.baton/settings.json]
   python3 -m baton ask "question"          relay one answer in the terminal"""
import argparse
import os
import sys
from .server import App, Store, serve, SYSTEM
from .relay import relay


def main(argv=None):
    ap = argparse.ArgumentParser(prog="baton")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve"); s.add_argument("--host", default="0.0.0.0"); s.add_argument("--port", type=int, default=8080)
    s.add_argument("--settings", default=os.path.expanduser("~/.baton/settings.json"))
    a_ = sub.add_parser("ask"); a_.add_argument("question"); a_.add_argument("--settings", default=os.path.expanduser("~/.baton/settings.json"))
    a = ap.parse_args(argv)
    app = App(Store(a.settings))
    if a.cmd == "serve":
        srv = serve(app, a.host, a.port)
        print(f"Baton on http://{a.host}:{a.port}  ({len(app.providers())} model(s) enabled)", file=sys.stderr)
        srv.serve_forever()
    else:
        for kind, d in relay([{"role": "user", "content": a.question}], app.providers(), system=SYSTEM):
            if kind == "text":
                print(d, end="", flush=True)
            elif kind == "handoff":
                print(f"\n\033[2m[{d['from']} stopped ({d['reason']}) → {d['to']}]\033[0m", file=sys.stderr)
        print()


if __name__ == "__main__":
    main()

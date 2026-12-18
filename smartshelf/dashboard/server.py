"""Local dashboard server backed by the live simulator.

    python -m dashboard.server            # then open http://localhost:8000
    python -m dashboard.server --port 8080 --speed 30 --seed 7

Serves dashboard/index.html and the same JSON API the ESP32 firmware serves:
    GET  /api/state                 quantities, status, recent events and alerts
    GET  /api/history?window=120[&since=t]   weight trace per slot (only points after t if given)
    POST /api/slot/<id>/recount     {"n": 20}
    POST /api/slot/<id>/empty
    POST /api/slot/<id>/name        {"name": "Biogesic 500 mg"}
Simulator only (the ESP32 does not have these):
    GET  /api/sim                   ground truth, speed
    POST /api/sim/action            {"slot": 1, "action": "take1|take3|return1|press|bump|misplace|restock|disconnect"}
    POST /api/sim/speed             {"speed": 60}   POST /api/sim/pause {"paused": true}
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from dashboard.live import ACTIONS, LiveShelf, run_loop  # noqa: E402

STATIC = {
    "/": ("dashboard/index.html", "text/html; charset=utf-8"),
    "/index.html": ("dashboard/index.html", "text/html; charset=utf-8"),
}
SHELF: LiveShelf | None = None


class Handler(BaseHTTPRequestHandler):
    server_version = "SmartShelfSim/1.0"

    def log_message(self, fmt, *args):  # keep the console quiet
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n == 0:
            return {}
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return {}

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path in STATIC:
            path, ctype = STATIC[u.path]
            with open(os.path.join(ROOT, path), "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif u.path == "/api/state":
            self._json(SHELF.state())
        elif u.path == "/api/history":
            since = q.get("since")
            self._json(SHELF.history(float(q.get("window", ["120"])[0]), float(since[0]) if since else None))
        elif u.path == "/api/sim":
            self._json(SHELF.sim())
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        u = urlparse(self.path)
        b = self._body()
        parts = u.path.strip("/").split("/")
        try:
            if u.path == "/api/sim/action":
                if b.get("action") not in ACTIONS:
                    return self._json({"error": f"action must be one of {sorted(ACTIONS)}"}, 400)
                return self._json(SHELF.action(int(b.get("slot", 1)), b["action"]))
            if u.path == "/api/sim/speed":
                SHELF.set_speed(float(b.get("speed", 10)))
                return self._json({"ok": True})
            if u.path == "/api/sim/pause":
                SHELF.paused = bool(b.get("paused", not SHELF.paused))
                return self._json({"ok": True, "paused": SHELF.paused})
            if len(parts) == 4 and parts[:2] == ["api", "slot"] and parts[3] == "recount":
                SHELF.recount(int(parts[2]), b.get("n"))
                return self._json({"ok": True})
            if len(parts) == 4 and parts[:2] == ["api", "slot"] and parts[3] == "empty":
                SHELF.confirm_empty(int(parts[2]))
                return self._json({"ok": True})
            if len(parts) == 4 and parts[:2] == ["api", "slot"] and parts[3] == "name":
                return self._json({"ok": True, "name": SHELF.set_name(int(parts[2]), b.get("name"))})
        except (KeyError, ValueError, IndexError, TypeError) as e:
            return self._json({"error": str(e)}, 400)
        self._json({"error": "not found"}, 404)


def main(argv=None):
    global SHELF
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--speed", type=float, default=10.0, help="simulated seconds per real second")
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args(argv)
    print("Preparing the simulated shelf (calibrating 4 slots)...", flush=True)
    SHELF = LiveShelf(seed=a.seed, speed=a.speed)
    stop = threading.Event()
    threading.Thread(target=run_loop, args=(SHELF, stop), daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    url = f"http://localhost:{a.port}"
    print(f"Smart Shelf dashboard running at {url}  (Ctrl+C to stop)", flush=True)
    if not a.no_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        srv.server_close()


if __name__ == "__main__":
    main()

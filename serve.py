#!/usr/bin/env python3
"""Server lokal tanpa Vercel CLI: menyajikan versi OSM (/) dan graf sederhana (/simple/).

    python3 serve.py           # lalu buka http://localhost:8000/
"""
import json
import os
import sys
import traceback
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "api"))
import _http  # noqa: E402
import _lib  # noqa: E402
import _simple_lib  # noqa: E402
import admin as admin_api  # noqa: E402


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=os.path.join(ROOT, "public"), **k)

    def _json(self, fn):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
            _http.send_bytes(self, _http.to_bytes(fn(body)))
        except Exception:  # noqa: BLE001
            _http.send_bytes(self, traceback.format_exc().encode("utf-8"), 500, "text/plain")

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/data":
            return _http.send_bytes(self, _http.to_bytes(_lib.data_payload()), cache="no-store")
        if parsed.path == "/api/admin":
            return admin_api.handle_get(self)
        if parsed.path == "/api/simple_data":
            return self._json(lambda _b: _simple_lib.data_payload())
        if parsed.path == "/api/steps":
            query = parse_qs(parsed.query)
            try:
                start = int(query["start"][0])
                if start not in _simple_lib.GRAPH:
                    raise ValueError("start node not in graph")
            except (KeyError, IndexError, ValueError):
                return _http.send_bytes(self, _http.to_bytes({"error": "start tidak valid"}), 400)
            return _http.send_bytes(self, _http.to_bytes(_simple_lib.steps_payload(start)))
        super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/route":
            return self._json(_lib.route_payload)
        if parsed.path == "/api/admin":
            return admin_api.handle_post(self)
        self.send_error(404)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", 8000))
    host = "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1"
    print("Memuat data… ", end="", flush=True)
    _lib.state()
    print("siap.")
    print(f"  - Versi Peta Nyata (OSM): http://{host}:{port}/")
    print(f"  - Versi Graf Sederhana  : http://{host}:{port}/simple/")
    ThreadingHTTPServer((host, port), H).serve_forever()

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
import _lib  # noqa: E402
import _simple_lib  # noqa: E402


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=os.path.join(ROOT, "public"), **k)

    def _send_bytes(self, data, code=200, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, fn):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
            data, code, ct = _lib.to_bytes(fn(body)), 200, "application/json"
        except Exception:  # noqa: BLE001
            data, code, ct = traceback.format_exc().encode("utf-8"), 500, "text/plain"
        self._send_bytes(data, code, ct)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/data":
            return self._json(lambda _b: _lib.data_payload())
        if parsed.path == "/api/simple_data":
            return self._json(lambda _b: _simple_lib.data_payload())
        if parsed.path == "/api/steps":
            query = parse_qs(parsed.query)
            try:
                start = int(query["start"][0])
                assert start in _simple_lib.GRAPH
            except Exception:
                return self._send_bytes(json.dumps({"error": "start tidak valid"}).encode("utf-8"), 400)
            return self._send_bytes(_simple_lib.to_bytes(_simple_lib.steps_payload(start)))
        super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/route":
            return self._json(_lib.route_payload)
        self.send_error(404)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    print("Memuat data… ", end="", flush=True)
    _lib.state()
    print("siap.")
    print(f"  - Versi Peta Nyata (OSM): http://localhost:{port}/")
    print(f"  - Versi Graf Sederhana  : http://localhost:{port}/simple/")
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()

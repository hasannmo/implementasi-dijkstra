import json
import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _http import send_bytes, to_bytes  # noqa: E402

try:
    import _lib
    IMPORT_ERROR = None
except Exception:
    IMPORT_ERROR = traceback.format_exc()


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if IMPORT_ERROR:
            return send_bytes(self, IMPORT_ERROR.encode("utf-8"), 500, "text/plain")
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            send_bytes(self, to_bytes(_lib.route_payload(body)))
        except Exception:  # noqa: BLE001
            send_bytes(self, traceback.format_exc().encode("utf-8"), 500, "text/plain")

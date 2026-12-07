import json
import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import _lib
    IMPORT_ERROR = None
except Exception:
    IMPORT_ERROR = traceback.format_exc()


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            if IMPORT_ERROR:
                raise RuntimeError(IMPORT_ERROR)
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            data, code, ctype = _lib.to_bytes(_lib.route_payload(body)), 200, "application/json"
        except Exception as e:  # noqa: BLE001
            data, code, ctype = traceback.format_exc().encode("utf-8"), 500, "text/plain"
            print(e)
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

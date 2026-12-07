import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _http import send_bytes, to_bytes  # noqa: E402

try:
    from _simple_lib import GRAPH, steps_payload
    IMPORT_ERROR = None
except Exception:
    IMPORT_ERROR = traceback.format_exc()


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if IMPORT_ERROR:
            return send_bytes(self, IMPORT_ERROR.encode("utf-8"), 500, "text/plain")
        query = parse_qs(urlparse(self.path).query)
        try:
            start = int(query["start"][0])
            if start not in GRAPH:
                raise ValueError("start node not in graph")
        except (KeyError, IndexError, ValueError):
            return send_bytes(self, to_bytes({"error": "start tidak valid"}), 400)
        send_bytes(self, to_bytes(steps_payload(start)), cache="public, s-maxage=3600")

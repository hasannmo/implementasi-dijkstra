import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _http import send_bytes, to_bytes  # noqa: E402

try:
    from _simple_lib import data_payload
    IMPORT_ERROR = None
except Exception:
    IMPORT_ERROR = traceback.format_exc()


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if IMPORT_ERROR:
            return send_bytes(self, IMPORT_ERROR.encode("utf-8"), 500, "text/plain")
        send_bytes(self, to_bytes(data_payload()), cache="public, s-maxage=3600")

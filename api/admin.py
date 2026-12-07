import json
import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _http import send_bytes, to_bytes  # noqa: E402

try:
    import _lib
    import _overlay
    IMPORT_ERROR = None
except Exception:
    IMPORT_ERROR = traceback.format_exc()


def _is_https(req_handler):
    proto = (req_handler.headers.get("X-Forwarded-Proto") or "").lower()
    return proto == "https" or bool(os.environ.get("VERCEL"))


def handle_get(req_handler):
    if IMPORT_ERROR:
        return send_bytes(req_handler, IMPORT_ERROR.encode("utf-8"), 500, "text/plain")
    payload = {
        "authenticated": _overlay.is_authenticated(req_handler.headers),
        "storage": _overlay.storage_mode(),
        **_overlay.auth_status(),
    }
    send_bytes(req_handler, to_bytes(payload), cache="no-store")


def handle_post(req_handler):
    if IMPORT_ERROR:
        return send_bytes(req_handler, IMPORT_ERROR.encode("utf-8"), 500, "text/plain")
    try:
        n = int(req_handler.headers.get("Content-Length") or 0)
        body = json.loads(req_handler.rfile.read(n) or b"{}") if n else {}
    except Exception:
        return send_bytes(req_handler, to_bytes({"error": "Body JSON tidak valid."}), 400)

    action = body.get("action")
    secure = _is_https(req_handler)

    if action == "login":
        if not _overlay.auth_status()["authConfigured"]:
            return send_bytes(
                req_handler,
                to_bytes({"error": "ADMIN_PASSWORD belum diatur di Environment Variables Vercel."}),
                503,
            )
        if not _overlay.verify_password(body.get("password")):
            return send_bytes(req_handler, to_bytes({"error": "Password admin salah."}), 401)
        tok = _overlay.issue_token()
        return send_bytes(
            req_handler,
            to_bytes({"ok": True, "authenticated": True, "token": tok}),
            cache="no-store",
            extra_headers=[("Set-Cookie", _overlay.cookie_header(tok, secure=secure))],
        )

    if action == "logout":
        return send_bytes(
            req_handler,
            to_bytes({"ok": True, "authenticated": False}),
            cache="no-store",
            extra_headers=[("Set-Cookie", _overlay.cookie_header("", max_age=0, secure=secure))],
        )

    if action == "save":
        if not _overlay.is_authenticated(req_handler.headers):
            return send_bytes(
                req_handler,
                to_bytes({"error": "Sesi admin tidak valid atau sudah berakhir. Silakan login ulang."}),
                401,
            )
        try:
            _overlay.save_overlay(body.get("overlay") or {})
            _lib.invalidate_overlay_cache()
            return send_bytes(
                req_handler,
                to_bytes({"ok": True, "data": _lib.data_payload()}),
                cache="no-store",
            )
        except ValueError as e:
            return send_bytes(req_handler, to_bytes({"error": str(e)}), 400)
        except RuntimeError as e:
            return send_bytes(req_handler, to_bytes({"error": str(e)}), 503)
        except Exception:  # noqa: BLE001
            return send_bytes(req_handler, traceback.format_exc().encode("utf-8"), 500, "text/plain")

    return send_bytes(req_handler, to_bytes({"error": "Aksi tidak dikenal."}), 400)


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        handle_get(self)

    def do_POST(self):
        handle_post(self)

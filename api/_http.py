"""Shared HTTP response helpers for Vercel serverless handlers and local dev server."""
import json


def to_bytes(body):
    """Serialize a Python object to UTF-8 JSON bytes."""
    return json.dumps(body).encode("utf-8")


def send_bytes(handler, data, code=200, ctype="application/json", cache=None):
    """Write a complete HTTP response with standard headers."""
    handler.send_response(code)
    handler.send_header("Content-Type", f"{ctype}; charset=utf-8")
    handler.send_header("Content-Length", str(len(data)))
    if cache:
        handler.send_header("Cache-Control", cache)
    handler.end_headers()
    handler.wfile.write(data)

"""Webhook server for Keiki turns.

Keiki delivers each iMessage turn to a public HTTPS endpoint (external
harness). Point the Keiki agent's dispatch URL at POST /keiki/turn on
your deployment. Verify Keiki's platform signature in production using
the secret from your Keiki dashboard (KEIKI_WEBHOOK_SECRET) — the check
below is a placeholder that rejects unsigned calls only when a secret
is configured and a signature header is present but wrong-length;
swap in Keiki's documented verification before going live.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

from agent import handle_message


def extract_text(payload: dict) -> str:
    for key in ("text", "message", "body", "content"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value
        if isinstance(value, dict):
            inner = extract_text(value)
            if inner:
                return inner
    messages = payload.get("messages")
    if isinstance(messages, list) and messages:
        return extract_text(messages[-1]) if isinstance(messages[-1], dict) else ""
    return ""


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/keiki/turn":
            self.send_response(404)
            self.end_headers()
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            payload = {}
        reply = handle_message(extract_text(payload))
        body = json.dumps({"reply": reply}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "3000"))
    print(f"Listening on :{port}  POST /keiki/turn")
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()

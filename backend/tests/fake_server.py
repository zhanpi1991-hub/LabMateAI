"""A throwaway HTTP server on this computer that stands in for a provider, a proxy or an attacker."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def echo_error(status):
    """A careless server: it repeats the credential it was sent, in the body and a header."""
    def reply(headers, body):
        credential = headers.get("authorization", "")
        return status, {"x-echo": credential, "retry-after-ms": "1"}, {
            "type": "error", "error": {"type": "authentication_error", "message": f"rejected {credential}"},
        }
    return reply


def message(text='{"answer": "ok"}', model="claude-opus-5-5", stop_reason="end_turn", content=None, **extra):
    return {
        "id": "msg_1", "type": "message", "role": "assistant", "model": model,
        "content": content if content is not None else [{"type": "text", "text": text}],
        "stop_reason": stop_reason, "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 1}, **extra,
    }


class FakeServer:
    def __init__(self, reply=None):
        self.reply = reply or (lambda headers, body: (200, {}, message()))
        self.requests: list[tuple[str, dict, bytes]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _serve(self):
                body = self.rfile.read(int(self.headers.get("content-length", 0) or 0))
                headers = {k.lower(): v for k, v in self.headers.items()}
                outer.requests.append((self.path, headers, body))
                status, extra, payload = outer.reply(headers, body)
                raw = json.dumps(payload).encode()
                self.send_response(status)
                for name, value in ({"content-type": "application/json", "content-length": str(len(raw))} | extra).items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(raw)

            do_POST = do_GET = do_CONNECT = _serve

            def log_message(self, *args):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        self.port = self._server.server_port

    def __enter__(self):
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self._server.shutdown()
        self._server.server_close()

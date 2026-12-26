"""The touch screen page and the small interface for a till system. Standard library only.

HTTP threads never touch the machine: they read the last snapshot and put commands into the queue of the control thread.
"""

import hmac
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ..errors import CommandError

HERE = Path(__file__).parent
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css")}
# What the screen may send. Anything else does not exist.
COMMANDS = {"start", "stop_now", "repaired", "throw_away", "scales_zero", "pause", "answer", "order", "cancel", "load", "load_cancel", "load_done", "set_slot",
            "clean_jug", "baskets_out", "refilled", "clean", "manual", "panel", "calibrate",
            "overheat", "unlock_arm"}
LOCAL = ("127.0.0.1", "localhost", "[::1]")


class _Handler(BaseHTTPRequestHandler):
    server_version, sys_version, protocol_version = "PastaCell", "", "HTTP/1.1"
    timeout = 20

    def log_message(self, *_):
        pass

    def _send(self, code: int, body, kind: str = "application/json") -> None:
        data = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def _json(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n > 10000:
            self.close_connection = True
            raise ValueError("too long")
        raw = self.rfile.read(n) if n else b"{}"
        if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
            raise ValueError("Content-Type must be application/json")      # keeps forms of foreign web pages out
        data = json.loads(raw or b"{}")
        if not isinstance(data, dict):
            raise ValueError("an object is expected")
        return data


class ScreenHandler(_Handler):
    def _foreign(self) -> bool:
        """Only pages that come from this program itself may talk to it."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        origin = self.headers.get("Origin")
        return host not in self.server.hosts or (origin is not None and origin.split("//")[-1] != self.headers.get("Host"))

    def do_GET(self):
        if self._foreign():
            return self._send(403, {"error": "not from here"})
        path = self.path.split("?")[0]
        if path in FILES:
            name, kind = FILES[path]
            return self._send(200, (HERE / name).read_bytes(), kind)
        if path == "/favicon.ico":
            return self._send(200, b"", "image/x-icon")
        m = self.server.machine()
        if path == "/api/state":
            if m is None:
                return self._send(503, {"error": "the control program is not running"})
            return self._send(200, m.public())
        if path == "/api/records":
            return self._send(200, m.records.read_all()[-200:] if m else [])
        extra = self.server.extra
        if extra and path.startswith("/sim/"):
            return self._send(200, extra(path[5:], None))
        self._send(404, {"error": "no such page"})

    def do_POST(self):
        if self._foreign():
            self.close_connection = True
            return self._send(403, {"error": "not from here"})
        try:
            args = self._json()
        except ValueError as e:
            return self._send(400, {"error": str(e)})
        extra = self.server.extra
        if extra and self.path.startswith("/sim/"):
            return self._send(200, extra(self.path[5:], args))
        name = self.path.removeprefix("/api/")
        if name not in COMMANDS or not self.path.startswith("/api/"):
            return self._send(404, {"error": "unknown command"})
        m = self.server.machine()
        try:
            if m is None:
                raise CommandError("The control program is not running.")
            self._send(200, {"ok": True, "text": m.command(name, **args)})
        except CommandError as e:
            self._send(409, {"error": str(e)})
        except TypeError:
            self._send(400, {"error": "wrong input"})


class TillHandler(_Handler):
    """GET /menu, POST /orders {"dish": "rose", "ref": "till 17"}, GET /orders/<number>. Nothing else is possible here."""

    def _allowed(self) -> bool:
        sent = (self.headers.get("Authorization") or "").removeprefix("Bearer ")
        good = hmac.compare_digest(sent.encode(), self.server.key.encode())
        m = self.server.machine()
        if good and m is not None:
            m.till_seen()
        return good

    def do_GET(self):
        m = self.server.machine()
        if not self._allowed():
            return self._send(401, {"error": "wrong key"})
        s = m.public() if m else None
        if not s:
            return self._send(503, {"error": "the machine is not running"})
        if self.path == "/menu":
            return self._send(200, {"accepting": s["mode"] != "stopped" and not s["paused"],
                                    "dishes": [{"id": d["id"], "label": d["label"], "allergens": d["allergens"],
                                                "ready_loaded": not d["missing"]} for d in s["menu"]]})
        if self.path.startswith("/orders/"):
            o = next((o for o in s["orders"] if str(o["id"]) == self.path[8:]), None)
            return self._send(200, o) if o else self._send(404, {"error": "no such order"})
        self._send(404, {"error": "no such page"})

    def do_POST(self):
        m = self.server.machine()
        try:
            args = self._json()
        except ValueError as e:
            return self._send(400, {"error": str(e)})
        if not self._allowed():
            return self._send(401, {"error": "wrong key"})
        if self.path != "/orders":
            return self._send(404, {"error": "no such page"})
        dish, ref = args.get("dish"), args.get("ref")
        if not isinstance(dish, str) or not (ref is None or isinstance(ref, str) and len(ref) <= 40):
            return self._send(400, {"error": "dish (text) is needed, ref is a text of at most 40 letters"})
        try:
            if m is None:
                raise CommandError("The control program is not running.")
            self._send(201, {"id": int(m.command("order", dish=dish, ref=ref))})
        except CommandError as e:
            self._send(409, {"error": str(e)})


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def serve(machine, web: dict, extra=None, till_key: str | None = None) -> list[_Server]:
    """machine: a function that returns the Machine (or None while the program is down). Starts the threads."""
    out = []
    s = _Server((web["screen"]["host"], web["screen"]["port"]), ScreenHandler)
    s.machine, s.extra, s.hosts = machine, extra, LOCAL
    out.append(s)
    if web["till"].get("enabled"):
        if not till_key or len(till_key) < 16:
            raise ValueError("the till interface needs a key of at least 16 characters in the environment variable PASTA_TILL_KEY")
        t = _Server((web["till"]["host"], web["till"]["port"]), TillHandler)
        t.machine, t.key = machine, till_key
        out.append(t)
    for x in out:
        threading.Thread(target=x.serve_forever, daemon=True, name="web").start()
    return out

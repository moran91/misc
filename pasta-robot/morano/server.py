"""The kitchen screen: orders, lanes, stock and what the machine needs from people."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .config import EXTRAS

PAGE = (Path(__file__).parent / "screen.html").read_bytes()


def snapshot(ctl):
    now, cfg = ctl.clock(), ctl.cfg
    full = {k: float(p["tank_g"]) for k, p in ctl.m["pumps"].items()}
    full |= {k: float(a["hopper_g"]) for k, a in ctl.m["augers"].items()}
    names = {v: k for k, v in cfg.channel_of.items()}
    return {
        "accepting": ctl.accepting, "stopped": ctl.stopped, "alerts": ctl.alerts,
        "menu": [{"key": r.key, "name": r.name, "name_he": r.name_he, "assumed": r.assumed,
                  "can_skip": sorted({d.ingredient for d in r.sauce + r.finish} & {"mushrooms", "tomatoes", "chestnuts", "parmesan", "mozzarella", "truffle_oil"})}
                 for r in cfg.recipes.values()],
        "extras": list(EXTRAS),
        "lanes": [{"name": ln.name, "fault": ln.fault, "pasta": ln.basket_order and ln.basket_order.recipe.name,
                   "drum": ln.drum_order and ln.drum_order.recipe.name, "step": ln.drum_order and ln.drum_order.state,
                   "cells": ln.cells, "plan": {str(i + 1): k for i, k in ctl.fill_plan(ln.name).items()}}
                  for ln in ctl.lanes.values()],
        "stock": [{"channel": k, "name": names[k], "pct": round(100 * v / full[k])} for k, v in ctl.stock.items()],
        "orders": [{"id": o.id, "name": o.recipe.name, "name_he": o.recipe.name_he, "state": o.state, "lane": o.lane,
                    "waited_s": round((o.ready_at or now) - o.placed), "by_hand": o.by_hand, "warn": o.warn,
                    "garnish": o.recipe.garnish} for o in ctl.orders[-14:]][::-1],
    }


def act(ctl, path, body):
    """One button press. Raises ValueError or KeyError for anything the screen should not have sent."""
    if path == "/order":
        return {"id": ctl.place(str(body["dish"]), [str(e) for e in body.get("extras", [])],
                                [str(w) for w in body.get("without", [])]).id}
    if path == "/refilled":
        ctl.refilled(str(body["channel"]))
    elif path == "/loaded":
        ctl.loaded(str(body["lane"]), ctl.fill_plan(str(body["lane"])))
    elif path == "/break":
        ctl.plan_break()
    elif path == "/start":
        ctl.start(filled=body.get("filled") is True)
    elif path == "/boiler":
        ctl.boiler_checked(str(body["lane"]))
    elif path == "/reset":
        if ctl.stopped:
            raise ValueError("release the emergency stop and close the doors first")
        ctl.reset_shuttle() if body["lane"] == "shuttle" else ctl.reset_lane(str(body["lane"]))
    else:
        raise KeyError(path)
    return {}


def make_server(ctl, lock, host="127.0.0.1", port=8080):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, body, kind="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/":
                self.reply(200, PAGE, "text/html")
            elif self.path == "/state":
                with lock:
                    s = snapshot(ctl)
                self.reply(200, s)
            else:
                self.reply(404, {"error": "not found"})

        def do_POST(self):
            # JSON only: a web page on another site cannot send this without the browser asking first
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self.reply(415, {"error": "JSON only"})
            try:
                n = int(self.headers.get("Content-Length", 0))
                if n > 10_000:
                    return self.reply(413, {"error": "too long"})
                body = json.loads(self.rfile.read(n))
                if not isinstance(body, dict):
                    raise ValueError("expected an object")
                with lock:
                    out = act(ctl, self.path, body)
                self.reply(200, out)
            except (ValueError, KeyError, TypeError) as e:
                self.reply(400, {"error": str(e).strip("'\"") or "bad request"})

        def log_message(self, *_):
            pass

    return ThreadingHTTPServer((host, port), Handler)


def serve_in_background(ctl, **kw):
    lock = threading.Lock()
    server = make_server(ctl, lock, **kw)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, lock

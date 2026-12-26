"""The screen page and the till interface over real HTTP, with the simulated machine behind them."""

import http.client
import json
import threading
import time

import pytest

from pasta_cell.sim.rig import Rig
from pasta_cell.web import serve

KEY = "0123456789abcdef-test"


@pytest.fixture
def site():
    with Rig(seed=1) as rig:
        rig.fill_everything()
        rig.machine.content.set_clean()
        servers = serve(lambda: rig.machine, {"screen": {"host": "127.0.0.1", "port": 0},
                                              "till": {"host": "127.0.0.1", "port": 0, "enabled": True}}, till_key=KEY)
        stop = threading.Event()

        def machine():
            while not stop.is_set():
                rig.scan()
        t = threading.Thread(target=machine)
        t.start()

        def ask(server, method, path, body=None, **headers):
            c = http.client.HTTPConnection("127.0.0.1", servers[server].server_address[1], timeout=10)
            data = json.dumps(body) if body is not None else None
            c.request(method, path, data, {"Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in headers.items()}})
            r = c.getresponse()
            raw = r.read()
            return r.status, json.loads(raw) if "json" in r.getheader("Content-Type") else raw
        try:
            yield ask
        finally:
            stop.set()
            t.join()
            for s in servers:
                s.shutdown()
                s.server_close()


def test_page_and_state(site):
    for path in ("/", "/app.js", "/style.css"):
        code, body = site(0, "GET", path)
        assert code == 200 and len(body) > 300
    code, s = site(0, "GET", "/api/state")
    assert code == 200 and s["mode"] == "stopped" and s["alarm"]["code"] == "POWER_UP" and s["alarm"]["do"]
    assert site(0, "GET", "/../config/machine.yaml")[0] == 404


def test_nothing_moves_before_start_and_errors_are_plain(site):
    assert site(0, "POST", "/api/order", {"dish": "rose"}) == (200, {"ok": True, "text": "1"})
    assert site(0, "GET", "/api/state")[1]["mode"] == "stopped"
    code, a = site(0, "POST", "/api/order", {"dish": "soup"})
    assert code == 409 and a["error"]
    assert site(0, "POST", "/api/manual", {})[0] == 409                    # refused unless the machine is idle and ready
    assert site(0, "POST", "/api/execute", {})[0] == 404
    assert site(0, "POST", "/api/order", {"wrong": 1})[0] in (400, 409)
    assert site(0, "POST", "/api/start", {})[0] == 200


def test_foreign_pages_are_kept_out(site):
    assert site(0, "GET", "/api/state", Host="evil.example")[0] == 403
    assert site(0, "POST", "/api/start", {}, Origin="http://evil.example")[0] == 403
    assert site(0, "POST", "/api/start", {}, Content_Type="text/plain")[0] == 400


def test_till(site):
    assert site(1, "GET", "/menu")[0] == 401
    auth = {"Authorization": f"Bearer {KEY}"}
    for _ in range(100):                                                    # 503 until the program has made its first scans
        code, menu = site(1, "GET", "/menu", **auth)
        if code != 503:
            break
        time.sleep(0.05)
    assert code == 200 and {d["id"] for d in menu["dishes"]} >= {"rose", "tomato"}
    code, o = site(1, "POST", "/orders", {"dish": "rose", "ref": "till 17"}, **auth)
    assert code == 201
    for _ in range(50):
        code, got = site(1, "GET", f"/orders/{o['id']}", **auth)
        if code == 200:
            break
    assert code == 200 and got["ref"] == "till 17" and got["state"] in ("waiting", "making")
    assert site(1, "POST", "/orders", {"dish": 5}, **auth)[0] == 400
    for path in ("/api/start", "/api/stop_now", "/start"):                  # the till can order, nothing else
        assert site(1, "POST", path, {}, **auth)[0] == 404


def test_till_needs_a_key():
    with pytest.raises(ValueError):
        serve(lambda: None, {"screen": {"host": "127.0.0.1", "port": 0}, "till": {"host": "127.0.0.1", "port": 0, "enabled": True}})

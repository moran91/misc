"""The kitchen screen's buttons, over real HTTP."""
import json
import urllib.error
import urllib.request

import pytest
from helpers import build, run
from morano.server import serve_in_background


@pytest.fixture
def shop():
    _, sim, ctl = build()
    server, lock = serve_in_background(ctl, port=0)
    base = f"http://127.0.0.1:{server.server_port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(path, body=None, kind="application/json"):
        req = urllib.request.Request(base + path, None if body is None else json.dumps(body).encode(),
                                     {"Content-Type": kind} if body is not None else {})
        try:
            with opener.open(req, timeout=5) as r:
                data = r.read()
                return r.status, json.loads(data) if path != "/" else data.decode()
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    yield sim, ctl, call
    server.shutdown()


def test_order_and_watch_it_cook(shop):
    sim, ctl, call = shop
    assert "Morano" in call("/")[1]
    assert call("/order", {"dish": "alfredo", "without": ["mushrooms"]}) == (200, {"id": 1})
    assert call("/state")[1]["orders"][0]["state"] in ("queued", "pasta")
    assert run(sim, ctl, 600, until=lambda: sim.served)
    s = call("/state")[1]
    assert s["orders"][0]["state"] == "ready" and "mushrooms" not in sim.served[0][2].parts


@pytest.mark.parametrize("path,body", [
    ("/order", {"dish": "sushi"}), ("/order", {}), ("/order", []), ("/order", {"dish": "tomato", "extras": ["gold"]}),
    ("/order", {"dish": "tomato", "extras": 5}), ("/refilled", {"channel": "P9"}), ("/loaded", {"lane": "Z"}),
    ("/reset", {"lane": "Z"}), ("/nothing", {})])
def test_bad_requests_are_refused_and_nothing_breaks(shop, path, body):
    sim, ctl, call = shop
    assert call(path, body)[0] == 400
    run(sim, ctl, 1)
    assert call("/state")[0] == 200 and not ctl.orders


def test_only_json_is_accepted(shop):
    assert shop[2]("/order", {"dish": "tomato"}, "text/plain")[0] == 415


def test_reset_is_refused_during_an_emergency_stop(shop):
    sim, ctl, call = shop
    sim.safety_ok = False
    run(sim, ctl, 1)
    assert call("/reset", {"lane": "A"})[0] == 400


def test_reset_cannot_disturb_a_lane_that_is_cooking(shop):
    sim, ctl, call = shop
    call("/order", {"dish": "tomato"})
    run(sim, ctl, 120)
    assert call("/reset", {"lane": "A"})[0] == 400 and call("/reset", {"lane": "shuttle"})[0] == 400
    assert run(sim, ctl, 400, until=lambda: sim.served) and sim.violations == []


def test_refill_break_from_the_screen(shop):
    sim, ctl, call = shop
    assert call("/break", {})[0] == 200
    run(sim, ctl, 3)
    assert "refill" in call("/state")[1]["alerts"]
    sim.refill_door = True
    run(sim, ctl, 3)
    assert call("/start", {"filled": True})[0] == 400          # the door is still open
    sim.refill_door = False
    run(sim, ctl, 3)
    assert call("/start", {"filled": True})[0] == 200 and call("/boiler", {"lane": "A"})[0] == 200
    call("/order", {"dish": "tomato"})
    assert run(sim, ctl, 600, until=lambda: sim.served) and sim.violations == []

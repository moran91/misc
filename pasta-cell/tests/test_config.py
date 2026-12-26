"""Wrong configuration is refused before anything moves."""

import pytest

from pasta_cell import config


def test_the_delivered_configuration_is_accepted():
    cfg = config.load()
    assert cfg.unverified_maps()                                # nothing has been checked on a real part yet


@pytest.mark.parametrize("part, change, text", [
    ("machine", {"safety": {"serve_min_c": 70}}, "serve_min_c"),
    ("machine", {"rack": {"max_product_c": 8.0}}, "max_product_c"),
    ("machine", {"rack": {"max_age_min": 240}}, "max_age_min"),
    ("machine", {"safety": {"empty_heat_max_s": 30}}, "heat limits"),
    ("machine", {"used_baskets": {"max": 20}}, "highest basket"),
    ("machine", {"bath": {"wet_way": {"y": 300}}}, "wet_way"),
    ("machine", {"rack": {"max_open_s_total": {"small": {"warm": [[0, 150], [180, 150]]}}}}, "max_open_s_total small"),
    ("machine", {"rack": {"air_cold_c": 2.0}}, "air_cold_c"),
    ("machine", {"rack": {"hot_max_min": 30}}, "hot_max_min"),
    ("machine", {"rack": {"hot_max_c_min": 200}}, "hot_max_c_min"),
    ("machine", {"pumps": {"tomato": {"gear": 60}}}, "gear"),
    ("recipes", {"loads": {"penne": {"cold_class": "fish"}}}, "cold_class"),
    ("recipes", {"loads": {"penne": {"strokes": 3}}}, "strokes"),
    ("machine", {"pumps": {"tomato": {"jug_rest_g": 90}}}, "jug_rest_g"),
    ("machine", {"kitchen_tests": {"one_wash_cycle": "yes"}}, "kitchen_tests"),
    ("machine", {"buses": {"process": {"baud": 1234}}}, "baud"),
    ("control", {"hold_to_run": {"hold_s": 5}}, "hold_s"),
    ("control", {"devices": {"grip": {"addr": 3}}}, "address 3"),
    ("control", {"relays": {"beeper": ["relay_a", 5]}}, "is used by"),
    ("control", {"devices": {"axes": {"per_axis": {"z": "no_such_map"}}}}, "per_axis"),
    ("control", {"water_meter": {"source": "input", "pulses_per_l": 660}}, "too fast"),
])
def test_dangerous_or_impossible_values(part, change, text):
    with pytest.raises(config.ConfigError, match=text):
        config.load(overrides={part: change})


def test_all_problems_are_listed_at_once():
    with pytest.raises(config.ConfigError) as e:
        config.load(overrides={"machine": {"safety": {"serve_min_c": 70}, "rack": {"max_product_c": 8.0}}})
    assert "serve_min_c" in str(e.value) and "max_product_c" in str(e.value)


def test_missing_file(tmp_path):
    with pytest.raises(config.ConfigError, match="machine.yaml is missing"):
        config.load(tmp_path)


def test_messages_are_complete():
    """Every code that the program can show has a text that says what to do."""
    import re
    from pathlib import Path
    cfg = config.load()
    src = "\n".join(p.read_text() for p in Path(config.__file__).parent.glob("*.py"))
    codes = set(re.findall(r'(?:StopFault|SafetyTrip|DishFault|CupFault|show|ask|clear)\(\s*"([A-Z_]{4,})"', src))
    codes |= set(re.findall(r'why="([A-Z_]{4,})"', src))
    missing = sorted(c for c in codes if c not in cfg.messages)
    assert not missing
    for code, m in cfg.messages.items():
        if m.get("level", "stop") == "stop":
            assert m.get("do"), f"{code} does not say what to do"

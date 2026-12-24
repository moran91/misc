"""The chef's documents, turned into grams."""
import pytest
from morano import config

cfg = config.load()


def doses(key, part="sauce", **kw):
    r = cfg.with_changes(cfg.recipes[key], **kw)
    return {d.ingredient: round(d.grams, 1) for d in getattr(r, part)}


def test_alfredo_matches_the_document():
    assert doses("alfredo") == {"cream": 300, "spice": 20, "salt": 18.8, "mushrooms": 40}   # salt = 4.7 g as 25% brine
    assert doses("alfredo", "finish") == {"parmesan": 22.5, "mozzarella": 20, "truffle_oil": 2.2}


def test_every_dish_has_a_channel_for_every_ingredient():
    assert len(cfg.recipes) == 10
    for r in cfg.recipes.values():
        assert r.channels <= set(cfg.machine["pumps"]) | set(cfg.machine["augers"])


def test_amounts_missing_from_the_documents_are_marked():
    assert {k for k, r in cfg.recipes.items() if r.assumed} == {
        "alfredo", "rosa", "bolognese", "ravioli_alfredo", "ravioli_rosa", "gnocchi_rosa", "mac_cheese"}


def test_extras_and_leaving_things_out():
    assert doses("rosa", "finish", extras=["extra_mozzarella"])["mozzarella"] == 70
    assert "mushrooms" not in doses("alfredo", without=["mushrooms"])
    with pytest.raises(ValueError):
        doses("tomato", without=["mushrooms"])


@pytest.mark.parametrize("bad", ["300", "3 spoons", "abc g", ""])
def test_unreadable_amounts_are_refused(bad):
    with pytest.raises(ValueError):
        cfg.grams("cream", bad)

"""The simulator server and the ESP32 serve the same JSON contract."""
import os
import re

from dashboard.live import LiveShelf

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SLOT_KEYS = {"id", "product", "name", "count", "uncertain", "state", "fault", "weight_g", "reorder", "low",
             "mu_hat_g", "capacity_g"}


def test_live_shelf_runs_and_api_shape():
    s = LiveShelf(seed=3, speed=60)
    for _ in range(20):
        s.tick(0.5)                                # 10 simulated minutes
    st = s.state()
    assert st["device"] == "simulator" and len(st["slots"]) == 4
    assert SLOT_KEYS <= set(st["slots"][0])
    h = s.history(600)
    assert len(h["slots"][0]["t"]) > 100
    s.action(1, "take1")
    for _ in range(4):
        s.tick(0.5)
    assert s.sim()["truth"][0]["true_count"] <= 20


def test_firmware_serves_same_slot_keys():
    src = open(os.path.join(ROOT, "firmware", "src", "main.cpp")).read()
    keys = set(re.findall(r'\\"([a-z_]+)\\":', src))
    assert SLOT_KEYS <= keys


def test_slot_names_can_be_typed_in_and_are_cleaned():
    import pytest
    s = LiveShelf(seed=4, speed=60)
    assert s.set_name(2, '  Neozep "Forte" 500 mg  ') == "Neozep 'Forte' 500 mg"
    assert s.state()["slots"][1]["name"] == "Neozep 'Forte' 500 mg"
    assert s.set_name(1, "Biogesic 500 mg (box of 10)") == "Biogesic 500 mg (box of 10)"
    long = s.set_name(1, "Ibuprofeno Niño 200 mg film-coated tablets, box of 100")
    assert len(long.encode("utf-8")) <= 47 and long.startswith("Ibuprofeno Niño")
    with pytest.raises(ValueError):
        s.set_name(1, "   ")
    with pytest.raises(ValueError):
        s.set_name(9, "Biogesic")


def test_firmware_has_the_name_command_and_endpoint():
    src = open(os.path.join(ROOT, "firmware", "src", "main.cpp")).read()
    assert 'c == "name"' in src and 'endsWith("/name")' in src
    page = open(os.path.join(ROOT, "dashboard", "index.html")).read()
    assert "/name`" in page and 'data-f": "name"' in page

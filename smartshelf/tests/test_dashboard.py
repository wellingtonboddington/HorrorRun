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

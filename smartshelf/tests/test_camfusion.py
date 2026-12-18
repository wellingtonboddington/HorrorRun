"""Camera study pieces: camera model, camera-only counter, weight+camera fusion, date ledger."""
import ast
import os

import numpy as np

from core.camfusion import DateLedger, FusedCounter, VisionCounter, replay_dates
from core.slotcore import OK, UNKNOWN
from sim.camera import CamObs, Snapshot, camera_params, observe
from sim.config import load_params

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAL = {"mu_hat": 30.0, "sigma_hat": 0.6, "sigma_m": 0.35, "p": 25, "tare_counts": 0.0, "K_hat": 1.0}
P = {"mu_min": 30.0}
CAT = {"B": (52.0, 1.0), "D": (180.0, 3.6)}
FCFG = {k.split(".", 1)[1]: v for k, v in load_params().items() if k.startswith("fusion.")}


def cam():
    return camera_params(load_params())


def wev(t, delta, status=OK, k=0):
    return (t, t + 2.0, t + 3.0, delta, k, 0.0, status, 0, 0)


def fused(wevents, obs, count=20, level=None, restock=()):
    lvl = level or (lambda t: count * 30.0)
    return FusedCounter("A", count, 5, CAL, CAT, P, cam(), FCFG).run(wevents, obs, [], lvl, [], restock)


def test_counting_code_never_imports_the_simulator():
    for f in ("camfusion.py", "slotcore.py", "calibrate.py", "setup_checks.py", "settings.py"):
        tree = ast.parse(open(os.path.join(ROOT, "core", f)).read())
        mods = [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        mods += [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        assert not any(m.split(".")[0] in ("sim", "experiments") for m in mods), f


def test_perfect_camera_reports_exactly_what_moved():
    from sim.shelf import SlotSim
    p = load_params()
    c = camera_params(p, {"p_event": 1, "p_dropout": 0, "p_item_seen": 1, "multi_factor": 1, "p_id": 1, "p_dir": 1,
                          "p_phantom": 0, "p_date_read": 1})
    rng = np.random.default_rng(1)
    s = SlotSim(1, {"id": "A", "name": "A", "mu_g": 30, "sigma_g": 0.6}, p, rng, 300)
    s.load_initial_stock(10)
    s.interaction(50, "multi", remove_own=3)
    obs, snaps = observe(s, ["A", "B"], c, rng)
    assert [(p_, d) for p_, d, _ in obs[0].items] == [("A", -1)] * 3
    assert obs[0].t_report > obs[0].t1


def test_vision_counter_counts_and_resyncs_when_all_boxes_visible():
    c = cam()
    obs = [CamObs(10, 12, 13, [("A", -1, None)]), CamObs(30, 32, 33, [("A", -1, None)])]   # 3 taken, 1 hidden
    snaps = [Snapshot(100 + 60 * i, 5) for i in range(6)]
    v = VisionCounter("A", 8, 2).run(obs, snaps, c)
    assert v.count == 5                     # 8 - 2 seen, then re-synced to the 5 it can see


def test_fusion_resting_hand_becomes_one_box():
    # the core saw +146 g (hand resting) then -178 g (hand leaves with one box); camera saw 1 box out
    ws = [wev(100, 146.0), wev(104, -178.0)]
    o = CamObs(99, 106, 107, [("A", -1, None)], t_seen=107)
    f = fused(ws, [o])
    assert f.count == 19 and not f.alerts


def test_fusion_catches_a_whole_multiple_weight_cannot_see():
    ws = [wev(100, 180.2, k=6)]             # weight alone: +6 boxes of 30 g
    o = CamObs(99, 103, 104, [("D", 1, None)], t_seen=104)
    f = fused(ws, [o])
    assert f.count == 20 and f.foreign == ["D"] and any(a[1] == 3 for a in f.alerts)


def test_fusion_falls_back_to_weight_when_camera_missed():
    f = fused([wev(100, -60.4, k=-2)], [])
    assert f.count == 18


def test_fusion_unexplained_weight_is_unknown():
    f = fused([wev(100, 17.0)], [CamObs(99, 103, 104, [], t_seen=104)])
    assert f.count == 20 and f.events[-1][6] == UNKNOWN


def test_date_ledger_rules():
    L = DateLedger([100, 100, 200])
    L.remove(1)                             # oldest first
    assert L.d[100] == 1
    L.add(1)                                # a return: the box last taken
    assert L.d[100] == 2
    L.add(2, restock_date=300)              # a restock with the date keyed in
    assert L.d[300] == 2
    L.add(1, restock_date=None)             # a restock nobody dated
    acc, early, early_known = L.score([100, 100, 200, 300, 300, 400])
    assert abs(acc - 5 / 6) < 1e-9 and not early and early_known


def test_date_ledger_unknown_dates_leave_first_in_first_out():
    # two undated boxes on the shelf at install, then a dated restock; three sales later
    # the undated boxes (older) are gone and the ledger is right again
    L = DateLedger([None, None])
    L.add(2, restock_date=300)
    L.remove(3)
    acc, early, _ = L.score([300])
    assert acc == 1.0 and early


def test_date_ledger_uses_camera_read_at_an_undated_restock():
    L = DateLedger([100])
    L.add(2, restock_date=None, read=[250])
    assert L.d[250] == 1 and L.d[None] == 1


def test_replay_dates_uses_staff_inputs():
    changes = [(100, 95, 2, [], [])]
    ui = [(95, "restock", 2), (95, "restock_date", 365)]
    out = replay_dates(changes, ui, [100], check_times=[200], truth_at=lambda t: [100, 365, 365])
    assert out[0][0] == 1.0
    out2 = replay_dates(changes, ui, [100], use_entry=False, check_times=[200], truth_at=lambda t: [100, 365, 365])
    assert out2[0][0] < 0.5


def test_fusion_restock_with_a_misnamed_box_keeps_the_count():
    # spec v3 scenario 22: staff restock 3 boxes; the camera names one of them as product D
    ws = [wev(100, 90.6, k=3)]
    o = CamObs(99, 104, 105, [("A", 1, None), ("D", 1, None), ("A", 1, None)], t_seen=105)
    f = fused(ws, [o], restock=[99.0])
    assert f.count == 23 and not f.foreign and not any(a[1] == 3 for a in f.alerts)


def test_fusion_camera_dropout_falls_back_to_weight():
    # spec v3 scenario 21: the camera lost the visit entirely
    f = fused([wev(100, -30.2, k=-1)], [])
    assert f.count == 19 and not f.alerts

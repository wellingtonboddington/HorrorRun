"""Golden-trace parity: the Python reference core and the C++ core (the one the
firmware runs) must produce IDENTICAL events and alerts on the same raw traces."""
import os
import shutil

import numpy as np
import pytest

pytestmark = pytest.mark.skipif(not (shutil.which("g++") or shutil.which("clang++")), reason="no C++ compiler")

GOLDEN = os.path.join(os.path.dirname(__file__), "golden", "day_seed5_2h.npz")


def _both(P, cal, others, count, t, raw, valid, restore=None):
    from core.cbinding import CCore
    from core.slotcore import SlotCore
    a = SlotCore(P, cal, others, count, restore=restore).run(t, raw, valid)
    b = CCore(P, cal, others, count, restore=restore).run(t, raw, valid)
    return a, b


@pytest.mark.parametrize("seed", [5, 11, 74, 1234])
def test_full_day_parity(seed):
    from experiments.pipeline import run_day
    a = run_day(seed, engine="py")["slots"][0]["res"]
    b = run_day(seed, engine="c")["slots"][0]["res"]
    assert len(a["events"]) > 5
    assert a["events"] == b["events"]
    assert a["alerts"] == b["alerts"]


def test_four_slot_parity_with_misplacements():
    from experiments.pipeline import run_day
    a = run_day(77, n_slots=4, misplace=True, engine="py", overrides={"environment.day_length_h": 4})
    b = run_day(77, n_slots=4, misplace=True, engine="c", overrides={"environment.day_length_h": 4})
    for x, y in zip(a["slots"], b["slots"]):
        assert x["res"]["events"] == y["res"]["events"]
        assert x["res"]["alerts"] == y["res"]["alerts"]


@pytest.mark.parametrize("num", [5, 7, 10, 11, 12])
def test_scenario_parity(num):
    from experiments.run_scenarios import run_scenario
    from sim import scenarios as S
    b = [x for x in S.ALL if x.__name__ == f"s{num:02d}"][0]
    _, o1, _, _ = run_scenario(b, 0, 1, "py")
    _, o2, _, _ = run_scenario(b, 0, 1, "c")
    assert o1[0]["events"] == o2[0]["events"]
    assert o1[0]["alerts"] == o2[0]["alerts"]


def test_stored_golden_trace():
    """A stored raw trace with its expected events: guards the C++ core without the simulator."""
    if not os.path.exists(GOLDEN):
        pytest.skip("golden trace not generated (python -m tests.make_golden)")
    z = np.load(GOLDEN, allow_pickle=True)
    P, cal, others = z["P"].item(), z["cal"].item(), [tuple(o) for o in z["others"]]
    # settings added after the trace was stored (code review 2026-12-18) take their config values;
    # the stored events must still match, i.e. the fixes did not change this day
    from core import settings
    c = settings.core_section()
    P.setdefault("fault_confirm_n", int(c["fault_confirm_n"]))
    P.setdefault("busy_alert_s", float(c["busy_alert_s"]))
    a, b = _both(P, cal, others, int(z["count"]), z["t"], z["raw"], z["valid"])
    exp = [tuple(e) for e in z["events"].tolist()]
    assert [tuple(e) for e in b.events] == exp
    assert a.events == b.events

"""Spec section 8 scenarios, 1 slot and 4 slots, on tuning seed 0.
(The full 10-seed table is produced by `python -m experiments.run_scenarios`.)"""
import shutil

import pytest

from experiments.run_scenarios import check, run_scenario
from sim import scenarios as S

ENGINE = "c" if (shutil.which("g++") or shutil.which("clang++")) else "py"


@pytest.mark.parametrize("builder", S.ALL, ids=[b.__name__ for b in S.ALL])
@pytest.mark.parametrize("n_slots", [1, 4])
def test_scenario(builder, n_slots):
    spec, out, warnings, _ = run_scenario(builder, 0, n_slots, ENGINE)
    ok, detail = check(spec, out, warnings)
    assert ok, f"scenario {spec.num}: {detail}"

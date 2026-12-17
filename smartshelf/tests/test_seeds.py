import json
import os

from experiments.mc import TEST_SEED0, TUNING_SEED_MAX
from experiments.mc import test_seeds as make_test_seeds
from experiments.mc import tuning_seeds

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_seed_ranges_disjoint():
    assert max(tuning_seeds(100_000)) == TUNING_SEED_MAX < TEST_SEED0 == min(make_test_seeds(10))


def test_tuning_used_tuning_seeds_only():
    t = json.load(open(os.path.join(ROOT, "results", "tuning.json")))
    lo, hi = [int(x) for x in t["seeds"].split()[-1].split("..")]
    assert 0 <= lo <= hi <= TUNING_SEED_MAX

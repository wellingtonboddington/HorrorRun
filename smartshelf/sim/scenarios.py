"""Scripted test scenarios (spec section 8).  Ground truth only: these build timelines.

Each builder takes (p, rng, n_slots) and returns a ScenarioSpec.  Slot 1 carries the
scenario; in 4-slot runs the other slots hold stock and stay idle unless the
scenario moves items between slots.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .config import load_params, load_products
from .shelf import Item, SlotSim

CATALOG_IDS = ["A", "B", "C", "D"]


@dataclass
class ScenarioSpec:
    num: int
    title: str
    expected: str
    p: dict
    slots: list
    stock: list
    catalog: list                       # products registered in the system (for misplacement matching)
    restart: tuple | None = None        # (t_off, t_on) power cut on slot 1
    temperature: bool = True
    info: dict = field(default_factory=dict)


def _make(p, rng, n_slots, duration, stock=20, slot1_product="A", extra_catalog=(), stocks=None):
    cat = load_products()
    ids = [slot1_product] + [x for x in CATALOG_IDS if x != slot1_product][: n_slots - 1]
    slots, st = [], []
    for i, pid in enumerate(ids[:n_slots]):
        s = SlotSim(i + 1, cat[pid], p, rng, duration)
        n = stock if i == 0 else 20
        if stocks is not None:
            n = stocks[i]
        s.load_initial_stock(n)
        slots.append(s)
        st.append(n)
    catalog = list(dict.fromkeys(ids[:n_slots] + [x for x in CATALOG_IDS] + list(extra_catalog)))
    return slots, st, catalog, cat


def s01(rng, n_slots):
    p = load_params({"environment.temp_profile": "cycle"})
    slots, st, catalog, _ = _make(p, rng, n_slots, 8 * 3600, stock=0, stocks=[0] * n_slots)
    return ScenarioSpec(1, "Empty slot idle 8 h, temperature cycle", "No events, no alerts", p, slots, st, catalog)


def s02(rng, n_slots):
    p = load_params()
    slots, st, catalog, _ = _make(p, rng, n_slots, 300)
    s = slots[0]
    s.interaction(60, "single", remove_own=1)
    it = s.last_removed[0]
    s.interaction(150, "return", add_items=[it])
    return ScenarioSpec(2, "Remove one item; return one item", "k = -1, then +1", p, slots, st, catalog)


def s03(rng, n_slots):
    p = load_params()
    slots, st, catalog, _ = _make(p, rng, n_slots, 360)
    for i, k in enumerate([2, 3, 4, 5]):
        slots[0].interaction(60 + 70 * i, "multi", remove_own=k, simultaneous=True)
    return ScenarioSpec(3, "Remove 2 to 5 items together", "k = -2, -3, -4, -5", p, slots, st, catalog)


def s04(rng, n_slots):
    p = load_params()
    slots, st, catalog, _ = _make(p, rng, n_slots, 200)
    s = slots[0]
    s.interaction(60.0, "single", remove_own=1, dwell=1.0, contact=False)
    s.busy_until = 0
    s.interaction(60.6, "single", remove_own=1, dwell=1.0, contact=False)
    return ScenarioSpec(4, "Rapid consecutive removals (0.6 s apart, closer than the window)",
                        "Merged into one event with total k = -2", p, slots, st, catalog)


def s05(rng, n_slots):
    p = load_params()
    slots, st, catalog, _ = _make(p, rng, n_slots, 400)
    for i, (A, dur) in enumerate([(50, 1.0), (150, 3.0), (400, 5.0), (800, 2.0), (1500, 4.0)]):
        slots[0].press(40 + 70 * i, A=A, dur=dur)
    return ScenarioSpec(5, "Hand presses/rests on the plate (50-1500 g, 1-5 s), nothing taken",
                        "No count change", p, slots, st, catalog)


def s06(rng, n_slots):
    p = load_params()
    slots, st, catalog, cat = _make(p, rng, n_slots, 300)
    s = slots[0]
    s.bump(40, A=300, tau=1.0, f=5)
    s.bump(100, A=150, tau=0.5, f=12)
    it = s.draw_item(cat["A"])
    s.interaction(180, "return", add_items=[it], contact=False)
    return ScenarioSpec(6, "Shelf bumps; placement with impact", "No false event; placement counted (+1) after settling",
                        p, slots, st, catalog)


def s07(rng, n_slots):
    p = load_params()
    slots, st, catalog, cat = _make(p, rng, n_slots, 400, extra_catalog=["A2"])
    s = slots[0]
    if n_slots > 1:
        src = slots[1]                                   # product B lives in slot 2
        it = src.items[0]
        src.interaction(50, "misplace_out", remove_items=[it])
    else:
        it = s.draw_item(cat["B"])
    s.interaction(80, "misplace_in", add_items=[it])
    look = s.draw_item(cat["A2"])
    s.interaction(200, "misplace_in", add_items=[look])
    return ScenarioSpec(7, "Wrong product placed: B (52 g), then near-identical A2 (30.3 g)",
                        "B: POSSIBLE_MISPLACE or UNKNOWN_CHANGE; A2: silent (+1) but flagged at setup",
                        p, slots, st, catalog, info={"lookalike": ("A", "A2")})


def s08(rng, n_slots):
    p = load_params()
    slots, st, catalog, cat = _make(p, rng, n_slots, 200)
    s = slots[0]
    old = s.items[0]
    new = Item("A", old.base_g)
    s.interaction(60, "swap", remove_items=[old], add_items=[new], simultaneous=True, contact=False)
    return ScenarioSpec(8, "Item removed and replaced by one of equal weight in one event",
                        "Expected failure: no event (documented)", p, slots, st, catalog)


def s09(rng, n_slots):
    p = load_params({"environment.temp_profile": "ramp"})
    slots, st, catalog, _ = _make(p, rng, n_slots, 4 * 3600)
    return ScenarioSpec(9, "Temperature ramp 24->34 C, 4 h static load of 20 items (creep)",
                        "No false events; absolute check within bias or RECOUNT_NEEDED", p, slots, st, catalog)


def s10(rng, n_slots):
    p = load_params()
    slots, st, catalog, _ = _make(p, rng, n_slots, 300)
    s = slots[0]
    s.interaction(60, "single", remove_own=1)
    it = s.last_removed[0]
    damaged = Item("A", it.base_g * 0.6)
    damaged.product = "damaged"
    s.interaction(150, "damaged", add_items=[damaged])
    return ScenarioSpec(10, "Partly used pack (60% weight) returned", "UNKNOWN_CHANGE", p, slots, st, catalog)


def s11(rng, n_slots):
    p = load_params()
    slots, st, catalog, _ = _make(p, rng, n_slots, 300)
    s = slots[0]
    s.interaction(60, "single", remove_own=1)
    s.interaction(130, "multi", remove_own=2, simultaneous=True)     # happens while powered off
    return ScenarioSpec(11, "Power cut 110-170 s; 2 items removed while off",
                        "Count restored from NVS; absolute check reconciles or RECOUNT_NEEDED",
                        p, slots, st, catalog, restart=(110.0, 170.0))


def s12(rng, n_slots):
    p = load_params()
    slots, st, catalog, cat = _make(p, rng, n_slots, 400)
    s = slots[0]
    s.tl.disconnect(60, 90)
    s.tl.broken_wire(150, 170)
    heavy = Item("weight", 5000.0)
    s.interaction(250, "overload", add_items=[heavy], contact=False)
    s.interaction(320, "overload_off", remove_items=[heavy], contact=False)
    return ScenarioSpec(12, "Sensor disconnected (60-90 s), broken wire (150-170 s), 5 kg overload",
                        "SENSOR_FAULT; OVERLOAD", p, slots, st, catalog)


def s13(rng, n_slots, product="S15"):
    p = load_params()
    cat = load_products()
    slots, st, catalog, _ = _make(p, rng, n_slots, 300, slot1_product=product)
    s = slots[0]
    # a box slid onto the plate over 5 s: the hand never presses, no impact.  With a 15 g box
    # the ramp keeps the moving variance below var_thr, as the scenario requires (spec 8 #13).
    it = s.draw_item(cat[product])
    w = s._place(it)
    s.tl.add_step(100, 5.0, w)
    s.items.append(it)
    s.count_steps.append((102.5, s.count))
    from .shelf import TruthEvent
    s.truth.append(TruthEvent("slow_place", 100, 105, 102.5, 1, w, s.count, None, 1))
    return ScenarioSpec(13, f"Item slid on slowly over 5 s, no impact ({cat[product]['mu_g']:.0f} g box)",
                        "Detected by the mean-shift trigger", p, slots, st, catalog, info={"product": product})


def s13b(rng, n_slots):
    spec = s13(rng, n_slots, product="A")
    spec.num = 13
    spec.expected = "Detected (note: a 30 g box over 5 s already exceeds var_thr)"
    spec.info["variant"] = "30g"
    return spec


def s14(rng, n_slots):
    p = load_params()
    slots, st, catalog, cat = _make(p, rng, n_slots, 300, extra_catalog=["M60"])
    s = slots[0]
    it = s.draw_item(cat["M60"])
    s.interaction(100, "misplace_in", add_items=[it])
    return ScenarioSpec(14, "Multiples: 60 g product added to the 30 g slot",
                        "Look-alike warning at setup; silent miscount (+2) documented",
                        p, slots, st, catalog, info={"lookalike": ("A", "M60")})


ALL = [s01, s02, s03, s04, s05, s06, s07, s08, s09, s10, s11, s12, s13, s13b, s14]

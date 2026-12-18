"""Items, customer interactions, traffic and the simulated setup procedure.

Everything here is GROUND TRUTH.  core/ never imports this module.
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field

import numpy as np

from .config import derive
from .model import Timeline, damped_sine, hand_force, make_unit, render, dT_for


@dataclass
class Item:
    product: str
    base_g: float          # intrinsic weight, drawn once, kept for life
    placed_g: float = 0.0  # weight as loaded on the plate this time (off-centre factor applied)
    expiry: int | None = None   # expiry date, days from today (dates study only)
    lot: int | None = None


@dataclass
class TruthEvent:
    kind: str
    t0: float
    t_settle: float
    t_change: float
    k: int                 # change in the slot's own-product count
    mass: float            # net true load change (g)
    count_after: int
    foreign_product: str | None = None
    n_items: int = 0
    moved: list = field(default_factory=list)   # [(product, +1 in / -1 out, expiry, lot)] in time order
    t_hand_end: float = 0.0                      # when the hand left the slot (camera timing)
    t_items_end: float = 0.0                     # when the last box finished moving
    hand: bool = True                            # a hand was at the slot (False for a shelf bump)


class DateModel:
    """Expiry dates and lots (dates study).  Own random stream, so it never shifts the weight sim."""

    def __init__(self, p: dict, rng):
        self.p, self.rng = p, rng
        self.next_lot = 1

    def _lot(self):
        self.next_lot += 1
        return self.next_lot - 1

    def initial(self, items):
        P, rng = self.p, self.rng
        e1 = int(rng.uniform(P["dates.first_expiry_min_d"], P["dates.first_expiry_max_d"]))
        e2 = e1 + int(rng.uniform(P["dates.lot_gap_min_d"], P["dates.lot_gap_max_d"]))
        l1, l2 = self._lot(), self._lot()
        share = rng.uniform(0.3, 0.7)
        for i, it in enumerate(items):
            it.expiry, it.lot = (e1, l1) if i < share * len(items) else (e2, l2)

    def new_lot(self, items):
        P, rng = self.p, self.rng
        latest = max((it.expiry for it in items), default=int(P["dates.first_expiry_max_d"]))
        if rng.random() < P["dates.p_older_delivery"]:
            e = max(7, latest - int(rng.uniform(1, P["dates.lot_gap_max_d"])))
        else:
            e = latest + int(rng.uniform(0, P["dates.lot_gap_max_d"]))
        return e, self._lot()

    def pick(self, items, idx_random):
        if self.rng.random() < self.p["dates.p_fefo"]:
            return min(range(len(items)), key=lambda i: items[i].expiry)
        return idx_random

    def chance(self, key):
        return self.rng.random() < self.p[key]


class SlotSim:
    """One slot on the shelf: plate contents, timeline and truth log."""

    def __init__(self, slot_id, product: dict, p: dict, rng, duration_s, unit=None):
        self.id = slot_id
        self.product = product
        self.p = p
        self.rng = rng
        d = derive(p)
        self.fs = d.fs
        self.unit = unit or make_unit(p, rng)
        self.tl = Timeline(d.fs, duration_s)
        self.items: list[Item] = []
        self.foreign: list[Item] = []
        self.held: list[Item] = []
        self.truth: list[TruthEvent] = []
        self.count_steps: list[tuple[float, int]] = []    # (time, count after)
        self.busy_until = -1.0
        self.dates = None                                 # DateModel when the dates study is on
        self.ui_inputs: list[tuple] = []                  # (t, kind, value): what staff type in
        self.date_steps: list[tuple] = []                 # (t, sorted expiries of own items on the plate)

    # ------------------------------------------------------------ items
    @property
    def count(self):
        return len(self.items)

    def draw_item(self, product: dict, scale: float = 1.0) -> Item:
        return Item(product["id"], float(self.rng.normal(product["mu_g"] * scale, product["sigma_g"])))

    def _place(self, it: Item) -> float:
        it.placed_g = it.base_g * (1 + self.rng.normal(0, self.unit.offcentre_sd))
        return it.placed_g

    def load_initial_stock(self, n: int):
        for _ in range(n):
            it = self.draw_item(self.product)
            self.tl.set_initial_load(self._place(it))
            self.items.append(it)
        self.count_steps.append((0.0, self.count))
        if self.dates is not None:
            self.dates.initial(self.items)
            self._log_dates(0.0)

    def _log_dates(self, t):
        self.date_steps.append((t, tuple(sorted(it.expiry for it in self.items))))

    # ------------------------------------------------------------ interactions
    def interaction(self, t0, kind, remove_own=0, remove_items=(), add_items=(), dwell=None,
                    contact=None, simultaneous=False):
        """A hand comes to the plate at t0, removes/adds items, leaves.  Returns TruthEvent."""
        P, rng, tl = self.p, self.rng, self.tl
        D = dwell if dwell is not None else rng.uniform(P["traffic.dwell_min_s"], P["traffic.dwell_max_s"])
        if contact is None:
            contact = rng.random() < P["traffic.hand_contact_prob"]
        if contact:
            F = rng.uniform(P["traffic.hand_contact_min_g"], P["traffic.hand_contact_max_g"])
            cv = rng.uniform(P["traffic.hand_cv_min"], P["traffic.hand_cv_max"])
            tl.add_wave(t0, D, hand_force(rng, F, cv, D, edge=P["traffic.hand_edge_s"], floor_sd=P["traffic.hand_floor_sd_g"],
                                          nf=int(P["traffic.tremor_n"]), fmin=P["traffic.tremor_fmin_hz"],
                                          fmax=P["traffic.tremor_fmax_hz"]))
        t_settle = t0 + D if contact else t0     # item settling = last physical change on the plate
        changes = []
        removed = []
        moved = []
        for _ in range(remove_own):
            idx = int(rng.integers(len(self.items)))
            if self.dates is not None:            # customers usually take the oldest box (FEFO)
                idx = self.dates.pick(self.items, idx)
            removed.append(self.items.pop(idx))
        removed += list(remove_items)
        for it in remove_items:
            if it in self.foreign:
                self.foreign.remove(it)
            elif it in self.items:
                self.items.remove(it)
        frac = rng.uniform(0.1, 0.9)
        for it in removed:
            tc = t0 + (frac if simultaneous else rng.uniform(0.1, 0.9)) * D
            r = rng.uniform(P["traffic.lift_ramp_min_s"], P["traffic.lift_ramp_max_s"])
            tl.add_step(tc, r, -it.placed_g)
            changes.append((tc + r / 2, -1 if it.product == self.product["id"] else 0, -it.placed_g))
            moved.append((tc, it.product, -1, it.expiry, it.lot))
            t_settle = max(t_settle, tc + r)
        for it in add_items:
            tc = t0 + (frac if simultaneous else rng.uniform(0.1, 0.9)) * D
            r = rng.uniform(P["traffic.place_ramp_min_s"], P["traffic.place_ramp_max_s"])
            w = self._place(it)
            tl.add_step(tc, r, w)
            A = rng.uniform(P["traffic.impact_min_frac"], P["traffic.impact_max_frac"]) * w
            tau = rng.uniform(P["traffic.impact_decay_min_s"], P["traffic.impact_decay_max_s"])
            f = rng.uniform(P["traffic.impact_freq_min_hz"], P["traffic.impact_freq_max_hz"])
            tl.add_wave(tc + r, 6 * tau, damped_sine(A, tau, f))
            t_settle = max(t_settle, tc + r + 3 * tau)
            own = it.product == self.product["id"]
            (self.items if own else self.foreign).append(it)
            changes.append((tc + r / 2, 1 if own else 0, w))
            moved.append((tc, it.product, 1, it.expiry, it.lot))
        changes.sort()
        moved.sort(key=lambda m: m[0])
        cnt = self.count - sum(c[1] for c in changes)
        for tch, dk, _ in changes:
            if dk:
                cnt += dk
                self.count_steps.append((tch, cnt))
        k = sum(c[1] for c in changes)
        mass = sum(c[2] for c in changes)
        fp = None
        for it in list(add_items) + list(remove_items):
            if it.product != self.product["id"]:
                fp = it.product
        ev = TruthEvent(kind, t0, t_settle, changes[0][0] if changes else t0, k, mass, self.count, fp,
                        len(changes), moved=[m[1:] for m in moved], t_hand_end=max(t0 + D, t_settle),
                        t_items_end=max([m[0] for m in moved] + [t0]))
        self.last_removed = removed
        if self.dates is not None:
            self._log_dates(max(t0 + D, t_settle))
        self.truth.append(ev)
        self.busy_until = max(self.busy_until, t_settle)
        return ev

    def press(self, t0, A=None, dur=None, cv=None):
        P, rng = self.p, self.rng
        A = A if A is not None else rng.uniform(P["disturbances.press_min_g"], P["disturbances.press_max_g"])
        dur = dur if dur is not None else rng.uniform(P["disturbances.press_min_s"], P["disturbances.press_max_s"])
        cv = cv if cv is not None else rng.uniform(P["traffic.hand_cv_min"], P["traffic.hand_cv_max"])
        self.tl.add_wave(t0, dur, hand_force(rng, A, cv, dur,
                                             edge=rng.uniform(P["disturbances.press_edge_min_s"], P["disturbances.press_edge_max_s"]),
                                             floor_sd=P["traffic.hand_floor_sd_g"], nf=int(P["traffic.tremor_n"]),
                                             fmin=P["traffic.tremor_fmin_hz"], fmax=P["traffic.tremor_fmax_hz"]))
        ev = TruthEvent("press", t0, t0 + dur, t0, 0, 0.0, self.count, t_hand_end=t0 + dur)
        self.truth.append(ev)
        self.busy_until = max(self.busy_until, t0 + dur)
        return ev

    def bump(self, t0, A=None, tau=None, f=None):
        P, rng = self.p, self.rng
        A = A if A is not None else rng.uniform(P["disturbances.bump_min_g"], P["disturbances.bump_max_g"])
        tau = tau if tau is not None else rng.uniform(P["disturbances.bump_decay_min_s"], P["disturbances.bump_decay_max_s"])
        f = f if f is not None else rng.uniform(P["disturbances.bump_freq_min_hz"], P["disturbances.bump_freq_max_hz"])
        self.tl.add_wave(t0, 6 * tau, damped_sine(A, tau, f))
        ev = TruthEvent("bump", t0, t0 + 3 * tau, t0, 0, 0.0, self.count, t_hand_end=t0, hand=False)
        self.truth.append(ev)
        return ev

    # ------------------------------------------------------------ output
    def render(self, temperature=True, drift=True, return_internals=False):
        dT = dT_for(self.p, self.tl.n, self.fs)[0] if temperature else None
        return render(self.tl, self.unit, self.rng, dT=dT, drift=drift, return_internals=return_internals)

    def true_count_at(self, times):
        ts = np.array([c[0] for c in self.count_steps])
        cs = np.array([c[1] for c in self.count_steps])
        idx = np.searchsorted(ts, times, side="right") - 1
        return cs[np.clip(idx, 0, None)]


# ====================================================================== traffic

class TrafficEngine:
    """Customer/staff traffic for a shelf, processed in time order.

    advance_until(t) applies every scheduled interaction up to t, so the dashboard can
    run a day live and inject actions; simulate_day() runs a whole day at once.
    """

    def __init__(self, p: dict, products: list[dict], rng, stock: int, misplace: bool = False,
                 duration_s: float | None = None, auto: bool = True, date_seed: int | None = None):
        self.p, self.rng = p, rng
        self.day = float(duration_s if duration_s is not None else float(p["environment.day_length_h"]) * 3600)
        self.slots = [SlotSim(i + 1, prod, p, rng, self.day) for i, prod in enumerate(products)]
        reorder = int(math.floor(stock * float(p["items.reorder_frac"])))
        for s in self.slots:
            if date_seed is not None:
                s.dates = DateModel(p, np.random.default_rng([date_seed, s.id]))
            s.lot_open = None
            s.lot_scale = None
            s.load_initial_stock(stock)
            s.reorder = reorder
            s.target = stock
            s.restock_pending = False
        self.heap, self.seq = [], 0
        self.end_margin = 20.0
        if auto:
            self._schedule(misplace)

    def push(self, t, si, kind, payload=None):
        self.seq += 1
        heapq.heappush(self.heap, (t, self.seq, si, kind, payload))

    def _poisson_times(self, rate_per_day):
        n = self.rng.poisson(rate_per_day)
        return np.sort(self.rng.uniform(0, self.day, n))

    def _schedule(self, misplace):
        p, rng = self.p, self.rng
        for si in range(len(self.slots)):
            for t in self._poisson_times(p["traffic.events_per_day"]):
                u = rng.random()
                kind = "single" if u < p["traffic.p_single"] else (
                    "multi" if u < p["traffic.p_single"] + p["traffic.p_multi"] else "return")
                self.push(t, si, kind)
            for t in self._poisson_times(p["disturbances.bumps_per_day"]):
                self.push(t, si, "bump")
            for t in self._poisson_times(p["disturbances.presses_per_day"]):
                self.push(t, si, "press")
        if misplace and len(self.slots) > 1:
            for t in self._poisson_times(p["traffic.misplace_per_day"]):
                b, s = rng.choice(len(self.slots), 2, replace=False)
                self.push(t, int(b), "misplace_out", int(s))

    def advance_until(self, t_end):
        """Apply all interactions starting before t_end.  Returns the slot indices touched."""
        p, rng = self.p, self.rng
        touched = set()
        while self.heap and self.heap[0][0] < t_end:
            t, _, si, kind, payload = heapq.heappop(self.heap)
            if t > self.day - self.end_margin:
                continue
            s = self.slots[si]
            if kind == "bump":
                s.bump(t)
                touched.add(si)
                continue
            if t < s.busy_until:
                self.push(s.busy_until + rng.uniform(0.5, 2.0), si, kind, payload)
                continue
            touched.add(si)
            if kind == "single":
                if s.count == 0:
                    continue
                s.interaction(t, "single", remove_own=1)
                s.held.extend(s.last_removed)
            elif kind == "multi":
                if s.count == 0:
                    continue
                k = min(int(payload or rng.integers(2, 6)), s.count)
                s.interaction(t, "multi" if k > 1 else "single", remove_own=k)
                s.held.extend(s.last_removed)
            elif kind == "return":
                if not s.held:
                    continue
                it = s.held.pop(int(rng.integers(len(s.held))))
                s.interaction(t, "return", add_items=[it])
                if s.dates is not None and s.dates.chance("dates.p_verify_return"):
                    s.ui_inputs.append((t, "return_date", it.expiry))
            elif kind == "press":
                s.press(t)
            elif kind == "restock":
                b = min(int(rng.integers(1, int(p["traffic.restock_batch_max"]) + 1)), s.target - s.count)
                if b > 0:
                    if s.lot_scale is None:      # a new delivery lot: its mean box weight may differ
                        lsd = float(p["items.lot_sd_pct"]) / 100
                        s.lot_scale = 1.0 + float(rng.normal(0, lsd)) if lsd > 0 else 1.0
                    items = [s.draw_item(s.product, s.lot_scale) for _ in range(b)]
                    if s.dates is not None:
                        if s.lot_open is None:
                            s.lot_open = s.dates.new_lot(s.items)
                        for it in items:
                            it.expiry, it.lot = s.lot_open
                        if s.dates.chance("dates.p_restock_press"):     # staff press "Restock" first (usually)
                            s.ui_inputs.append((t, "restock", b))
                        if s.dates.chance("dates.p_entry_restock"):
                            s.ui_inputs.append((t, "restock_date", s.lot_open[0]))
                    ev = s.interaction(t, "restock", add_items=items)
                    if s.count < s.target:
                        self.push(ev.t_settle + rng.uniform(p["traffic.restock_gap_min_s"],
                                                            p["traffic.restock_gap_max_s"]), si, "restock")
                        continue
                s.restock_pending = False
                s.lot_open = None
                s.lot_scale = None
                continue
            elif kind == "misplace_out":
                if s.count == 0:
                    continue
                idx = int(rng.integers(len(s.items)))
                it = s.items[idx]
                s.interaction(t, "misplace_out", remove_items=[it])
                self.push(t + rng.uniform(p["traffic.misplace_delay_min_s"], p["traffic.misplace_delay_max_s"]),
                          payload, "misplace_in", it)
            elif kind == "misplace_in":
                ev = s.interaction(t, "misplace_in", add_items=[payload])
                touched.add(si)
                if rng.random() < p["traffic.misplace_fix_prob"]:
                    self.push(ev.t_settle + rng.uniform(p["traffic.fix_delay_min_s"], p["traffic.fix_delay_max_s"]),
                              si, "fix", payload)
                continue
            elif kind == "fix":
                if payload in s.foreign:
                    s.interaction(t, "fix", remove_items=[payload])
                continue
            elif kind == "disconnect":
                s.tl.disconnect(t, t + float(payload or 10.0))
                continue
            if s.count <= s.reorder and not s.restock_pending:
                s.restock_pending = True
                self.push(t + p["traffic.restock_delay_min"] * 60 * rng.uniform(0.5, 1.5), si, "restock")
        return touched


def simulate_day(p: dict, products: list[dict], rng, stock: int, misplace: bool = False,
                 date_seed: int | None = None):
    """One 12 h operating day for len(products) slots.  Returns list[SlotSim]."""
    eng = TrafficEngine(p, products, rng, stock, misplace, date_seed=date_seed)
    eng.advance_until(float("inf"))
    return eng.slots


# ====================================================================== setup procedure

def simulate_setup(p: dict, unit, product: dict, rng, n_items: int | None = None):
    """Simulated installation: idle empty slot, reference mass, then p items weighed one at a time.

    Returns raw, valid and the sample windows the user confirms in the setup UI.  The
    core's calibration sees only these raw readings plus the NOMINAL reference mass.
    """
    d = derive(p)
    fs = d.fs
    warm = float(p["core.warmup_s"])
    n_items = int(n_items if n_items is not None else p["items.calib_p"])
    ref_nom = float(p["items.ref_mass_5kg_g"] if d.capacity_g > 1500 else p["items.ref_mass_1kg_g"])
    tol = float(p["items.ref_mass_tol_pct"]) / 100
    ref_true = ref_nom * (1 + rng.uniform(-tol, tol))
    dur = warm + 25 + n_items * 9 + 5
    tl = Timeline(fs, dur)
    win = {"idle": (0, int(warm * fs)), "items": []}
    t = warm + 1.0

    def place(t, w):
        r = rng.uniform(0.05, 0.2)
        tl.add_step(t, r, w)
        tau = rng.uniform(0.05, 0.3)
        tl.add_wave(t + r, 6 * tau, damped_sine(rng.uniform(0.2, 1.0) * w, tau,
                                                rng.uniform(p["traffic.impact_freq_min_hz"], p["traffic.impact_freq_max_hz"])))

    def lift(t, w):
        tl.add_step(t, rng.uniform(0.1, 0.4), -w)

    place(t, ref_true)
    win["ref"] = (int((t + 4) * fs), int((t + 14) * fs))
    lift(t + 16, ref_true)
    t += 21
    true_w = []
    for _ in range(n_items):
        w = rng.normal(product["mu_g"], product["sigma_g"])
        w *= 1 + rng.normal(0, unit.offcentre_sd)
        true_w.append(w)
        place(t, w)
        win["items"].append((int((t + 3) * fs), int((t + 6) * fs)))
        lift(t + 6.5, w)
        t += 9
    raw, valid = render(tl, unit, rng, dT=None, drift=False)
    return {"raw": raw, "valid": valid, "windows": win, "ref_nominal_g": ref_nom,
            "_truth": {"ref_true_g": ref_true, "item_weights_g": true_w}}

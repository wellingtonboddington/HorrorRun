"""A live 4-slot shelf for the dashboard: the simulator produces raw HX711 counts in
(accelerated) real time, the core turns them into counts, events and alerts.

The core sees only raw counts and calibration, exactly as on the ESP32.  The
"truth" block is shown on the dashboard, clearly labelled, so you can see when the
kit is right and when it is wrong.
"""
from __future__ import annotations

import math
import threading
import traceback
import time
from collections import deque

import numpy as np

from core import calibrate as cal_mod
from core import settings
from core.slotcore import ALERT_NAMES, STATE_NAMES, STATUS_NAMES, SlotCore
from sim.config import derive, load_params, load_products
from sim.model import FixedNoiseRenderer, dT_for
from sim.shelf import TrafficEngine, simulate_setup

PRODUCTS = ["A", "B", "C", "D"]
NAME_BYTES = 47   # the ESP32 stores 48 bytes per name, with the terminating 0


def clean_slot_name(text):
    """Same rules as firmware/src/slotname.h: no control characters, \" and \\ become ',
    trimmed, at most NAME_BYTES bytes of UTF-8 without splitting a character."""
    if not isinstance(text, str):
        return ""
    s = "".join(("'" if ch in "\"\\" else ch) for ch in text if ord(ch) >= 0x20 and ord(ch) != 0x7F)
    s = s.lstrip(" ")
    while len(s.encode("utf-8")) > NAME_BYTES:
        s = s[:-1]
    return s.rstrip(" ")
ACTIONS = {"take1": "single", "take3": "multi", "return1": "return", "press": "press", "bump": "bump",
           "misplace": "misplace_out", "restock": "restock", "disconnect": "disconnect"}


def clock(p, t):
    s = int(float(p["environment.day_start_h"]) * 3600 + t)
    return f"{s // 3600 % 24:02d}:{s // 60 % 60:02d}:{s % 60:02d}"


class LiveShelf:
    def __init__(self, seed: int = 2026, speed: float = 10.0):
        self.lock = threading.RLock()
        self.speed = speed
        self.paused = False
        self.error = None
        self.seed = seed
        self._new_day(seed)

    # ------------------------------------------------------------------ setup
    def _new_day(self, seed):
        p = load_params()
        self.p = p
        d = derive(p)
        self.fs = d.fs
        rng = np.random.default_rng(seed)
        cat = load_products()
        prods = [cat[k] for k in PRODUCTS]
        self.eng = TrafficEngine(p, prods, rng, stock=int(p["items.stock"]), misplace=True)
        self.slots = self.eng.slots
        if not hasattr(self, "names"):              # names typed by staff survive into the next day
            self.names = [s.product["name"] for s in self.slots]
        cals = []
        for s in self.slots:
            su = simulate_setup(p, s.unit, s.product, rng)
            cals.append(cal_mod.calibrate(su["raw"], su["windows"], su["ref_nominal_g"], d.fs,
                                          p["core.window_s"], p["core.after_s"]))
        self.cals = cals
        mu_min = min(c["mu_hat"] for c in cals)
        self.cores, self.renderers, self.raw, self.valid = [], [], [], []
        dT = dT_for(p, self.slots[0].tl.n, d.fs)[0]
        for i, s in enumerate(self.slots):
            others = [(j, cals[j]["mu_hat"], cals[j]["sigma_hat"]) for j in range(4) if j != i]
            P = settings.make_params(d.fs, d.capacity_g, s.reorder, mu_min)
            self.cores.append(SlotCore(P, cals[i], others, s.count))
            self.renderers.append(FixedNoiseRenderer(s.tl, s.unit, seed * 10 + i, dT=dT))
            self.raw.append(None)
            self.valid.append(None)
        self.t = 0.0
        self.idx = 0
        self.ev_cursor = [0] * 4
        self.al_cursor = [0] * 4
        self.truth_cursor = [0] * 4
        self.events = deque(maxlen=200)
        self.alerts = deque(maxlen=200)
        self.truth_log = deque(maxlen=200)
        self.hist = [deque(maxlen=20000) for _ in range(4)]     # (t, weight_g, count) at 2 Hz
        self._acc = [[0.0, 0] for _ in range(4)]
        self.day_seed = seed
        self._advance_traffic(10.0, force=True)

    def _advance_traffic(self, t_end, force=False):
        touched = self.eng.advance_until(t_end)
        for i in (range(4) if force else touched):
            self.raw[i], self.valid[i] = self.renderers[i].render()
            self.slots[i].count_steps.sort()

    # ------------------------------------------------------------------ run
    def tick(self, dt_wall):
        with self.lock:
            if self.paused:
                return
            target = self.t + dt_wall * self.speed
            day = self.eng.day
            if target >= day - 30:
                self._new_day(self.day_seed + 1)
                return
            self._advance_traffic(target + 8.0)
            n1 = int(target * self.fs)
            dec = max(1, int(self.fs / 2))
            for i, c in enumerate(self.cores):
                raw, valid = self.raw[i], self.valid[i]
                K, tare = self.cals[i]["K_hat"], c.tare
                for j in range(self.idx, n1):
                    tj = j / self.fs
                    c.process(tj, int(raw[j]), bool(valid[j]))
                    if valid[j]:
                        a = self._acc[i]
                        a[0] += (int(raw[j]) - c.tare) / K
                        a[1] += 1
                    if j % dec == dec - 1:
                        a = self._acc[i]
                        # None (JSON null) when every sample of the half-second was missing: NaN is not JSON
                        w = round(a[0] / a[1], 2) if a[1] else None
                        self.hist[i].append((round(tj, 2), w, c.count))
                        self._acc[i] = [0.0, 0]
                for e in c.events[self.ev_cursor[i]:]:
                    self.events.append({"t": e[2], "clock": clock(self.p, e[2]), "slot": i + 1,
                                        "product": PRODUCTS[i], "delta_g": round(e[3], 1), "k": e[4],
                                        "status": STATUS_NAMES[e[6]], "count": e[7]})
                self.ev_cursor[i] = len(c.events)
                for a in c.alerts[self.al_cursor[i]:]:
                    self.alerts.append({"t": a[0], "clock": clock(self.p, a[0]), "slot": i + 1,
                                        "type": ALERT_NAMES[a[1]], "detail": self._detail(a)})
                self.al_cursor[i] = len(c.alerts)
                tr = self.slots[i].truth
                while self.truth_cursor[i] < len(tr) and tr[self.truth_cursor[i]].t0 <= target:
                    e = tr[self.truth_cursor[i]]
                    self.truth_log.append({"t": e.t0, "clock": clock(self.p, e.t0), "slot": i + 1,
                                           "kind": e.kind, "k": e.k, "mass_g": round(e.mass, 1)})
                    self.truth_cursor[i] += 1
            self.idx = n1
            self.t = target

    def _detail(self, a):
        name = ALERT_NAMES[a[1]]
        if name == "LOW_STOCK":
            return f"{int(a[2])} left (reorder level {int(a[3])})"
        if name == "UNKNOWN_CHANGE":
            return f"{a[2]:+.1f} g fits no whole number of items"
        if name == "POSSIBLE_MISPLACE":
            pid = int(a[2])
            return f"looks like {self.names[pid] if 0 <= pid < 4 else pid} ({a[3]:.0f} g)"
        if name == "RECOUNT_NEEDED":
            return {1: "ambiguous multi-item change", 2: f"absolute weight says {int(a[3])}",
                    3: "changed while offline"}.get(int(a[2]), "")
        if name == "SENSOR_FAULT":
            return {1: "no data from HX711", 2: "reading at rail (wire?)", 3: "stuck value",
                    4: "impossible negative load"}.get(int(a[2]), "")
        if name == "OVERLOAD":
            return f"{a[2]:.0f} g on the plate"
        return ""

    # ------------------------------------------------------------------ actions
    @staticmethod
    def _slot_index(slot):
        si = int(slot) - 1
        if not 0 <= si < 4:
            raise ValueError("slot must be 1-4")
        return si

    def action(self, slot, act):
        with self.lock:
            si = self._slot_index(slot)
            kind = ACTIONS[act]
            t = self.t + 0.5
            payload = None
            if kind == "multi":
                payload = 3
            elif kind == "misplace_out":
                payload = (si + 1) % 4          # the item lands in the next slot
            elif kind == "disconnect":
                payload = 10.0
            elif kind == "restock":
                self.slots[si].restock_pending = True
            self.eng.push(t, si, kind, payload)
            return {"ok": True, "at": clock(self.p, t)}

    def set_speed(self, x):
        with self.lock:
            self.speed = float(min(max(x, 0.1), 600))

    def recount(self, slot, n):
        if isinstance(n, bool) or not isinstance(n, int) or n < 0:
            raise ValueError("count must be a whole number, 0 or more")
        with self.lock:
            self.cores[self._slot_index(slot)].set_count(self.t, n)

    def set_name(self, slot, name):
        clean = clean_slot_name(name)
        if not clean:
            raise ValueError("name must be some text")
        with self.lock:
            self.names[self._slot_index(slot)] = clean
        return clean

    def confirm_empty(self, slot):
        with self.lock:
            self.cores[self._slot_index(slot)].confirm_empty(self.t)

    # ------------------------------------------------------------------ API
    def state(self):
        with self.lock:
            slots = []
            for i, c in enumerate(self.cores):
                s = self.slots[i]
                slots.append({
                    "id": i + 1, "product": PRODUCTS[i], "name": self.names[i], "count": c.count,
                    "uncertain": bool(c.uncertain), "state": STATE_NAMES[c.state], "fault": bool(c.fault),
                    "weight_g": round(c.mean, 1), "reorder": s.reorder, "low": c.count <= s.reorder,
                    "mu_hat_g": round(self.cals[i]["mu_hat"], 2), "capacity_g": c.capacity,
                })
            return {"device": "simulator", "error": self.error, "time_s": round(self.t, 1), "clock": clock(self.p, self.t),
                    "slots": slots, "events": list(self.events)[-40:][::-1], "alerts": list(self.alerts)[-40:][::-1]}

    def history(self, window_s=120.0, since=None, max_points=400):
        with self.lock:
            out = []
            for i in range(4):
                h = [x for x in self.hist[i] if x[0] >= self.t - window_s and (since is None or x[0] > since)]
                if since is None:
                    step = max(1, math.ceil(len(h) / max_points))
                    h = h[::step]
                out.append({"id": i + 1, "t": [x[0] for x in h], "w": [x[1] for x in h],
                            "count": [x[2] for x in h], "mu_hat_g": self.cals[i]["mu_hat"]})
            return {"time_s": self.t, "window_s": window_s, "slots": out}

    def sim(self):
        with self.lock:
            truth = []
            for i, s in enumerate(self.slots):
                truth.append({"id": i + 1, "true_count": int(s.true_count_at(np.array([self.t]))[0]),
                              "foreign_items": sum(1 for e in s.truth if e.t0 <= self.t and e.kind == "misplace_in")
                              - sum(1 for e in s.truth if e.t0 <= self.t and e.kind == "fix")})
            return {"speed": self.speed, "paused": self.paused, "truth": truth,
                    "truth_events": list(self.truth_log)[-30:][::-1], "day_seed": self.day_seed}


def run_loop(shelf: LiveShelf, stop: threading.Event, dt=0.1):
    last = time.time()
    while not stop.is_set():
        now = time.time()
        try:
            shelf.tick(now - last)
        except Exception as e:   # keep serving, and tell the page the simulation stopped
            if shelf.error is None:
                traceback.print_exc()
            shelf.error = f"simulation stopped: {e!r}"
        last = now
        time.sleep(max(0.0, dt - (time.time() - now)))

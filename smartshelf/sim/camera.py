"""Camera observation model (camera study).  GROUND TRUTH in, noisy camera reports out.

There is no pixel simulation: a camera's job here is summarised as per-visit outputs with
error rates (all ASSUMPTION in config/params.yaml, the key ones swept):

* a visit (a hand at the slot) is noticed with p_event, and lost entirely with p_dropout;
* each moved box is visible with p_item_seen * multi_factor**(position in the same grab);
* a visible box gets the right product with p_id (else another catalog product), the right
  direction with p_dir, and its printed expiry is read with p_date_read;
* a phantom box (moved in the camera's opinion only) appears with p_phantom per visit;
* the report is ready latency_s after the hand leaves;
* shelf snapshots every snapshot_s count the boxes the camera can see: at most
  visible_capacity, each detected with p_box.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class CamObs:
    t0: float
    t1: float
    t_report: float                             # hand gone + latency: the whole visit is known
    items: list = field(default_factory=list)   # [(product, +1/-1, expiry or None)]
    t_seen: float = 0.0                          # last box seen moving + latency


@dataclass
class Snapshot:
    t: float
    n_detected: int


def camera_params(p: dict, overrides: dict | None = None) -> dict:
    c = {k.split(".", 1)[1]: v for k, v in p.items() if k.startswith("camera.")}
    c.update(overrides or {})
    return c


def observe(slot, catalog_ids: list[str], c: dict, rng) -> tuple[list[CamObs], list[Snapshot]]:
    own = slot.product["id"]
    obs = []
    busy = []
    for ev in slot.truth:
        if not ev.hand:
            continue
        busy.append((ev.t0, ev.t_hand_end))
        if rng.random() < c["p_dropout"] or rng.random() > c["p_event"]:
            continue
        items = []
        nth = {1: 0, -1: 0}
        for (prod, d, expiry, _lot) in ev.moved:
            pseen = c["p_item_seen"] * c["multi_factor"] ** nth[d]
            nth[d] += 1
            if rng.random() >= pseen:
                continue
            if rng.random() < c["p_id"]:
                pred = prod
            else:
                others = [x for x in catalog_ids if x != prod]
                pred = others[int(rng.integers(len(others)))] if others else prod
            dd = d if rng.random() < c["p_dir"] else -d
            date = expiry if (expiry is not None and rng.random() < c["p_date_read"]) else None
            items.append((pred, dd, date))
        if rng.random() < c["p_phantom"]:
            items.append((own, 1 if rng.random() < 0.5 else -1, None))
        obs.append(CamObs(ev.t0, ev.t_hand_end, ev.t_hand_end + c["latency_s"], items,
                          t_seen=min(ev.t_items_end + 0.5, ev.t_hand_end) + c["latency_s"]))
    snaps = []
    T = slot.tl.duration_s
    V = int(c["visible_capacity"])
    t = float(c["snapshot_s"])
    bi = sorted(busy)
    while t < T:
        if not any(a - 5 <= t <= b + 5 for a, b in bi):
            n_true = int(slot.true_count_at(np.array([t]))[0])
            vis = min(n_true, V)
            snaps.append(Snapshot(t, int(rng.binomial(vis, c["p_box"]))))
        t += float(c["snapshot_s"])
    return obs, snaps

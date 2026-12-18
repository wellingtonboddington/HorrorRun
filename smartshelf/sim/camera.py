"""Camera observation model (camera study).  GROUND TRUTH in, noisy camera reports out.

There is no pixel simulation: a camera's job here is summarised as per-visit outputs with
error rates (all ASSUMPTION in config/params.yaml, the key ones swept):

* a visit (a hand at the slot) is noticed with p_event, and lost entirely with p_dropout;
* each moved box is visible with p_item_seen * multi_factor**(position in the same grab);
* a visible box gets the right product with p_id (else another catalog product; a box with a
  look-alike twin in the catalog is told apart with p_id_lookalike, else taken for the twin),
  the right direction with p_dir, and its printed expiry is read with p_date_read (a read date
  is wrong with p_date_misread);
* a phantom box (moved in the camera's opinion only) appears with p_phantom per visit;
* the report is ready latency_s after the hand leaves;
* shelf snapshots every snapshot_s count the boxes the camera can see: at most
  visible_capacity, each detected with p_box.  The camera skips a snapshot only around hand
  visits IT noticed; a box of another product on the plate is counted as own when it is
  taken for the slot's product (1 - p_id).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from sim.config import load_products

_TWINS = None


def _twins():
    global _TWINS
    if _TWINS is None:
        _TWINS = {}
        for pid, pr in load_products().items():
            if pr.get("lookalike_of"):
                _TWINS[pid] = pr["lookalike_of"]
                _TWINS[pr["lookalike_of"]] = pid
    return _TWINS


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
    twins = _twins()
    obs = []
    foreign_steps = []                  # (t, +1/-1): boxes of other products on the plate
    for ev in slot.truth:
        for (prod, d, _e, _l) in ev.moved:
            if prod != own:
                foreign_steps.append((ev.t_settle, d))
        if not ev.hand:
            continue
        if rng.random() < c["p_dropout"] or rng.random() > c["p_event"]:
            continue
        items = []
        nth = {1: 0, -1: 0}
        for (prod, d, expiry, _lot) in ev.moved:
            pseen = c["p_item_seen"] * c["multi_factor"] ** nth[d]
            nth[d] += 1
            if rng.random() >= pseen:
                continue
            twin = twins.get(prod)
            if twin is not None and twin in catalog_ids:
                pred = prod if rng.random() < c["p_id_lookalike"] else twin
            elif rng.random() < c["p_id"]:
                pred = prod
            else:
                others = [x for x in catalog_ids if x != prod]
                pred = others[int(rng.integers(len(others)))] if others else prod
            dd = d if rng.random() < c["p_dir"] else -d
            date = expiry if (expiry is not None and rng.random() < c["p_date_read"]) else None
            if date is not None and rng.random() < c["p_date_misread"]:
                date = int(date + (1 if rng.random() < 0.5 else -1) * rng.integers(30, 181))
            items.append((pred, dd, date))
        if rng.random() < c["p_phantom"]:
            items.append((own, 1 if rng.random() < 0.5 else -1, None))
        obs.append(CamObs(ev.t0, ev.t_hand_end, ev.t_hand_end + c["latency_s"], items,
                          t_seen=min(ev.t_items_end + 0.5, ev.t_hand_end) + c["latency_s"]))
    snaps = []
    T = slot.tl.duration_s
    V = int(c["visible_capacity"])
    t = float(c["snapshot_s"])
    bi = sorted((o.t0, o.t1) for o in obs)          # only visits the camera itself noticed
    foreign_steps.sort()
    fi, n_foreign = 0, 0
    while t < T:
        while fi < len(foreign_steps) and foreign_steps[fi][0] <= t:
            n_foreign += foreign_steps[fi][1]
            fi += 1
        if not any(a - 5 <= t <= b + 5 for a, b in bi):
            n_true = int(slot.true_count_at(np.array([t]))[0])
            vis = min(n_true, V)
            vis_f = min(max(n_foreign, 0), V - vis)
            n = int(rng.binomial(vis, c["p_box"]))
            if vis_f > 0:
                n += int(rng.binomial(vis_f, c["p_box"] * (1 - c["p_id"])))
            snaps.append(Snapshot(t, n))
        t += float(c["snapshot_s"])
    return obs, snaps

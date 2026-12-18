"""Camera-only counting, weight + camera fusion, and the expiry-date ledger (camera study).

Inputs are sensor outputs and staff inputs only:
* weight: the core's events (core/slotcore.py) and the raw HX711 counts it read;
* camera: per-visit reports (boxes seen moving, product, direction, any expiry read)
  and shelf snapshots (boxes it can see);
* staff: "Restock" presses, the expiry date they key in, dates they check on returns.
Nothing here imports the simulator.

Fusion is a most-likely-explanation choice per hand visit: hypotheses are "k boxes of this
slot's product, plus or minus boxes of another product the camera named"; each is scored by
the weight likelihood N(delta; mass, var) times the camera likelihood of what it reported,
times a prior.  While the camera still sees the hand, weight changes are held and summed,
so a resting hand never becomes boxes.
"""
from __future__ import annotations

import math
from collections import Counter

import numpy as np

from core.slotcore import EV_OFFSET_MATCH, OK, RECONCILED, UNKNOWN, MISPLACED, rnd

LOW_STOCK, UNKNOWN_CHANGE, POSSIBLE_MISPLACE, RECOUNT_NEEDED = 1, 2, 3, 4
AMBIG = 1


def _lbinom(c, n, q):
    """log P(camera reports c of n true boxes), each seen w.p. q; extra reports are phantoms."""
    q = min(max(q, 1e-6), 1 - 1e-6)
    if c <= n:
        return math.lgamma(n + 1) - math.lgamma(c + 1) - math.lgamma(n - c + 1) + c * math.log(q) + (n - c) * math.log(1 - q)
    return n * math.log(q) + (c - n) * math.log(0.02)


class _Base:
    """Shared bookkeeping: count, alerts, LOW_STOCK, event list in the core's tuple format."""

    def __init__(self, own, count, reorder):
        self.own = own
        self.count = int(count)
        self.reorder = reorder
        self.events, self.alerts = [], []
        self.uncertain = False
        self.foreign = []          # [pid] boxes of other products believed on the plate
        self.changes = []          # for the date ledger: (t, k, dates_out, dates_in, restock_flag_window)

    def _apply(self, t, k, ev):
        old = self.count
        self.count = max(0, self.count + k)
        self.events.append(ev[:7] + (self.count,) + ev[8:])
        if old > self.reorder >= self.count:
            self.alerts.append((t, LOW_STOCK, self.count, self.reorder))


class VisionCounter(_Base):
    """Camera only: counts boxes it sees moving; re-syncs to snapshots when every box is visible."""

    def run(self, obs, snaps, c):
        V = int(c["visible_capacity"])
        stream = [(o.t_report, 0, o) for o in obs] + [(s.t, 1, s) for s in snaps]
        stream.sort(key=lambda x: (x[0], x[1]))
        last = []
        for t, kind, x in stream:
            if kind == 0:
                own_in = sum(1 for p, d, _ in x.items if p == self.own and d > 0)
                own_out = sum(1 for p, d, _ in x.items if p == self.own and d < 0)
                k = own_in - own_out
                for p, d, _ in x.items:
                    if p != self.own:
                        if d > 0:
                            self.foreign.append(p)
                            self.alerts.append((t, POSSIBLE_MISPLACE, -1, 1))
                        elif p in self.foreign:
                            self.foreign.remove(p)
                if k != 0:
                    self._apply(t, k, (x.t0, x.t1, t, 0.0, k, 0.0, OK, 0, 0))
                    self.changes.append((t, x.t0, k, [e for p, d, e in x.items if p == self.own and d < 0],
                                         [e for p, d, e in x.items if p == self.own and d > 0]))
                last = []
            else:
                last = (last + [x.n_detected])[-5:]
                if len(last) == 5 and max(last) < V - 1:       # every box is in view
                    est = max(last)                             # missed detections only lower it
                    if est != self.count:
                        k = est - self.count
                        self._apply(t, k, (t, t, t, 0.0, k, 0.0, RECONCILED, 0, 0))
                        self.changes.append((t, t, k, [], []))
        return self


class FusedCounter(_Base):
    """Weight (core events + raw level) fused with camera reports."""

    def __init__(self, own, count, reorder, cal, catalog, P, c, f):
        super().__init__(own, count, reorder)
        self.mu, self.s, self.sm, self.p = cal["mu_hat"], cal["sigma_hat"], cal["sigma_m"], cal["p"]
        self.cal = cal
        self.catalog = catalog        # {pid: (mu_hat, sigma_hat)} of the other products
        self.P, self.c, self.f = P, c, f
        self.min_delta = max(5 * math.sqrt(2) * self.sm, 0.2 * P["mu_min"])
        q_seen = c["p_item_seen"]
        self.q = q_seen * c["p_id"] * c["p_dir"]

    # ---------------------------------------------------------------- scoring
    def _var(self, k, F):
        v = 2 * self.sm ** 2 + abs(k) * self.s ** 2 + k * k * self.s ** 2 / self.p
        for (pid, d), m in F.items():
            v += m * self.catalog[pid][1] ** 2
        return v

    def _mass(self, k, F):
        return k * self.mu + sum(d * m * self.catalog[pid][0] for (pid, d), m in F.items())

    def _cam_ll(self, k, F, rep):
        """log P(camera report | true moves), matching reported boxes to true ones:
        exact (seen, right product and direction), wrong product, wrong direction, phantom;
        true boxes left over were unseen.  A greedy best match stands in for the sum."""
        if rep is None:
            return 0.0
        c = self.c
        ps, pid, pdir = c["p_item_seen"], c["p_id"], c["p_dir"]
        ncat = max(1, len(self.catalog))
        true = Counter()
        if k > 0:
            true[(self.own, 1)] += k
        elif k < 0:
            true[(self.own, -1)] += -k
        for key, m in F.items():
            true[key] += m
        rep = Counter(rep)
        ll = 0.0
        for key in list(true):                       # exact matches
            m = min(true[key], rep.get(key, 0))
            if m:
                ll += m * math.log(ps * pid * pdir)
                true[key] -= m
                rep[key] -= m
        for (p, d), n in list(true.items()):         # wrong product, same direction
            for (rp, rd), rn in list(rep.items()):
                if n and rn and rd == d and rp != p:
                    m = min(n, rn)
                    ll += m * math.log(ps * (1 - pid) * pdir / ncat)
                    n -= m
                    rep[(rp, rd)] -= m
            true[(p, d)] = n
        for (p, d), n in list(true.items()):         # wrong direction
            for (rp, rd), rn in list(rep.items()):
                if n and rn and rd != d:
                    m = min(n, rn)
                    ll += m * math.log(ps * (1 - pdir))
                    n -= m
                    rep[(rp, rd)] -= m
            true[(p, d)] = n
        mf = c["multi_factor"]
        for (p, d), n in true.items():                # unseen: later boxes in a grab hide more often
            for j in range(n):
                ll += math.log(1 - ps * mf ** j * 0.999)
        phantoms = sum(v for v in rep.values() if v > 0)
        ll += phantoms * math.log(max(c["p_phantom"], 1e-3))
        return ll

    def _k_prior(self, k, restock):
        a = abs(k)
        if a <= 1 or (restock and 0 < k <= 5):
            return 0.0
        return math.log(self.f["k_prior_multi"] if a <= 5 else self.f["k_prior_large"])

    def _decide(self, delta, rep, restock=False):
        """Returns (k, F, posterior, resid_z) for the most likely explanation of one hand visit."""
        mu = self.mu
        k_w = rnd(delta / mu)
        k_cam = None
        if rep is not None:
            k_cam = rep.get((self.own, 1), 0) - rep.get((self.own, -1), 0)
        # every explanation is always on the table; the camera's report only re-weights them
        Fs = [{}]
        for pid in self.catalog:
            for kb in (1, 2, 3):
                Fs.append({(pid, 1): kb})
        for pid in self.catalog:                 # removing another product's box(es); one we never
            for kb in range(1, max(1, self.foreign.count(pid)) + 1):     # saw arrive gets a low prior
                Fs.append({(pid, -1): kb})
        if rep is not None:
            for (pid, d), m in rep.items():
                if pid != self.own and pid in self.catalog and {(pid, d): m} not in Fs:
                    if d < 0 and self.foreign.count(pid) < m:
                        continue
                    Fs.append({(pid, d): m})
        pm = self.f["p_misplace_prior"] * (0.1 if restock else 1.0)   # staff pressed "Restock"
        cand = []
        for F in Fs:
            # own-box counts near what the weight left over after this explanation's other boxes
            kf = rnd((delta - self._mass(0, F)) / mu)
            K = set(range(kf - 1, kf + 2))
            if not F:
                K |= set(range(k_w - 2, k_w + 3))
            if k_cam is not None:
                K.add(k_cam)
            for k in K:
                if self.count + k < 0:
                    continue
                v = self._var(k, F)
                r = delta - self._mass(k, F)
                lw = -0.5 * r * r / v - 0.5 * math.log(2 * math.pi * v)
                lp = math.log(1 - pm) if not F else 0.0
                for (pid, d), m in F.items():
                    if d < 0 and self.foreign.count(pid) >= m:
                        lp += m * math.log(self.f["p_remove_known_prior"])   # a misplaced box we know of
                    elif d < 0:
                        lp += 2 * m * math.log(pm)      # never seen arriving
                    else:
                        lp += m * math.log(pm)          # each misplaced box is a rare event
                if F and k != 0 and any((d > 0) != (k > 0) for (_, d) in F):
                    lp += math.log(0.1)          # boxes out AND another product in, in one visit: rare
                lp += self._k_prior(k, restock)
                cand.append((lw + self._cam_ll(k, F, rep) + lp, k, F, abs(r) / math.sqrt(v)))
        if not cand:                            # nothing possible (e.g. a removal from an empty slot)
            return 0, {}, 0.0, float("inf")
        cand.sort(key=lambda x: -x[0])
        best = cand[0]
        z = np.array([x[0] for x in cand])
        post = float(np.exp(best[0] - z.max()) / np.exp(z - z.max()).sum())
        return best[1], best[2], post, best[3]

    # ---------------------------------------------------------------- main loop
    def run(self, wevents, obs, snaps, level_fn, check_times, restock_times=()):
        self.restock_times = sorted(restock_times)
        slack = self.f["assoc_slack_s"]
        wev = [e for e in wevents if e[6] != RECONCILED]
        # connected groups of overlapping camera visits and weight events (one weight event can
        # span two visits when two people act seconds apart, and the other way round)
        nodes = [("o", o, o.t0 - slack, o.t1 + slack) for o in obs] + [("w", e, e[0], e[1]) for e in wev]
        nodes.sort(key=lambda x: x[2])
        comps, cur, end = [], [], -1e18
        for nd in nodes:
            linked = cur and nd[2] <= end and (nd[0] != cur[-1][0] or any(x[0] != nd[0] for x in cur))
            if cur and (nd[2] > end or not linked):
                comps.append(cur)
                cur, end = [], -1e18
            cur.append(nd)
            end = max(end, nd[3])
        if cur:
            comps.append(cur)
        groups = []
        for comp in comps:
            os_ = [x[1] for x in comp if x[0] == "o"]
            ws = [x[1] for x in comp if x[0] == "w"]
            if os_ and ws:
                groups.append((os_, ws))
            else:
                groups += [([o], []) for o in os_] + [([], [e]) for e in ws]
        # a hand that rested on the plate: the core reports an unexplained change, then (within
        # unknown_hold_s) a change that undoes it plus/minus boxes.  Decide the two together.
        groups.sort(key=lambda g: min([e[0] for e in g[1]] + [o.t0 for o in g[0]]))
        hold = float(self.P.get("unknown_hold_s", 10.0))
        merged = []
        for g in groups:
            if (merged and g[1] and g[1][0][8] & EV_OFFSET_MATCH and merged[-1][1]
                    and merged[-1][1][-1][6] == UNKNOWN and g[1][0][0] - merged[-1][1][-1][2] <= hold):
                merged[-1] = (merged[-1][0] + g[0], merged[-1][1] + g[1])
            else:
                merged.append(g)
        groups = merged
        items = []
        for os_, ws in groups:
            o = None
            if os_:
                o = os_[0] if len(os_) == 1 else type(os_[0])(min(x.t0 for x in os_), max(x.t1 for x in os_),
                                                               max(x.t_report for x in os_),
                                                               [it for x in os_ for it in x.items],
                                                               max(x.t_seen for x in os_))
            if o is not None and ws:
                # weight and camera agree (one weight event, same box count, no other product):
                # decide as soon as both have it; otherwise wait until the hand has left
                k_cam = sum(d for p, d, _ in o.items if p == self.own)
                foreign_seen = any(p != self.own for p, _, _ in o.items)
                agree = len(ws) == 1 and ws[0][6] == OK and ws[0][4] == k_cam and not foreign_seen
                t_dec = max(o.t_seen if agree else o.t_report, max(e[2] for e in ws))
            elif o is not None:
                t_dec = o.t_report + 5.0          # give the weight a chance; none came
            else:
                t_dec = ws[-1][2]
            items.append((t_dec, 0, (o, ws)))
        busy = [(o.t0 - 10, o.t1 + 10) for o in obs] + [(e[0] - 10, e[2] + 10) for e in wev]
        for t in check_times:
            if not any(a <= t <= b for a, b in busy):
                items.append((t, 1, None))
        for s in snaps:
            items.append((s.t, 2, s))
        items.sort(key=lambda x: (x[0], x[1]))
        V = int(self.c["visible_capacity"])
        last_snap, abs_hist = [], []
        for t, kind, x in items:
            if kind == 0:
                self._visit(t, *x)
                last_snap, abs_hist = [], []
            elif kind == 1:
                self._abs_check(t, level_fn(t), abs_hist)
            else:
                last_snap = (last_snap + [x.n_detected])[-5:]
                # the scale is the better absolute sensor: a snapshot only settles a count that is
                # already uncertain
                if (self.uncertain and len(last_snap) == 5 and max(last_snap) < V - 1
                        and max(last_snap) != self.count):
                    k = max(last_snap) - self.count
                    self._apply(t, k, (t, t, t, 0.0, k, 0.0, RECONCILED, 0, 0))
                    self.changes.append((t, t, k, [], []))
                    self.uncertain = False
        return self

    def _visit(self, t, o, ws):
        rep = None
        if o is not None:
            rep = Counter()
            for p, d, _ in o.items:
                rep[(p, d)] += 1
        dates_out = [e for p, d, e in (o.items if o else []) if p == self.own and d < 0]
        dates_in = [e for p, d, e in (o.items if o else []) if p == self.own and d > 0]
        t_on = min([e[0] for e in ws] + ([o.t0] if o else []))
        t_st = max([e[1] for e in ws] + ([o.t1] if o else []))
        if not ws:
            # the camera saw boxes move but the scale saw no change: a swap of similar weight,
            # or a phantom.  Act only if what it saw adds up to (about) no weight change.
            k = rep.get((self.own, 1), 0) - rep.get((self.own, -1), 0)
            fin = [(p, d) for (p, d), m in rep.items() for _ in range(m) if p != self.own]
            mass = k * self.mu + sum(d * self.catalog.get(p, (self.mu, 0))[0] for p, d in fin)
            if (k != 0 or fin) and abs(mass) < self.min_delta and len(o.items) >= 2:
                for p, d in fin:
                    if d > 0:
                        self.foreign.append(p)
                        self.alerts.append((t, POSSIBLE_MISPLACE, -1, 1))
                    elif p in self.foreign:
                        self.foreign.remove(p)
                if k:
                    self._apply(t, k, (t_on, t_st, t, 0.0, k, 0.0, OK, 0, 1))
                    self.changes.append((t, t_on, k, dates_out, dates_in))
            return
        delta = sum(e[3] for e in ws)
        if abs(delta) < self.min_delta:
            return
        restock = any(t_on - 30 <= x <= t_st for x in self.restock_times)
        k, F, post, zres = self._decide(delta, rep, restock)
        if zres > 3.0:                          # nothing explains the weight: same as the core's UNKNOWN
            self.uncertain = True
            self.alerts.append((t, UNKNOWN_CHANGE, delta, 0.0))
            self.events.append((t_on, t_st, t, delta, 0, 0.0, UNKNOWN, self.count, 0))
            return
        for (pid, d), m in F.items():
            for _ in range(m):
                if d > 0:
                    self.foreign.append(pid)
                elif pid in self.foreign:
                    self.foreign.remove(pid)
            if d > 0:
                self.alerts.append((t, POSSIBLE_MISPLACE, -1, m))
        status = OK if post >= self.f["accept_posterior"] else AMBIG
        if status != OK:
            self.uncertain = True
        if k != 0:
            self._apply(t, k, (t_on, t_st, t, delta, k, zres, status, 0, 0))
            self.changes.append((t, t_on, k, dates_out, dates_in))
        elif F:
            self.events.append((t_on, t_st, t, delta, 0, zres, MISPLACED, self.count, 0))

    def _abs_check(self, t, level, hist):
        """Weight's absolute cross-check (spec 6.4), as in the core, on the raw level."""
        g = self.s / self.mu
        n = self.count
        sd = math.sqrt(n * g * g * (1 + n / self.p) + 2 * (self.sm / self.mu) ** 2)
        if sd >= 0.19:
            return
        fm = sum(self.catalog.get(p, (0.0, 0.0))[0] for p in self.foreign)
        x = (level - fm) / self.mu
        na = rnd(x)
        if na == n:
            hist.clear()
            self.uncertain = False
            return
        if fm > 0 and rnd(level / self.mu) == n and abs(level / self.mu - n) <= 3 * sd:
            self.foreign.clear()               # the scale says no other product is there: stale list
            hist.clear()
            return
        hist.append(na)
        if len(hist) >= 3 and len(set(hist[-3:])) == 1 and abs(x - na) <= 3 * sd:
            if self.uncertain:
                k = na - n
                self._apply(t, k, (t, t, t, 0.0, k, 0.0, RECONCILED, 0, 0))
                self.changes.append((t, t, k, [], []))
                self.uncertain = False
            elif len(hist) == 3:
                self.alerts.append((t, RECOUNT_NEEDED, 2, na))


# ======================================================================== expiry dates

class DateLedger:
    """What the system believes the expiry dates of the boxes in a slot are.

    Every box keeps the order it was put on the shelf in.  Removals: a date the camera read,
    else the box most likely to be taken first: the earliest known date, unless a box of
    unknown date went on the shelf before that box (then the unknown one, first in first
    out), so boxes of unknown date leave the ledger as the stock turns over.
    Additions after a staff "Restock" press: the date staff keyed in, else a date the camera
    read, else unknown.  Other additions are returns: a date the camera read or staff
    checked, else the date of the box most recently taken out.
    """

    def __init__(self, dates):
        self.boxes = [[d, i] for i, d in enumerate(dates)]    # [date or None, shelf order]
        self.seq = len(self.boxes)
        self.taken = []

    @property
    def d(self):
        return Counter(b[0] for b in self.boxes)

    def total(self):
        return len(self.boxes)

    def _put(self, date):
        self.boxes.append([date, self.seq])
        self.seq += 1

    def _take_one(self, date=None):
        pick = None
        if date is not None:
            same = [b for b in self.boxes if b[0] == date]
            if same:
                pick = min(same, key=lambda b: b[1])
        if pick is None:
            known = [b for b in self.boxes if b[0] is not None]
            unknown = [b for b in self.boxes if b[0] is None]
            k = min(known, key=lambda b: (b[0], b[1])) if known else None
            u = min(unknown, key=lambda b: b[1]) if unknown else None
            if k is None and u is None:
                return
            pick = u if (k is None or (u is not None and u[1] < k[1])) else k
        self.boxes.remove(pick)
        self.taken.append(pick[0])

    def remove(self, k, read=()):
        read = [x for x in read if x is not None][:k]
        for x in read:
            self._take_one(x)
        for _ in range(k - len(read)):
            self._take_one()

    def add(self, k, restock_date="none", read=(), verified=None):
        read = [x for x in read if x is not None]
        for i in range(k):
            if restock_date != "none":              # a restock: keyed date, else read, else unknown
                self._put(restock_date if restock_date is not None else (read[i] if i < len(read) else None))
            elif i < len(read):
                self._put(read[i])
            elif verified is not None and i == 0:
                self._put(verified)
            else:
                self._put(self.taken.pop() if self.taken else None)

    def score(self, truth_dates):
        """(share of boxes with the right date, earliest date right with no unknown boxes,
        earliest KNOWN date right)."""
        t = Counter(truth_dates)
        n = sum(t.values())
        d = self.d
        overlap = sum(min(v, d.get(x, 0)) for x, v in t.items())
        known = [x for x, v in d.items() if v > 0 and x is not None]
        if not t:
            return 1.0, True, True
        earliest_known = bool(known) and min(known) == min(t)
        return overlap / n, earliest_known and d.get(None, 0) == 0, earliest_known


def replay_dates(changes, ui_inputs, initial_dates, use_entry=True, use_verify=False, use_ocr=True,
                 check_times=(), truth_at=None):
    """Applies one counting system's count changes to a ledger; scores it at check_times."""
    L = DateLedger(initial_dates)
    restocks = [(t, kind, v) for t, kind, v in ui_inputs if kind in ("restock", "restock_date")]
    verifies = [(t, v) for t, kind, v in ui_inputs if kind == "return_date"]
    out = []
    ci = 0
    changes = sorted(changes)
    for tc in list(check_times) + [float("inf")]:
        while ci < len(changes) and changes[ci][0] <= tc:
            t, t_on, k, d_out, d_in = changes[ci]
            ci += 1
            if k < 0:
                L.remove(-k, d_out if use_ocr else ())
            elif k > 0:
                rs = [x for x in restocks if t_on - 30 <= x[0] <= t]
                if rs:
                    date = next((v for _, kind, v in rs if kind == "restock_date"), None) if use_entry else None
                    L.add(k, restock_date=date, read=d_in if use_ocr else ())
                else:
                    ver = next((v for tv, v in verifies if t_on - 30 <= tv <= t), None) if use_verify else None
                    L.add(k, read=d_in if use_ocr else (), verified=ver)
        if tc != float("inf"):
            out.append(L.score(truth_at(tc)))
    return out

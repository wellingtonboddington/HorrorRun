"""Reference event detector, counter and alert logic for ONE weighing slot (spec 6.3-6.5).

Input: timestamped raw HX711 counts only, plus the slot's setup and its simulated
calibration (tare, K_hat, idle noise, mu_hat, sigma_hat).  Never ground truth.

This file is mirrored line by line by core_c/slotcore.cpp.  Arithmetic is written
in the same order in both so the golden-trace parity test can require identical
results.  Do not "simplify" one side without the other.
"""
from __future__ import annotations

import math

RAIL_HI = 2 ** 23 - 1
RAIL_LO = -(2 ** 23)

# states
WARMUP, STABLE, ACTIVE, SETTLING, FAULT = 0, 1, 2, 3, 4
STATE_NAMES = ["WARMUP", "STABLE", "ACTIVE", "SETTLING", "FAULT"]
# event status
OK, AMBIGUOUS, UNKNOWN, MISPLACED, CLEARED, RECONCILED = 0, 1, 2, 3, 4, 5
STATUS_NAMES = ["OK", "AMBIGUOUS", "UNKNOWN", "MISPLACED", "CLEARED", "RECONCILED"]
# alerts
LOW_STOCK, UNKNOWN_CHANGE, POSSIBLE_MISPLACE, RECOUNT_NEEDED, SENSOR_FAULT, OVERLOAD, SLOT_BUSY = 1, 2, 3, 4, 5, 6, 7
ALERT_NAMES = {1: "LOW_STOCK", 2: "UNKNOWN_CHANGE", 3: "POSSIBLE_MISPLACE", 4: "RECOUNT_NEEDED",
               5: "SENSOR_FAULT", 6: "OVERLOAD", 7: "SLOT_BUSY"}
# alert detail codes (field a)
FAULT_NODATA, FAULT_RAIL, FAULT_STUCK, FAULT_NEGATIVE = 1, 2, 3, 4
RECOUNT_AMBIGUOUS, RECOUNT_ABS, RECOUNT_RESYNC = 1, 2, 3
# manual-input re-base (a recount entered while a change is still settling)
REBASE_NONE, REBASE_COUNT, REBASE_EMPTY = 0, 1, 2
# event flags
EV_RESYNC, EV_SHIFT_TRIGGER, EV_OFFSET_MATCH = 1, 2, 4

MAX_OTHERS = 8
MAX_OFFSETS = 16


def rnd(x: float) -> int:
    """Round half away from zero (same as the C++ core)."""
    return int(math.floor(x + 0.5)) if x >= 0 else -int(math.floor(-x + 0.5))


def iround_pos(x: float) -> int:
    return int(math.floor(x + 0.5))


class SlotCore:
    """P: thresholds (see core/settings.py).  cal: calibration dict.  others: [(pid, mu_hat, sigma_hat)]."""

    def __init__(self, P: dict, cal: dict, others=(), initial_count: int = 0, restore: dict | None = None):
        fs = float(P["fs"])
        self.fs = fs
        self.Nw = max(2, iround_pos(P["window_s"] * fs))
        self.Nst = max(1, iround_pos(max(P["stable_s"], P["settle_s"]) * fs))
        self.Na = max(1, iround_pos(P["after_s"] * fs))
        self.abs_n = max(1, iround_pos(P["abs_interval_s"] * fs))
        self.over_n = max(1, iround_pos(P["overload_hold_s"] * fs))
        self.miss_n = int(P["fault_missing_n"])
        self.rep_n = int(P["fault_repeat_n"])
        self.neg_g = -float(P["fault_neg_frac"]) * float(P["capacity_g"])
        self.capacity = float(P["capacity_g"])
        self.reorder = int(P["reorder_level"])
        self.nsig = float(P["accept_nsig"])
        self.band_frac = float(P["band_frac"])
        self.gate = float(P["abs_sd_gate"])
        self.recount_n = int(P["recount_n"])
        self.kmax = int(P["misplace_kmax"])
        self.hold_s = float(P["unknown_hold_s"])
        self.add_hold_k = int(P["add_hold_k"])
        self.Nhold = max(0, iround_pos(P["add_hold_s"] * fs))
        self.bad_n = max(1, int(P["fault_confirm_n"]))
        self.busy_s = float(P["busy_alert_s"])

        self.tare = float(cal["tare_counts"])
        self.K = float(cal["K_hat"])
        self.mu = float(cal["mu_hat"])
        self.s = float(cal["sigma_hat"])
        self.p = float(cal["p"])
        self.sm = float(cal["sigma_m"])
        self.var_thr = float(P["var_k"]) * float(cal["var_idle"])
        self.shift_thr = float(P["shift_h"]) * float(cal["sigma_w"])
        self.min_delta = max(5.0 * math.sqrt(2.0) * self.sm, 0.2 * float(P["mu_min"]))
        self.alpha = 1.0 / (float(P["ref_tau_s"]) * fs)
        self.others = [(int(a), float(b), float(c)) for a, b, c in list(others)[:MAX_OTHERS]]

        # filters
        self.m0 = self.m1 = self.m2 = 0.0
        self.med_n = 0
        self.buf = [0.0] * self.Nw
        self.pos = 0
        self.filled = 0
        self.mean = 0.0
        self.var = 0.0
        # detector
        self.state = WARMUP
        self.init_pending = True
        self.resync = False
        self.ref = 0.0
        self.baseline = 0.0
        self.quiet = 0
        self.qmean = 0.0
        self.acc_sum = 0.0
        self.acc_n = 0
        self.t_onset = 0.0
        self.t_settled = 0.0
        self.trig = 0
        self.abs_ctr = 0
        self.busy_alerted = False
        self.rebase = REBASE_NONE
        # counting
        self.count = int(initial_count)
        self.uncertain = False
        self.offsets = []          # [mass, sd, kind(0 misplaced product, 1 unexplained), pid, t_added, alerted]
        self.mismatch = 0
        self.recount_latched = False
        self.recon_n = -1
        self.recon_ctr = 0
        # faults
        self.fault = False
        self.fault_reason = 0
        self.bad = 0
        self.missing = 0
        self.repeat = 0
        self.last_raw = 0
        self.have_last = False
        self.saved_ref = 0.0
        self.over_ctr = 0
        self.over_latched = False
        # outputs
        self.events = []   # (t_onset, t_settled, t_emit, delta, k, residual, status, count, flags)
        self.alerts = []   # (t, code, a, b)
        self.nvs = {}
        if restore is not None:
            self.count = int(restore["count"])
            self.uncertain = bool(restore["uncertain"])
            self.tare = float(restore["tare"])
            self.saved_ref = float(restore["ref"])
            # records still on hold when saved restart their hold at the first sample (t_added < 0)
            self.offsets = [list(o[:4]) + [-1.0, int(o[5]) if len(o) > 5 else 1] for o in restore["offsets"]]
            self.rebase = int(restore.get("rebase", REBASE_NONE))
            self.init_pending = False
            self.resync = True
            self.baseline = self.saved_ref
        self._persist()

    # ------------------------------------------------------------------ helpers
    def _alert(self, t, code, a=0.0, b=0.0):
        self.alerts.append((t, code, float(a), float(b)))

    def _persist(self):
        ref = self.ref if not (self.resync or self.init_pending) else self.saved_ref
        self.nvs = {"count": self.count, "uncertain": self.uncertain, "tare": self.tare, "ref": ref,
                    "offsets": [list(o) for o in self.offsets], "rebase": self.rebase}

    def _add_offset(self, t, mass, sd, kind, pid):
        # alerts for unexplained/misplaced mass are held for hold_s: mass that disappears
        # again within that time was a hand on the plate, not an item.
        if len(self.offsets) < MAX_OFFSETS:
            self.offsets.append([mass, sd, kind, pid, t, 0])
        else:
            self.uncertain = True
            self._alert(t, UNKNOWN_CHANGE, mass, 0.0)

    def _check_pending(self, t):
        merge = False
        for o in self.offsets:
            if o[5] == 0:
                if o[4] < 0.0:
                    o[4] = t
                elif t - o[4] >= self.hold_s:
                    o[5] = 1
                    if o[2] == 0:
                        self._alert(t, POSSIBLE_MISPLACE, o[3], o[0])
                    else:
                        self.uncertain = True
                        self._alert(t, UNKNOWN_CHANGE, o[0], 0.0)
                        merge = True
                    self._persist()
        if merge:
            self._merge_unexplained()
            self._persist()

    def _merge_unexplained(self):
        # Alerted unexplained mass is kept as ONE record (its sum), so the list cannot fill up in
        # slots where the absolute check is off; a sum that cancels out is dropped.
        first = -1
        j = 0
        while j < len(self.offsets):
            o = self.offsets[j]
            if o[2] == 1 and o[5] != 0:
                if first < 0:
                    first = j
                else:
                    self.offsets[first][0] += o[0]
                    self.offsets.pop(j)
                    continue
            j += 1
        if first >= 0 and abs(self.offsets[first][0]) < self.min_delta:
            self.offsets.pop(first)

    def offset_mass(self):
        tot = 0.0
        for o in self.offsets:
            tot += o[0]
        return tot

    def has_unexplained(self):
        for o in self.offsets:
            if o[2] == 1:
                return True
        return False

    def abs_sd(self, n):
        g = self.s / self.mu
        r = self.sm / self.mu
        return math.sqrt(n * g * g * (1.0 + n / self.p) + 2.0 * r * r)

    def gated(self, n):
        return self.abs_sd(n) < self.gate

    def misplaced_mass(self):
        tot = 0.0
        for o in self.offsets:
            if o[2] == 0:
                tot += o[0]
        return tot

    def has_pending(self):
        for o in self.offsets:
            if o[5] == 0:
                return True
        return False

    def n_abs(self, level):
        # unexplained mass is NOT subtracted: if it was whole items, the absolute count shows it
        return rnd((level - self.misplaced_mass()) / self.mu)

    # ------------------------------------------------------------------ input
    def process(self, t: float, raw: int, valid: bool = True):
        if not valid:
            self.missing += 1
            if self.missing > self.miss_n and not self.fault:
                self._enter_fault(t, FAULT_NODATA)
            return
        self.missing = 0
        if self.have_last and raw == self.last_raw:
            self.repeat += 1
        else:
            self.repeat = 1
        self.last_raw = raw
        self.have_last = True
        g = (raw - self.tare) / self.K
        reason = 0
        if raw >= RAIL_HI or raw <= RAIL_LO:
            reason = FAULT_RAIL
        elif self.repeat >= self.rep_n:
            reason = FAULT_STUCK
        elif g < self.neg_g:
            reason = FAULT_NEGATIVE
        if reason != 0:
            if not self.fault:
                if reason == FAULT_STUCK:
                    self._enter_fault(t, reason)
                else:
                    # one glitched sample is skipped; fault_confirm_n in a row is a fault
                    self.bad += 1
                    if self.bad >= self.bad_n:
                        self._enter_fault(t, reason)
            return
        self.bad = 0
        if self.fault:
            self._exit_fault()
        self._step(t, g)

    def _enter_fault(self, t, reason):
        self.fault = True
        self.fault_reason = reason
        self._alert(t, SENSOR_FAULT, reason, 0.0)
        if self.state == ACTIVE or self.state == SETTLING or self.resync or self.init_pending:
            if not self.init_pending:
                self.saved_ref = self.baseline
        else:
            self.saved_ref = self.ref
        self.state = FAULT

    def _exit_fault(self):
        self.fault = False
        self.med_n = 0
        self.filled = 0
        self.pos = 0
        self.over_ctr = 0
        if not self.init_pending:
            self.resync = True
            self.baseline = self.saved_ref
        self.state = WARMUP

    # ------------------------------------------------------------------ per sample
    def _step(self, t, g):
        if len(self.offsets) > 0:
            self._check_pending(t)
        self.m0 = self.m1
        self.m1 = self.m2
        self.m2 = g
        if self.med_n < 3:
            self.med_n += 1
        if self.med_n == 3:
            a, b, c = self.m0, self.m1, self.m2
            if a > b:
                a, b = b, a
            if b > c:
                b = c
            x = a if a > b else b
        else:
            x = g
        has_old = self.filled == self.Nw
        x_old = self.buf[self.pos]
        self.buf[self.pos] = x
        self.pos += 1
        if self.pos == self.Nw:
            self.pos = 0
        if self.filled < self.Nw:
            self.filled += 1
        if self.filled < self.Nw:
            return
        s = 0.0
        for i in range(self.Nw):
            s += self.buf[i]
        mean = s / self.Nw
        v = 0.0
        for i in range(self.Nw):
            dlt = self.buf[i] - mean
            v += dlt * dlt
        var = v / self.Nw
        self.mean = mean
        self.var = var

        # overload
        if mean > self.capacity:
            self.over_ctr += 1
            if self.over_ctr >= self.over_n and not self.over_latched:
                self.over_latched = True
                self._alert(t, OVERLOAD, mean, 0.0)
        else:
            self.over_ctr = 0
            if self.over_latched and mean < 0.95 * self.capacity:
                self.over_latched = False

        if self.state == WARMUP:
            self.state = ACTIVE
            self.quiet = 0
            self.t_onset = t
            self.trig = 0
            self.busy_alerted = False
        if (self.state == ACTIVE or self.state == SETTLING) and not self.busy_alerted and \
                t - self.t_onset >= self.busy_s:
            # the plate has not settled for busy_alert_s: something keeps it moving
            self.busy_alerted = True
            self._alert(t, SLOT_BUSY, t - self.t_onset, 0.0)
        if self.state == STABLE:
            if has_old:
                self.ref += self.alpha * (x_old - self.ref)
            tv = var > self.var_thr
            ts = abs(mean - self.ref) > self.shift_thr
            if tv or ts:
                self.state = ACTIVE
                self.t_onset = t
                self.baseline = self.ref
                self.quiet = 0
                self.trig = 1 if tv else 2
                self.busy_alerted = False
                return
            self.abs_ctr += 1
            if self.abs_ctr >= self.abs_n:
                self.abs_ctr = 0
                self._abs_check(t, self.ref)
            return
        if self.state == ACTIVE:
            if var <= self.var_thr:
                if self.quiet == 0 or abs(mean - self.qmean) > self.shift_thr:
                    self.qmean = mean
                    self.quiet = 1
                else:
                    self.quiet += 1
                if self.quiet >= self.Nst:
                    self.state = SETTLING
                    self.t_settled = t
                    self.acc_sum = 0.0
                    self.acc_n = 0
            else:
                self.quiet = 0
            return
        if self.state == SETTLING:
            if var > self.var_thr or abs(mean - self.qmean) > self.shift_thr:
                self.state = ACTIVE
                self.quiet = 0
                return
            self.acc_sum += x
            self.acc_n += 1
            if self.acc_n >= self.Na:
                after = self.acc_sum / self.acc_n
                if not self.init_pending and not self.resync and self.rebase == REBASE_NONE and \
                        self.acc_n < self.Na + self.Nhold:
                    # an addition of several items must stay put a little longer: a hand pressing or
                    # resting on the plate always ADDS force and leaves again within seconds
                    d = after - self.baseline
                    if d > 0.0 and rnd(d / self.mu) >= self.add_hold_k:
                        return
                self._finish(t, after)

    # ------------------------------------------------------------------ event end
    def _finish(self, t, after):
        self.state = STABLE
        self.abs_ctr = 0
        if self.init_pending or self.rebase != REBASE_NONE:
            # first settle, or a count the user entered while the plate was still moving:
            # the settled weight becomes the reference and nothing is counted
            rz = self.rebase == REBASE_EMPTY
            self.init_pending = False
            self.resync = False
            self.rebase = REBASE_NONE
            self.ref = after
            if rz:
                self._rezero(after)
            else:
                self._drop_explained_misplaced(after)
            self._persist()
            return
        was_resync = self.resync
        self.resync = False
        delta = after - self.baseline
        self.ref = after
        if abs(delta) < self.min_delta:
            if was_resync:
                self._abs_check(t, after)
            self._persist()
            return
        mu, s, sm = self.mu, self.s, self.sm
        k = rnd(delta / mu)
        res = delta - k * mu
        ak = abs(k)
        vk = 2.0 * sm * sm + ak * s * s + k * k * s * s / self.p
        band = self.nsig * math.sqrt(vk)
        if k == 0:
            status = UNKNOWN
        elif band >= self.band_frac * mu:
            status = AMBIGUOUS
        elif abs(res) <= band:
            status = OK
        else:
            status = UNKNOWN
        if status == OK and self.count + k < 0:
            status = AMBIGUOUS
        old = self.count
        applied = 0
        flags = 0
        # Composite hypothesis: the change undoes an outstanding offset (a hand that rested on
        # the plate moments ago, a misplaced item taken away) plus/minus whole items.
        # Candidates: misplaced-product offsets of any age, unexplained ones still on hold.
        # The more likely of "k items" and "offset + k items" (smaller z) is taken.
        best = -1
        bestz = 0.0
        bestk = 0
        bestr = 0.0
        for j in range(len(self.offsets)):
            o = self.offsets[j]
            if o[2] == 1 and o[5] != 0:
                continue
            d2 = delta + o[0]
            k2 = rnd(d2 / mu)
            r2 = d2 - k2 * mu
            ak2 = abs(k2)
            v2 = o[1] * o[1] + 2.0 * sm * sm + ak2 * s * s + k2 * k2 * s * s / self.p
            sd2 = math.sqrt(v2)
            if self.nsig * sd2 < self.band_frac * mu and self.count + k2 >= 0:
                z = abs(r2) / sd2
                if z <= self.nsig and (best < 0 or z < bestz):
                    best, bestz, bestk, bestr = j, z, k2, r2
        bestm = 1
        # several misplaced items of one product taken in one grab: the first m records of that product
        for j in range(len(self.offsets)):
            o = self.offsets[j]
            if o[2] != 0 or self._first_of_pid(j) != j:
                continue
            msum = o[0]
            vsum = o[1] * o[1]
            m = 1
            for i in range(j + 1, len(self.offsets)):
                q = self.offsets[i]
                if q[2] != 0 or q[3] != o[3]:
                    continue
                msum += q[0]
                vsum += q[1] * q[1]
                m += 1
                d2 = delta + msum
                k2 = rnd(d2 / mu)
                r2 = d2 - k2 * mu
                ak2 = abs(k2)
                v2 = vsum + 2.0 * sm * sm + ak2 * s * s + k2 * k2 * s * s / self.p
                sd2 = math.sqrt(v2)
                if self.nsig * sd2 < self.band_frac * mu and self.count + k2 >= 0:
                    z = abs(r2) / sd2
                    if z <= self.nsig and (best < 0 or z < bestz):
                        best, bestz, bestk, bestr, bestm = j, z, k2, r2, m
        if best >= 0 and status == OK and bestz >= abs(res) / math.sqrt(vk):
            best = -1
        if best >= 0:
            status = UNKNOWN
        if status == UNKNOWN:
            if best >= 0:
                self._pop_records(best, bestm)
                self.count += bestk
                applied = bestk
                res = bestr
                status = OK if bestk != 0 else CLEARED
                flags |= EV_OFFSET_MATCH
            elif delta > 0.0:
                # (2) an addition that matches kb items of another slot's product
                best = -1
                bestz = 0.0
                bestk = 0
                for j in range(len(self.others)):
                    pid, mb, sb = self.others[j]
                    for kb in range(1, self.kmax + 1):
                        z = abs(delta - kb * mb) / math.sqrt(kb * sb * sb + 2.0 * sm * sm)
                        if z <= self.nsig and (best < 0 or z < bestz):
                            best, bestz, bestk = j, z, kb
                if best >= 0:
                    pid, mb, sb = self.others[best]
                    status = MISPLACED
                    self._add_offset(t, bestk * mb, math.sqrt(bestk * sb * sb), 0, pid)
                else:
                    self._add_offset(t, delta, 0.0, 1, -1)
            else:
                self._add_offset(t, delta, 0.0, 1, -1)
        elif status == OK:
            self.count += k
            applied = k
        else:  # AMBIGUOUS
            nc = self.count + k
            self.count = nc if nc > 0 else 0
            applied = self.count - old
            self.uncertain = True
            self._alert(t, RECOUNT_NEEDED, RECOUNT_AMBIGUOUS, k)
        flags |= (EV_RESYNC if was_resync else 0) | (EV_SHIFT_TRIGGER if self.trig == 2 else 0)
        self.events.append((self.t_onset, self.t_settled, t, delta, applied, res, status, self.count, flags))
        if self.count != old:
            self.mismatch = 0
            self.recount_latched = False
            if old > self.reorder and self.count <= self.reorder:
                self._alert(t, LOW_STOCK, self.count, self.reorder)
        if was_resync and applied != 0:
            self.uncertain = True
            if self.gated(self.count) and self.n_abs(after) == self.count:
                self.uncertain = False
            else:
                self._alert(t, RECOUNT_NEEDED, RECOUNT_RESYNC, applied)
                self.recount_latched = True
        else:
            self._abs_check(t, after)
        if self.count == 0 and len(self.offsets) == 0 and abs(after) <= 3.0 * sm:
            self._rezero(after)
        self._persist()

    def _first_of_pid(self, j):
        pid = self.offsets[j][3]
        for i in range(len(self.offsets)):
            if self.offsets[i][2] == 0 and self.offsets[i][3] == pid:
                return i
        return -1

    def _pop_records(self, j, m):
        if m == 1:
            self.offsets.pop(j)
            return
        pid = self.offsets[j][3]
        i = j
        while m > 0 and i < len(self.offsets):
            if self.offsets[i][2] == 0 and self.offsets[i][3] == pid:
                self.offsets.pop(i)
                m -= 1
            else:
                i += 1

    def _drop_explained_misplaced(self, level):
        # After a manual count: if the plate weighs exactly that many own items, the misplaced
        # items on record are gone (the user tidied the slot while counting).
        if self.misplaced_mass() == 0.0 or not self.gated(self.count):
            return
        x = level / self.mu
        na = rnd(x)
        if na == self.count and abs(x - na) <= self.nsig * self.abs_sd(na):
            keep = []
            for o in self.offsets:
                if o[2] != 0:
                    keep.append(o)
            self.offsets = keep

    def _abs_check(self, t, level):
        if self.has_pending():
            return
        if not self.gated(self.count):
            self.mismatch = 0
            self.recon_ctr = 0
            return
        x = (level - self.misplaced_mass()) / self.mu
        na = rnd(x)
        if self.uncertain:
            # Reconcile an uncertain count with the absolute count, but only when the plate
            # holds a whole number of items (no unexplained junk) for recount_n periods.
            if na >= 0 and self.gated(na) and abs(x - na) <= self.nsig * self.abs_sd(na):
                if na == self.recon_n:
                    self.recon_ctr += 1
                else:
                    self.recon_n = na
                    self.recon_ctr = 1
                if self.recon_ctr >= self.recount_n:
                    self._reconcile(t, na)
            else:
                self.recon_ctr = 0
            return
        if na != self.count:
            self.mismatch += 1
            if self.mismatch >= self.recount_n and not self.recount_latched:
                self.recount_latched = True
                self._alert(t, RECOUNT_NEEDED, RECOUNT_ABS, na)
        else:
            self.mismatch = 0

    def _reconcile(self, t, na):
        old = self.count
        self.count = na
        keep = []
        for o in self.offsets:
            if o[2] == 0:
                keep.append(o)
        self.offsets = keep
        self.uncertain = False
        self.mismatch = 0
        self.recon_ctr = 0
        self.recount_latched = False
        self.events.append((t, t, t, 0.0, na - old, 0.0, RECONCILED, self.count, 0))
        if old > self.reorder and self.count <= self.reorder:
            self._alert(t, LOW_STOCK, self.count, self.reorder)
        self._persist()

    def _rezero(self, level):
        self.tare += level * self.K
        for i in range(self.Nw):
            self.buf[i] -= level
        self.m0 -= level
        self.m1 -= level
        self.m2 -= level
        self.ref -= level

    # ------------------------------------------------------------------ user actions
    def confirm_empty(self, t):
        self.count = 0
        self.offsets = []
        self.uncertain = False
        self.mismatch = 0
        self.recount_latched = False
        self.recon_n = -1
        self.recon_ctr = 0
        if self.state == STABLE:
            self._rezero(self.ref)
        else:
            # still moving, warming up or in fault: zero on the next settled weight instead
            self.rebase = REBASE_EMPTY
            if self.fault and self.fault_reason == FAULT_NEGATIVE and self.have_last:
                # the plate reads far below zero (zeroed with something on it that is now gone)
                self.tare = float(self.last_raw)
        self._persist()

    def set_count(self, t, n):
        """Manual recount.  Returns False (and changes nothing) for a negative count."""
        n = int(n)
        if n < 0:
            return False
        self.count = n
        self.uncertain = False
        keep = []
        for o in self.offsets:
            if o[2] == 0:
                keep.append(o)
        self.offsets = keep
        self.mismatch = 0
        self.recount_latched = False
        self.recon_n = -1
        self.recon_ctr = 0
        if self.state == STABLE:
            self._drop_explained_misplaced(self.ref)
        else:
            self.rebase = REBASE_COUNT   # the last manual input wins
        self._persist()
        return True

    # ------------------------------------------------------------------ convenience
    def run(self, t, raw, valid=None):
        for i in range(len(raw)):
            self.process(float(t[i]), int(raw[i]), True if valid is None else bool(valid[i]))
        return self

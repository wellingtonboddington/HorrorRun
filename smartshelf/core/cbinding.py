"""ctypes binding to the C++ core (core_c/).  Builds the shared library on first use."""
from __future__ import annotations

import ctypes as C
import os
import shutil
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
CDIR = os.path.join(os.path.dirname(HERE), "core_c")
if sys.platform.startswith("win"):
    LIBNAME = "slotcore.dll"
elif sys.platform == "darwin":
    LIBNAME = "libslotcore.dylib"
else:
    LIBNAME = "libslotcore.so"
LIBPATH = os.path.join(CDIR, LIBNAME)


class SSParams(C.Structure):
    _fields_ = [(n, C.c_double) for n in ("fs", "window_s", "stable_s", "after_s", "settle_s", "ref_tau_s", "var_k",
                                         "shift_h", "accept_nsig", "band_frac", "abs_sd_gate")] + [
        ("recount_n", C.c_int32), ("abs_interval_s", C.c_double), ("fault_missing_n", C.c_int32),
        ("fault_repeat_n", C.c_int32), ("fault_neg_frac", C.c_double), ("overload_hold_s", C.c_double),
        ("misplace_kmax", C.c_int32), ("unknown_hold_s", C.c_double), ("add_hold_k", C.c_int32), ("add_hold_s", C.c_double),
        ("capacity_g", C.c_double), ("reorder_level", C.c_int32),
        ("mu_min", C.c_double), ("fault_confirm_n", C.c_int32), ("busy_alert_s", C.c_double)]


class SSCal(C.Structure):
    _fields_ = [(n, C.c_double) for n in ("tare_counts", "K_hat", "var_idle", "sigma_m", "sigma_w", "mu_hat",
                                         "sigma_hat", "p")]


class SSOther(C.Structure):
    _fields_ = [("pid", C.c_int32), ("mu", C.c_double), ("sigma", C.c_double)]


class SSEvent(C.Structure):
    _fields_ = [("t_onset", C.c_double), ("t_settled", C.c_double), ("t_emit", C.c_double), ("delta", C.c_double),
                ("k", C.c_int32), ("residual", C.c_double), ("status", C.c_int32), ("count", C.c_int32),
                ("flags", C.c_int32)]


class SSAlert(C.Structure):
    _fields_ = [("t", C.c_double), ("code", C.c_int32), ("a", C.c_double), ("b", C.c_double)]


class SSOffset(C.Structure):
    _fields_ = [("mass", C.c_double), ("sd", C.c_double), ("kind", C.c_int32), ("pid", C.c_int32),
                ("t_added", C.c_double), ("alerted", C.c_int32)]


class SSNvs(C.Structure):
    _fields_ = [("count", C.c_int32), ("uncertain", C.c_int32), ("tare", C.c_double), ("ref", C.c_double),
                ("n_offsets", C.c_int32), ("offsets", SSOffset * 16), ("rebase", C.c_int32)]


def build(force=False):
    if os.path.exists(LIBPATH) and not force:
        src_t = max(os.path.getmtime(os.path.join(CDIR, f)) for f in ("slotcore.cpp", "slotcore.h", "capi.cpp"))
        if os.path.getmtime(LIBPATH) >= src_t:
            return LIBPATH
    cxx = os.environ.get("CXX") or shutil.which("g++") or shutil.which("clang++")
    if not cxx:
        raise RuntimeError("No C++ compiler found (g++ or clang++). Use engine='py' or install a compiler.")
    flags = ["-O2", "-std=c++11", "-ffp-contract=off", "-fno-fast-math"]
    if sys.platform.startswith("win"):
        flags += ["-shared", "-static-libgcc", "-static-libstdc++"]
    elif sys.platform == "darwin":
        flags += ["-dynamiclib", "-fPIC"]
    else:
        flags += ["-shared", "-fPIC"]
    cmd = [cxx] + flags + ["-o", LIBPATH, os.path.join(CDIR, "slotcore.cpp"), os.path.join(CDIR, "capi.cpp")]
    subprocess.check_call(cmd)
    return LIBPATH


_lib = None


def lib():
    global _lib
    if _lib is None:
        build()
        L = C.CDLL(LIBPATH)
        L.ss_create.restype = C.c_void_p
        L.ss_create.argtypes = [C.POINTER(SSParams), C.POINTER(SSCal), C.POINTER(SSOther), C.c_int, C.c_int32,
                                C.POINTER(SSNvs)]
        L.ss_destroy.argtypes = [C.c_void_p]
        L.ss_process.restype = C.c_int
        L.ss_process.argtypes = [C.c_void_p, C.POINTER(C.c_double), C.POINTER(C.c_int32), C.POINTER(C.c_uint8),
                                 C.c_int64, C.POINTER(SSEvent), C.c_int32, C.POINTER(C.c_int32),
                                 C.POINTER(SSAlert), C.c_int32, C.POINTER(C.c_int32)]
        L.ss_get_nvs.argtypes = [C.c_void_p, C.POINTER(SSNvs)]
        for f in ("ss_get_count", "ss_get_uncertain", "ss_get_state"):
            getattr(L, f).argtypes = [C.c_void_p]
            getattr(L, f).restype = C.c_int32
        L.ss_get_mean.argtypes = [C.c_void_p]
        L.ss_get_mean.restype = C.c_double
        L.ss_confirm_empty.argtypes = [C.c_void_p, C.c_double]
        L.ss_set_count.argtypes = [C.c_void_p, C.c_double, C.c_int32]
        L.ss_set_count.restype = C.c_int32
        _lib = L
    return _lib


class CCore:
    """Same surface as core.slotcore.SlotCore (process/events/alerts/nvs)."""

    def __init__(self, P, cal, others=(), initial_count=0, restore=None):
        L = lib()
        self._P = SSParams(**{k: P[k] for k, _ in SSParams._fields_})
        self._cal = SSCal(**{k: cal[k] for k, _ in SSCal._fields_})
        others = list(others)[:8]
        arr = (SSOther * max(1, len(others)))(*[SSOther(int(a), float(b), float(c)) for a, b, c in others])
        self._others = arr
        nv = None
        if restore is not None:
            nv = SSNvs(int(restore["count"]), int(bool(restore["uncertain"])), float(restore["tare"]),
                       float(restore["ref"]), len(restore["offsets"]))
            for i, o in enumerate(restore["offsets"][:16]):
                nv.offsets[i] = SSOffset(float(o[0]), float(o[1]), int(o[2]), int(o[3]), -1.0,
                                         int(o[5]) if len(o) > 5 else 1)
            nv.rebase = int(restore.get("rebase", 0))
            self._nv = nv
        self.h = L.ss_create(C.byref(self._P), C.byref(self._cal), arr, len(others), int(initial_count),
                             C.byref(nv) if nv is not None else None)
        if not self.h:
            raise ValueError("C++ core refused the settings: window longer than SS_MAX_WINDOW samples")
        self.events, self.alerts = [], []

    def __del__(self):
        try:
            if getattr(self, "h", None):
                lib().ss_destroy(self.h)
        except Exception:
            pass

    def run(self, t, raw, valid=None, ev_cap=100000, al_cap=100000):
        L = lib()
        t = np.ascontiguousarray(t, dtype=np.float64)
        raw = np.ascontiguousarray(raw, dtype=np.int32)
        vptr = None
        if valid is not None:
            valid = np.ascontiguousarray(valid, dtype=np.uint8)
            vptr = valid.ctypes.data_as(C.POINTER(C.c_uint8))
        evs = (SSEvent * ev_cap)()
        als = (SSAlert * al_cap)()
        ne, na = C.c_int32(0), C.c_int32(0)
        rc = L.ss_process(self.h, t.ctypes.data_as(C.POINTER(C.c_double)), raw.ctypes.data_as(C.POINTER(C.c_int32)),
                          vptr, len(raw), evs, ev_cap, C.byref(ne), als, al_cap, C.byref(na))
        if rc != 0:
            raise RuntimeError("output buffer overflow")
        for i in range(ne.value):
            e = evs[i]
            self.events.append((e.t_onset, e.t_settled, e.t_emit, e.delta, e.k, e.residual, e.status, e.count,
                                e.flags))
        for i in range(na.value):
            a = als[i]
            self.alerts.append((a.t, a.code, a.a, a.b))
        return self

    def process(self, t, raw, valid=True):
        self.run(np.array([t]), np.array([raw]), np.array([valid]), ev_cap=64, al_cap=64)

    @property
    def count(self):
        return lib().ss_get_count(self.h)

    @property
    def uncertain(self):
        return bool(lib().ss_get_uncertain(self.h))

    @property
    def state(self):
        return lib().ss_get_state(self.h)

    @property
    def mean(self):
        return lib().ss_get_mean(self.h)

    @property
    def nvs(self):
        nv = SSNvs()
        lib().ss_get_nvs(self.h, C.byref(nv))
        return {"count": nv.count, "uncertain": bool(nv.uncertain), "tare": nv.tare, "ref": nv.ref,
                "offsets": [[nv.offsets[i].mass, nv.offsets[i].sd, nv.offsets[i].kind, nv.offsets[i].pid,
                             nv.offsets[i].t_added, nv.offsets[i].alerted]
                            for i in range(nv.n_offsets)], "rebase": nv.rebase}

    def confirm_empty(self, t):
        lib().ss_confirm_empty(self.h, t)

    def set_count(self, t, n):
        return bool(lib().ss_set_count(self.h, t, int(n)))


def run(P, cal, others, initial_count, t, raw, valid):
    c = CCore(P, cal, others, initial_count).run(t, raw, valid)
    return {"events": c.events, "alerts": c.alerts, "final_count": c.count}

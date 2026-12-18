"""Figures for the report and the presentation (results/figures/*.png).

    python -m experiments.figures
"""
from __future__ import annotations

import json
import math
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from core.setup_checks import abs_count_nmax  # noqa: E402
from sim.config import load_params  # noqa: E402

SM = float(load_params()["evaluation.sigma_m_typical_g"])   # typical measured sigma_m (theory curves only)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "results")
FIG = os.path.join(RES, "figures")
# reference palette (dataviz skill): series slots, chrome, status
S1, S2, S3 = "#257de0", "#f47230", "#00b894"
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
GOOD, CRIT = "#0aac23", "#dc3c3d"
SEQ = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]

plt.rcParams.update({
    "font.family": "sans-serif", "font.sans-serif": ["DejaVu Sans", "Arial", "Helvetica"], "font.size": 10,
    "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2, "axes.titlecolor": INK,
    "axes.titlesize": 11, "axes.titleweight": "bold", "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.spines.top": False, "axes.spines.right": False, "axes.axisbelow": True, "legend.frameon": False,
    "figure.dpi": 100, "savefig.dpi": 200, "savefig.bbox": "tight",
})


def load(name):
    p = os.path.join(RES, "mc", name)
    return json.load(open(p)) if os.path.exists(p) else None


PREFIX = [""]


def save(fig, name):
    os.makedirs(FIG, exist_ok=True)
    name = PREFIX[0] + name
    fig.savefig(os.path.join(FIG, name), facecolor="white")
    plt.close(fig)
    print("figure", name)


def ci_err(v, scale=1.0):
    return [[max(0.0, (v[0] - v[1]) * scale)], [max(0.0, (v[2] - v[0]) * scale)]]


def fig_targets():
    nom, s4 = load("nominal.json"), load("shelf4.json")
    if not nom:
        return
    conds = [("1 slot", nom["agg"])] + ([("4 slots", s4["agg"])] if s4 else [])
    panels = [("Single-item k correct", "single_k_correct", 100, "%", 98, "lower CI bound must be ≥ 98%"),
              ("Displayed quantity correct", "time_correct", 100, "%", 98, "lower CI bound must be ≥ 98%"),
              ("Update delay, 95th pct", "delay_p95_single", 1, "s", 3, "upper CI bound must be < 3 s"),
              ("False alerts per slot-day", "false_alerts_total", 1, "", 1, "upper CI bound must be < 1")]
    fig, axs = plt.subplots(1, 4, figsize=(13, 3.0))
    for ax, (title, key, sc, unit, tgt, rule) in zip(axs, panels):
        for i, (lab, agg) in enumerate(conds):
            v = agg[key]
            two = key == "delay_p95_single" and "delay_p95_display" in agg
            ax.errorbar([i], [v[0] * sc], yerr=ci_err(v, sc), fmt="o", color=S1, ms=7, capsize=5, lw=2)
            if two:
                ax.annotate(f"{v[0]:.2f}s", (i, v[0]), xytext=(10, 0), textcoords="offset points",
                            va="center", color=S1, fontsize="medium")
                d = agg["delay_p95_display"]
                ax.errorbar([i], [d[0]], yerr=ci_err(d), fmt="s", color=S2, ms=7, capsize=5, lw=2)
                ax.annotate(f"{d[0]:.2f}s", (i, d[0]), xytext=(10, 0), textcoords="offset points",
                            va="center", color=S2, fontsize="medium")
            else:
                ax.annotate(f"{v[0]*sc:.2f}{unit}", (i, v[0] * sc), xytext=(10, 0), textcoords="offset points",
                            va="center", color=INK, fontsize="medium")
        ax.axhline(tgt, color=CRIT, lw=1.2)
        ax.text(-0.55, tgt, " target", color=CRIT, va="bottom", ha="left", fontsize="small")
        ax.set_xticks(range(len(conds)), [c[0] for c in conds])
        ax.set_xlim(-0.6, len(conds) - 0.4)
        ax.set_title(title, loc="left")
        ax.set_xlabel(rule, fontsize="small")
        if key == "false_alerts_total":
            ax.set_ylim(0, 1.2)
        elif key == "delay_p95_single":
            ax.set_ylim(2.5, 3.8)
            if "delay_p95_display" in conds[0][1]:
                ax.set_xlabel("upper CI bound must be < 3 s\n■ on screen   ● in the core", fontsize="small")
        else:
            ax.set_ylim(97, 100.2)
    fig.suptitle("Pass targets under the nominal condition (test seeds, 95% CIs)", x=0.01, ha="left", fontweight="bold")
    fig.tight_layout()
    save(fig, "targets.png")


def fig_tradeoff():
    p = os.path.join(RES, "tuning.json")
    if not os.path.exists(p):
        return
    t = json.load(open(p))
    rows, ch = t["rows"], t["chosen"]
    fig, ax = plt.subplots(figsize=(6.8, 4.2))
    x = [r["delay_p95"] for r in rows]
    y = [r["single"] * 100 for r in rows]
    ax.scatter(x, y, s=36, color=S1, edgecolor="white", linewidth=1.2, zorder=3)
    ax.scatter([ch["delay_p95"]], [ch["single"] * 100], s=120, facecolor="none", edgecolor=INK, linewidth=2, zorder=4)
    o = ch["overrides"]
    ax.annotate(f"chosen: W={o['core.window_s']} s, T_stable={o['core.stable_s']} s,\nT_after={o['core.after_s']} s, var_k={o['core.var_k']}",
                (ch["delay_p95"], ch["single"] * 100), xytext=(-250, -6), textcoords="offset points", fontsize="small", color=INK,
                arrowprops=dict(arrowstyle="-", color=INK2))
    ax.axvline(3.0, color=CRIT, lw=1.2)
    ax.axhline(98.0, color=CRIT, lw=1.2)
    ax.text(3.0, ax.get_ylim()[0], " delay target", color=CRIT, fontsize="small", va="bottom")
    ax.text(ax.get_xlim()[0], 98.0, " accuracy target", color=CRIT, fontsize="small", va="bottom")
    ax.set_xlabel("Update delay, 95th percentile (s)")
    ax.set_ylabel("Single-item k correct (%)")
    ax.set_title("Each dot is one tuning setting",
                 loc="left", fontsize="medium")
    save(fig, "tradeoff.png")


def fig_sweeps():
    sw, nom = load("sweeps.json"), load("nominal.json")
    if not sw or not nom:
        return
    nomv = {"sigma_x": 1.0, "gamma": 2.0, "mu": 30, "stock": 20, "temp": "cycle", "capacity": 5000,
            "excitation": "A", "noise_mode": "white", "rate": 10}
    labels = {"sigma_x": "Extra noise σx (g)", "gamma": "Item weight spread γ (%)", "mu": "Item weight μ (g)",
              "stock": "Stock level (items)", "temp": "Temperature profile", "capacity": "Load-cell capacity (g)",
              "excitation": "Excitation option", "noise_mode": "Noise type", "rate": "Sample rate (SPS)"}
    keys = [k for k in labels if k in sw]
    fig, axs = plt.subplots(3, 3, figsize=(13, 9))
    for ax, k in zip(axs.flat, keys):
        pts = [(nomv[k], nom["agg"])] + [(r["value"], r["agg"]) for r in sw[k]]
        numeric = all(isinstance(v, (int, float)) for v, _ in pts)
        if numeric:
            pts.sort(key=lambda z: z[0])
        xs = list(range(len(pts)))
        for metric, col, lab in (("single_k_correct", S1, "single-item k correct"), ("time_correct", S2, "quantity correct (time share)")):
            y = [a[metric][0] * 100 for _, a in pts]
            lo = [a[metric][0] * 100 - a[metric][1] * 100 for _, a in pts]
            hi = [a[metric][2] * 100 - a[metric][0] * 100 for _, a in pts]
            ax.errorbar(xs, y, yerr=[lo, hi], fmt="o-", color=col, ms=5, lw=2, capsize=3, label=lab)
        ax.axhline(98, color=CRIT, lw=1)
        ax.set_xticks(xs, [str(v) for v, _ in pts])
        for i, (v, _) in enumerate(pts):
            if v == nomv[k]:
                ax.get_xticklabels()[i].set_fontweight("bold")
        ax.set_title(labels[k], loc="left")
        ymin = min(min(a["single_k_correct"][1], a["time_correct"][1]) for _, a in pts) * 100
        ax.set_ylim(max(0, min(96, ymin - 1)), 100.5)
        ax.set_ylabel("%")
    axs.flat[0].legend(loc="lower left", fontsize=8)
    for ax in list(axs.flat)[len(keys):]:
        ax.axis("off")
    fig.suptitle("Sensitivity sweeps (1,000 test-seed days per point; nominal value in bold; red line = 98% target)",
                 x=0.01, ha="left", fontweight="bold")
    fig.tight_layout()
    save(fig, "sweeps_accuracy.png")
    # delay and false alerts
    fig, axs = plt.subplots(3, 3, figsize=(13, 9))
    for ax, k in zip(axs.flat, keys):
        pts = [(nomv[k], nom["agg"])] + [(r["value"], r["agg"]) for r in sw[k]]
        if all(isinstance(v, (int, float)) for v, _ in pts):
            pts.sort(key=lambda z: z[0])
        xs = list(range(len(pts)))
        y = [a["delay_p95_single"][0] for _, a in pts]
        ax.plot(xs, y, "o-", color=S1, lw=2, ms=5, label="p95 update delay (s)")
        f = [a["false_alerts_total"][0] for _, a in pts]
        ax.plot(xs, f, "s-", color=S2, lw=2, ms=5, label="false alerts / slot-day")
        ax.axhline(3, color=CRIT, lw=1)
        ax.axhline(1, color=CRIT, lw=1)
        ax.set_xticks(xs, [str(v) for v, _ in pts])
        ax.set_title(labels[k], loc="left")
        ax.set_ylim(0, max(3.5, max(y + f) * 1.1))
    axs.flat[0].legend(loc="center left", fontsize=8)
    for ax in list(axs.flat)[len(keys):]:
        ax.axis("off")
    fig.suptitle("Sweeps: delay and false alerts (red lines = targets 3 s and 1 per day)", x=0.01, ha="left", fontweight="bold")
    fig.tight_layout()
    save(fig, "sweeps_delay_alerts.png")


def fig_heatmap():
    g = load("grid.json")
    if not g:
        return
    mus = sorted({c["mu"] for c in g["cells"]})
    gs = sorted({c["gamma"] for c in g["cells"]})
    M = np.full((len(gs), len(mus)), np.nan)
    for c in g["cells"]:
        M[gs.index(c["gamma"]), mus.index(c["mu"])] = c["agg"]["single_k_correct"][0] * 100
    fig, ax = plt.subplots(figsize=(6.5, 4))
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("seq", SEQ)
    im = ax.imshow(M, cmap=cmap, vmin=95, vmax=100, aspect="auto", origin="lower")
    for i in range(len(gs)):
        for j in range(len(mus)):
            v = M[i, j]
            ax.text(j, i, f"{v:.1f}", ha="center", va="center", color="white" if v > 98.6 else INK, fontsize=9)
    ax.set_xticks(range(len(mus)), [f"{m} g" for m in mus])
    ax.set_yticks(range(len(gs)), [f"{x}%" for x in gs])
    ax.set_xlabel("Item weight μ")
    ax.set_ylabel("Weight spread γ = σ/μ")
    ax.grid(False)
    cb = fig.colorbar(im, ax=ax)
    cb.set_label("single-item k correct (%)")
    ax.set_title(f"Event counting accuracy over item weight and spread ({g['runs_per_cell']} days per cell)", loc="left", fontsize=10)
    save(fig, "heatmap_mu_gamma.png")


def fig_abs():
    a = load("abs_counting.json")
    if not a:
        return
    cells = a["cells"]
    gs = sorted({c["gamma"] for c in cells})
    ns = sorted({c["n"] for c in cells})
    fig, axs = plt.subplots(1, 2, figsize=(13, 4.4), gridspec_kw={"width_ratios": [1.15, 1]})
    ax = axs[0]
    M = np.full((len(gs), len(ns)), np.nan)
    for c in cells:
        M[gs.index(c["gamma"]), ns.index(c["n"])] = c["correct"] / c["reps"] * 100
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("seq", SEQ)
    im = ax.imshow(M, cmap=cmap, vmin=40, vmax=100, aspect="auto", origin="lower")
    for i in range(len(gs)):
        for j in range(len(ns)):
            ax.text(j, i, f"{M[i, j]:.0f}", ha="center", va="center", color="white" if M[i, j] > 75 else INK, fontsize=8.5)
    # Steiner-MacKay bound: largest n with predicted SD < 0.19 (99.15% correct after rounding)
    # staircase on cell edges: cells left of the line have predicted SD < 0.19
    bx, by = [], []
    for i, g in enumerate(gs):
        nmax = abs_count_nmax(g / 100, 25, SM, float(a["mu_g"]))
        edge = sum(1 for n_ in ns if n_ <= nmax) - 0.5
        bx += [edge, edge]
        by += [i - 0.5, i + 0.5]
    ax.plot(bx, by, color=S2, lw=3, label="Steiner–MacKay bound (predicted SD = 0.19 item)")
    ax.set_xticks(range(len(ns)), ns)
    ax.set_yticks(range(len(gs)), [f"{g}%" for g in gs])
    ax.set_xlabel("Items on the plate (stock level n)")
    ax.set_ylabel("Weight spread γ")
    ax.grid(False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.16), fontsize=8.5)
    fig.colorbar(im, ax=ax).set_label("absolute count correct (%)")
    ax.set_title("Safe range of ABSOLUTE counting (total weight ÷ μ̂)", loc="left")
    ax = axs[1]
    for g, col in zip([1.0, 2.0, 5.0], [S1, S2, S3]):
        cs = sorted([c for c in cells if c["gamma"] == g], key=lambda c: c["n"])
        ax.plot([c["n"] for c in cs], [c["emp_sd"] for c in cs], "o", color=col, ms=6, label=f"γ={g}% simulated")
        nn = np.linspace(1, max(ns), 200)
        th = [np.sqrt(n * (g / 100) ** 2 * (1 + n / 25) + 2 * (SM / a["mu_g"]) ** 2) for n in nn]
        ax.plot(nn, th, "-", color=col, lw=2, label=f"γ={g}% Steiner–MacKay")
    ax.axhline(0.19, color=CRIT, lw=1.2)
    ax.text(max(ns), 0.19, "0.19 item gate ", color=CRIT, ha="right", va="bottom", fontsize=8)
    ax.set_xlabel("Items on the plate (n)")
    ax.set_ylabel("SD of absolute count (items)")
    ax.set_title("Simulated SD vs the Steiner–MacKay prediction", loc="left")
    ax.legend(fontsize=7.5, ncol=2)
    ax.set_ylim(0, 1.6)
    fig.tight_layout()
    save(fig, "abs_counting.png")


def fig_delay():
    nom = load("nominal.json")
    if not nom:
        return
    d = np.array(nom["delays_single"])
    fig, ax = plt.subplots(figsize=(6.8, 3.4))
    ax.hist(d, bins=np.arange(1.5, 6.01, 0.1), color=S1, rwidth=0.85)
    p95 = np.quantile(d, 0.95)
    ax.axvline(p95, color=INK, lw=1.5)
    ax.text(p95, ax.get_ylim()[1] * 0.92, f"  p95 = {p95:.2f} s", color=INK, fontsize=9)
    ax.axvline(3.0, color=CRIT, lw=1.2)
    ax.text(3.0, ax.get_ylim()[1] * 0.75, "  target 3 s", color=CRIT, fontsize=9)
    ax.set_xlabel("Seconds from the item settling to the dashboard update")
    ax.set_ylabel("single-item events")
    ax.set_title(f"Update delay, nominal condition (n = {len(d):,})", loc="left")
    ax.set_xlim(1.5, 6)
    save(fig, "delay_hist.png")


def fig_abs_heat_only():
    """Deck version: the safe-range heat map alone, large enough to read on a slide."""
    a = load("abs_counting.json")
    if not a:
        return
    cells = a["cells"]
    gs = sorted({c["gamma"] for c in cells})
    ns = sorted({c["n"] for c in cells})
    M = np.full((len(gs), len(ns)), np.nan)
    for c in cells:
        M[gs.index(c["gamma"]), ns.index(c["n"])] = c["correct"] / c["reps"] * 100
    from matplotlib.colors import LinearSegmentedColormap
    fig, ax = plt.subplots(figsize=(11, 4.2))
    im = ax.imshow(M, cmap=LinearSegmentedColormap.from_list("seq", SEQ), vmin=40, vmax=100, aspect="auto", origin="lower")
    for i in range(len(gs)):
        for j in range(len(ns)):
            ax.text(j, i, f"{M[i, j]:.0f}%", ha="center", va="center", color="white" if M[i, j] > 75 else INK)
    bx, by = [], []
    for i, g in enumerate(gs):
        edge = sum(1 for n_ in ns if n_ <= abs_count_nmax(g / 100, 25, SM, float(a["mu_g"]))) - 0.5
        bx += [edge, edge]
        by += [i - 0.5, i + 0.5]
    ax.plot(bx, by, color=S2, lw=3.5)
    ax.set_xticks(range(len(ns)), ns)
    ax.set_yticks(range(len(gs)), [f"{g}%" for g in gs])
    ax.set_xlabel("Boxes on the plate")
    ax.set_ylabel("Weight spread γ")
    ax.grid(False)
    fig.colorbar(im, ax=ax, pad=0.015).set_label("total-weight count right")
    save(fig, "abs_heat.png")


# ---------------------------------------------------------------- camera study

S4 = "#f2a600"
SYS = [("Weight only", S1), ("Camera only, half the boxes in view", S2), ("Camera only, every box in view", S4),
       ("Weight + camera", S3)]


def _cam_systems(cs):
    from experiments.camera_study import ALL_VISIBLE
    nom = cs["by_setting"][0]
    return [cs["W"], nom["C"], cs["by_setting"][ALL_VISIBLE]["C"], nom["F"]]


def fig_camera_compare():
    cs = load("camera_study.json")
    if not cs:
        return
    aggs = _cam_systems(cs)
    panels = [("Quantity right", "time_correct", 100, "% of the time"),
              ("End-of-day count right", "end_of_day_correct", 100, "% of slot-days"),
              ("Wrong boxes caught", "misplace", 100, "% of misplacements"),
              ("False alerts", "false_alerts_total", 1, "per slot per day")]
    fig, axs = plt.subplots(1, 4, figsize=(15, 3.8))
    for ax, (title, key, sc, unit) in zip(axs, panels):
        for i, ((name, col), a) in enumerate(zip(SYS, aggs)):
            v = a[key]
            ax.barh([i], [v[0] * sc], color=col, height=0.62)
            ax.errorbar([v[0] * sc], [i], xerr=[[max(0.0, (v[0] - v[1]) * sc)], [max(0.0, (v[2] - v[0]) * sc)]], color=INK, capsize=3, lw=1)
            ax.text(v[2] * sc, i, f"  {v[0]*sc:.1f}" if sc == 100 else f"  {v[0]:.2f}", va="center", fontsize="small", color=INK)
        ax.set_yticks(range(4), [n for n, _ in SYS] if ax is axs[0] else [""] * 4)
        ax.invert_yaxis()
        ax.set_title(title, loc="left")
        ax.set_xlabel(unit, fontsize="small")
        ax.grid(axis="y", visible=False)
        if sc == 100:
            ax.set_xlim(0, 112)
    fig.suptitle(f"Same {cs['n_days']:,} simulated 4-slot days, three ways of counting "
                 f"(seeds {cs['seeds'][0]:,}-{cs['seeds'][1]:,}, 95% CIs)",
                 x=0.01, ha="left", fontweight="bold")
    fig.tight_layout()
    save(fig, "camera_compare.png")


def fig_camera_sweep():
    cs = load("camera_study.json")
    if not cs:
        return
    from experiments.camera_study import PID, SEEN
    fig, axs = plt.subplots(1, 2, figsize=(12, 4.2))
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("seq", SEQ)
    for ax, sys_, title in ((axs[0], "C", "Camera only (half the boxes in view)"), (axs[1], "F", "Weight + camera")):
        M = np.full((len(SEEN), len(PID)), np.nan)
        for r in cs["by_setting"][1:1 + len(SEEN) * len(PID)]:
            st = r["setting"]
            M[SEEN.index(st["p_item_seen"]), PID.index(st["p_id"])] = r[sys_]["time_correct"][0] * 100
        lo = 0 if sys_ == "C" else 95
        im = ax.imshow(M, cmap=cmap, vmin=lo, vmax=100, aspect="auto", origin="lower")
        for i in range(len(SEEN)):
            for j in range(len(PID)):
                ax.text(j, i, f"{M[i, j]:.1f}%", ha="center", va="center",
                        color="white" if M[i, j] > lo + 0.6 * (100 - lo) else INK)
        ax.set_xticks(range(len(PID)), [f"{x:.0%}" for x in PID])
        ax.set_yticks(range(len(SEEN)), [f"{x:.0%}" for x in SEEN])
        ax.set_xlabel("Camera names the product right")
        ax.set_ylabel("Box visible as it moves")
        ax.grid(False)
        ax.set_title(title + ": quantity shown correctly", loc="left", fontsize="medium")
        fig.colorbar(im, ax=ax, pad=0.02)
    fig.tight_layout()
    save(fig, "camera_sweep.png")


def fig_blind_spots():
    cs = load("camera_study.json")
    if not cs:
        return
    bs = cs["blind_spots"]
    names = list(bs)
    fig, ax = plt.subplots(figsize=(11, 4.6))
    w = 0.26
    for j, (key, lab, col) in enumerate((("W", "Weight only", S1), ("C", "Camera only", S2), ("F", "Weight + camera", S3))):
        y = np.arange(len(names)) + (j - 1) * w
        vals = [bs[n][key] * 100 for n in names]
        ax.barh(y, vals, height=w * 0.9, color=col, label=lab)
        for yy, v in zip(y, vals):
            ax.text(v + 1, yy, f"{v:.0f}%", va="center", fontsize="x-small", color=INK)
    ax.set_yticks(range(len(names)), names)
    ax.invert_yaxis()
    ax.set_xlim(0, 112)
    ax.set_xlabel(f"handled correctly (% of {bs[names[0]]['n']} runs each)")
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.01), ncol=3, fontsize="small")
    ax.grid(axis="y", visible=False)
    save(fig, "blind_spots.png")


def fig_dates():
    md = load("multiday.json")
    if not md or "dates" not in md.get("nominal", {}):
        return
    d = md["nominal"]["dates"]
    names = list(d)
    n_days = md["days"]
    fig, axs = plt.subplots(1, 2, figsize=(13, 3.9))
    for ax, key, title in ((axs[0], "right_date", f"Boxes with the right expiry date, day {n_days}"),
                           (axs[1], "earliest_right", f"Earliest expiry right (no unknown boxes), day {n_days}")):
        for i, n in enumerate(names):
            v = d[n][-1][key]
            v1 = d[n][0][key]
            col = S3 if "camera" in n else S1
            ax.barh([i], [v[0] * 100], color=col, height=0.6)
            ax.errorbar([v[0] * 100], [i], xerr=[[max(0.0, (v[0] - v[1]) * 100)], [max(0.0, (v[2] - v[0]) * 100)]], color=INK, capsize=3, lw=1)
            ax.plot([v1[0] * 100], [i], marker="|", ms=14, mew=2, color=INK2)
            ax.text(max(v[2], v1[0]) * 100 + 1, i, f"{v[0]*100:.1f}%", va="center", fontsize="small", color=INK)
        ax.set_yticks(range(len(names)), names if ax is axs[0] else [""] * len(names))
        ax.invert_yaxis()
        ax.set_xlim(0, 110)
        ax.set_title(title, loc="left", fontsize="medium")
        ax.set_xlabel("% of hourly checks (grey tick: day 1)", fontsize="small")
        ax.grid(axis="y", visible=False)
    fig.tight_layout()
    save(fig, "dates.png")


def fig_multiday():
    md = load("multiday.json")
    if not md:
        return
    days = np.arange(1, md["days"] + 1)
    series = [("Weight only, half the misplaced boxes stay", md["nominal"]["W"], S1, "o"),
              ("Weight + camera, same shelves", md["nominal"]["F"], S3, "s"),
              ("Weight only, every misplaced box taken back", md["all_fixed"]["W"], S2, "^"),
              ("Weight only, 1 slot, no misplacements", md["one_slot"]["W"], "#f2a600", "D")]
    fig, ax = plt.subplots(figsize=(10, 4.6))
    ends = []
    for lab, rows, col, mk in series:
        y = np.array([r["time_correct"][0] for r in rows]) * 100
        lo = np.array([r["time_correct"][1] for r in rows]) * 100
        hi = np.array([r["time_correct"][2] for r in rows]) * 100
        ax.fill_between(days, lo, hi, color=col, alpha=0.15, lw=0)
        ax.plot(days, y, marker=mk, color=col, lw=2, ms=6)
        ends.append([y[-1], y[-1], lab, col])
    # end labels, pushed apart so they do not overlap
    ends.sort(key=lambda e: -e[0])
    gap = 1.25
    for i in range(1, len(ends)):
        ends[i][1] = min(ends[i][1], ends[i - 1][1] - gap)
    for yv, yl, lab, col in ends:
        ax.annotate(f"{yv:.1f}%  {lab}", (days[-1], yv), xytext=(days[-1] + 0.12, yl), textcoords="data",
                    va="center", color=col, fontsize="small", fontweight="bold", annotation_clip=False)
    ax.axhline(98, color=CRIT, lw=1.2)
    ax.text(2.5, 97.85, "target 98%", color=CRIT, fontsize="small", va="top", ha="center")
    ax.set_xticks(days, [f"Day {d}" for d in days])
    ax.set_xlim(0.8, md["days"] + 0.2)
    lo_all = min(min(r["time_correct"][1] for r in s[1]) for s in series) * 100
    ax.set_ylim(min(80, math.floor(lo_all) - 1), 100.5)
    ax.set_ylabel("quantity shown correctly (%)")
    ax.set_title(f"Five opening days in a row, one calibration, nobody acts on alerts ({md['shelves_per_variant']} shelves per line)",
                 loc="left")
    save(fig, "multiday.png")


def fig_camera_controls():
    cs = load("camera_study.json")
    if not cs or "controls" not in cs:
        return
    c = cs["controls"]
    rows = [("Weight + camera (full)", cs["by_setting"][0]["F"], S3),
            ("… camera sees hands only, no boxes", c["hand_only"], S3),
            ("… camera recognises no products", c["no_recog"], S3),
            ("… camera worse than the fusion assumes", c["mismatch"], S3),
            ("Weight only", cs["W"], S1),
            ("Camera only, every box in view, 10 s snapshots", c["cam_fast"], S2)]
    fig, axs = plt.subplots(1, 2, figsize=(13, 3.6))
    for ax, key, title in ((axs[0], "time_correct", "Quantity shown correctly"), (axs[1], "misplace", "Wrong-product boxes caught")):
        for i, (lab, a, col) in enumerate(rows):
            v = a[key]
            ax.barh([i], [v[0] * 100], color=col, height=0.6)
            ax.errorbar([v[0] * 100], [i], xerr=[[max(0.0, (v[0] - v[1]) * 100)], [max(0.0, (v[2] - v[0]) * 100)]], color=INK, capsize=3, lw=1)
            ax.text(v[2] * 100 + 0.3, i, f"{v[0]*100:.1f}%", va="center", fontsize="small", color=INK)
        ax.set_yticks(range(len(rows)), [r[0] for r in rows] if ax is axs[0] else [""] * len(rows))
        ax.invert_yaxis()
        ax.set_xlim(80 if key == "time_correct" else 0, 101.5 if key == "time_correct" else 112)
        ax.set_title(title, loc="left", fontsize="medium")
        ax.set_xlabel("%", fontsize="small")
        ax.grid(axis="y", visible=False)
    fig.tight_layout()
    save(fig, "camera_controls.png")


def deck():
    """Larger-type versions of three figures for the slide deck (results/figures/deck_*.png)."""
    PREFIX[0] = "deck_"
    with plt.rc_context({"font.size": 14, "axes.titlesize": 15, "xtick.labelsize": 13, "ytick.labelsize": 13,
                         "axes.labelsize": 14, "legend.fontsize": 13}):
        fig_targets()
        fig_tradeoff()
        fig_abs_heat_only()
        fig_camera_compare()
        fig_blind_spots()
        fig_dates()
        fig_multiday()
        fig_camera_controls()
    PREFIX[0] = ""


def main():
    deck()
    fig_targets()
    fig_tradeoff()
    fig_sweeps()
    fig_heatmap()
    fig_abs()
    fig_delay()
    fig_camera_compare()
    fig_camera_sweep()
    fig_blind_spots()
    fig_dates()
    fig_multiday()
    fig_camera_controls()


if __name__ == "__main__":
    main()

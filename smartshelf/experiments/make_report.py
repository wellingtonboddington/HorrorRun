"""Builds results/REPORT.md from the stored results (no simulation is run here).

    python -m experiments.make_report
"""
from __future__ import annotations

import json
import os

from sim.config import derived_table, load_params, load_table

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "results")


def J(*p):
    f = os.path.join(RES, *p)
    return json.load(open(f)) if os.path.exists(f) else None


def pct(v):
    return f"{v[0]*100:.2f}% [{v[1]*100:.2f}, {v[2]*100:.2f}]"


def num(v, d=3):
    return f"{v[0]:.{d}f} [{v[1]:.{d}f}, {v[2]:.{d}f}]"


def yes(b):
    return "**PASS**" if b else "**FAIL**"


def targets_table(agg):
    p = agg["passes"]
    return "\n".join([
        "| Target (spec 9.3) | Result, 95% CI | Bound used | Verdict |",
        "|---|---|---|---|",
        f"| Correct k in ≥ 98% of single-item events | {pct(agg['single_k_correct'])} (n = {agg['single_events']:,}) | lower | {yes(p['single_k_correct>=98%'])} |",
        f"| Displayed quantity correct ≥ 98% of the time | {pct(agg['time_correct'])} | lower | {yes(p['time_correct>=98%'])} |",
        f"| Update delay < 3 s (95th percentile), inside the core, single-box events | {num(agg['delay_p95_single'], 2)} s | upper | {yes(p['delay_p95<3s'])} |",
    ] + ([
        f"| … the same, **on the dashboard screen** (it polls every 0.7 s) | {num(agg['delay_p95_display'], 2)} s | upper | {yes(p['delay_p95<3s on screen'])} |",
        f"| … every update, multi-box changes included (they wait 4 s more by design) | {num(agg['delay_p95_all'], 2)} s | upper | {yes(agg['delay_p95_all'][2] < 3.0)} |",
    ] if "delay_p95_display" in agg else []) + [
        f"| Fewer than 1 false alert per slot per day | {num(agg['false_alerts_total'])} | upper | {yes(p['false_alerts<1/day'])} |",
    ])


SLOT_NAMES = {1: "A 30 g", 2: "B 52 g", 3: "C 70 g", 4: "D 180 g"}

# Adversarial review of 2026-12-18 (details and probe numbers in PROGRESS.md)
REVIEW = [
    ("Every simulated day starts from the true count, a fresh calibration and a tidy plate; over several days weight alone "
     "drifts (reviewer: 98.96% → 85.19% by day 5, 4 slots)", "critical", "Measured: section 5 (multi-day runs on test seeds); "
     "verdict made conditional; limitation stated"),
    ("Date ledger was seeded each day with every true date (the 51% no-entry baseline was an artifact); unknown dates "
     "never left the ledger, so over days it collapsed", "critical", "Fixed: ledger starts from what staff typed; unknown "
     "dates leave first in, first out; camera date reads used at restock; scored over 5 days with slot-clustered CIs (section 10)"),
    ("Delay measured inside the core, single-box events only; on screen (0.7 s polling) p95 ≈ 3.5 s; all updates p95 ≈ 6.8 s",
     "critical", "Measured and reported as a FAIL on screen (sections 3, 7); not re-tuned"),
    ("The fused misplacement gain is not from product recognition: a camera reporting only hand visits does as well",
     "critical", "Confirmed with controls (section 9); claims reworded"),
    ("Four-slot pass holds only pooled; slots fail on their own", "major", "Per-slot verdicts (section 4)"),
    ("Restock lots assumed to weigh the same as calibration boxes; a 1.5% lot shift drops quantity correct to ~95%",
     "major", "New parameter `items.lot_sd_pct` (0 nominal, not measured) and sweep (section 7)"),
    ("Hand dwell, contact and traffic were never swept and can flip the verdict", "major", "Added to the sweeps (section 7)"),
    ("Fusion was always told the true camera error rates", "major", "Mismatch control (section 9); SPEC 6.7 corrected"),
    ("Camera-only was handicapped by its slow re-count", "major", "Control with every box in view and 10 s snapshots (section 9)"),
    ("A recount typed while a change is settling was added twice; 'confirm empty' then was ignored", "major", "Fixed in both cores (re-base on the next settle); tests"),
    ("Bad recount input crashed the simulated dashboard and set 0 on the ESP32", "major", "Input checks in core, dashboard, firmware API and serial"),
    ("Two misplaced boxes taken in one grab were not matched; a recount kept stale misplaced records → endless RECOUNT_NEEDED",
     "major", "Multi-record matching; recount drops records the weight disproves"),
    ("A far-below-zero fault after re-zeroing with something on the plate could not be cleared", "major", "'Confirm empty' clears it"),
    ("Simulated camera got unrealistic help (truth-based snapshot skipping, own boxes only, perfect date reads, restock always pressed)",
     "minor", "Fixed in sim/camera.py and the date model; remaining simplifications in section 13"),
    ("Unexplained-mass records filled up in high-stock slots; a reboot during the alert hold lost the alert; one glitched sample "
     "raised SENSOR_FAULT; a never-settling plate raised nothing", "minor",
     "Records merge; hold restarts after reboot; `fault_confirm_n` = 2; SLOT_BUSY after `busy_alert_s` = 120 s"),
    ("Firmware: calibration job state, flash wear (~635 writes/day), unwired slots alerting, 0-based product ids, millis() wrap, "
     "large history replies", "minor", "All fixed; both PlatformIO builds pass"),
    ("Weight history JSON had NaN; C++ core silently capped long windows", "minor", "null instead of NaN; C++ refuses the settings"),
    ("Hard-coded simulator numbers; two test seed ranges overlapped", "minor", "Moved to params.yaml with tags; μ×γ grid moved to 1,600,000+"),
    ("Report/deck wording overclaimed (look-alikes, 4-slot pass, sweeps footnote, near-line operating range); hands-slide numbers had no stored source",
     "minor", "Reworded; hand numbers now from `experiments/ablation.py` (tuning seeds, stored)"),
    ("Cost table cannot give a per-shelf cost", "minor", "Stated in section 9; no total given"),
    ("Look-alike products were told apart as easily as any pair; μ sweep confounded with stock; calibration easier than in life",
     "minor", "`p_id_lookalike` = 0.7 (assumed); both disclosed in sections 7 and 13"),
]


def slot_fails(ag):
    """Which spec 9.3 targets one slot misses (CI bound rule)."""
    out = []
    if ag["single_k_correct"][1] < 0.98:
        out.append("single-box accuracy")
    if ag["time_correct"][1] < 0.98:
        out.append("quantity shown correctly")
    if ag["delay_p95_single"][2] >= 3.0:
        out.append("delay")
    if ag["false_alerts_total"][2] >= 1.0:
        out.append("false alerts")
    return out


def verdict_box(nom, s4, md, sw):
    if not nom:
        return ""
    a = nom["agg"]
    p = a["passes"]
    L = ["> **Verdict after the adversarial review (2026-12-18).**", ">"]
    core3 = all(p[k] for k in ("single_k_correct>=98%", "time_correct>=98%", "false_alerts<1/day"))
    L.append(f"> * **One slot, one day from a clean start:** single-box accuracy {a['single_k_correct'][0]*100:.2f}%, "
             f"quantity shown correctly {a['time_correct'][0]*100:.2f}%, false alerts {a['false_alerts_total'][0]:.3f} per day: "
             + ("these three targets **pass**." if core3 else "**not all three pass**."))
    if "delay_p95_display" in a:
        L.append(f"> * **Delay:** p95 {a['delay_p95_single'][0]:.2f} s inside the core ({'pass' if p['delay_p95<3s'] else 'fail'}), "
                 f"but **{a['delay_p95_display'][0]:.2f} s on the dashboard screen ({'pass' if p['delay_p95<3s on screen'] else 'FAIL'})**, "
                 f"and {a['delay_p95_all'][0]:.1f} s when multi-box restocks are counted. The core passes with about "
                 f"{3 - a['delay_p95_single'][2]:.2f} s to spare; any display latency breaks it.")
    if s4:
        bad = [f"{SLOT_NAMES[int(k)]} ({', '.join(slot_fails(v))})" for k, v in s4["by_slot"].items() if slot_fails(v)]
        L.append(f"> * **Four slots with misplacements:** the pooled figures pass, but judged slot by slot "
                 + (f"**{len(bad)} of 4 slots fail**: {'; '.join(bad)}." if bad else "every slot passes."))
    if md and "nominal" in md:
        W5, F5 = md["nominal"]["W"][-1], md["nominal"]["F"][-1]
        A5 = md["all_fixed"]["W"][-1]
        L.append(f"> * **Several days without a recount:** with half of the misplaced boxes left on the shelf, weight alone falls to "
                 f"**{W5['time_correct'][0]*100:.1f}%** on day {W5['day']} (every day above starts from the true count). Weight + camera holds "
                 f"{F5['time_correct'][0]*100:.1f}%; weight alone holds {A5['time_correct'][0]*100:.1f}% if staff take every misplaced box back.")
    if sw:
        def core_fail(a):
            return not all(v for kk, v in a["passes"].items() if kk != "delay_p95<3s on screen")
        fails = [f"{k} = {r['value']}" for k, lst in sw.items() for r in lst if core_fail(r["agg"])]
        n_all = sum(len(v) for v in sw.values())
        L.append(f"> * **Sweeps:** {len(fails)} of {n_all} changed conditions miss a target even with the delay timed inside "
                 f"the core ({', '.join(fails)}); on screen, every condition misses the delay.")
    L.append(">\n> The pass is therefore conditional: single days, a daily recount and tidy-up, products near 30 g, the assumed "
             "hand behaviour, and boxes from every delivery weighing the same as the calibration boxes. Section 11 lists every "
             "review finding and what was done.\n")
    return "\n".join(L) + "\n"


def other_metrics(agg):
    fa = ", ".join(f"{k} {v[0]:.3f}" for k, v in agg["false_alerts_by_type"].items() if v[0] > 0) or "none"
    return "\n".join([
        "| Metric | Result, 95% CI |", "|---|---|",
        f"| Event detection precision | {pct(agg['precision'])} |",
        f"| Event detection recall | {pct(agg['recall'])} |",
        f"| Share of detected events with the correct k (all sizes) | {pct(agg['all_k_correct'])} |",
        f"| Median update delay (single-item events) | {agg['delay_median_single']:.2f} s |",
        f"| False alerts per slot-day, by type | {fa} |",
        f"| Count correct at end of day | {pct(agg['end_of_day_correct'])} |",
        f"| Misplacements detected | {pct(agg['misplace']) if agg['misplace_total'] else 'n/a (none simulated)'} (n = {agg['misplace_total']}) |",
    ])


def main():
    p = load_params()
    tab = load_table()
    nom, s4, sw, grid, ab, tb = J("mc", "nominal.json"), J("mc", "shelf4.json"), J("mc", "sweeps.json"), \
        J("mc", "grid.json"), J("mc", "abs_counting.json"), J("mc", "tables.json")
    tun, scen, meta = J("tuning.json"), J("scenarios.json"), J("mc", "meta.json")
    L = []
    w = L.append
    w("# Smart Shelf Sensor Kit: simulation report\n")
    w("*Generated by `python -m experiments.make_report` from the files in `results/`. "
      "Every number below comes from a stored result file.*\n")
    w("> **What this shows.** The design is plausible *under the stated assumptions*. Most of the assumptions "
      "(hand behaviour, traffic, item weights, noise level, camera accuracy) are not measured yet. It does not prove the kit "
      "works in a pharmacy; section 11 of the spec (bench tests, real box weights, time study) is still needed.\n")
    w(verdict_box(nom, s4, J("mc", "multiday.json"), sw))

    w("## 1. Method in one page\n")
    w("* **Simulator (`sim/`)** turns a timeline of true events into raw HX711 counts: item weights drawn once per item "
      "(Normal μ, σ), off-centre error per placement, a hand that may touch or rest on the plate, placement impacts, shelf "
      "bumps, hand presses, creep (first-order), zero drift (random walk), temperature on the load-cell body (first-order lag "
      "of the air), the HX711 4-conversion settling, electronic noise from the datasheet plus swept extra noise, 24-bit clipping.")
    w("* **Core (`core/`, mirrored in `core_c/`)** sees only timestamped raw counts and the results of a *simulated* "
      "calibration (tare, K̂ from a reference mass, μ̂ and σ̂ from p = 25 items weighed one by one, idle noise σ_m). "
      "It never sees true weights, true K, temperature or the event log.")
    w("* **Detection:** median-3 spike filter; moving mean and variance over W; ACTIVE on a variance trigger *or* a mean-shift "
      "trigger; back to STABLE after T_stable of quiet with no mean drift, then the after-level is the mean of T_after.")
    w("* **Counting:** k = round(Δ/μ̂); accept when |residual| ≤ 3·√var(k) and the band is < μ̂/2 (else AMBIGUOUS); "
      "UNKNOWN changes keep the count, mark it uncertain and raise UNKNOWN_CHANGE; additions that match 1-3 items of another "
      "slot's product raise POSSIBLE_MISPLACE. Absolute cross-check gated at predicted SD < 0.19 item.")
    w("* **Evaluation (`experiments/`)** compares the core's output with the simulator's ground truth. "
      "Tuning used seeds 0-99,999 only; every result in sections 3-10 uses **test seeds ≥ 1,000,000**, run after the "
      "thresholds were frozen (two settings added after the code review, `fault_confirm_n` and `busy_alert_s`, were set "
      "on tuning seeds and the whole test set was run again; section 11).")
    w("* **Every single-day run starts from a perfect state:** the true count typed in, a fresh calibration at that morning's "
      "temperature, no misplaced boxes on the plate. That is a daily recount, tidy-up and recalibration. Section 5 drops "
      "this and runs five days in a row.\n")

    w("### Design choices added while building (all tuned on tuning seeds, documented in PROGRESS.md)\n")
    w("1. **Baseline** = exponential average (τ = `ref_tau_s`) of STABLE data, fed with samples leaving the moving window, "
      "i.e. data *ending one window before* the current sample, as in spec 6.3 step 5, but exponentially weighted so the "
      "mean-shift trigger has a reference that slow placements cannot drag along.")
    w("2. **Composite matching.** When a hand rests on the plate, the core can settle on \"items + hand\". The next change "
      "(hand leaves) is matched against *pending offset + whole items*; whichever of \"k items\" and \"offset + k items\" has "
      "the smaller residual z is taken.")
    w("3. **Alert hold (`unknown_hold_s` = 10 s).** UNKNOWN_CHANGE / POSSIBLE_MISPLACE fire only if the unexplained mass is "
      "still there after 10 s; mass that leaves again was a hand.")
    w("4. **Add-hold (`add_hold_k` = 2, `add_hold_s` = 4 s).** An *addition* of ≥ 2 items must stay stable 4 s longer. A hand "
      "always adds force and presses last 1-5 s; at 10 SPS the HX711 filter removes hand tremor, so a steady press otherwise "
      "looks exactly like 13 boxes arriving (scenario 5 failed without this). Removals and single-item returns are not delayed.")
    w("5. **Reconciliation.** If the count is already *uncertain* and the absolute count is trustworthy (SD < 0.19) and lands on "
      "a whole number for 3 stable periods, the count is set to it (event status RECONCILED). A *firm* count that disagrees still "
      "raises RECOUNT_NEEDED, as the spec says. Unexplained mass is not subtracted in the absolute check.")
    w("6. **Noise is added after the HX711 filter**, so σ_x and the datasheet figures are the per-sample output SD as they are "
      "specified (spec 6.1 writes e(t) inside H).\n")

    if tun and tun.get("chosen"):
        ch = tun["chosen"]
        o = ch["overrides"]
        w("## 2. Tuning (tuning seeds only) and frozen thresholds\n")
        w(f"Grid over W, T_stable, T_after and var_k, {tun['seeds']}. Objective fixed before any test run: among settings whose "
          "CI bounds meet the delay and false-alert targets, take the highest lower bound of single-item accuracy.\n")
        w(f"**Chosen and frozen on {p['core.frozen_on']}:** W = {o['core.window_s']} s, T_stable = {o['core.stable_s']} s, "
          f"T_after = {o['core.after_s']} s, var_k = {o['core.var_k']} (tuning: single-item {ch['single']*100:.2f}%, "
          f"p95 delay {ch['delay_p95']:.2f} s).\n")
        w("![trade-off](figures/tradeoff.png)\n")
        w("**Finding:** accuracy and delay trade off directly. Every extra half-second of required stillness removes more "
          "resting-hand errors and adds half a second to the display. Under the assumed hand behaviour, the 3 s delay target "
          "leaves only about 0.07 s of margin.\n")

    if nom:
        w("## 3. Results under the nominal condition (test seeds)\n")
        w("Nominal: 5 kg cell, option A (4.3 V), 10 SPS, σ_x = 1 g, μ = 30 g, γ = 2 %, p = 25, stock 20, daily 24-34 °C cycle, "
          f"traffic as in 6.2. **{nom['agg']['n_runs']:,} simulated 12 h days**, seeds {nom['agg']['seeds'][0]:,}-{nom['agg']['seeds'][1]:,}.\n")
        w(targets_table(nom["agg"]) + "\n")
        w(other_metrics(nom["agg"]) + "\n")
        w("![targets](figures/targets.png)\n")
        w("![delay](figures/delay_hist.png)\n")
        w("Note on intervals: Wilson intervals treat events as independent, but events in one day share a calibration. "
          "The time-share metric therefore uses a bootstrap over days instead.\n")
    if s4:
        a = s4["agg"]
        w("## 4. Four slots with misplacements (test seeds)\n")
        w(f"{s4['condition']}. {a['n_runs']:,} shelf-days = {a['slot_days']:,} slot-days, seeds {a['seeds'][0]:,}-{a['seeds'][1]:,}. "
          "Misplacement rate 1 per shelf per day (ASSUMPTION); half are later removed by staff.\n")
        w(targets_table(a) + "\n")
        w(other_metrics(a) + "\n")
        w("The pooled figures above mix four products. The spec's targets apply to every slot, so each slot is judged on its own:\n")
        w("| Slot | Product | Single-item k correct | Quantity correct (time) | p95 delay (core) | False alerts / day | Misplacements into this slot detected | Verdict |")
        w("|---|---|---|---|---|---|---|---|")
        for sid, ag in s4["by_slot"].items():
            mp = pct(ag["misplace"]) if ag["misplace_total"] else "n/a"
            f_ = slot_fails(ag)
            w(f"| {sid} | {SLOT_NAMES[int(sid)]} | {pct(ag['single_k_correct'])} | {pct(ag['time_correct'])} | "
              f"{ag['delay_p95_single'][0]:.2f} s | {ag['false_alerts_total'][0]:.3f} | {mp} (n={ag['misplace_total']}) | "
              f"{'**PASS**' if not f_ else '**FAIL**: ' + ', '.join(f_)} |")
        w("")
    if tb:
        w("### Setup-time checks on the shelf's products\n")
        w("| Product | μ (g) | γ | largest n with absolute-count SD < 0.19 | largest k before AMBIGUOUS |")
        w("|---|---|---|---|---|")
        for r in tb["products"]:
            w(f"| {r['product']} | {r['mu_g']:.0f} | {r['gamma']*100:.1f}% | {r['abs_nmax']} | {r['k_band_limit']} |")
        w("")
        la = tb.get("lookalikes_shelf", [])
        w(f"Look-alike rule of spec 6.5 (k ≤ 3) on products A-D: **{len(la)} warning(s)**"
          + (": " + "; ".join(f"{x['ka']}×{x['a']} vs {x['kb']}×{x['b']} (gap {x['gap_g']:.1f} g < {x['threshold_g']:.1f} g)" for x in la) if la else "") + ".")
        sm = tb.get("silent_multiples_shelf", [])
        if sm:
            w("\nExtension added here: the spec's rule stops at 3 items, but the counter accepts much larger k. Foreign additions "
              "that the counter would silently accept as whole items:\n")
            for x in sm:
                w(f"* {x['kb']} × {x['foreign']} in the {x['slot_product']} slot reads as +{x['ka']} {x['slot_product']} "
                  f"(gap {x['gap_g']:.1f} g, band {x['band_g']:.1f} g)")
            w("\nThe most important one is **one 180 g D box put in the 30 g A slot = +6 A boxes, silently**. This is the main "
              "reason misplacement detection is below 100% in section 4.\n")

    md = J("mc", "multiday.json")
    if md:
        w("## 5. Several days in a row (one calibration, one starting count)\n")
        w(f"Added after the method review. {md['shelves_per_variant']} shelves per variant run {md['days']} opening days of 12 h back to "
          f"back (seeds {md['seeds_4slot'][0]:,}+ for 4 slots, {md['seeds_1slot'][0]:,}+ for 1 slot), with the single-day traffic per "
          "12 h. Nights (no traffic) are left out; the 24 h temperature cycle still runs. Nobody acts on alerts. "
          "Quantity shown correctly per day (bootstrap 95% CI over slots) / count right at the end of the day:\n")
        w("| Variant | System | " + " | ".join(f"Day {d}" for d in range(1, md["days"] + 1)) + " |")
        w("|---|---|" + "---|" * md["days"])
        labels = {"nominal": "4 slots, half of misplaced boxes never taken back", "all_fixed": "4 slots, every misplaced box taken back within 2 h",
                  "one_slot": "1 slot, no misplacements"}
        sysn = {"W": "weight only", "F": "weight + camera", "C": "camera only"}
        for v in ("nominal", "all_fixed", "one_slot"):
            if v not in md:
                continue
            for sy in ("W", "F", "C"):
                if sy in md[v]:
                    w(f"| {labels[v]} | {sysn[sy]} | " + " | ".join(
                        f"{x['time_correct'][0]*100:.1f}% [{x['time_correct'][1]*100:.1f}, {x['time_correct'][2]*100:.1f}] / {x['end_of_day_correct']*100:.0f}%"
                        for x in md[v][sy]) + " |")
        nf = md["nominal"]["foreign_on_plate_end"]
        w(f"\nMisplaced boxes on a plate at the end of each day (nominal): " + ", ".join(f"{x:.2f}" for x in nf) + ".\n")
        bp = md["nominal"]["W_by_product"]
        w("Weight only, nominal, by product (quantity shown correctly): " + "; ".join(
            f"{SLOT_NAMES[i + 1]} day 1 {bp[k][0]*100:.1f}% → day {md['days']} {bp[k][-1]*100:.1f}%" for i, k in enumerate(bp)) + ".\n")
        w("![multi-day](figures/multiday.png)\n")
        w("**Why weight alone drifts:** a misplaced box that nobody takes back stays on the plate for days. A 180 g D box in the 30 g "
          "slot weighs exactly six A boxes and is counted as +6 with no alert; other foreign boxes raise an alert, but the "
          "study models no staff response to alerts. Over five days these add up. With every misplaced box taken back, weight "
          "alone stays flat, so the drift is the misplaced boxes, not sensor drift. The camera slows it a lot (section 9 "
          "explains where its help comes from) but does not stop it: weight + camera still slips by about 1.6 points over five days. Single-day results (sections 3-4) are valid only if someone recounts and tidies every day, "
          "or acts on every alert.\n")
        w("A side finding: one calibration lasts the whole run here, so an unlucky calibration hurts for days. σ̂ from 25 boxes "
          "varies by about ±14% (1 SD); a low draw narrows the k-band and turns 5-box restocks into UNKNOWN. A conservative σ̂ "
          "(for example an upper confidence bound) is a candidate fix, not yet tested.\n")

    if scen:
        w("## 6. Scenario tests (spec section 8)\n")
        w(f"Each scenario was run on {scen['seeds']}, on 1 slot and on 4 slots, with the frozen thresholds.\n")
        w("| # | Scenario | Expected | 1 slot | 4 slots | Example outcome |")
        w("|---|---|---|---|---|---|")
        rows = {}
        for r in scen["rows"]:
            rows.setdefault((r["num"], r["title"]), {})[r["slots"]] = r
        for (n_, title), d in rows.items():
            r1, r4 = d.get(1), d.get(4)
            ex = (r1 or r4)["example"].split(" | ")[0].replace("|", "/")
            w(f"| {n_} | {title} | {(r1 or r4)['expected']} | {r1['passed']}/{r1['runs']} | {r4['passed']}/{r4['runs']} | {ex} |")
        fails = [(r["num"], r["slots"], f) for r in scen["rows"] for f in r["failures"]]
        if fails:
            w("\n**Failures (reported, not tuned away):**\n")
            for n_, ns, (sd, det) in fails:
                w(f"* Scenario {n_}, {ns} slot(s), seed {sd}: {det}")
        w("\n* Scenario 8 (swap within one event) is an *expected* failure: no weight change, so no event.\n"
          "* Scenarios 7 and 14: near-identical or whole-multiple products are counted silently. They are flagged at setup, not resolved.\n"
          "* Scenario 13: a 30 g box slid on over 5 s already exceeds the variance threshold (frozen var_k = 6). The mean-shift path "
          "is exercised with a 15 g box, where the scenario's premise (variance below threshold) holds.\n")

    if sw:
        w("## 7. Sensitivity sweeps (test seeds, 1,000 days per point)\n")
        w("\"Passes\" uses the four targets with the delay inside the core; on screen every condition fails the delay (section 3). "
          "The last four parameters were added after the method review.\n")
        w("| Parameter | Value | Single-item k correct | Quantity correct | p95 delay core / screen (s) | False alerts/day | Passes (core delay) |")
        w("|---|---|---|---|---|---|---|")
        for k, lst in sw.items():
            for r in lst:
                a = r["agg"]
                core_pass = all(v for kk, v in a["passes"].items() if kk != "delay_p95<3s on screen")
                scr = f" / {a['delay_p95_display'][0]:.2f}" if "delay_p95_display" in a else ""
                w(f"| {k} | {r['value']} | {pct(a['single_k_correct'])} | {pct(a['time_correct'])} | "
                  f"{a['delay_p95_single'][0]:.2f}{scr} | {a['false_alerts_total'][0]:.3f} | {'yes' if core_pass else '**no**'} |")
        w("\nRead with care: (1) in the `mu` sweep, stock is capped at 80% of capacity, so 300 g runs with 13 boxes and 500 g "
          "with 8; the 500 g row is not comparable with the others. (2) `lot_sd` is the spread of the mean box weight between "
          "delivery lots (calibration boxes are one lot); it has not been measured. (3) `dwell_max`, `hand_contact` and "
          "`traffic` are the hand and traffic assumptions the results depend on; a filmed time study would settle them.")
        w("\n![sweeps](figures/sweeps_accuracy.png)\n\n![sweeps2](figures/sweeps_delay_alerts.png)\n")
    if grid:
        w(f"### Item weight × spread ({grid['runs_per_cell']} test days per cell)\n")
        w("![heatmap](figures/heatmap_mu_gamma.png)\n")
    if ab:
        w("## 8. Safe operating range of absolute counting (Steiner-MacKay)\n")
        w(f"Static loads of n items, fresh simulated calibration each time (p = 25), {ab['reps']} repetitions per cell, μ = {ab['mu_g']} g. "
          "The orange line is the largest n where the predicted SD √(nγ²(1+n/p) + 2(σ_m/μ)²) stays below 0.19 item "
          "(99.15 % correct after rounding).\n")
        w("![abs](figures/abs_counting.png)\n")
        w("| γ | n | Correct | Simulated SD (items) | Predicted SD |")
        w("|---|---|---|---|---|")
        for c in ab["cells"]:
            w(f"| {c['gamma']}% | {c['n']} | {c['correct']/c['reps']*100:.1f}% | {c['emp_sd']:.3f} | {c['theory_sd']:.3f} |")
        w("\nWhere the simulated SD is above the prediction at small γ, the extra error comes from sources Steiner-MacKay does "
          "not include: the ±0.05 % reference-mass tolerance in K̂, creep and off-centre loading. Their size depends on assumed "
          "values. Event counting (differences) is not limited by n; absolute counting is.\n")

    cs = J("mc", "camera_study.json")
    if cs:
        import yaml
        from experiments.camera_study import ALL_VISIBLE
        cn = cs["by_setting"][0]
        systems = [("Weight only (frozen core)", cs["W"]), ("Camera only, half the boxes in view", cn["C"]),
                   ("Camera only, every box in view", cs["by_setting"][ALL_VISIBLE]["C"]), ("Weight + camera (fused)", cn["F"])]
        w("## 9. Camera, weight, or both (added study)\n")
        w("Added at the project owner's request: the spec had the camera stubbed. **No camera has been measured for this kit, so "
          "every camera number is an ASSUMPTION** (config/params.yaml, `camera:`), and the two that matter most are swept. "
          "One camera watches a 4-slot shelf. Per hand visit it reports which boxes it saw move, in or out, and which product; "
          "it misses boxes hidden in the hand (more often in multi-box grabs), misnames products (look-alike packages more "
          "often), gets the direction wrong, invents phantom boxes, and loses whole visits to glare. Shelf snapshots count only "
          "the boxes in view, skip only the hand visits the camera itself noticed, and may count a misplaced box as one of "
          "the slot's own.\n")
        w("**Fusion** (core/camfusion.py) sums the weight changes during a camera visit and picks the most likely explanation: "
          "k boxes of this slot's product, plus or minus boxes of another product, scored by the weight likelihood times the "
          "camera likelihood times a prior (per misplaced box; on the number of boxes per visit; a known misplaced box being "
          "taken back). A staff \"Restock\" press lowers the prior on other products. Its rules were fixed on tuning seeds "
          "30,000+ and, after the method review, on multi-day tuning seeds 50,000+; the bugs found are listed in PROGRESS.md.\n")
        w(f"Test: {cs['n_days']:,} simulated 4-slot days (seeds {cs['seeds'][0]:,}-{cs['seeds'][1]:,}), the same days for every system. "
          "Each day starts from a perfect state (see section 5 for several days in a row).\n")
        w("| System | Single-box events right | Quantity shown correctly | Count right at end of day | Wrong-product boxes caught | False alerts / slot-day | p95 delay (core) |")
        w("|---|---|---|---|---|---|---|")
        for name, a in systems:
            w(f"| {name} | {pct(a['single_k_correct'])} | {pct(a['time_correct'])} | {pct(a['end_of_day_correct'])} | "
              f"{pct(a['misplace'])} | {num(a['false_alerts_total'])} | {a['delay_p95_single'][0]:.2f} s |")
        w("\n![camera](figures/camera_compare.png)\n")
        if "controls" in cs:
            ctl = cs["controls"]
            w("### Where the camera's help comes from (controls added after the claims review)\n")
            w("| Variant (nominal camera unless stated) | Quantity shown correctly | Count right at end of day | Wrong-product boxes caught | False alerts / slot-day |")
            w("|---|---|---|---|---|")
            rows = [("Weight + camera (full)", cn["F"]),
                    ("Weight + a camera that reports hand visits but no boxes", ctl["hand_only"]),
                    ("Weight + a camera with no product recognition (every box called own)", ctl["no_recog"]),
                    ("Weight + a camera worse than the fusion assumes (seen 0.6, product 0.8, phantoms 0.1)", ctl["mismatch"]),
                    ("Weight only", cs["W"]),
                    ("Camera only, every box in view, snapshots every 10 s", ctl["cam_fast"])]
            for name, a in rows:
                w(f"| {name} | {pct(a['time_correct'])} | {pct(a['end_of_day_correct'])} | {pct(a['misplace'])} | {num(a['false_alerts_total'])} |")
            w("\n**Reading:** recognising the product adds nothing measurable here: a camera that names no products does as well "
              "as the full one, and one that reports only *that* a hand came, with no boxes, gets most of the gain. The gain comes "
              "from the fusion's model of the camera (a hand seen with no boxes reported makes \"one 180 g box\" far likelier than "
              "\"six 30 g boxes\") and from shelf snapshots settling uncertain counts. Both rest on the assumed camera model, so a "
              "real camera's miss and phantom rates decide how much of this survives. The camera-only rows are poor mainly because of the slow "
              "shelf re-count and the boxes hidden from view, not because counting by camera cannot work: with every box in view "
              "and frequent snapshots it gets much closer.\n")
        w("**Camera quality sweep** (quantity shown correctly; same days):\n\n![sweep](figures/camera_sweep.png)\n")
        w("### Situations weight alone cannot handle\n")
        w("| Situation | Weight only | Camera only | Weight + camera |")
        w("|---|---|---|---|")
        for k, v in cs["blind_spots"].items():
            w(f"| {k} | {v['W']*100:.0f}% | {v['C']*100:.0f}% | {v['F']*100:.0f}% |")
        n_bs = next(iter(cs["blind_spots"].values()))["n"]
        w(f"\n{n_bs} runs per row (seeds from 1,300,000). Misplacement rows: \"handled\" = the wrong box is flagged and the box count "
          "stays right. Hand rows: the count stays right with no false alert; weight alone already handles these (they show that "
          "adding the camera does not break them). Look-alike rows use `p_id_lookalike` = "
          f"{p['camera.p_id_lookalike']} (assumed): the camera tells near-identical packages apart less often than other pairs.\n\n"
          "![blind](figures/blind_spots.png)\n")
        costs = yaml.safe_load(open(os.path.join(os.path.dirname(RES), "config", "costs.yaml"), encoding="utf-8"))
        w("### Indicative component prices (not quotes)\n")
        w("Found by web search on 2026-12-17; many listings were out of stock or imported. Replace with local quotes.\n")
        w("| Part | Indicative price | Sources |")
        w("|---|---|---|")
        for k, c in costs["components"].items():
            w(f"| {c['what']} | {c['indicative']} | " + ", ".join(f"[{i+1}]({u})" for i, u in enumerate(c["sources"])) + " |")
        ps = costs.get("per_shelf_php_listed_only", {})
        if ps:
            w(f"\n**Per 4-slot shelf, listed Philippine prices only:** weight only ₱{ps['weight_only'][0]:,}-{ps['weight_only'][1]:,}; "
              f"weight + camera ₱{ps['weight_camera'][0]:,}-{ps['weight_camera'][1]:,}, before wiring, enclosure and mounts, plus a "
              "shared device for product recognition (₱0 with the pharmacy's PC, up to about ₱8,400). Several listings were out of "
              "stock, so these are not good enough for a payback calculation. Full list with quantities: `docs/MATERIALS.md`.\n")

    if md and "dates" in md.get("nominal", {}):
        w("## 10. Expiry dates over five days (added study)\n")
        w("Every simulated box carries a lot and expiry date. A shelf starts with two lots; restocks bring a new lot, which "
          "sometimes expires earlier than stock already on the shelf. Customers take the oldest box 70% of the time (all "
          "ASSUMPTION, `dates:`). The kit keeps a date ledger per slot:\n")
        w("* **start:** the dates staff typed at installation (none in the \"no date entry\" row);\n"
          "* **removal:** the dates the camera read, else the oldest date, unless a box of unknown date went on the shelf before "
          "that box (first in, first out), so unknown dates leave as the stock turns over;\n"
          "* **restock** (staff press \"Restock\", 95% of the time): the date staff key in (90%), else a date the camera read, else unknown;\n"
          "* **return:** a date the camera read, or one staff checked (50% of returns), else the date of the box last taken out.\n")
        w(f"Same {md['shelves_per_variant']} shelves × {md['days']} days as section 5 (nominal variant), checked every hour. "
          "CIs are bootstrapped over slots (one mean per slot and day). \"Earliest right\" needs the earliest date right *and* no "
          "box of unknown date in the slot; \"earliest known right\" ignores unknown boxes.\n")
        w("| Method | Right date, day 1 | Right date, day " + str(md["days"]) + " | Earliest right, day 1 | Earliest right, day "
          + str(md["days"]) + " | Earliest known right, day " + str(md["days"]) + " |")
        w("|---|---|---|---|---|---|")
        for k, rows in md["nominal"]["dates"].items():
            d1, dn = rows[0], rows[-1]
            w(f"| {k} | {pct(d1['right_date'])} | {pct(dn['right_date'])} | {pct(d1['earliest_right'])} | "
              f"{pct(dn['earliest_right'])} | {pct(dn['earliest_known_right'])} |")
        w("\nWithout any date entry the ledger knows nothing (0%): the earlier single-day figure of about 51% came from starting "
          "each day with every true date known, and is withdrawn. Typing the dates at installation and at restock keeps them "
          "right over the five days; the proposed spec target for the earliest expiry (≥ 90%) is not met by any method.\n\n"
          "![dates](figures/dates.png)\n")

    w("## 11. Adversarial review (2026-12-18)\n")
    w("Three independent reviewers (methods and statistics; core code and firmware; camera study and claims) tried to break "
      "the study. Their probes used tuning or fresh seeds only. Every finding was checked; the table says what was done. "
      "Code and evaluation changes were made on tuning seeds, then the whole test set was run again (this report).\n")
    w("| # | Finding | Severity | What was done |")
    w("|---|---|---|---|")
    for i, (f_, sev, act) in enumerate(REVIEW, 1):
        w(f"| {i} | {f_} | {sev} | {act} |")
    ab_ = J("mc", "ablation_tuning.json")
    if ab_:
        w("\n**What the hand-related design choices buy** (tuning seeds "
          f"{ab_['seeds'][0]}-{ab_['seeds'][1]}, 1 slot; explains the design, not a test result):\n")
        w("| Core | Single-box k correct | Quantity shown correctly | False alerts / slot-day |")
        w("|---|---|---|---|")
        for r in ab_["rows"]:
            a = r["agg"]
            w(f"| {r['name']} | {pct(a['single_k_correct'])} | {pct(a['time_correct'])} | {num(a['false_alerts_total'])} |")
    w("")

    w("## 12. Parameters and their sources\n")
    w("| Parameter | Value | Unit | Tag | Source | Note |")
    w("|---|---|---|---|---|---|")
    for k, pr in tab.items():
        w(f"| `{k}` | {pr.value} | {pr.unit} | {pr.tag} | {pr.source} | {pr.note} |")
    w("\n**Derived at the nominal condition:**\n")
    w("| Quantity | Value | Unit | How |")
    w("|---|---|---|---|")
    for r in derived_table(p):
        w(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} |")
    counts = {}
    for pr in tab.values():
        counts[pr.tag] = counts.get(pr.tag, 0) + 1
    w(f"\nTag count: {', '.join(f'{k} {v}' for k, v in sorted(counts.items()))}. "
      "Every ASSUMPTION must be replaced by a MEASURED value before the results are used as evidence (spec 11).\n")

    w("## 13. Limitations\n")
    w("* **The pass needs a daily reset.** Single-day results assume the true count, a fresh calibration and a tidy plate every "
      "morning. Without that, weight alone drifts with misplaced boxes (section 5). No staff response to alerts is modelled.")
    w("* **The delay fails on screen.** The core's p95 is just under 3 s; the dashboard's 0.7 s polling pushes it over. Pushing "
      "updates to the page, or re-tuning a shorter window on tuning seeds and testing again on fresh seeds, are the options.")
    w("* **Products other than ~30 g are weaker.** On the four-slot shelf the 70 g and 180 g slots miss single-box accuracy "
      "and the 30 g slot misses quantity correct (section 4); the sweeps fail at 100 g and 300 g.")
    w("* **Boxes from a new delivery are assumed to weigh what the calibration boxes weighed** unless `lot_sd` is set. A 1-2% "
      "shift between lots breaks restock counting (section 7). Weigh boxes from at least three lots on the bench.")
    w("* **Camera results rest entirely on assumed camera accuracy.** No camera was tested. Remaining simplifications: report "
      "timing is exact, a date read is either right or a lot gap off, hands are noticed 99% of the time, recognition errors "
      "are uniform over other products except look-alike pairs.")
    w("* **Hand behaviour drives the results.** Longer hand dwell (up to 8 s) or hands that always touch the plate change the "
      "verdict (section 7). The hand model is an assumption; filmed staff and customers would settle it.")
    w("* **Calibration is easier than in life:** no temperature change or disturbance during setup, at the day-start state. "
      "A reviewer's probe found a 6 g aged zero error lowers quantity correct by about 0.6 points.")
    w("* **Traffic, bumps, presses and misplacement rates are assumptions** until the survey (spec 12).")
    w("* **Weight alone cannot see:** swaps of equal weight (scenario 8), near-identical products (7) and whole multiples (14, "
      "and D = 6 × A on this shelf). These are flagged at setup only.")
    w("* **Absolute counting** is only trustworthy to the n in section 8. Past that, a miscount found by events alone "
      "cannot be confirmed automatically and needs a hand recount.")
    w("* **Not tested:** real hardware, Wokwi runs (the firmware builds for the ESP32 with PlatformIO but has not been run), "
      "temperature compensation (not implemented; drift handled by event differencing and the absolute-check gate), loose "
      "tablets / opened boxes (spec 12).\n")
    if meta:
        w(f"*Monte Carlo run: {meta['runs_per_condition']} runs per condition, started {meta['started']}, "
          f"{meta['seconds']/60:.0f} min.*\n")
    with open(os.path.join(RES, "REPORT.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    print("wrote results/REPORT.md")


if __name__ == "__main__":
    main()

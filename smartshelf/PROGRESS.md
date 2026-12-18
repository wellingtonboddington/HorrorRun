# Progress log

All dates 2026-12-17 (one working session). Tuning seeds 0-99,999; test seeds from 1,000,000.

## Phase A: config, 1-slot simulator, Python core, unit tests

**Works:** tagged config loader (rejects unknown tags, converts zero-TC % of capacity per 10 °C to g/°C, derives K and
noise in grams); sensor model with exact per-conversion averaging of steps and waveforms; simulated setup procedure
(idle, reference mass, p = 25 items) and a calibration that sees raw counts only; first Python core. Scenarios 1-3 pass
on tuning seeds.

**Assumptions added (all tagged ASSUMPTION in params.yaml):** unit-to-unit offset SD 30,000 counts; hand contact
probability 50 %, 10-150 g, unsteadiness 3-10 % of force (sum of 0.3-6 Hz sinusoids, ≥ 1 g); lift ramps 0.1-0.4 s,
placement ramps 0.05-0.2 s; placement impact 0.2-1.0 × item weight, decay 0.05-0.3 s, 5-15 Hz; restocking 10 min
(×0.5-1.5) after reaching the reorder level, in batches of 1-5, 10-20 s apart; reorder level = 25 % of stock; returns
reuse a previously removed item; stock limited to 80 % of capacity; warm-up 120 s; reference mass 1 kg (5 kg cell) /
500 g (1 kg cell).

## Phase B: all scenarios, tuning on tuning seeds, freeze

Started from the spec's start values. Problems found on tuning seeds 0-199 and what was changed (logic, not thresholds):

| Problem seen (tuning seeds) | Change |
|---|---|
| A hand resting on the plate made the core settle on "hand weight" (+79 g UNKNOWN), then "hand + item leaves" (-110 g UNKNOWN); the count stayed wrong all day (displayed quantity correct only 81 %). | **Composite matching**: a change is compared with "pending offset + whole items". **Alert hold** 10 s: mass that leaves again was a hand. |
| "Offset + k items" occasionally matched an old, already-alerted offset by coincidence. | Composite candidates: misplaced-product offsets of any age, unexplained ones only while still on hold; take the hypothesis with the smaller residual z. |
| A single item in the 3-sigma tail (e.g. 31.9 g vs μ̂ 29.9 g) is UNKNOWN by the spec rule, so the count stayed wrong; my offset bookkeeping also hid it from the absolute check. | Absolute check ignores unexplained mass. **Reconciliation:** an *uncertain* count is set to the absolute count when that is trustworthy (SD < 0.19) and whole for 3 stable periods. Firm counts still only raise RECOUNT_NEEDED. |
| A steady 400 g hand press (5 s) was counted as +13 items, then -13 (scenario 5 failed). At 10 SPS the HX711 filter removes hand tremor. | **Add-hold:** additions of ≥ 2 items must stay stable 4 s longer. Removals and single returns unaffected. |
| Evaluator matched detections by change time; a hand that masked the lift made a correct detection look "missed". | Evaluation matches by interval overlap (hand arrives .. load settled) vs (onset .. settled). |

**Tuning round 1** (`results/tuning_round1.jsonl`, before add-hold) and **round 2** (`results/tuning.json`, seeds
10,000-10,199) over W, T_stable, T_after, h, var_k. Objective set before tuning: meet delay (upper CI < 3 s) and false
alerts (upper CI < 1/day), maximise the lower CI of single-item accuracy.

**Frozen 2026-12-17:** W = 0.7 s, T_stable = 1.0 s, T_after = 1.0 s, var_k = 6, h = 5, τ_ref = 20 s, hold 10 s,
add-hold k ≥ 2 for 4 s. No threshold was changed after this point.

**Scenarios (tuning seeds 0-9, 1 and 4 slots):** 298/300 runs as expected. Failures: scenario 3 (4 slots, seed 8:
a 4-item grab split into "unknown" + "-4"); scenario 13 (seed 3: detected by the variance trigger, not mean-shift).
Scenario 13 was changed to a 15 g box because with var_k = 6 a 30 g box slid over 5 s exceeds the variance threshold,
so the scenario's premise did not hold; the 30 g case is kept as row 13 (variant) and documented.

## Phase C: Monte Carlo on test seeds

Nominal (1,000 days, seeds 1,000,000-1,000,999): **all four targets pass** (single-item 98.85 % [98.68, 99.00];
quantity correct 99.59 % [99.46, 99.67]; p95 delay 2.93 s [2.928, 2.932]; false alerts 0.048/day [0.035, 0.064]).

4 slots with misplacements (1,000 shelf-days, seeds 1,100,000+): all four targets pass.

**Correction after the test run (evaluation only, no core change):** the first 4-slot evaluation reported 56.9 %
misplacements detected. Inspection on *tuning* seeds showed the evaluator only accepted alerts within 15 s of the item
settling, while the core deliberately holds these alerts 10 s (+4 s add-hold), so correct alerts at 16-17 s were scored
as missed. The window was widened to 60 s and the 4-slot condition re-scored on the same test seeds: misplacement
detection 91.4 % [89.5, 93.0]; the four target metrics were identical (same seeds, same core). The same inspection found a real silent case
(one 180 g D box in the 30 g A slot = +6 A boxes) that the spec's k ≤ 3 look-alike rule cannot flag; an extended
setup check (`silent_multiples`) was added and is reported.

Sweeps (1,000 test days per point), μ × γ grid (250 per cell) and the absolute-counting experiment: see
`results/REPORT.md`. Judged by the CI-bound rule, 7 of 22 sweep conditions fail at least one target: σ_x = 5 g (single-item accuracy, delay);
γ = 5 % (quantity correct); μ = 100 g and 300 g (single-item accuracy, 98.09 % and 97.91 %); stock 100 (quantity correct:
the absolute cross-check no longer applies at that size, so uncertain counts are not reconciled); AR(1) low-frequency
noise (delay upper bound); 80 SPS (p95 delay 3.98 s: the thresholds were tuned at 10 SPS, so 80 SPS needs its own tuning
before it can be judged). Passing: σ_x 0.1-3 g, γ 0.5-3 %, μ 10 and 500 g, stock 10 and 50, ramp and constant
temperature, 1 kg cell, power option B.

## Phase D: C++ core, parity, firmware, Wokwi

C++ core (`core_c/`) mirrors the Python reference line by line; golden-trace parity tests (4 full days, a 4-slot day,
5 scenarios, a stored trace) give **identical** events and alerts. Firmware compiles the same core file.

**Real ESP32 build (PlatformIO, espressif32 9.0.0):** the first build FAILED. Static RAM overflowed DRAM by 15 KB, and the
calibration code put a 9.6 KB array on the ~8 KB loop-task stack (a crash at calibration time on real hardware). The host
stub check could not see either. Fixed by sizing the core's window buffer to 128 samples (largest window used: 120) and its
event/alert queues to 16 (drained every sample), and by streaming the calibration statistics. Now both `esp32dev` and
`wokwi` builds succeed with no warnings: RAM 28.9 % (94.7 KB of 320 KB), flash 79.5 %. Parity tests unchanged.
**Not done:** running it on a board or in Wokwi (needs the Wokwi CLI and a token).

## Phase E: dashboard

`dashboard/index.html` + `dashboard/server.py` (live simulator, standard library only) and the same page and JSON API
embedded in the firmware. Offline replay: `viewer/sim_viewer.html`.

## Phase F: report and bench-test protocol

`results/REPORT.md` is generated from stored results. The bench-test checklist (spec 11) is below.

### Bench-test checklist (spec 11)

- [ ] Weigh ≥ 25 units of each test product one by one (μ, σ) → `products.yaml`, tag MEASURED.
- [ ] Log an empty and a loaded cell for ≥ 8 h with a temperature sensor on the load-cell body (noise, creep, temperature effect, zero drift).
- [ ] Measure E+ on the HX711 module; measure K with a reference mass.
- [ ] Film staff/customers at a shelf for a day: hand contact rate, force, dwell → replace the hand and traffic ASSUMPTIONs.
- [ ] Replace ASSUMPTION values with MEASURED ones; rerun `python run.py reproduce`.
- [ ] Run the same scripted actions on the bench and in the simulator; compare event-by-event.
- [ ] IE evaluation: time manual counting vs system-assisted counting against a verified true count.

## Added study: camera, weight, or both; expiry dates (2026-12-17, at the project owner's request)

The spec had the camera out of scope (stubbed). The owner asked to simulate a visual sensor, compare it with weight and
with both together, and to track expiry dates with staff checking dates at restock. Added:

* `sim/shelf.py`: each box has a lot and expiry date (own random stream, so the earlier weight results are unchanged:
  the golden-trace parity test still passes); each interaction logs exactly which boxes moved; staff inputs ("Restock",
  date keyed in, date checked on a return) are logged as UI inputs.
* `sim/camera.py`: per-visit camera reports with assumed error rates (all `camera:` in params.yaml, ASSUMPTION).
* `core/camfusion.py`: camera-only counter, weight + camera fusion, expiry-date ledger. Sensor and staff inputs only;
  a test checks that nothing in `core/` imports the simulator.
* `config/costs.yaml`: indicative prices from a web search, with links (not quotes).

**Fusion design changes, all on tuning seeds 30,000-30,099 (100 days), before any test run:**

| Problem seen | Change |
|---|---|
| Camera noticed the hand but saw no box: weight-only explanations were dropped, a real misplacement became "unknown" | Every explanation is always considered; the camera report only re-weights them |
| Decision waited for the hand to leave even when weight and camera agreed: p95 delay 3.21 s | Agreeing cases decide when both have reported; only disagreements wait for the hand to leave |
| A misread box (D read as B) was scored as a phantom: "4 out + 1 A in" won | Camera likelihood matches reports to true boxes (exact / wrong product / wrong direction / phantom / unseen); mixed in-and-out explanations get a lower prior |
| One weight event spanning two camera visits (two people seconds apart) | Weight events and camera visits are joined into connected groups |
| A box of another product leaving that the fusion never saw arrive | Allowed with a low prior |
| Stale "wrong product on the plate" list corrupted the absolute weight check | If the scale agrees with the count only without that list, the list is cleared |
| Snapshots (3% miss per box) overrode a correct weight count at low stock | In the fusion, snapshots only settle a count that is already uncertain; camera-only uses the max of 5 snapshots |
| Unseen-box probability ignored multi-box grabs; a staff restock read as "2 boxes + 2 of another product" | Unseen probability follows the per-grab model; a "Restock" press divides the other-product prior by 10 |

Tuning-seed result after these changes (100 days): fused quantity correct 99.23 % vs weight 98.42 %, end of day 99.25 %
vs 97.5 %, misplacements caught 100 % vs 90 %, false alerts 0.142 vs 0.133, p95 delay 2.94 s vs 2.93 s. Then frozen and
run once on test seeds 1,200,000-1,200,999 (blind-spot cases 1,300,000+). Results: `results/REPORT.md` sections 8-9.

## Adversarial review (2026-12-18, at the project owner's request)

Three independent reviewers, each told to break the study: (1) methods, evaluation and statistics; (2) core code,
C++ parity, firmware and dashboard; (3) camera study and the claims in the report, README and deck. Their probes used
tuning seeds or fresh seeds ≥ 5,000,000 only; their scripts were kept out of the repository. Every finding was checked
before anything was changed; the confirmed ones are below with what was done. Report section 11 has the same table.

**Checked and found sound by the reviewers:** CI formulas (Wilson, Garwood, order statistics, bootstrap); treating events
as independent (day-level bootstrap gives almost the same interval); tuning/test separation (thresholds unchanged since
the freeze, tuning.json written before the test run, no winner's curse); the 15 s → 60 s misplacement window (detection
is flat from 25 s on, because of the frozen hold times); no ground truth reaching `core/`; conservative false-alert and
event matching; Python/C++ parity (300-seed fuzz over faults, rails, gaps, restores, manual inputs: 0 differences);
HX711 driver timing; both PlatformIO builds.

### Critical findings

| Finding | Check | Action |
|---|---|---|
| Every simulated day starts from the true count, a fresh calibration and a tidy plate | Reproduced on tuning seeds 50,000+: 4 slots, weight only, 98.5 % → 85.6 % quantity correct by day 5; flat at 99 % when every misplaced box is taken back | `experiments/multiday.py` (5 × 12 h, one calibration); test seeds 1,400,000+ (below) |
| Date ledger seeded with every true date each day; unknown dates never left it | Confirmed (`camera_study.py` used `date_steps[0]`; FEFO removal always took known dates) | Ledger starts from what staff typed at installation; unknown dates leave first in, first out; camera date reads used at an undated restock; scored over 5 days, CIs clustered by slot |
| Delay timed where the core emits, single-box only | Confirmed: on screen (0.7 s polling) p95 3.53 s on 30 test days; all updates 6.7 s | `delay_p95_display` and `delay_p95_all` added to every result; reported as a FAIL on screen; not re-tuned |
| Fused misplacement gain is not from product recognition | Confirmed (120 fresh days, seeds 5,100,000+): weight 91.3 %, full camera 98.4 %, camera reporting hands only 99.2 %, no recognition 96.8 % caught | Control runs in the camera study; claims reworded everywhere |

### Major and minor findings (code)

| Finding | Action |
|---|---|
| A recount or "confirm empty" typed while a change was still settling was added again (20 + 10 restocked, recount 30 → shown 40) | Both cores: the manual input applies to the next settled weight (`rebase`, saved in NVS) |
| Negative or non-numeric recount: Python crashed the simulated dashboard; ESP32 set 0 | Refused in the core, dashboard, firmware API (strict parse) and serial (`count_ok`); slot range checked |
| Two misplaced boxes taken in one grab not matched; a recount kept stale misplaced records → endless RECOUNT_NEEDED | Matching tries the first m records of one product; a recount drops misplaced records the weight disproves |
| Far-below-zero fault after zeroing with something on the plate could not be cleared | "Confirm empty" in that fault re-zeroes from the latest reading |
| Unexplained-mass records filled the list in high-stock slots | Alerted unexplained records merge into one; a sum that cancels is dropped |
| Reboot during the 10 s alert hold lost the alert | Restored records still on hold restart their hold at the first sample |
| One glitched sample raised SENSOR_FAULT | `fault_confirm_n` = 2 (rail / far-negative samples in a row); one is skipped |
| A plate that never settles raised nothing (10-min sway: removal reported 400 s late) | SLOT_BUSY after `busy_alert_s` = 120 s (longest normal event on tuning seeds 10,000-10,099: 25 s) |
| C++ silently capped the window at 128 samples | `ss_create` refuses; the binding raises; firmware prints a settings error |
| Firmware: calibration job state leaked between slots, flash written on every settle (~635/day), unwired slots alerting, 0-based product ids, `millis()` wrap, large history replies | Job reset, slot check, `cancel s`, refuse `done` without items, 5 s skip as in calibrate.py; ref-only writes at most every 10 min; uncalibrated slots not run; ids 1-based; 64-bit `esp_timer`; history chunked from a fixed buffer, `since=` for new points only |
| Dashboard history JSON had NaN after "Unplug 10 s"; simulation errors were silent | `null`; the error is shown on the page |

Regression tests: `tests/test_review_fixes.py` (both cores). Both PlatformIO builds pass (RAM 30.0 %, flash 79.7 %).

### Major and minor findings (methods and claims)

| Finding | Action |
|---|---|
| 4-slot pass holds only pooled | Per-slot verdicts: A fails quantity shown (lower bound 96.54 %), C and D fail single-box (97.96 %, 97.74 %) |
| Restock lots assumed to weigh like the calibration boxes | `items.lot_sd_pct` (0 nominal, NOT MEASURED) and a sweep |
| Hand dwell, contact, traffic never swept | Sweeps `dwell_max` 8 s, `hand_contact` 0.8 / 1.0, `traffic` 60/day |
| Fusion always given the true camera rates; SPEC 6.7 said otherwise | Mismatch control; SPEC corrected |
| Camera-only handicapped by its slow re-count | Control: every box in view, 10 s snapshots |
| Simulated camera got help: truth-based snapshot skipping, own boxes only, perfect date reads, Restock always pressed, look-alikes as easy as any pair | Fixed in `sim/camera.py` and the date model (`p_date_misread`, `p_restock_press`, `p_id_lookalike`) |
| Hard-coded simulator numbers | Moved to params.yaml with tags (stock cap, misplace/fix delays, impact frequency, tremor, hand edges, truth filter, σ_m for theory curves); 30 test days reproduce the stored results exactly |
| μ × γ grid seeds overlapped the camera study | Grid moved to 1,600,000+ |
| Wording: "including look-alikes", sweeps footnote, near-line operating range, hands-slide numbers without a stored source, section references, per-shelf cost | Reworded; hand numbers now from `experiments/ablation.py` (tuning seeds, stored); cost total stated as not computable |

### Fusion bugs found in the multi-day check (tuning seeds 50,000+, before the test run)

| Problem seen | Change |
|---|---|
| A misplaced D box taken back with no camera report was read as −6 A boxes: own-box counts were searched only near Δ/µ̂, so "D out, no own boxes" was never a candidate | Own-box counts searched per explanation, near what the weight leaves over after it |
| "1 B + 3 C misplaced" beat "5 B restocked": the misplacement prior was charged once per visit | Prior per misplaced box; taking back a known misplaced box has its own prior (`p_remove_known_prior` 0.2); 2-5 own boxes in one visit `k_prior_multi` 0.3, 6+ `k_prior_large` 0.01 (a restock of 1-5 costs nothing) |
| A hand-rest pair from the core (unexplained change, then its undo + 1 box) was decided as two visits: one box counted twice | The pair is decided together |

Multi-day tuning check after the fixes (40 shelves): fused 99.7 % → 99.6 % over 5 days (was 99.7 → 96.8 %).

A side finding: σ̂ from 25 boxes varies by about ±14 %; an unlucky low draw narrows the k-band for a whole multi-day run.
Candidate fix (not tested): a conservative σ̂.

### Test set run again after the review (2026-12-18, all on test seeds)

| Run | Seeds | Result |
|---|---|---|
| Nominal, 1 slot, 1,000 days | 1,000,000+ | Unchanged by the core fixes: single-box 98.85 % [98.68, 99.00], quantity 99.59 %, false alerts 0.048/day; delay p95 2.93 s in the core, **3.54 s on screen (fail)**, 6.8 s over every update |
| 4 slots, 1,000 shelf-days | 1,100,000+ | Pooled pass except on-screen delay; per slot: A fails quantity shown (96.54 % lower bound), C and D fail single-box (97.96 %, 97.74 %) |
| Scenarios, 10 seeds each | 0-9 | 298 / 300, the same two misses as before |
| Sweeps, 29 conditions × 1,000 days | 1,000,000+ | 17 pass with the core delay; fail: σ_x 5 g, γ 5 %, µ 100 g, µ 300 g, stock 100, AR(1) noise (delay upper bound 3.03 s), 80 SPS, lot shift 1 % and 2 %, hand dwell to 8 s, hands always touching, 60 actions/day |
| µ × γ grid | 1,600,000+ (moved) | Same picture as before |
| Multi-day, 200 shelves × 5 days | 1,400,000+ / 1,450,000+ | Weight only 98.1 % → 84.2 % (A slot 96.2 → 68.5 %); every misplaced box taken back: flat at ~98.9 %; weight + camera 99.0 → 97.4 %; 1 slot 99.7 → 99.5 % |
| Dates over 5 days | 1,400,000+ | No entry 0 %; keyed at install and restock 94 → 96 % right, earliest right 83 → 80 %; + camera reads 96 → 97 %, earliest 87 → 85 % (earliest known 90 %) |
| Camera study, 1,000 days | 1,200,000+ | Weight 98.54 %, fused 99.22 %, hand-only camera 99.05 %, no recognition 99.20 %, worse-than-assumed camera 98.93 %, camera only all-in-view 10 s snapshots 96.94 %; misplacements caught 91.1 % → 100 % |
| Ablation (hands slide) | tuning 0-199 | False alerts 0.06/day frozen core, 0.42 without alert hold and add-hold; single-box 98.69 % vs 98.45 % |

The replay viewer's day (seed 2026) is identical with the fixed core, so the 30-second clip still matches it.

## Product names per slot (2026-12-18, at the project owner's request)

Staff type each slot's product name once: `name s <text>` on the ESP32's serial monitor, or the **Rename** button on
the dashboard (`POST /api/slot/<id>/name`, also in the simulated dashboard). The name shows on the slot's card and in
POSSIBLE_MISPLACE alerts ("looks like <name of that slot's product>"). Names are cleaned before they are stored
(control characters dropped, `"` and `\` become `'`, at most 47 bytes of UTF-8 cut on a character boundary), the same
way in `firmware/src/slotname.h` and `dashboard/live.py`; a test compiles the C++ and checks both agree, including the
JSON reader. The stored settings block grew (24 → 48 bytes for the name), so a board set up with older firmware would
start uncalibrated once; no board has been set up yet. Both PlatformIO builds pass; 123 tests pass.

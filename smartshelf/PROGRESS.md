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

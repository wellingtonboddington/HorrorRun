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

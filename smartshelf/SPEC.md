# Smart Shelf Sensor Kit: Simulation Spec (v3.1)

Implementation spec for Claude Code · v2 17 December 2026 · v3 and v3.1 18 December 2026

* v2 = v1 reviewed by Claude Opus: equations, units, pins and references checked.
* **v3 = v2 plus visual sensors (a shelf camera, alone and fused with weight) and an expiry-date ledger**, at the
  project owner's request. Additions are marked **(v3)**. Section 13 lists every change from v2 and why.
  Nothing in v2's pass targets (9.3) changed.
* **v3.1 = v3 corrected after an adversarial review** (multi-day runs, delay on screen, per-slot verdicts, date ledger,
  camera controls). Marked **(v3.1)**; listed at the end of section 13.

---

## 1. Instructions to the implementer (Claude Code)

1. Build the simulator, reference logic, tests, experiments, firmware and dashboard described in sections 6 to 11, in the phase order of section 10.
2. **Keep ground truth away from the software.** `core/` sees only timestamped raw ADC counts, the product setup and calibration results that the simulator produced *through simulated measurement*. It never sees true item weights, the true `mu_i`/`sigma_i`, the true K, true temperature or the event log. **(v3)** The same holds for the camera: the counting software sees only what a camera would report (section 6.6) and what staff type in, never which boxes really moved.
3. Keep the logic physics-based and statistical. No scripted outcomes.
4. **Keep tuning and test data separate.** Tuning uses seeds from one range and test uses a disjoint range (section 9.1). Never change a threshold after looking at test results. If you must change one, re-run the whole test set and record the change in the report.
5. **Report failures honestly.** A scenario that fails is a result. Do not tune on test data to hide it.
6. Every parameter lives in one config file with a source tag: `PAPER`, `DATASHEET`, `DERIVED`, `ASSUMPTION` or `MEASURED`. Never invent a citation or a number. If something is not in this spec, mark it `ASSUMPTION` and list it in the report. **(v3)** No camera accuracy figure for this kit exists yet: every camera parameter is `ASSUMPTION` and the ones that drive results are swept.
7. Do not change the pass targets (section 9.3). They are the project's choices, to be confirmed with the adviser.
8. At the end of each phase, update `PROGRESS.md` with what works, what fails and which assumptions you added.

## 2. Project summary

- **Field:** Industrial engineering capstone and feasibility study.
- **Location and users:** Pharmacies, Dumaguete City, Philippines.
- **Product:** Sensors plus code that attach to existing shelves. The shelf itself is not the product. **(v3)** Two sensor types are studied: a load cell per slot (weight) and a camera per shelf (vision), alone and together.
- **Problem:** Counting and monitoring inventory by hand takes labor. The survey must confirm how much.
- **Order of work:** (1) simulation, (2) research and survey, (3) build.
- **Main question:** Does the kit improve how a pharmacy counts and monitors stock? **(v3)** Sub-question: is weight, a camera, or both the better kit for the price?

## 3. Scope

**In scope**
- Detect items removed from or returned to a slot.
- Update the quantity automatically and show it on a dashboard.
- One product type assigned to each weighing slot.
- Flag an item that does not match its slot (optional user setting).
- Start with 1 slot, then 4 slots.
- **(v3) Visual sensor, in simulation:** one camera per shelf reports, per hand visit, which boxes it saw move, in or out, and which product; and periodic shelf snapshots counting the boxes in view. Compare weight only, camera only, and weight + camera fused, on the same simulated days.
- **(v3) Expiry-date ledger:** staff key in the expiry date when they restock; the system tracks the dates of the boxes in each slot as boxes are taken and returned; a camera may read the printed date.

**Out of scope for this phase**
- Checkout, payment, automatic arranging.
- Lot traceability for recalls or regulatory records (the v3 date ledger is for near-expiry visibility only).
- **(v3)** Camera hardware, camera firmware and training a product-recognition model (later phase, section 10). v2's camera stub is replaced by a simulated camera; no real camera is built in this phase.
- Telling apart products of near-identical weight, or products whose weights are near whole multiples of each other, **by weight alone**. The software must detect and warn about these pairs (section 6.5), not resolve them. **(v3)** The fused weight + camera system is expected to resolve some of them; its success rate is a result, not an assumption.

## 4. Research basis

| Source | What it supports | Limit for this project |
|---|---|---|
| Falcão et al. (2020), FAIM [1] | Detecting weight-change events from a moving mean and variance; matching the change to item weight distributions; fusing location, weight and vision. Weight noise modeled as zero-mean normal with σ_w = 5 g. Event window of 61 samples (half-window 0.5 s), variance threshold 0.01 kg². **(v3)** Also the general approach of fusing a camera with weight sensing on shelves. | Convenience store: 85 items of 33 products on 4-inch-wide plates, with cameras. The reported "up to 92.6%" identification accuracy is for their fused system. It is not a target or a prediction for this kit, **and none of its vision accuracy figures are reused as camera parameters (v3).** |
| Steiner and MacKay (2004), Scale Counting [2] | Count = total weight / average item weight. var(count) ≈ n·γ²·(1 + n/p) and bias ≈ n·γ²/p, where γ = σ/µ. Measurement bias is removed by taring. Scale resolution adds a variance term. | Small industrial parts, not medicine boxes. |
| HX711 datasheet [3] | 24-bit ADC. 10 or 80 SPS on the internal oscillator. Input noise 50 nV rms at 10 SPS and 90 nV rms at 80 SPS (gain 128). Settling time 400 ms at 10 SPS and 50 ms at 80 SPS. Full-scale input ±0.5·AVDD/128. AVDD regulator output must be at least 100 mV below VSUP. Gain drift ±5 ppm/°C, offset drift ±6 nV/°C. PD_SCK held high for more than 60 µs powers the chip down. | Electronic noise only. Excludes mechanical noise and load-cell effects. |
| Kok et al. (2024) [4] | Quotes a load-cell datasheet: sensitivity changes by less than 0.15% per 10 °C (≈ 0.015%/°C). Reports an offset trend from about 5×10⁴ s that the authors attribute to creep. | Infusion-bag weighing at 22 °C. Gives no creep rate or time constant. |
| Munser et al. (2025) [5] | 5 kg bending-beam cell with HX711. Readings depend on temperature, and a linear temperature correction was enough. Correction needs the load-cell body temperature, not air temperature. Coefficients changed between runs, so the authors re-estimate them each run. | Plant-growth weighing. The units of the temperature coefficient are not stated, so do not reuse their numbers. |

FAIM [1] notes that weight-only identification struggles when item weights are multiples of each other or vary widely. One product per slot reduces this problem, but it does not remove misplacement ambiguity.

**(v3)** No source in this list gives camera accuracy for medicine boxes on pharmacy shelves. The camera is therefore specified by its outputs and error rates (6.6), all `ASSUMPTION`, to be replaced by bench measurements (section 11).

## 5. Hardware to be modeled (and built later)

- **Board:** ESP32 development board with an **ESP32-WROOM-32** module (e.g. DevKitC, or DevKit V1 in Wokwi). On **WROVER** modules, GPIO16/17 are used by the PSRAM and are not available [6]. ESP32-S3 and ESP32-C3 boards have different pinouts, so the pin table does not apply to them.
- **Per slot:** a single-point or bar load cell (1 kg or 5 kg, chosen by the slot's maximum load) and one HX711 module.
- Rigid top and base plates, so the load passes only through the load cell.
- Dashboard on a phone or laptop over local Wi-Fi.
- Temperature sensor (optional, for drift correction). If used, mount it on the load-cell body, not in free air [5].
- **(v3) Camera (simulated now, built later):** one camera board per 4-slot shelf, e.g. an ESP32-S3 camera board (OV2640 or OV5640 sensor) or an ESP32-CAM. It is a **separate board** from the weighing ESP32, so the pin table below is unaffected; the two talk over local Wi-Fi. Mount it above and in front of the plates, aimed at the boxes and the hands reaching for them.
  - **Product recognition** needs more computing than an ESP32-CAM has for a model that tells many box designs apart. Options to compare later: on-board recognition on an ESP32-S3 with a small model, or a shared phone or PC in the pharmacy that receives frames. The study treats the recognizer only through its error rates.
  - **Lighting:** shelves near windows produce glare; the simulation's "dropout" rate stands in for it.
  - **Privacy (v3):** a camera in a pharmacy can capture customers. Aim it at the plates, not at faces; process frames on the device; keep no video. The Philippine Data Privacy Act of 2012 (Republic Act No. 10173) governs personal information; confirm the setup with the adviser and the pharmacy before any filming.
  - **Indicative prices:** `config/costs.yaml` (web listings, not quotes).

**Pins (verified for ESP32-WROOM-32):**

| Slot | HX711 DT | HX711 SCK |
|---|---|---|
| 1 | GPIO16 | GPIO17 |
| 2 | GPIO18 | GPIO19 |
| 3 | GPIO25 | GPIO26 |
| 4 | GPIO32 | GPIO33 |

None of these are strapping pins (0, 2, 5, 12, 15) or flash pins (6 to 11). GPIO25/26 are ADC2 pins, which conflict with Wi-Fi only for analog reads. Digital use is fine. If a WROVER board is chosen, move slot 1 to GPIO21/GPIO22 or GPIO4/GPIO13 and re-check.

**Power:**
- An HX711 module powered at 3.3 V **cannot** give 4.3 V excitation. The datasheet requires AVDD to be at least 100 mV below the supply [3], so excitation is at most about 3.2 V.
- If the module is powered at 5 V with one VCC pin, DOUT swings to 5 V, which is above the ESP32's 3.3 V input limit.
- **Option A (preferred):** use a module with separate VCC (analog) and VDD (digital) pins. Put VCC at 5 V and VDD at 3.3 V.
- **Option B:** power a single-pin module at 3.3 V and accept the lower excitation. Measure E+ on the real board and enter it as `MEASURED`.
- The simulator models both options (section 6.2).
- **(v3)** The camera board needs its own 5 V supply (camera boards draw far more current than an HX711).

## 6. Simulation design

### 6.1 Sensor model

All signals are in grams unless stated. For slot s at sample time t:

```
m(t)   = (1 + a·dT_cell(t)) · (L(t) + c(t)) + b·dT_cell(t) + d(t) + v(t) + e(t)
y(t)   = H(m)(t)                              # HX711 digital filter step response
raw(t) = clip( round(K · y(t)) + offset, -2^23, 2^23 - 1 )
```

- **L(t):** true load, the sum of the individual weights of items on the plate. Each placement multiplies its item's weight by an off-centre factor (1 + ε_pos), ε_pos ~ Normal(0, σ_oc), drawn once per placement (`ASSUMPTION`).
- **Item weights:** each physical item is drawn once from Normal(mu_i, sigma_i) and keeps that weight for its whole life. Damaged or partly used packs get a new weight (scenario 10).
- **a:** span temperature coefficient (per °C). **b:** zero temperature coefficient, in **g per °C**. Convert from "% of capacity per 10 °C" in the config loader.
- **dT_cell(t):** load-cell body temperature minus calibration temperature. Body temperature follows air temperature with a first-order lag τ_T (`ASSUMPTION`). The optional temperature sensor reads body temperature plus noise. It never reads the true value.
- **c(t):** creep, `dc/dt = (c_frac·L(t) − c(t)) / τ_c`. Recovery after unloading follows from the same equation.
- **d(t):** slow zero drift, a random walk with step σ_d per √hour (`ASSUMPTION`).
- **v(t):** disturbances: shelf bumps, a hand pressing or resting on the plate, and placement impact as a damped oscillation (`ASSUMPTION`, section 6.2).
- **e(t):** noise = electronic part (from the datasheet, converted to grams) + extra part (swept). White by default, optional AR(1).
- **H:** settling within 4 conversions (400 ms at 10 SPS, 50 ms at 80 SPS); 4-tap moving average shape (`ASSUMPTION`).
- **K:** counts per gram. **offset:** zero offset in counts, drawn per unit.
- **Missing samples:** if the HX711 is disconnected or powered down, no sample arrives. If the wire is broken, the reading is stuck at a rail. Both feed SENSOR_FAULT.
- **(v3) Box identity:** every physical box also carries a lot and an expiry date (section 6.9), and every hand visit logs exactly which boxes moved, in which direction and in what order. Only the simulator sees this log.

### 6.2 Parameters

All parameters live in `config/params.yaml`. Each parameter has `value`, `unit`, `tag`, `source` and `note`. v2's table is unchanged (see `config/params.yaml`, sections `hx711`, `loadcell`, `power`, `noise`, `environment`, `items`, `traffic`, `disturbances`, `core`). **(v3)** New sections:

| Parameter (v3) | Start value | Tag |
|---|---|---|
| `camera.p_event` — camera notices a hand at the slot | 0.99 | ASSUMPTION |
| `camera.p_item_seen` — a moved box is visible (not hidden in the hand) | 0.90; **swept 0.6–0.97** | ASSUMPTION |
| `camera.multi_factor` — each extra box in one grab multiplies p_item_seen by | 0.85 | ASSUMPTION |
| `camera.p_id` — a seen box gets the right product | 0.95; **swept 0.8–0.99** | ASSUMPTION |
| `camera.p_dir` — in/out direction right | 0.98 | ASSUMPTION |
| `camera.p_phantom` — a box reported that did not move, per visit | 0.03 | ASSUMPTION |
| `camera.p_dropout` — whole visit lost (glare, body in the way) | 0.02 | ASSUMPTION |
| `camera.latency_s` — result ready after the last box moved / the hand left | 1.0 s | ASSUMPTION |
| `camera.p_date_read` — printed expiry read on a seen box | 0.5 | ASSUMPTION |
| `camera.visible_capacity` — boxes per slot in view (rest hidden behind/under) | 10 of 20; also all in view | ASSUMPTION |
| `camera.p_box` — a visible box is detected in a snapshot | 0.97 | ASSUMPTION |
| `camera.snapshot_s` — snapshot interval when nothing happens | 60 s | ASSUMPTION |
| `dates.first_expiry_*`, `dates.lot_gap_*` — expiries of lots on the shelf | 60–365 d; gaps 30–180 d | ASSUMPTION |
| `dates.p_older_delivery` — a delivery expires earlier than stock on the shelf | 0.15 | ASSUMPTION |
| `dates.p_fefo` — a customer takes the earliest-expiry box | 0.7 | ASSUMPTION |
| `dates.p_entry_restock` — staff key in the date when restocking | 0.9 | ASSUMPTION |
| `dates.p_verify_return` — staff check the date of a returned box | 0.5 | ASSUMPTION |
| `fusion.assoc_slack_s`, `fusion.p_misplace_prior`, `fusion.accept_posterior` | 1.5 s, 0.05, 0.9 | ASSUMPTION (tuning seeds) |

### 6.3 Signal processing and event detection

Unchanged from v2 (two triggers: variance and mean shift; windows in seconds; σ_m measured from idle data; do not copy FAIM's thresholds). See the report for the implemented baseline (an exponential average of STABLE data delayed by one window).

### 6.4 Counting and classification

Unchanged from v2 (mu_hat from simulated calibration; acceptance band 3·√var(k) and < 0.5·mu_hat; AMBIGUOUS; absolute cross-check gated at predicted SD < 0.19 item; re-zero only when confirmed empty).

### 6.5 Alerts

Unchanged from v2 (LOW_STOCK, UNKNOWN_CHANGE, POSSIBLE_MISPLACE, RECOUNT_NEEDED, SENSOR_FAULT, OVERLOAD; look-alike check at setup). **(v3)** Also flag at setup every pair where k_b boxes of another product equal a whole number of this slot's boxes **that the counter would accept** (not only k ≤ 3): one 180 g box in a 30 g slot reads as +6.

### 6.6 Visual sensor model (v3)

There is no pixel simulation. A camera's contribution is summarized by what it reports:

- **Per hand visit** (a hand at the slot, from arrival to leaving): the list of boxes it saw move, each with predicted product, predicted direction (in/out) and, if read, the printed expiry date; the time the report is ready.
- **Errors:** a visit is missed (1 − p_event) or lost to dropout; each moved box is seen with p_item_seen × multi_factor^(its position in the grab); a seen box is misnamed with 1 − p_id (as a random other catalog product) and gets the wrong direction with 1 − p_dir; a phantom box is added with p_phantom; a date is read with p_date_read.
- **Shelf snapshots** every snapshot_s while no hand is present: the number of this slot's boxes detected, at most visible_capacity, each detected with p_box.
- The counting software sees only these reports. It never sees which boxes really moved.

### 6.7 Camera-only counting and weight + camera fusion (v3)

**Camera only:** count += (own boxes seen coming in) − (own boxes seen going out); a box of another product seen coming in raises POSSIBLE_MISPLACE. When every box is in view (the largest of the last 5 snapshots is below visible_capacity − 1), the count is reset to that number (missed detections only lower a snapshot).

**Weight + camera:** for each group of overlapping camera visits and weight events:

1. While the camera still sees the hand, weight changes are held and summed, so a resting hand never becomes boxes.
2. Hypotheses: plus or minus 1–3 boxes of another product (any catalog product), and for each, k boxes of this slot's product near what the weight leaves over (and the camera's own-box count).
3. Score = weight likelihood N(Δ; mass, var) × camera likelihood × prior. The camera likelihood matches reported boxes to true ones as exact, wrong product, wrong direction or phantom, and treats true boxes left over as unseen (with the multi-box factor). **(v3.1)** The prior is per box: each misplaced box costs p_misplace_prior, taking back a misplaced box the system knows of costs p_remove_known_prior, one never seen arriving costs p_misplace_prior²; 2–5 own boxes in one visit cost k_prior_multi and 6 or more k_prior_large (a staff restock of 1–5 boxes costs nothing). A staff "Restock" press divides the other-product prior by 10.
3a. **(v3.1)** A hand that rested on the plate shows in the core as an unexplained change followed, within unknown_hold_s, by a change that undoes it plus or minus boxes; the two are decided together.
4. If no hypothesis is within 3σ of the weight change: UNKNOWN_CHANGE, count unchanged (as v2).
5. When weight and camera agree (one weight event, same box count, no other product), decide as soon as both have reported; otherwise wait until the hand has left.
6. Absolute checks: the weight cross-check of 6.4 (net of known foreign boxes; a foreign list the scale contradicts is cleared); a snapshot may settle only a count that is already uncertain.

The fusion uses the camera's nominal error rates as its model of the camera. **A real installation must measure them** (section 11). **(v3.1)** The v3 text said the study sweeps the true rates against a fixed model; it did not (the sweep changed both together). A control now runs a camera worse than the fusion assumes (seen 0.6, product right 0.8, phantoms 0.1).

### 6.8 Camera blind spots (v3)

Weight alone cannot see swaps of equal weight, look-alike products, or whole multiples; a camera alone cannot see hidden boxes and misses boxes inside a hand. The study measures each system on these cases (section 8, scenarios 15–20).

### 6.9 Expiry dates (v3)

**Truth:** a shelf starts with two lots; each restock brings a new lot (sometimes expiring earlier than stock already there); customers take the earliest-expiry box with p_fefo, else any box; returns bring back a box a customer took. Staff press "Restock" first with p_restock_press.

**Ledger (software):** per slot, the expiry dates (or "unknown") in the order the boxes went on the shelf, **starting from what staff typed at installation** (v3 wrongly started each simulated day from the true dates).
- Removal: the dates the camera read; otherwise the earliest known date, unless a box of unknown date went on the shelf before that box (then the unknown one: first in, first out, so unknown dates leave as stock turns over).
- Addition after a staff "Restock" press: the date staff keyed in, else a date the camera read, else "unknown".
- Any other addition is a return: a date the camera read, or one staff checked, else the date of the box most recently taken out.
- On a count reconciliation: add "unknown" or remove the earliest.

**Scored hourly over five days in a row** (v3.1; one day from a perfect start hides the build-up): share of boxes whose date the ledger has right (multiset overlap), whether the earliest expiry shown is right with no unknown box in the slot, and whether the earliest *known* date is right. Confidence intervals are bootstrapped over slots, not hourly checks.

## 7. Software structure

```
smartshelf/
  SPEC.md       this document
  config/       params.yaml (tagged), products.yaml, slots.yaml, costs.yaml (v3, indicative prices)
  sim/          items, load cell, HX711, temperature, disturbances, traffic, scenarios, camera (v3), dates (v3)
  core/         filter, event detector, counter, alerts (Python reference); camfusion.py (v3): camera-only
                counter, weight + camera fusion, expiry-date ledger
  core_c/       portable C++ core, built for the host and for the ESP32
  firmware/     ESP32 app (PlatformIO), HX711 driver, NVS persistence, web server; Wokwi diagram.json + scenarios
  dashboard/    local web page: quantity, status, alerts, history
  tests/        unit tests, scenario tests, golden-trace parity tests, camera/fusion/date tests (v3)
  experiments/  Monte Carlo sweeps, camera study (v3), plots, report
  REFERENCES.md, PROGRESS.md
```

v2's notes on speed, records, firmware and Wokwi are unchanged. **(v3, for the camera build phase)** Records to add: Event.source (weight, camera, fused); Slot.camera_id; a per-slot expiry ledger. The camera study reuses the weight core's events and raw readings; it does not change the frozen weight thresholds.

## 8. Test scenarios

v2's scenarios 1–14 are unchanged. **(v3)** Added:

| # | Scenario | Expected outcome |
|---|---|---|
| 15 | Look-alike box (30.3 g) placed in a 30 g slot | Weight only: counted silently (as 7). Camera and fused: POSSIBLE_MISPLACE, count unchanged |
| 16 | 60 g box placed in a 30 g slot (whole multiple) | Weight only: +2 silently (as 14). Camera and fused: flagged, count unchanged |
| 17 | 180 g box placed in a 30 g slot | Weight only: +6 silently. Camera and fused: flagged, count unchanged |
| 18 | 30 g box swapped for a 30.3 g look-alike in one motion | Weight only: no event (as 8). Camera and fused: flagged |
| 19 | Hand rests 4 s on the plate while a box is taken | All systems: count −1, no false alert |
| 20 | Hand presses 400 g for 5 s | All systems: no count change, no alert |
| 21 | Camera loses a visit (dropout) while a box is taken | Fused: falls back to weight (−1) |
| 22 | Camera misnames an own box as another product on a restock | Fused: weight rejects the misnaming, count right |
| 23 | Restock with the date keyed in; a customer takes a newer box; a box is returned | Ledger follows the rules of 6.9; date errors only where 6.9 predicts them |

Scenarios 15–20 run as the "blind-spot" cases of the camera study (200 runs each); 21–23 are covered by unit tests of the fusion and the ledger.

## 9. Experiments and metrics

### 9.1 Runs

v2 unchanged. **(v3)** Camera study: 1,000 simulated 4-slot days on test seeds from 1,200,000, the same days for weight only, camera only and fused; blind-spot cases on seeds from 1,300,000; fusion rules developed on tuning seeds 30,000+. Sweep camera p_item_seen × p_id (4 × 4) and visible capacity (10 of 20; all in view).

**(v3.1, after the adversarial review)**
- **Several days in a row:** 200 shelves × 5 opening days of 12 h from one calibration and one starting count (test seeds 1,400,000+; 1 slot 1,450,000+; development on tuning seeds 50,000+), for weight only, camera only and fused, with half of the misplaced boxes never taken back and with all of them taken back. Every single-day run starts from the true count, a fresh calibration and a tidy plate, which is a daily recount the kit is meant to save.
- **Camera controls:** a camera that reports hand visits but no boxes; one with no product recognition; one worse than the fusion assumes; camera only with every box in view and 10 s snapshots.
- **More sweeps:** lot-to-lot mean box weight (items.lot_sd_pct), hand dwell up to 8 s, hand contact 80 % and 100 %, 60 events per slot-day.
- The µ × γ grid moved to seeds 1,600,000+ (it overlapped the camera study).

### 9.2 Report, with 95% confidence intervals

v2 unchanged. **(v3)** Also, for each of weight only, camera only and fused: misplaced boxes caught; count right at end of day; update delay; false alerts by type; blind-spot cases handled; expiry-date overlap and earliest-date-correct for each date method; indicative cost per 4-slot shelf (where the prices allow it).

**(v3.1)** The update delay is reported where the core emits the update **and** on the dashboard screen (the page polls every 0.7 s, adding 0–0.7 s), for single-box events and for every update. Four-slot results are judged **per slot** as well as pooled.

### 9.3 Pass targets

Unchanged from v2. These are project choices, not from the literature. Confirm them with the adviser. Under the nominal condition:

- Correct k in ≥ 98% of single-item events.
- Displayed quantity correct ≥ 98% of the time.
- Update delay < 3 s (95th percentile).
- Fewer than 1 false alert per slot per day.

**Pass means the bound of the 95% CI meets the target:** the lower bound for proportions, the upper bound for delay and false-alert rate.

**(v3) Proposed additional targets for a kit with a camera (to confirm with the adviser; not yet project choices):** the four targets above must still hold; misplaced boxes caught ≥ 95% (lower bound); earliest expiry shown correctly ≥ 90% of hourly checks (lower bound). Until confirmed they are reported, not used for pass/fail.

## 10. Phases and deliverables

| Phase | Work | Done when |
|---|---|---|
| A | Config loader with tags; sim for 1 slot; Python core; unit tests | Scenarios 1 to 3 pass on tuning seeds |
| B | All 14 scenarios on 1 slot; tune on tuning seeds only; freeze thresholds | Thresholds frozen in config with a date |
| C | Monte Carlo on test seeds; 4 slots; misplacement and look-alike checks | Report draft with CIs and the operating-range chart |
| D | C++ core, golden-trace parity, ESP32 firmware, Wokwi diagram and scenarios | Parity test passes; Wokwi scenarios pass |
| E | Dashboard (sim server and ESP32 serve the same API) | Shows quantity, status, alerts and history |
| F | Final report and bench-test protocol | Section 11 steps written as a checklist |
| **G (v3)** | Camera model, camera-only counter, fusion, date ledger; camera study on test seeds | Report sections with CIs; scenarios 15–23 |
| **H (v3, later)** | Camera bench test on the real target boxes; choose the recognition device; privacy review | Measured camera rates replace the ASSUMPTIONs |
| **I (v3, later)** | Camera firmware or phone app, and its link to the weighing ESP32 | Fused counting on the bench |

## 11. From simulation to real evidence

A passing simulation shows the design is plausible under the stated assumptions. It does not prove the kit works in a pharmacy.

1. Weigh at least 25 units of each test product individually (mu, sigma).
2. Log an empty and a loaded load cell for several hours with a body-temperature sensor attached (noise, creep, temperature effect, zero drift).
3. Measure E+ on the HX711 module and the real K with a reference mass.
4. Replace `ASSUMPTION` values with `MEASURED` ones and rerun.
5. Compare predicted and real accuracy on the same scripted actions.
6. For the IE evaluation, time manual and system-assisted counting, and compare both with a verified true count.
7. **(v3)** Camera bench test: film scripted take/return/misplace actions with the real target boxes under the pharmacy's lighting; measure p_item_seen (single and multi-box grabs), p_id, p_dir, phantoms, dropouts and date-read rate; check how many boxes per slot are in view. Feed the measured rates to both the simulated camera and the fusion's camera model, and rerun the camera study.
8. **(v3)** Dates: record how often staff actually key in dates at restock and how often customers take the oldest box.

## 12. Open questions (for the project owner and adviser, not for Claude Code)

- Real box weights and their spread for the target products.
- Do the target pharmacies sell loose tablets from opened boxes?
- Real traffic per slot per day, and how often staff lean on or bump shelves.
- Which ESP32 board and which HX711 module (single VCC pin or split VCC/VDD) will be bought.
- **(v3)** Is a camera acceptable to the pharmacy and its customers (privacy), and where can it be mounted with good light?
- **(v3)** Which device runs product recognition (ESP32-S3 on board, a phone, a PC), and what accuracy does it reach on the actual boxes?
- **(v3)** Budget per shelf: does catching wrong-slot boxes justify a camera board and a recognition device?
- **(v3)** Should expiry tracking include near-expiry alerts (how many days ahead)?
- **(v3)** Are the proposed camera targets (9.3) the right ones?
- **(v3.1)** Does the 3 s delay target apply on the screen, and to multi-box restocks (which wait 4 s more by design)? Measured inside the core it passes by 0.07 s; on screen it fails.
- **(v3.1)** Is a daily recount and tidy-up acceptable, or must the kit hold its count for days? Without it, weight alone drifts (misplaced boxes pile up).
- **(v3.1)** How much do boxes from different deliveries differ in mean weight? A 1–2 % shift breaks restock counting.

## 13. Changes from v2 and why (v3)

1. **Visual sensors added** at the project owner's request (scope, hardware, 6.6–6.8, scenarios 15–22, metrics, phases G–I). v2 had the camera stubbed. A shelf camera is the natural complement to weight: it sees product identity, which weight cannot (look-alikes, whole multiples, swaps), and it sees hands, which cause weight's remaining errors.
2. **Camera specified by its outputs and error rates**, not pixels, because no camera has been measured; every rate is ASSUMPTION and the decisive ones are swept. FAIM's [1] fused accuracy is not reused.
3. **Expiry-date ledger added** (3, 6.9, scenario 23) at the owner's request: staff key in dates at restock, so that taking a box out and returning it does not scramble the dates. Lot traceability stays out of scope.
4. **Setup check extended** (6.5): v2's look-alike rule stops at 3 boxes, but the counter accepts much larger k, so a 180 g box in a 30 g slot is silently +6. Found while building the camera study.
5. **Privacy added** (5): a camera in a pharmacy can capture people; RA 10173 governs personal information.
6. **Proposed camera targets** (9.3) are listed but not used for pass/fail until the adviser confirms them. v2's targets are unchanged.

### v3.1 (2026-12-18, after an adversarial review of the study)

7. **Multi-day runs, display delay, per-slot verdicts, camera controls and new sweeps** (9.1, 9.2): the review showed the single-day, in-core, pooled view hid failures.
8. **Date ledger corrected** (6.9): v3 seeded it with the true dates each day and never removed unknown dates.
9. **Fusion priors and the hand-rest pairing** (6.7) after multi-day runs on tuning seeds exposed bugs; §6.7's mismatch sentence corrected.
10. Core: a recount typed while the plate settles applies to the next settled weight; `fault_confirm_n` (2) and `busy_alert_s` (120 s, alert SLOT_BUSY) added. The pass targets are unchanged.

## 14. References

1. Falcão, J., Ruiz, C., Pan, S., Noh, H. Y., and Zhang, P. (2020). FAIM: Vision and weight sensing fusion framework for autonomous inventory monitoring in convenience stores. *Frontiers in Built Environment*, 6, 568372. https://doi.org/10.3389/fbuil.2020.568372
2. Steiner, S. H., and MacKay, R. J. (2004). Scale counting. *Technometrics*, 46(3), 348–354. https://doi.org/10.1198/004017004000000374
3. Avia Semiconductor. *HX711: 24-Bit Analog-to-Digital Converter (ADC) for Weigh Scales*, datasheet. https://cdn.sparkfun.com/datasheets/Sensors/ForceFlex/hx711_english.pdf
4. Kok, C. L., Ho, C. K., Dai, Y., Lee, T. K., Koh, Y. Y., and Chai, J. P. (2024). A novel and self-calibrating weighing sensor with intelligent peristaltic pump control for real-time closed-loop infusion monitoring in IoT-enabled sustainable medical devices. *Electronics*, 13(9), 1724. https://www.mdpi.com/2079-9292/13/9/1724
5. Munser, L., Sathyanarayanan, K. K., Raecke, J., Mansour, M. M., Uland, M. E., and Streif, S. (2025). Precise and continuous biomass measurement for plant growth using a low-cost sensor setup. *Sensors*, 25(15), 4770. https://doi.org/10.3390/s25154770
6. Espressif Systems. ESP-FAQ, Hardware design: GPIO16 and GPIO17 are used for PSRAM on ESP32-WROVER modules. https://docs.espressif.com/projects/esp-faq/en/latest/hardware-related/hardware-design.html
7. Wokwi. wokwi-hx711 part reference. https://docs.wokwi.com/parts/wokwi-hx711

Component prices are not references: see `config/costs.yaml` (web listings found on 17 December 2026, with links).

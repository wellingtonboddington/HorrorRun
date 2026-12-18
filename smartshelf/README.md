# Smart Shelf Sensor Kit: simulation, core logic, firmware and dashboard

Capstone feasibility study (industrial engineering, pharmacies in Dumaguete City). Load-cell sensors that clip onto
existing shelves, count boxes by weight, and show quantity, status and alerts on a phone or laptop. This folder
implements spec v2: a physics-based simulator, the counting logic (Python reference + identical C++ core for the
ESP32), tests, Monte Carlo experiments, ESP32 firmware with a Wokwi diagram, and a live dashboard.

**The spec:** [`SPEC.md`](SPEC.md) (v3: v2 plus visual sensors and expiry dates).

**Results so far:** see [`results/REPORT.md`](results/REPORT.md). Under the nominal (assumed) condition, all four
pass targets are met on 1,000 test days, and the same holds with 4 slots and misplacements. The report also lists
what fails and what is still an assumption.

---

## See it without installing anything

Open **`viewer/sim_viewer.html`** in any browser (double-click it; no internet needed). It replays one simulated
12-hour day on a 4-slot shelf:

* boxes on each plate (orange `?` = wrong product), a hand shape when someone is at the slot;
* **"Really on the plate"** (simulator truth) next to **"Kit shows"** (what the counting logic worked out from raw
  load-cell readings only);
* a weight chart, a whole-day strip that marks every time the kit was wrong for more than 10 s, and logs of what
  really happened against what the kit reported.

Use **Play**, the speed buttons, the time slider, and **"Next time the kit was wrong"**.

## The presentation

* **Online deck** (16 slides, can be downloaded as PowerPoint or PDF from its menu): https://claude.ai/artifact/4VkGFWDn8eSpkSs3PBv8SX
* **Offline copy:** open `presentation/slides.html` (arrow keys to move, `N` for speaker notes, `F` for full screen).
  Its source is `presentation/deck/`; rebuild with `python presentation/build_offline.py`.
* **30-second clip** of the simulation with captions: `presentation/simulation_clip_30s.mp4` (re-record with
  `node presentation/record_clip.js <absolute path to viewer/sim_viewer.html>`, needs Playwright and ffmpeg).
* The full written results, with every table and chart: [`results/REPORT.md`](results/REPORT.md).

## Camera, weight, or both; and expiry dates

Added after the main study: a simulated camera (every accuracy number assumed and swept), compared with weight alone and
with weight + camera fused, on the same 1,000 simulated 4-slot days; plus an expiry-date ledger where staff key in the
date at restock. Results: `results/REPORT.md` sections 8-9. Short version, under the assumed camera quality:

* **Weight + camera** keeps weight's accuracy and delay, and catches 99.9 % of wrong-product boxes (weight alone 91 %),
  including look-alikes and whole multiples that weight cannot see.
* **Camera alone** is much worse at counting (it cannot count boxes it cannot see, and loses boxes hidden in a hand).
* **Dates:** keying in the expiry date at restock is what matters (51 % -> 93 % of boxes with the right date); a camera
  reading printed dates adds about 1.4 points.
* Indicative part prices (not quotes) with links: `config/costs.yaml`.

Rerun: `python run.py camera` (100 days) or `python run.py camera --full` (1,000 days, about 20 minutes on 4 cores).

## Run it on your computer

You need **Python 3.10 or newer** (python.org; on Windows tick "Add python.exe to PATH" when installing).

Open a terminal in this `smartshelf` folder, then install the packages once:

```bash
pip install -r requirements.txt
```

### 1. Live dashboard (the simulated shelf running in real time)

```bash
python run.py dashboard
```

Your browser opens `http://localhost:8000`. Four slots run live at 10× speed. Press buttons to act on a slot (take
1, take 3, return, press a hand on it, bump the shelf, move a box to the next slot, restock, unplug the sensor) and
watch the kit's count, alerts and weight trace react. Grey boxes show the simulator's truth, which the kit never
sees. Stop with `Ctrl+C`. Options: `python run.py dashboard --speed 60 --port 8080 --seed 7`.

The dashboard needs only Python; no C++ compiler.

### 2. Tests

```bash
python run.py test
```

### 3. Re-run the experiments

The Monte Carlo uses the C++ core (fast). It builds itself automatically if a compiler is present:
* **Windows:** install [MSYS2](https://www.msys2.org) and its `mingw-w64-ucrt-x86_64-gcc` package, and add its `bin` folder to PATH (or use WSL).
* **macOS:** `xcode-select --install`
* **Linux:** `sudo apt install g++`

```bash
python run.py quick        # 100 days per condition, about 5-10 minutes
python run.py reproduce    # everything at 1,000 days per condition, about 40-60 minutes on 4 cores
python run.py report       # rebuild figures + results/REPORT.md from stored results
python run.py viewer       # (re)build and open the offline replay
```

On Linux/macOS, `make reproduce`, `make test` and `make dashboard` do the same.

---

## What is where

| Folder | Contents |
|---|---|
| `config/` | `params.yaml`: every parameter with value, unit, source tag (PAPER / DATASHEET / DERIVED / ASSUMPTION / MEASURED) and source; frozen core thresholds. `products.yaml`, `slots.yaml`. |
| `sim/` | Ground truth: load cell + HX711 model, temperature, creep, drift, noise, hands, bumps, traffic, scenarios, simulated setup/calibration. |
| `core/` | Python reference logic: calibration, event detector, counter, alerts, setup checks (look-alikes, operating range), camera stub. Sees raw counts only. |
| `core_c/` | The same logic in portable C++ (no heap, no STL): used by the Monte Carlo through `ctypes` and compiled into the firmware. Golden-trace parity tests require identical output to the Python reference. |
| `firmware/` | ESP32-WROOM-32 firmware (PlatformIO): HX711 driver, NVS persistence, Wi-Fi web server with the same dashboard and API, serial calibration commands; `diagram.json` + `wokwi/` scenarios. |
| `dashboard/` | `index.html` (same page on the simulator and the ESP32) and `server.py` (live simulator server). |
| `experiments/` | Monte Carlo, tuning, scenarios runner, evaluation against truth, figures, report, viewer builder. |
| `tests/` | Unit, scenario, parity, firmware-compile and API-contract tests. |
| `results/` | `REPORT.md`, figures, raw result JSON, tuning log, scenario table. |
| `presentation/` | The results deck: source (`deck/`) and an offline copy (`slides.html`). |
| `viewer/` | Offline day replay. |

Seeds: tuning used seeds 0-99,999 only; all reported results use test seeds from 1,000,000. The tuning record is
in `results/tuning.json`, and `PROGRESS.md` logs every phase and every change.

## Real hardware (later)

Wiring for ESP32-WROOM-32 (not WROVER/S3/C3):

| Slot | HX711 DT | HX711 SCK |
|---|---|---|
| 1 | GPIO16 | GPIO17 |
| 2 | GPIO18 | GPIO19 |
| 3 | GPIO25 | GPIO26 |
| 4 | GPIO32 | GPIO33 |

Power option A (preferred): an HX711 module with separate VCC (5 V, analog) and VDD (3.3 V, digital). A single-pin
module at 5 V would drive DOUT above the ESP32's 3.3 V limit. Calibrate each slot over the serial monitor (115200
baud): `tare 1`, then `ref 1 1000` with a known 1 kg mass, then `item 1` for each of 25 boxes, then
`done 1 <count>`. The bench-test protocol is in spec section 11 and in `results/REPORT.md`.

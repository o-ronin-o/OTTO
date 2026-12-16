# OTTO validation: final report

Branch: `validation`. Everything here can be rerun with `python -m validation.run_all` (see section 12).

---

## 1. The short version

**The question:** does OTTO's simulated car data (VED driving + injected faults) behave like real cars seen through a
real OBD dongle? Is it good enough to show a combustion-engine professor?

**What I did:**
- Collected 9 outside datasets of real cars and one real engine with measured faults.
- Measured reference numbers on them, compared OTTO against those numbers, and fixed what did not match.
- Fixed several bugs, added 3 test layers, and built a new, larger dataset, **fleet-v0.3**.

**Headline numbers (the original sample-v0.1, the team's fleet-v0.2 and the new fleet-v0.3):**

| What is measured | Real cars | v0.1 (8 cars) | v0.2 | v0.3 |
|---|---|---|---|---|
| Fleet checks passed (of the checks with a target) | — | 9 PASS, 2 WARN, 2 FAIL (only 1 healthy car; 2 checks had too few trips) | 9 PASS, 2 WARN, 4 FAIL | 14 PASS, 1 WARN, 0 FAIL |
| Voltage wobble inside a trip (V) | 0.06–0.25 | 0.02 (FAIL) | 0.02 (FAIL) | 0.072 (PASS) |
| Voltage change per °C (V) | −0.016 to −0.005 | −0.002 (FAIL) | +0.0007 (FAIL) | −0.0107 (PASS) |
| Voltage boost just after the start (V) | 0.05–0.45 | 0.0 (WARN) | 0.0 (WARN) | 0.255 (PASS) |
| Looks like a real logger: share of seconds the voltage reading stays the same | 84 % (carOBD dongle) | 14 % | 14 % | 85 % |
| Healthy cars with a false engine code | ≤ 5 % | can't tell (1 healthy car) | 11.4 % (FAIL) | 4.5 % (PASS) |
| Healthy cars with a false weak-battery warning | ≤ 5 % | can't tell (1 healthy car) | 29.5 % (FAIL) | 5.7 % (WARN; was 72.7 % before the battery fix) |
| Coolant model error on held-out real cold starts (carOBD / Opel / Kia, °C) | — | not measured | 4.1 / 6.4 / 8.5 | 2.3 / 3.3 / 3.5 |
| Fuel trim needed for a full vacuum leak (35 % of idle air) | +35–60 % (LiU bench, 4–6 mm hole) | not checked | +35 % (formula bug) | +54 % |
| Lean-code rule (P0171) | GM: ≥ +29 % for 35 s, 2 trips | +25 % for 60 s, 1 trip | +25 % for 60 s, 1 trip | GM rule |
| "Can a classifier tell OTTO from a real car?" Unpaired AUC on held-out trips, voltage / coolant (0.5 = can't) | same car: 0.45 / 0.59; other real cars: 1.00 | not measured | paired 1.00 / 0.93 (unpaired not measured) | **0.39 / 0.80** (copied real texture) |
| Before a fault starts, can a model guess which car will get it? AUC | 0.5 ideal | too few cars | 0.45 | 0.53 |
| Anomaly-first detector (own-car baseline): fault episodes caught / false alarms per 1000 healthy hours | — | too few cars | 38.5 % / 8.7 (8 faults) | 41.3 % / 12.8 (9 faults, twice the cars) |

v0.1 is compared in detail in section 7.7.

**Honest bottom line:**
- The physics is now backed by real numbers almost everywhere.
- Two weak spots are left:
  1. OTTO voltage is now as hard to tell from the real car as the real car is from itself. Coolant can still be
     told apart, through its early warm-up and its overshoot. That needs a two-part coolant model (7.4).
  2. Some fault strengths are my estimates, not measurements. Section 9 lists what to ask the professor.
- **Compared with the very first sample (v0.1),** voltage went from the weakest signal to one that matches a real
  dongle, and false alarms can now actually be measured (7.7).
- **Next:** make OTTO produce only what a dongle can read, and run the detector on real healthy dongle logs
  (section 11).

---

## 2. What was done, step by step

Each step was planned in writing before any code was changed:
- `00_PLAN.md` (whole plan);
- `01_AUDIT.md` (problems found);
- `02_FIXES_PLAN.md` (physics fixes);
- `03_EXTENSION_PLAN.md` (bigger dataset).

1. **Rebuilt fleet-v0.2 from the public VED files** with the teammates' unchanged code. It runs, but it does **not**
   give the same dataset as the one in git (section 4.1).
2. **Audited the repository.** I ran every test and read the injector. Results are in section 4.
3. **Collected outside data.** 9 real-car datasets, 1 engine-bench dataset and several official documents. See
   `DATASETS.md` and section 3.
4. **Built the validation layer** (`validation/` folder). Ten checks are described in section 6.
5. **Tuned the simulator on real data.** Always tuned on one half of the trips and scored on the other half.
6. **Fixed the physics.** Every change is behind a switch (`physics_version`), so the old v0.2 data can still be
   rebuilt exactly. That is checked automatically: 27 of 27 scenarios are identical.
7. **Extended the data:** 296 cars instead of 148, a 9th fault, dongle emulation, and saved inputs for
   reproducibility.
8. **Tried an anomaly-first detector** on the fleet and on the real engine bench.
9. **Measured the real-vs-real floor and copied real sensor noise** into OTTO (section 7.4).
10. **Compared with the original sample-v0.1** using the same scorecard (section 7.7).
11. **Listed what is still needed to hold up against real dongle readings** (section 11).
12. **Wrote this report.**

---

## 3. Datasets used

Download links and licences are in `DATASETS.md`. Every outside dataset is read straight from its zip by
`validation/datasets.py`, which turns it into one common per-second table (speed, rpm, airflow, coolant, voltage,
fuel trims, ...). Nothing from the outside datasets is copied into OTTO **except** the voltage and coolant "texture"
from carOBD (7.4). Everything else only gives us reference numbers or a test.

**At a glance:**

| Data | Kind | Cars | What it gave us |
|---|---|---|---|
| VED | real driving, no faults | 383 (we use 148) | the driving of every OTTO car |
| carOBD | real dongle | 1 | voltage and coolant texture, logger profile, start dips, fingerprint target |
| Opel Corsa | real dongle | 1 | 489 cold starts for coolant tuning, a slow-logger profile, a real intake leak |
| Kia Soul (HCRL) | real dongle | 1 | warm-up, healthy fuel trims |
| Levin | real dongles | about 30 | warm-up by weather, running coolant and voltage across many cars |
| Itabira | real phone app + dongle | 3 | hot-climate warm-up, coolant, voltage |
| APMonitor | real logger | 1 | running coolant and voltage on a big engine |
| LiU-ICE | real engine on a test bench, real faults | 1 engine | leak physics, test of an "unknown fault" detector |
| GM, battery, NHTSA, GAO documents | official rules and studies | — | when trouble codes set, healthy limits, how often tyres are low |
| OTTO sample-v0.1, fleet-v0.2, fleet-v0.3 | our own synthetic data | 8 / 148 / 296 | the thing being tested |

### 3.1 Our base: VED (Vehicle Energy Dataset)

- **What it is:** a year of everyday driving (Nov 2017 – Nov 2018) from 383 private cars in Ann Arbor, Michigan,
  USA, collected by the University of Michigan with OBD loggers. It's public (Oh, LeBlanc and Peng, 2019).
- **Signals:** GPS, speed, rpm, airflow (MAF), engine load, outside temperature and, on some cars, fuel rate and fuel
  trims. **No coolant temperature, no battery voltage, no tyre pressures, and no faults.**
- **How we use it:**
  - It's the real driving behind every OTTO car. Speed, rpm, airflow and load come from VED; the missing signals
    (coolant, voltage, tyres) come from physics models; faults are injected at their physical cause.
  - We keep petrol and hybrid cars with at least 15 trips and 5 hours of driving: **148 cars**.
  - Readings are lined up to one row per second, filling gaps of up to 5 s.
  - Hourly weather comes from the Detroit Metro station (72537, about 30 km away) through Meteostat.
- **Watch out:** cars are logged only 12–25 hours a year. The long gaps between logged trips are "logger off", not
  "car parked" (section 4.3 #9). Michigan driving is mild and flat, so hot, heavy drives are rare.
- **eVED** (VED plus road slope and speed limits) exists but wasn't downloaded yet.

### 3.2 Real cars seen through real dongles

These are our "what does a real dongle really show" references. None of them has a known fault, except the Opel
(see below).

**carOBD (Toyota Etios 1.5, Brazil): our main real-dongle reference**
- **What it is:** one car, 129 trips, recorded once a second with a Carloop logger plugged into the OBD port.
- **Signals:** speed, rpm, engine load, manifold pressure, intake temperature, coolant, voltage (as reported by the
  engine computer, PID 42) and fuel trims. There's no airflow sensor reading, so airflow is estimated from manifold
  pressure, rpm and intake temperature.
- **How we use it:**
  - the voltage and coolant **texture bank** that OTTO copies (128 trips);
  - the **carOBD logger profile**: voltage refreshed every 2 s in 0.0196 V steps, coolant in 1 °C steps;
  - start dips (median 11.1 V at 1 Hz) and healthy trims (long-term −0.8 %);
  - the fingerprint test and the real-vs-real floor;
  - coolant tuning (thermostat 86 °C, heat share 0.28).
- **Watch out:** it's one car from one maker. Its coolant reading only changes on about 5 % of seconds.

**Opel Corsa 1.2 (2012)**
- **What it is:** one car, 654 trips, logged with a cheap ELM327 adapter and the python-OBD library.
- **How it was recorded:** values are polled in three groups, so coolant and voltage only refresh about every
  37 s, in 0.1 V steps. That's what a slow, busy dongle looks like; it's our `elm327_slow` profile.
- **How we use it:** 489 cold starts for coolant tuning (best thermostat 95 °C), running coolant (96 °C), and voltage
  (14.1 V, start boost 0.1 V, −0.010 V per °C).
- **Watch out:** its long-term fuel trim sits at about **+14 %**. A fuel mass balance shows the car has a **real
  intake leak**, so its trims are *not* used as healthy references. It's the only real car we found with a real,
  standing air-leak fault, which makes it a good test case later (section 10).

**Kia Soul (HCRL, Korea)**
- **What it is:** one car, 44 trips by 10 different drivers, 1 Hz. It was built by a security lab to tell drivers
  apart.
- **How we use it:** warm-up (thermostat fitted at 84 °C), running coolant, and healthy fuel trims (long-term +3.1 %,
  spread 1.6 %).
- **Watch out:** few cold starts (only 4 in the held-out half), and no voltage.

**Levin vehicle telematics**
- **What it is:** about 30 cars, 7.2 million rows, many PIDs, from a telematics dongle fleet.
- **How we use it:** warm-up time by outside temperature (the main source for the cold and mild bands), running
  coolant (81–91 °C over 5 cars) and voltage across 8 cars (13.7–14.2 V).
- **Watch out:** the logger is rougher. The value 255 means "no reading" and is removed, and one car's voltage is stuck
  at 12.88 V (a stale reading, left out).

**Itabira (Minas Gerais, Brazil)**
- **What it is:** 3 cars, 355 trips in 2022, logged with the Torque Pro phone app through an ELM327 adapter, 1 Hz.
- **How we use it:** hot-climate warm-up, running coolant (88–89 °C) and voltage (13.4–14.0 V, 0.1 V steps). It's
  also a "different real car" in the real-vs-real test.
- **Watch out:** no airflow signal, and the fuel trims are decoder garbage, so they aren't used.

**APMonitor automotive (Chrysler Pacifica 3.6)**
- **What it is:** one large-engine car, 1 Hz, from a university teaching page.
- **How we use it:** running coolant (89 °C) and voltage (14.2 V).

### 3.3 Real engine with real, measured faults: LiU-ICE

- **What it is:** a 1.6 L turbo petrol engine on a test bench at Linköping University (Sweden), driven through
  standard test cycles (WLTP, FTP-75). There are 42 runs: healthy runs, 4 mm and 6 mm intake leaks, and sensor
  faults (airflow, manifold-pressure and intercooler-pressure sensors reading 5, 10 or 15 % off).
- **Why it matters:** it's the only data we found where the **size of the fault is known and measured**.
- **How we use it:**
  - check our leak physics: how much air a hole lets in, and how that changes with load (section 7.3);
  - test a "learn normal only" detector on faults it never saw.
- **Watch out:** it's a bench, not a car on the road, and the leaks are switched on, not growing over months.

### 3.4 Documents used for rules and limits

| Document | What we took from it |
|---|---|
| GM 2013 OBD-II engine diagnostics summary (13OBDG03) | When the real trouble codes set: P0171/P0172 (+29 % / −28 % trim, 35 s, 2 trips), the P0128 timed thermostat test, P0101 airflow check, P0119, P00B7 |
| Battery load-test table | Lowest allowed crank voltage by temperature: 9.6 V at 21 °C down to 8.5 V at −18 °C |
| NHTSA DOT HS 811 681 (tyre-light study) | 23 % of cars without a tyre light and 12 % with one have a tyre at least 25 % low |
| GAO-07-246R and NHTSA | Tyres lose 1–2 psi a month on their own |
| Orifice-flow law (any gas-dynamics textbook) | A leak's flow stays flat while manifold vacuum is strong, then falls as load rises. LiU confirms the shape |

### 3.5 Our own synthetic datasets (the thing being tested)

| | sample-v0.1 | fleet-v0.2 (team) | fleet-v0.2-rebuild | fleet-v0.3 (new) |
|---|---|---|---|---|
| Built by | first OTTO session, Nov 2026 (`otto_data_pipeline`, outside this repo) | teammates, `otto_injector_v0_2` | me, with the teammates' unchanged code | this work, `physics_version: v0.3` |
| Cars | 8 (7 faulty, 1 healthy) | 148 (44 healthy) | 148 (44 healthy) | 296 (88 healthy), 2 copies of each VED car |
| Driving | 5 winter months (Nov 2017 – Apr 2018), 1,002 trips | full VED year | full VED year, 17,070 trips | full VED year, 34,140 trips |
| Faults | 8 types, sped up to fit 5 months | 8 types, 104 episodes | 8 types, 104 episodes | 9 types (+ MAF drift), 208 episodes |
| Looks like | perfect 1 Hz values | perfect 1 Hz values | perfect 1 Hz values | carOBD dongle + copied real texture |
| In git | no | only the episode list and dataset card | only small summary files | only small summary files |
| Used here for | "how far have we come" (7.7) | — (rebuild doesn't match it, 4.1) | the "before" in every comparison | the "after" |

### 3.6 Looked at and rejected

| Name | Why not |
|---|---|
| Kaggle "OBD-II sensor anomaly" dataset | Mostly synthetic: physically impossible rows, a classifier separates it from real data perfectly (AUC 1.0), and its "39 cars" look like about 2 |
| OBDII-DS3 (14 Brazilian cars) | Most signals are missing in most rows, and many cars run on ethanol blends. One useful fact: 3 of the 14 everyday cars had a stored trouble code, so ordinary "healthy" cars do carry codes |
| AutoSense OBD-II | Diesel cars; our physics is petrol |
| SCANIA Component X | Truck data with hidden feature names; can't be checked |

### 3.7 Reference numbers measured on the real cars

**Reference numbers measured on the real cars** (`results/real_references.md`):

| Signal | Real value |
|---|---|
| Warm-up to 70 °C, median, outside 0–10 / 10–20 / 20–45 °C | 429 / 366 / 292 s |
| Running coolant per car | 81–96 °C |
| Charging voltage per car (running median) | 13.4–14.2 V |
| Voltage wobble inside a trip | 0.075–0.22 V |
| Voltage after the start minus after 20 min | 0.1–0.4 V |
| Voltage change per °C warmer | −0.010 to −0.015 V/°C |
| Lowest voltage at engine start, seen at 1 Hz (median) | 11.1 V |
| Healthy long-term fuel trim (carOBD, Kia) | −0.8 % and +3.1 % (spread 1.6–2.3 %) |

---

## 4. Problems found in the repository

### 4.1 Rebuilding v0.2 does not give the same dataset
- Same 148 cars, but only 59 % of the faulty cars got the same fault, and healthy battery warnings went from 7 to 13
  cars.
- **Why:** which car gets which fault depends on each car's average weather and driving. A slightly different weather
  file (or VED file) reshuffles everything.
- **Fixed for v0.3:** every dataset now saves `allocation.csv` (who got what) and `inputs.json` (checksums of every
  input file and package version). The build can reuse a saved allocation (`"allocation_file"` in the config).

### 4.2 A test file never ran
- `scenario_generator/tests/test_fault_labels,py` had a comma in its name, so it never ran.
- After renaming it, 13 of 18 tests failed, because the test helper was older than the code.
- **Fixed:** 18 of 18 now pass.

### 4.3 Physics and labelling problems in the simulator (all fixed in v0.3)

| # | Problem | Evidence |
|---|---|---|
| 1 | Fuel trim formula divided the leak by the *true* air, but the engine computer only knows the *measured* air. A full leak gave +35 % trim instead of about +54 %. | Mass balance; LiU bench (+35 % to +60 % at light load) |
| 2 | Vacuum leak flow was the same at every load. A real hole leaks less as the throttle opens. | LiU bench (section 7.3) and the orifice-flow law |
| 3 | Lean/rich code rule: +25 % for 60 s on one trip. | GM rule: filtered trim ≥ +29 % (≤ −28 %), at least 35 s, **2 trips** |
| 4 | Cooling fault too weak (about +2 °C at full strength). | Simulator run on real Toyota and Opel drives |
| 5 | Weak-battery rule was a fixed 9.6 V at every temperature. | Load-test table: 9.6 V at 21 °C down to 8.5 V at −18 °C |
| 6 | Charging voltage was a flat line (wobble 0.02 V), with no start boost and no temperature effect. | carOBD, Opel, Levin, APMonitor |
| 7 | Tyres were only topped up after a warning, so every healthy car got a tyre light. | NHTSA: 11.8 % of TPMS cars had a tyre 25 % low |
| 8 | Thermostat code used a simple "never got close" rule. | GM timed test (P0128) |
| 9 | **New finding:** healthy batteries drifted to empty. VED cars log only 12–25 h of driving a year, so gaps between logged trips are mostly "logger off", not "car parked". Standby drain over those gaps emptied the battery. | 72.7 % of healthy v0.3 cars got a weak-battery warning before this fix |

### 4.4 Analysis notebooks (`ts_analysis`)
Documented, not rewritten (they need the team's own runs):
- **Window sizes:** the Matrix Profile window sizes m = 5 / 10 are *seconds* on 1 Hz data, not 25 / 50 minutes.
- **Labels:** about 75 % of "fault" verdicts are on windows that are not labelled faulty.
- **Unbacked numbers:** the time-to-detection numbers in `MP_as_a_judge.md` have no code that produces them.
- **Answer leak:** one coolant score uses information from the label.

---

## 5. Physics changes in v0.3 (all behind `"physics_version": "v0.3"`)

| Change | Value now | Based on |
|---|---|---|
| Fuel trim uses measured air | trim = true air ÷ measured air − 1 | mass balance, LiU |
| Leak shrinks with load | isentropic orifice law (flat below 0.53 pressure ratio) | LiU bench confirms the shape |
| Lean/rich codes (P0171/P0172) | filtered trim ≥ +29 % / ≤ −28 % for ≥ 35 s, 2 trips in a row | GM 13OBDG03 |
| Thermostat code (P0128) | GM timed test: reach thermostat − 11 °C (− 31 °C when cold) within 436–1002 s of driving, 2 trips | GM 13OBDG03 |
| Cooling fault | radiator and fan lose up to 85 % (was 65 %) | full fault must be able to overheat |
| Thermostat stuck open | stays 80 % open (was 50 %) | 50 % could not fail the GM test |
| Weak battery | temperature-adjusted limit (9.6 V at 21 °C ... 8.5 V at −18 °C) | battery load-test table |
| Battery standby drain | counted for at most 4 days of a logging gap | VED logging gaps (4.3 #9): healthy weak-battery warnings fell from 72.7 % to 5.7 % |
| Battery charging | up to 0.2 × capacity per hour at half charge | normal lead-acid charge acceptance |
| Charging voltage | per-car set point 13.55–14.25 V; +0.05–0.65 V just after the start (fades over 5–15 min); −0.006 to −0.016 V per °C; load jumps, slow drift and per-car noise level | carOBD, Opel, Levin, APMonitor |
| Thermostat setting per car | 82–96 °C (was 86–92) | real cars run at 81–96 °C |
| Warm-up speed per car | heat share 0.25–0.31 (was 0.28–0.33) | fitted on real cold starts (7.2) |
| Tyres | 35 % of owners top up every 25–60 days | NHTSA TPMS study |
| **New 9th fault: MAF sensor drift** (P0101) | airflow sensor reads up to 30 % low; trims lean at every load | LiU sensor faults; repair practice |
| **Copied real texture** (`otto/texture.py`) | voltage and warm-coolant noise copied from 128 real carOBD trips (real minus physics, level removed); replaces the model's own voltage noise | fingerprint test (7.4) |
| Per-trip voltage variation | start boost × lognormal(0.6) and a ±0.06 V level per trip | carOBD trip-to-trip spread |
| **Dongle emulation** (`otto/dongle.py`) | the saved data looks like a chosen logger: refresh rate, step size, dead band. v0.3 uses the carOBD logger (voltage every 2 s in 0.0196 V steps, coolant in 1 °C, trims in 0.78 % steps) | carOBD and Opel loggers |

---

## 6. The validation layer (`validation/`)

| Check | File | What it answers |
|---|---|---|
| Unit tests (46) | `otto_injector_v0_2/tests` | Does each rule behave as designed? (9 new tests for v0.3 physics, 1 for dongles, 1 for copied texture) |
| v0.2 regression | `regression_v02.py` | Does v0.2 mode still give exactly the old output? (27/27 identical) |
| Real reference numbers | `real_checks.py` | What do real cars actually do? |
| Physics on real drives | `physics_on_real.py` | Feed a real trip's speed / rpm / airflow into OTTO: does the simulated coolant match the logged one? |
| Coolant tuning | `tune_coolant.py` | Best warm-up settings, scored on held-out trips |
| Fingerprint test | `fingerprint.py`, `texture_eval.py` | Can a classifier tell OTTO's signals from a real car's? Scored on held-out trips |
| Real-vs-real baseline | `real_vs_real.py` | What does the same test give for two real cars, i.e. the honest target? |
| Texture bank | `build_texture.py` | Real minus noise-free physics on the same drives, copied onto simulated trips |
| Fleet scorecard | `fleet_checks.py` | 16 checks of a whole fleet against the real reference numbers |
| v0.1 comparison | `compare_v01.py` | The same scorecard on the original sample-v0.1, plus two "looks like a real logger" numbers |
| Hidden-clue check | `leakage_check.py` | Before a fault starts, does anything give away which car will get it? |
| LiU engine bench | `liu_check.py` | Does our leak physics match a real engine? Can a "learn normal only" detector find unseen faults? |
| Anomaly-first baseline | `anomaly_baseline.py` | How well does a simple "learn normal, flag the rest" detector do on an OTTO fleet? |
| Run everything | `run_all.py` | Writes `results/SCORECARD.md` |

---

## 7. Results

### 7.1 Fleet scorecard (v0.2 vs v0.3)

| Group | Check | Real cars | v0.2 | v0.3 |
|---|---|---|---|---|
| possible values | rows outside physical limits (%) | 0 | 0.0 (PASS) | 0.0 (PASS) |
| possible values | coolant jumps > 3 °C in 1 s (%) | ~0 (real sensors) | 0.0003 (PASS) | 0.0 (PASS) |
| coolant | median warm-up to 70 °C, outside 0..10 °C (s) | 281–687 | 267.0 (WARN) | 331.0 (PASS) |
| coolant | median warm-up to 70 °C, outside 10..20 °C (s) | 230–603 | 238.0 (PASS) | 284.0 (PASS) |
| coolant | median warm-up to 70 °C, outside 20..45 °C (s) | 179–494 | 182.0 (PASS) | 219.0 (PASS) |
| coolant | running coolant, per-car median (°C), middle 80% of cars | 80–97 | 88–93 (PASS) | 83–96 (PASS) |
| coolant | healthy trips > 15 min that never reach 70 °C (%) | ≤ 10 | 4.6 (PASS) | 5.4 (PASS) |
| 12 V | running voltage, per-car median (V), middle 80% of cars | 13.3–14.32 | 14.03–14.44 (PASS) | 13.77–14.35 (PASS) |
| 12 V | voltage wobble inside a trip (std, V) | 0.06–0.25 | 0.02 (FAIL) | 0.072 (PASS) |
| 12 V | voltage right after start minus after 20 min (V) | 0.05–0.45 | 0.0 (WARN) | 0.255 (PASS) |
| 12 V | voltage change per °C warmer (V/°C) | -0.016–-0.005 | 0.0007 (FAIL) | -0.0107 (PASS) |
| 12 V | start dip seen at 1 Hz, median (V) | 10.49–11.94 | 10.62 (PASS) | 10.89 (PASS) |
| false alarms | healthy cars with any engine code (%) | ≤ 5 | 11.4 (FAIL) | 4.5 (PASS) |
| false alarms | healthy cars with a weak-battery warning (%) | ≤ 5 | 29.5 (FAIL) | 5.7 (WARN) |
| false alarms | share of healthy driving time with tyre light on (%) | ≤ 12 (NHTSA: 11.8% of TPMS cars had a tyre 25% low) | 2.3 (PASS) | 1.9 (PASS) |
| false alarms | healthy cars that ever get a tyre light (%) | info only | 100.0 (info) | 69.3 (info) |

**Notes:**
- **Warm-up.** All three warm-up bands pass, but OTTO cars still warm up about 20–25 % faster than the *median* real
  car (219 s vs 292 s at 20–45 °C). VED's real driving loads go into the model, so part of this may be how the VED
  cars were driven. The coolant tuning on real drives (7.2) shows the model itself is close when it gets a real
  trip's own airflow.
- **Weak battery.** The one remaining WARN, 5.7 %, is 5 of 88 healthy cars. They set in March to August, not in
  winter, so the cause is not cold. Not traced yet; the next suspect is the extra summer electrical load (+6 A above
  25 °C) on cars that only do short trips.
- **Tyre light.** "Ever got a tyre light" fell from 100 % to 69 % of healthy cars, because a third of owners now top
  up on their own. Over a full year, most real cars without regular top-ups do see the light at least once.

### 7.2 Coolant model on real cold starts (held-out half of the trips)

The simulator gets each real trip's own speed, rpm and airflow; its coolant is compared with the logged coolant.

| Car | Setting | Error (°C, typical) | Warm-up time error | End temperature error |
|---|---|---|---|---|
| carOBD Toyota (33 trips) | before | 4.1 | −4 % | +3.1 °C |
| | after (own thermostat) | **2.3** | +15 % | −0.8 °C |
| Opel Corsa (80 trips) | before | 6.4 | −12 % | −6.7 °C |
| | after | **3.3** | −1 % | −1.7 °C |
| Kia Soul (4 trips) | before | 8.5 | +5 % | +6.5 °C |
| | after | **3.5** | +21 % | +0.7 °C |

**What it means:**
- The biggest win is giving each car its own thermostat setting. Real cars run anywhere from 81 to 96 °C, so the
  fleet now draws 82–96 °C.
- One warm-up speed does not fit every car: within ±20 %, real cars differ. So the fleet draws a range.

### 7.3 LiU engine bench (real engine, real faults)

**Leak physics (fuel mass balance, no model needed):**
- **Precision.** The two healthy runs agree within 3 %.
- **Leak size at light load.** A 4 mm hole lets in 26 % of the engine's air and a 6 mm hole 28–37 %. The fuel trim
  needed is +35 % to +60 %, so the old formula (+35 % at full fault) was too low.
- **Leak against load.** Flow stays roughly flat (about 1 g/s for 4 mm) from idle up to mid load, then falls at high
  load: 0.81 g/s measured against 0.74 g/s from the orifice law. That is the shape v0.3 uses.
- **Hole size.** The 6 mm hole leaks about 1.9× as much as the 4 mm hole; hole area alone predicts 2.25×.

**"Learn normal only" detector (never saw a fault):**
- **How it works.** Small models predict airflow, manifold pressure and intercooler pressure from the other signals,
  using only 2 healthy runs. The third healthy run is held out to count false alarms.
- **Weather correction.** Pressures are taken relative to the weather's air pressure; without that, the healthy
  hold-out run was flagged 99 % of the time.

| Fault | Runs | Alarms (rule: > 20 % of the run flagged) | Share of seconds flagged (median) |
|---|---|---|---|
| healthy (held out) | 2 | **0** | 7 % |
| sensor bias ±15 % | 24 | 24 | 94 % |
| sensor bias ±10 % | 24 | 24 | 92 % |
| sensor bias ±5 % | 24 | 20 | 82 % |
| intake leak 4 mm / 6 mm | 4 | 4 | 71 % / 84 % |

- **Overall:** 72 of 76 faults found with no fault in training.
- **Which signal flagged:** for manifold-pressure faults, always the pressure model (100 %); for airflow faults, the
  airflow model 88 % of the time.

### 7.4 Fingerprint test: can a classifier tell OTTO from a real dongle?

**AUC scale:** 1.0 means the classifier always spots the simulation; 0.5 means it can't.

**Step 1: what do two real cars score?** (`real_vs_real.py`, same features and classifier)

| Comparison | All | Coolant | Voltage |
|---|---|---|---|
| carOBD vs itself (odd vs even trips) | 0.39 | 0.46 | 0.45 |
| carOBD early months vs late months | 0.88 | 0.85 | 0.86 |
| carOBD vs Opel / Levin car / Itabira car | 0.99–1.00 | 0.99–1.00 | 0.99–1.00 |

- **Every other real car is recognised instantly**: different engine, logger and driver.
- **The same car in another season already scores 0.85–0.88.**
- **So 0.5 is only reachable against the same car in the same months.** That floor (about 0.45–0.6) is the target.

**Step 2: copy the real noise instead of imitating it** (`otto/texture.py`, `build_texture.py`, `texture_eval.py`)

- **Building the bank.** For each real carOBD trip, the noise-free physics is run on the same drive, and real minus
  simulated is kept. That leftover is the real logger, regulator, electrical loads and thermostat hunting.
- **Using it.** Random chunks are added to simulated trips with their level and slow trend removed, so faults and the
  car's own set points still come from the physics. Then the dongle is applied.
- **Coolant chunks** are smoothed over 30 s first, so the real logger's 1 °C rounding isn't copied and then rounded
  again. The carOBD dongle profile also got a 0.8 °C dead band on coolant: real carOBD coolant changes on only 5 % of
  seconds.
- **Per-trip variation.** The test also showed that one real car differs a lot *between trips*: start boost about
  0–0.6 V, plus the level shifts that lights, fan and A/C cause. v0.3 now draws a start boost and a level per trip.

**Result on 67 carOBD trips the bank never saw** (the bank is built from the other 61; the car's settings are also
fitted on those 61):

| Setup | Paired: all | Paired: coolant | Paired: voltage | Unpaired: all | Unpaired: coolant | Unpaired: voltage |
|---|---|---|---|---|---|---|
| model noise, new random car each trip (old test) | 0.92 | 0.89 | 0.85 | 0.76 | 0.73 | 0.77 |
| model noise, carOBD's own settings | 0.96 | 0.89 | 0.90 | 0.87 | 0.80 | 0.81 |
| **copied real texture + per-trip variation** | **0.88** | **0.85** | **0.72** | **0.74** | **0.80** | **0.39** |
| floor: real vs real, same car, same trips | — | — | — | 0.52 | 0.59 | 0.45 |

**How to read it:**
- **Paired** compares OTTO and real on the same drives.
- **Unpaired** compares OTTO on some trips with the real car on others, the same way the floor is measured.

**What it means:**
- **Voltage is solved.** Unpaired, OTTO voltage is as hard to tell from carOBD as carOBD is from itself (0.39 vs
  0.45).
- **Coolant still gives it away** (0.80 vs 0.59). The giveaways are physics, not noise. Real coolant climbs faster in
  the first 5 minutes (26 vs 21 °C) and barely overshoots after warm-up (1 vs 3 °C). Both point to the same missing
  piece: a real engine first heats a small coolant loop through the block, then opens the big radiator loop. OTTO has
  one lump of coolant. **Next step: a two-part coolant model.**
- **Two tries that did not work:** a slow-reacting thermostat (the overshoot got worse) and a narrower thermostat
  opening range (no gain).
- **Fixed settings alone made it worse** (row 2). The old test only looked better because each trip drew a new
  random car, which happened to imitate real trip-to-trip variation.

**Limit:** the texture comes from one car (carOBD). In the fleet, each car gets its own random noise level on top. A
second 1 Hz car with voltage and coolant would make the bank less "one Toyota".

### 7.5 Hidden clues before a fault starts

| Fault | v0.2 AUC | v0.3 AUC | v0.3 cars | v0.3 trips before onset |
|---|---|---|---|---|
| all faults | 0.447 | 0.532 | 185 | 6912 |
| alternator_weakening | 0.432 | 0.536 | 22 | 1152 |
| battery_aging | 0.372 | 0.522 | 22 | 901 |
| cooling_degradation | 0.461 | 0.539 | 20 | 789 |
| ect_sensor_intermittent | 0.397 | 0.438 | 21 | 523 |
| injector_leak | 0.388 | 0.516 | 21 | 752 |
| maf_sensor_drift | — | 0.533 | 20 | 720 |
| slow_tire_leak | 0.36 | 0.435 | 21 | 849 |
| thermostat_stuck_open | 0.455 | 0.515 | 18 | 610 |
| vacuum_leak | 0.347 | 0.537 | 20 | 616 |

AUC near 0.5 = no hidden clue (values below 0.5 are noise from small groups of cars).

**A lesson from this check:** the first version compared trips from before the onset with healthy trips from the
whole year and gave AUC 0.66 on v0.3. Trips before an onset come mostly from the first months of the record
(winter), and v0.3 voltage really depends on temperature, so the season gave it away, not the fault. With healthy
trips taken from the same calendar months, the AUC is 0.53. Copies of the same VED car are also kept in the same
fold. Any model trained on OTTO must avoid the same season trap: compare like with like in time. Features: the 8 per-trip health signs plus outside temperature, speed and trip length.

### 7.6 Anomaly-first detector on the fleet

**What it is:**
- Per trip it computes 8 health signs: trim at idle, trim at cruise, running coolant, coolant rise, coolant jumps,
  running voltage, start voltage, and the tyre spread.
- "Normal" comes only from healthy cars in the training folds. Each car's own first 10 trips are its personal normal,
  just as a dongle would learn after being plugged in.
- An alarm needs 3 unusual trips in a row.
- It names a system (air/fuel, cooling, coolant sensor, charging, battery, tyres).
- It never saw a fault, so every fault is "unknown" to it.

| Fleet | Normal learned from | Fault episodes | Caught | Caught when a code set | Right system named | False alarms / 1000 h (healthy) | Median days alarm before code |
|---|---|---|---|---|---|---|---|
| fleet-v0.2-rebuild | fleet normal | 104 | 35.6 % | 51.6 % | 81.1 % | 21.08 | -2.4 |
| fleet-v0.2-rebuild | own-car baseline | 104 | 38.5 % | 58.1 % | 92.5 % | 8.68 | -0.8 |
| fleet-v0.3 | fleet normal | 208 | 34.1 % | 49.6 % | 93.0 % | 11.45 | -3.1 |
| fleet-v0.3 | own-car baseline | 208 | 41.3 % | 60.6 % | 88.4 % | 12.8 | 0.0 |

Per fault, fleet-v0.3, own-car baseline:

| Fault | Episodes | Caught | Code set | Caught when code set | Right system | Median days before code | Caught before the code |
|---|---|---|---|---|---|---|---|
| alternator_weakening | 23 | 56.5 % | 21 | 61.9 % | 100.0 % | 40.7 | 76.9 % |
| battery_aging | 23 | 43.5 % | 20 | 50.0 % | 100.0 % | -0.6 | 20.0 % |
| cooling_degradation | 24 | 8.3 % | 10 | 20.0 % | 0.0 % | 13.4 | 50.0 % |
| ect_sensor_intermittent | 24 | 45.8 % | 19 | 57.9 % | 90.9 % | -19.5 | 18.2 % |
| injector_leak | 23 | 56.5 % | 9 | 88.9 % | 84.6 % | 17.0 | 100.0 % |
| maf_sensor_drift | 23 | 39.1 % | 12 | 75.0 % | 88.9 % | -7.0 | 22.2 % |
| slow_tire_leak | 22 | 68.2 % | 22 | 68.2 % | 100.0 % | -0.5 | 40.0 % |
| thermostat_stuck_open | 23 | 13.0 % | 2 | 0.0 % | 33.3 % | nan | nan % |
| vacuum_leak | 23 | 43.5 % | 12 | 75.0 % | 80.0 % | 0.0 | 55.6 % |

**How to read it:**
- **caught:** an alarm came after the fault started and before it was repaired.
- **caught when a code set:** the same, but only for episodes where the real trouble code eventually came on, so the
  fault was strong enough to be seen.
- **days before code:** positive means the alarm came *before* the trouble code, which is the predictive-maintenance
  value.

**Lessons:**
1. **Each car's own baseline catches more.** On v0.3 it catches 41.3 % of episodes vs 34.1 % for a fleet-wide normal,
   and 61 % vs 50 % of the episodes where a code eventually set. False alarms are similar (12.8 vs 11.5 per 1000 h).
   On v0.2 the own-car baseline also cut false alarms from 21 to 9 per 1000 h.
   - **Why v0.3 has more false alarms than v0.2:** v0.3 healthy cars are more varied (thermostat 82–96 °C, voltage
     texture, boost per trip), so "normal" is wider and harder to learn.
   - **What 12.8 per 1000 h means:** a typical car drives 300–500 h a year, so that is about **4–6 false alarms per
     car per year**. Far too many for a product: this is a baseline to beat, not a product.
2. **VED logs are sparse.** Many cars sit unlogged for weeks, so a fault often grows unseen and the code fires on the
   first trip back. "3 trips in a row" is then too slow; a production detector should count persistence in **days**.
3. **Strengths and weaknesses.**
   - **Caught before the code:** the weak alternator in 77 % of caught episodes, about 41 days early; injector leaks
     in 100 %, about 17 days early.
   - **Hard to see:** cooling degradation (caught 8 %) only shows on hot, heavy drives, and VED's Michigan driving
     rarely has those. The stuck-open thermostat (13 %) is mostly visible in cold weather.
   - **Practical point:** these two faults need targeted signs (coolant against load, warm-up against weather), not
     generic ones.

### 7.7 How far we came from the original sample-v0.1

`compare_v01.py` runs the same scorecard, with the same real reference numbers, on all three versions. Full table:
`results/compare_v01.md`.

**How the comparison is made:**
- v0.1 has only one healthy car. So besides that one car, it's also scored on all 8 cars using only the trips
  *before* any fault started.
- The fleets are scored the same two ways. Both views give the same verdicts on every voltage check.
- In the "before the fault" view, the false-alarm checks are left out, because those cars aren't healthy cars.

| Check | Real cars | v0.1 (8 cars, before faults) | v0.2-rebuild (44 healthy cars) | v0.3 (88 healthy cars) |
|---|---|---|---|---|
| Voltage wobble inside a trip (V) | 0.06–0.25 | 0.02 ❌ | 0.02 ❌ | **0.072 ✅** |
| Voltage change per °C warmer (V/°C) | −0.016 to −0.005 | −0.002 ❌ | +0.0007 ❌ | **−0.0107 ✅** |
| Voltage boost just after the start (V) | 0.05–0.45 | 0.0 ⚠️ | 0.0 ⚠️ | **0.255 ✅** |
| Warm-up to 70 °C, under 10 °C outside (s) | 281–687 | 253 ⚠️ | 267 ⚠️ | **331 ✅** |
| Warm-up to 70 °C, 10–20 °C outside (s) | 230–603 | 232 ✅ | 238 ✅ | 284 ✅ |
| Running coolant, middle 80 % of cars (°C) | 80–97 | 89–93 ✅ | 88–93 ✅ | 83–96 ✅ |
| Running voltage, middle 80 % of cars (V) | 13.3–14.32 | 14.04–14.39 ✅ | 14.03–14.44 ✅ | 13.77–14.35 ✅ |
| Start dip at 1 Hz (V) | 10.49–11.94 | 10.79 ✅ | 10.62 ✅ | 10.89 ✅ |
| Healthy cars with a false engine code | ≤ 5 % | can't tell (1 healthy car) | 11.4 % ❌ | **4.5 % ✅** |
| Healthy cars with a false weak-battery warning | ≤ 5 % | can't tell (1 healthy car) | 29.5 % ❌ | 5.7 % ⚠️ |
| Impossible values, coolant jumps | 0 | 0 ✅ | 0 ✅ | 0 ✅ |

**Does it look like it came through a real dongle?**

| | Real carOBD dongle | v0.1 | v0.2-rebuild | v0.3 |
|---|---|---|---|---|
| Running seconds where the voltage reading stays the same | 83.7 % | 13.9 % | 13.9 % | **85.0 %** |
| Running seconds where coolant reverses direction (flicker) | 0 % | 0.23 % | 0.17 % | 0.11 % |

**What changed, in plain words:**
- **Voltage was the weakest part of v0.1, and v0.2 inherited it.** v0.1 used a fixed charging voltage per car
  (14.0–14.5 V), rounded to 0.01 V. It had no wobble, no boost after the start, and no reaction to weather. v0.3
  behaves like a real charging system, and in the fingerprint test it's now as hard to tell from the real car as the
  real car is from itself (7.4).
- **v0.1 and v0.2 didn't look like a dongle.** A real dongle refreshes slowly and in fixed steps, so the reading
  stays put most seconds. v0.1 and v0.2 changed almost every second, which a model could learn as a "this is
  synthetic" giveaway. v0.3 matches the real logger.
- **Warm-ups were slightly too fast in cold weather** in v0.1 and v0.2. Tuning on three real cars fixed that (7.2).
- **False alarms couldn't be measured in v0.1**, with a single healthy car. v0.2 was too high, and v0.3 is close to
  target.
- **Fault rules are now the real ones.** v0.1 and v0.2 set the lean code at +25 % trim for 60 s on one trip. v0.3
  uses GM's rule (+29 %, 35 s, two trips in a row).
- **Things v0.1 couldn't show at all** because it had 8 cars:
  - whether faults leave hidden clues before they start (7.5);
  - how well an anomaly-first detector does (7.6);
  - honest per-car scoring with separate folds.

  v0.3 measures all of these.
- **Still the same in all three:** running coolant, running voltage level, start dip and impossible values were fine
  from the start.
- **Still not fixed:** coolant flicker (0.11 % vs 0 % real) and coolant shape (fingerprint AUC 0.80 vs floor 0.59).
  Both need the two-part coolant model (7.4).

---

## 8. The bigger dataset (fleet-v0.3)

- **296 cars** (148 real VED cars × 2 copies). Each copy has its own car settings, its own fault (or none) and its own
  timing, and stays in the same fold as its real car, so no model is tested on a copy of a training car.
- **9 faults** (MAF sensor drift added) plus healthy cars.
- **Dongle emulation:** the saved signals look like the carOBD logger. Other profiles are available (`elm327_slow`,
  `ideal`). Codes are still decided on the true values, as in a real car.
- **Reproducible:** `allocation.csv` and `inputs.json` are saved with the data.
- **Size:** about 650 MB, not in git. Rebuild with `python build_sample.py config/fleet_v0_3.json` (about 17 min on
  16 cores).

---

## 9. Questions for the combustion-engine professor

These values are estimates or choices of mine. Please confirm or correct them:

1. **Stuck-open thermostat:** is it realistic that it stays about **80 %** open? 50 % could not fail the GM warm-up
   test.
2. **Cooling degradation:** at full strength, the radiator and fan lose **85 %** of their effect. Is that a realistic
   "end of life" for a clogged radiator plus a weak fan?
3. **MAF drift:** the sensor under-reads by up to **30 %**. What is typical for a dirty or aging hot-film sensor?
4. **Vacuum leak size:** at full fault, 35 % of the engine's idle air comes through the leak, which needs about +54 %
   fuel trim. The LiU 6 mm hole gives 28–37 % at light load, and the 4 mm hole 26 %. Is a 6 mm hole a fair "worst
   case"?
5. **Warm-up heat share:** 25–31 % of fuel energy goes to the coolant during warm-up. Is that plausible for small
   petrol engines?
6. **Battery:** a weak battery is judged by crank voltage against a temperature-adjusted load-test limit. Is that how
   they would judge it from a 1 Hz dongle?
7. **What is missing:** are there faults a dongle could see that we left out? Candidates: misfire (needs rpm at high
   rate), O2 sensor aging (needs O2 PIDs), EGR, a clogged catalyst.

---

## 10. Modelling suggestions

1. **Go anomaly-first.**
   - Learn each car's own normal (first 1–2 weeks), then flag departures in physics-based health signs (sections 7.3
     and 7.6).
   - Only then classify *which system*. A fixed 8- or 9-class classifier cannot handle a fault it never saw.
2. **Use physics residuals, not raw signals.** Examples:
   - trim at idle vs trim at cruise (leak vs MAF drift);
   - coolant against the warm-up expected for this weather;
   - voltage against the expected set point.
   These transfer between cars much better than raw values.
3. **Count persistence in days**, not trips, because of the sparse VED driving.
4. **Always score by car.** Keep replicas in their real car's fold, as the build does now. Report:
   - detection rate per fault;
   - false alarms per 1000 h on healthy cars;
   - days of warning before the trouble code.
5. **Test on real data whenever possible.** Before trusting a model on OTTO data, run it on the LiU bench (real
   faults) and on the Opel Corsa, which has a real intake leak.
6. **Matrix Profile notebooks:** fix the window sizes (seconds vs minutes) and evaluate on labelled windows only (see
   4.4).

---

## 11. Making OTTO hold up against real dongle readings (next steps)

The final product will only ever see what a cheap OBD dongle reads. v0.3 already looks like one dongle (carOBD).
These are the gaps still left, in order of value. Collecting our own car data is ruled out, so everything below uses
data we already have, or the professor's lab if they can help.

### 11.1 Only produce what a dongle can read

A dongle can only ask the car for a fixed menu of values (PIDs). Some OTTO columns aren't on that menu for most
cars:

| OTTO signal | What a real dongle gives | What to change |
|---|---|---|
| Four tyre pressures, every second | Not part of standard OBD. Some cars give them through maker-specific codes; many cars don't measure pressure at all and only light a warning lamp | Tyre pressures only on some cars; the rest show just the warning light |
| Airflow (`maf_gs`) | Only on cars with an airflow sensor. Many cars, including the carOBD Toyota, use a manifold-pressure sensor instead | Draw the sensor type per car; the airflow-sensor fault (P0101) only exists on airflow-sensor cars |
| Trouble code text, every second | Codes are read occasionally: "pending" after the first bad trip, "stored" plus the check-engine light after the second | Split into pending, stored and check-engine light, polled every few minutes |
| Battery voltage | Either from the engine computer (PID 42, fine steps, as on carOBD), or from the dongle's own pin (0.1 V steps, often a little off, as on the Opel and Itabira logs) | Draw the source per car and add a small fixed offset for the dongle-pin reading |
| Coolant, fuel trims | Standard and supported almost everywhere | Fine as they are |

Any detector should be trained only on signals a customer's dongle will really deliver.

### 11.2 Record like a dongle, not one particular dongle

- **Polling budget.** A cheap dongle can only answer so many questions per second. The more values it's asked for,
  the slower each one updates: 2 s on carOBD, about 37 s on the Opel. `otto/dongle.py` should work out each value's
  refresh time from the list of values and a per-car dongle speed, instead of using fixed times.
- **Mix loggers across the fleet.** Give each car a random logger profile, so a detector doesn't learn one dongle's
  habits.
- **Real logging problems.** Missing chunks, reconnects, uneven timestamps, "NO DATA" answers, and records with the
  key on but the engine off. OTTO has none of these yet.
- **The dongle's own power draw.** A dongle left plugged in slowly drains a parked battery, and some cheap clones draw
  a lot. This matters for the battery fault, and it might also explain part of the remaining 5.7 % of healthy cars
  with weak-battery warnings.

### 11.3 Test on real dongle data we already have

1. **Run the detector on real healthy cars. This is the most important test, and it's quick.**
   - Train the anomaly detector (7.6) on OTTO, then run it on carOBD, the Levin cars, Itabira and the Opel.
   - Every alarm on a healthy real car is a false alarm. The rate should be close to the 12.8 per 1000 h seen on OTTO's
     healthy cars.
   - The Opel should be flagged, because it has a real intake leak.
2. **Aim for "just another car in the crowd".** Real cars are told apart from each other at AUC 0.99–1.00 (7.4), so
   "fool the classifier against one car" isn't the right goal for a whole fleet. Instead, check that each OTTO car
   sits as close to its nearest real car as real cars sit to each other.
3. **Test the texture on a car it didn't come from.** Build a second texture bank from a Levin or Itabira car, and
   score each bank on the other car. That shows whether the voltage result holds beyond one Toyota.

### 11.4 Real faults through a real dongle

The LiU bench (7.3) has real faults but no dongle. The strongest single piece of evidence would be a few controlled
faults recorded through an ordinary OBD dongle: a small intake leak, a removed thermostat, an old battery. This is
worth asking the combustion-engine professor about (section 9), in case their lab has an engine or car where that is
safe to do.

---

## 12. How to rerun everything

```bash
python -m validation.fetch_data                                  # external data into validation/data/external
python -m validation.build_texture --all-trips                   # real-texture bank for the fleet build
python -m validation.build_texture                               # tune-half bank for the fingerprint test
cd otto_injector_v0_2
python build_sample.py config/fleet_v0_3.json                    # about 17 min
python -m pytest -q tests                                        # 46 tests
cd ..
python -m validation.run_all                                     # all checks -> validation/results/SCORECARD.md
python -m validation.run_all --quick                             # skips the 20-min coolant tuning
python -m validation.compare_v01 --v01 PATH/sample-v0.1          # v0.1 comparison on its own (also part of run_all)
```

---

## 13. Limits of this work

- **Few reference cars.** The voltage "real dongle" reference is mostly one car (carOBD); Levin adds about 30 cars,
  but its logger is rougher.
- **Fault strengths.** These come from documents, the bench and reasoning, not from real cars that developed the same
  faults slowly over months. No such public dataset was found.
- **VED has no coolant or voltage.** Those signals are fully simulated, and only checked against other cars.
- **eVED was not downloaded.** It would add road grade, which matters for load and coolant.
- **sample-v0.1 is small.** It has 8 cars, one of them healthy, over five winter months. Its scores show the
  direction of change, not exact rates.
- **Not yet tested on real dongles end to end.** The detector has been run on the LiU bench, but not yet on the real
  healthy dongle logs (11.3).

---

## 14. References

- **VED:** Oh, LeBlanc, Peng, *Vehicle Energy Dataset (VED)*, arXiv 1905.02081; github.com/gsoh/VED.
- **LiU-ICE:** Jung et al., *The LiU-ICE benchmark: an industrial fault diagnosis case study*, arXiv 2408.13269 (2024);
  and Jung et al., *Control Engineering Practice* 164:106427 (2025).
- **Theissler 2017:** *Detecting known and unknown faults in automotive systems using ensemble-based anomaly
  detection*, Knowledge-Based Systems 123:163–173, doi 10.1016/j.knosys.2017.02.023.
- **COSMO:** Byttner, Rögnvaldsson et al., consensus self-organized models for fleet fault detection, SAE 2008-01-1297
  and the 2011 journal version.
- **Wu and Keogh:** *Current time series anomaly detection benchmarks are flawed and are creating the illusion of
  progress*. This is why our checks use per-car splits and held-out data.
- **GM:** 2013 OBD-II engine diagnostics summary 13OBDG03 (thresholds for P0101, P0128, P0171/P0172, P0119, P00B7).
- **NHTSA:** DOT HS 811 681 (TPMS effectiveness: 23.1 % / 11.8 % of cars with a tyre at least 25 % low).
- **GAO:** GAO-07-246R (tyre under-inflation; natural loss of 1–2 psi per month).
- **Battery:** load-test tables (half the CCA for 15 s, temperature-adjusted minimum voltage).
- **Datasets:** see `DATASETS.md`.

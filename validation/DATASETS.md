# External data used to check OTTO

Plain-language descriptions of every dataset (what it is, how it was recorded, what we used it for, what to watch out
for), including OTTO's own sample-v0.1 / fleet-v0.2 / fleet-v0.3, are in `FINAL_REPORT.md` section 3.

Download: `python -m validation.fetch_data` (saves into `validation/data/external/`, which git ignores).
Loaders: `validation/datasets.py`. Every dataset is read straight from its zip and turned into the same table
(speed, rpm, airflow, coolant, voltage, fuel trims, ...).

**Licences.** Check each source page before you redistribute anything. We only use these datasets to measure
reference numbers and to test our models. Nothing from them is copied into the OTTO fleet.

## Real cars, real dongles (used)

| Name | What it is | Size | What we use it for | Source |
|---|---|---|---|---|
| **VED** (our base) | 383 cars in Ann Arbor, USA, Nov 2017 – Nov 2018. Speed, rpm, airflow, fuel and trims; no coolant or voltage. | 54 weekly files | Driving input for the whole OTTO fleet. | github.com/gsoh/VED |
| **eVED** | VED plus elevation and speed limits. | — | Not downloaded yet. Useful later for road grade. | bitbucket.org/datarepo/eved-dataset |
| **carOBD** | 1 Toyota Etios 1.5, Brazil, Carloop logger, 1 Hz, 129 trips. | 4 MB | Coolant warm-up, voltage noise, crank dips, healthy fuel trims. Our "real dongle" reference. | github.com/eron93br/carOBD |
| **Opel Corsa 1.2** | 1 car, ELM327 + python-OBD, 654 trips. | 143 MB | Coolant warm-up on 489 cold starts. Its fuel trims show a **real intake leak**. | kaggle.com/datasets/pedro2025/obd2-panel-opel-2012 |
| **Kia Soul (HCRL)** | 1 car, Korea, 1 Hz, 44 trips, 10 drivers. | 18 MB | Coolant warm-up, healthy fuel trims. | ocslab.hksecurity.net/Datasets/driving-dataset |
| **Levin telematics** | About 30 cars (China), many PIDs, 7.2 M rows. | 616 MB | Warm-up bands, running coolant, voltage across many cars. | kaggle.com/datasets/yunlevin/levin-vehicle-telematics |
| **Itabira, Brazil** | 3 cars, Torque Pro app + ELM327, 1 Hz, 355 trips, 2022. | 17 MB | Hot-climate warm-up, running coolant, voltage with 0.1 V steps. Fuel trims are decoder garbage. | kaggle.com/datasets/brunops2/obd-2-vehicular-dataset-trace |
| **APMonitor automotive** | 1 Chrysler Pacifica 3.6, 1 Hz. | 12 MB | Running coolant and voltage. | apmonitor.com/pds/index.php/Main/AutomotiveMonitoring |

## Real engine with known, measured faults (used)

| Name | What it is | What we use it for | Source |
|---|---|---|---|
| **LiU-ICE** | A 1.6 L turbo petrol engine on a test bench, run on WLTP and FTP-75. Faults: 4 mm and 6 mm intake leaks, and ±5/10/15 % bias on the airflow, manifold-pressure and intercooler-pressure sensors. 42 runs. | Leak size against engine load (does our leak model behave like a real hole?), and a "learn normal only" anomaly detector tested on faults it never saw. `validation/liu_check.py` | vehsys.gitlab-pages.liu.se/diagnostic_competition (Jung et al. 2024, arXiv 2408.13269) |

## Reference documents (used for rules and thresholds)

| Document | What we took from it |
|---|---|
| GM 2013 OBD-II engine diagnostics summary (13OBDG03) | When the real codes set: P0171/P0172 lean/rich limits (+29 % / −28 %, 2 trips), the P0128 timed thermostat test, P0101 airflow rationality, P0119, P00B7. |
| Battery load-test table (half the CCA for 15 s) | Minimum crank voltage against temperature: 9.6 V at 21 °C down to 8.5 V at −18 °C. |
| NHTSA DOT HS 811 681 (TPMS study) | 23 % of cars without TPMS and 12 % with TPMS have a tyre at least 25 % low. |
| GAO-07-246R and NHTSA | Tyres lose 1–2 psi per month naturally. |
| Isentropic orifice flow (any gas-dynamics textbook) | Leak flow is flat while the manifold is below 0.53 bar ratio, then falls as load rises. LiU confirms this. |

## Looked at and rejected

| Name | Why not |
|---|---|
| OBD-II sensor anomaly dataset (Kaggle, qasimghumman) | Mostly synthetic. It has physically impossible rows, a classifier tells it from real data perfectly (AUC 1.0), and its "39 cars" look like about 2. |
| OBDII-DS3 (Kaggle, cephasax) | 14 Brazilian cars, but most signals are missing in most rows, and many cars run on ethanol blends. One fact is useful: 3 of the 14 everyday cars had a stored trouble code while being logged (P0133 slow oxygen sensor, a C0300 chassis code, and one car with odd codes). So ordinary "healthy" cars do carry codes. |
| AutoSense OBD-II | Diesel cars (ANCEL scanner), with codes written down by hand. Our physics is petrol, so it does not fit. |
| SCANIA Component X | Truck data with anonymised features; could not be checked. |

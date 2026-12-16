# OTTO synthetic fault dataset - fleet-v0.3

Real VED driving, physics-model signals, faults injected at their cause. Seed 42; same inputs give the same data.

> Physics v0.3: coolant, 12 V, fuel-trim and tyre behaviour checked against real cars and a real engine bench, and code rules follow GM's OBD-II monitors (see `validation/FINAL_REPORT.md` on the validation branch). Signals as recorded by the `carobd` dongle profile. Fault progression is still accelerated, and some fault strengths are estimates.

Cars: 296 (88 healthy). Windows: 43,362.

## Files
`timeseries_1hz/` (one parquet per car, `pd.read_parquet` reads the folder), `timeseries_1hz_preview.csv`,
`windows_5min.csv`, `trips.csv`, `events.csv`, `episodes.csv`, `vehicles.csv`, `healthy_code_rates.csv`, `plots/`.

## Evaluation protocol
- 5-fold cross-validation by car (`fold`). Never split by window.
- Score early warning only on windows with `early_warning_eval = 1` (before the fault's own code, not masked).
- Time-to-event: use `episodes.csv`. `masked` and `not_started` episodes are excluded.
- Report metrics on all episodes and on those with `observable = 1`.
- Not model inputs: identifiers, GPS, `odo_km`, `timestamp`, all label columns, `maintenance_event`, `hidden_*`.

## Cars per condition and fold
| condition | 0 | 1 | 2 | 3 | 4 |
|---|---|---|---|---|---|
| alternator_weakening | 5 | 2 | 9 | 4 | 3 |
| battery_aging | 2 | 6 | 5 | 5 | 5 |
| cooling_degradation | 5 | 3 | 3 | 5 | 8 |
| ect_sensor_intermittent | 4 | 3 | 5 | 6 | 6 |
| injector_leak | 5 | 7 | 3 | 3 | 5 |
| maf_sensor_drift | 4 | 5 | 6 | 3 | 5 |
| none | 17 | 21 | 15 | 19 | 16 |
| slow_tire_leak | 6 | 4 | 5 | 3 | 4 |
| thermostat_stuck_open | 4 | 4 | 4 | 7 | 4 |
| vacuum_leak | 6 | 5 | 3 | 5 | 4 |

## Episode outcomes
`observable`: a full-severity, never-repaired trial on the same driving raises the code at least once.
`twin_also_fired`: the healthy twin raised the same code in the same period, so that warning may not be due to the fault.

| fault_type | censored | event | masked | not_started | observable | twin_also_fired | episodes |
|---|---|---|---|---|---|---|---|
| alternator_weakening | 1 | 21 | 0 | 1 | 23 | 0 | 23 |
| battery_aging | 2 | 20 | 0 | 1 | 23 | 0 | 23 |
| cooling_degradation | 12 | 10 | 0 | 2 | 19 | 0 | 24 |
| ect_sensor_intermittent | 3 | 19 | 0 | 2 | 24 | 0 | 24 |
| injector_leak | 12 | 9 | 0 | 2 | 17 | 0 | 23 |
| maf_sensor_drift | 8 | 12 | 0 | 3 | 19 | 0 | 23 |
| slow_tire_leak | 0 | 22 | 0 | 0 | 22 | 1 | 22 |
| thermostat_stuck_open | 17 | 2 | 0 | 4 | 2 | 0 | 23 |
| vacuum_leak | 8 | 12 | 1 | 2 | 23 | 0 | 23 |

## Warning codes on healthy cars
| code | healthy_cars_with_code | healthy_cars | sets_per_1000_h |
|---|---|---|---|
| P0128 | 0 | 88 | 0.0 |
| P0217 | 0 | 88 | 0.0 |
| OTTO_BATT_WEAK | 5 | 88 | 3.31 |
| P0562 | 1 | 88 | 1.33 |
| P0171 | 3 | 88 | 1.99 |
| P0172 | 0 | 88 | 0.0 |
| TPMS_LOW | 61 | 88 | 64.95 |
| P0119 | 0 | 88 | 0.0 |
| P0101 | 0 | 88 | 0.0 |
| BRAKE_WEAR | 0 | 88 | 0.0 |

## Fault catalog
| fault | warning_code | injected_cause | signals_moved |
|---|---|---|---|
| thermostat_stuck_open | P0128 | thermostat valve held partly open | ect_c (slow warm-up, low running temp), fuel_lph |
| cooling_degradation | P0217 | radiator + fan effectiveness reduced (leak / clog / weak fan) | ect_c (running temp creeps up, overshoots under load) |
| battery_aging | OTTO_BATT_WEAK | 12 V capacity loss + internal resistance growth | v_batt (lower rest voltage, deeper crank dip, slower recovery) |
| alternator_weakening | P0562 | regulator set-point and output current drop | v_batt (running voltage sags, battery drains while driving) |
| vacuum_leak | P0171 | unmetered air enters after the MAF sensor | stft_pct/ltft_pct go positive, maf_gs reads low |
| injector_leak | P0172 | unmetered fuel from a leaking injector | stft_pct/ltft_pct go negative |
| slow_tire_leak | TPMS_LOW | extra air loss on one tire | tire_*_kpa on one corner falls faster than the others |
| ect_sensor_intermittent | P0119 | coolant sensor connector going open-circuit | ect_c drops to -40 for seconds while everything else is normal (sensor fault, not engine fault) |
| maf_sensor_drift | P0101 | contaminated MAF sensor under-reads the air (up to 30% at full severity) | maf_gs reads low at every load, stft_pct/ltft_pct go positive at every load (unlike a vacuum leak) |
| brake_pads | BRAKE_WEAR | pad material worn by braking energy | hidden_pad_*_mm (no sensor until the wear indicator) |

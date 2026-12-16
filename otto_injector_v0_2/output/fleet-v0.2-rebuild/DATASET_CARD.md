# OTTO synthetic fault dataset - fleet-v0.2

Real VED driving, physics-model signals, faults injected at their cause. Seed 42; same inputs give the same data.

> Fault progression is accelerated and the coolant, 12 V and tire models are **uncalibrated**.

Cars: 148 (44 healthy). Windows: 21,681.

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
| alternator_weakening | 3 | 3 | 2 | 2 | 3 |
| battery_aging | 2 | 3 | 3 | 3 | 2 |
| cooling_degradation | 3 | 2 | 3 | 2 | 3 |
| ect_sensor_intermittent | 2 | 3 | 2 | 3 | 3 |
| injector_leak | 3 | 2 | 3 | 3 | 2 |
| none | 9 | 9 | 9 | 8 | 9 |
| slow_tire_leak | 2 | 3 | 2 | 3 | 3 |
| thermostat_stuck_open | 3 | 2 | 3 | 3 | 2 |
| vacuum_leak | 3 | 3 | 2 | 2 | 3 |

## Episode outcomes
`observable`: a full-severity, never-repaired trial on the same driving raises the code at least once.
`twin_also_fired`: the healthy twin raised the same code in the same period, so that warning may not be due to the fault.

| fault_type | censored | event | not_started | observable | twin_also_fired | episodes |
|---|---|---|---|---|---|---|
| alternator_weakening | 1 | 10 | 2 | 13 | 1 | 13 |
| battery_aging | 1 | 12 | 0 | 13 | 1 | 13 |
| cooling_degradation | 11 | 2 | 0 | 5 | 0 | 13 |
| ect_sensor_intermittent | 1 | 12 | 0 | 13 | 0 | 13 |
| injector_leak | 7 | 5 | 1 | 11 | 0 | 13 |
| slow_tire_leak | 0 | 13 | 0 | 13 | 6 | 13 |
| thermostat_stuck_open | 10 | 2 | 1 | 5 | 0 | 13 |
| vacuum_leak | 5 | 6 | 2 | 12 | 0 | 13 |

## Warning codes on healthy cars
| code | healthy_cars_with_code | healthy_cars | sets_per_1000_h |
|---|---|---|---|
| P0128 | 2 | 44 | 2.44 |
| P0217 | 0 | 44 | 0.0 |
| OTTO_BATT_WEAK | 13 | 44 | 15.87 |
| P0562 | 3 | 44 | 3.66 |
| P0171 | 0 | 44 | 0.0 |
| P0172 | 0 | 44 | 0.0 |
| TPMS_LOW | 44 | 44 | 90.35 |
| P0119 | 0 | 44 | 0.0 |
| BRAKE_WEAR | 0 | 44 | 0.0 |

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
| brake_pads | BRAKE_WEAR | pad material worn by braking energy | hidden_pad_*_mm (no sensor until the wear indicator) |

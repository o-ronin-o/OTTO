# OTTO validation scorecard

Fleets checked: fleet-v0.2-rebuild, fleet-v0.3

## unit tests (injector): OK (56 s)

```
46 passed in 54.94s
```

## v0.2 regression: OK (52 s)

```
v0.2 mode reproduces the original simulator exactly
```

## reference numbers from real cars: OK (20 s)

```
results/real_references.md
```

## real vs real baseline (what two real cars score): OK (39 s)

|    | comparison                                  | trips      |   auc_all |   auc_coolant |   auc_voltage |
|---:|:--------------------------------------------|:-----------|----------:|--------------:|--------------:|
|  0 | carOBD vs carOBD (odd vs even trips)        | 64 vs 64   |     0.386 |         0.463 |         0.454 |
|  1 | carOBD early vs late months                 | 64 vs 64   |     0.875 |         0.849 |         0.86  |
|  2 | carOBD vs Opel Corsa (ELM327, 37 s refresh) | 120 vs 120 |     1     |         0.998 |         1     |
|  3 | carOBD vs Levin car 43 (China)              | 120 vs 120 |     1     |         0.998 |         1     |
|  4 | carOBD vs Itabira car 2 (Brazil, phone app) | 120 vs 46  |     0.999 |         0.991 |         0.99  |

## fingerprint: OTTO vs real carOBD (held-out trips, copied texture): OK (143 s)

|    | setup                                           |   paired_all |   unpaired_all | top_giveaways                          |   paired_coolant |   unpaired_coolant |   paired_voltage |   unpaired_voltage |
|---:|:------------------------------------------------|-------------:|---------------:|:---------------------------------------|-----------------:|-------------------:|-----------------:|-------------------:|
|  0 | model noise, new random car each trip           |        0.924 |          0.755 | ect_warm_std, v_change_share, v_median |            0.894 |              0.73  |            0.846 |              0.773 |
|  1 | model noise, carOBD's own settings              |        0.959 |          0.874 | v_change_share, ect_warm_std, ect_end  |            0.892 |              0.799 |            0.903 |              0.811 |
|  2 | copied real texture, carOBD's own settings      |        0.884 |          0.743 | ect_overshoot, v_change_share, v_boost |            0.847 |              0.802 |            0.718 |              0.387 |
|  3 | FLOOR: real vs real (same car, same test trips) |      nan     |          0.517 | nan                                    |          nan     |              0.587 |          nan     |              0.447 |

## LiU engine bench: leak physics + unknown-fault detector: OK (10 s)

```
results/liu_check.md
```

## fleet scorecard vs real cars: OK (9 s)

|                                                                                                                                 | ('otto', 'fleet-v0.2-rebuild')   | ('otto', 'fleet-v0.3')   | ('verdict', 'fleet-v0.2-rebuild')   | ('verdict', 'fleet-v0.3')   |
|:--------------------------------------------------------------------------------------------------------------------------------|:---------------------------------|:-------------------------|:------------------------------------|:----------------------------|
| ('12 V', 'running voltage, per-car median (V), middle 80% of cars', '13.3–14.32')                                               | 14.03–14.44                      | 13.77–14.35              | PASS                                | PASS                        |
| ('12 V', 'start dip seen at 1 Hz, median (V)', '10.49–11.94')                                                                   | 10.62                            | 10.89                    | PASS                                | PASS                        |
| ('12 V', 'voltage change per °C warmer (V/°C)', '-0.016–-0.005')                                                                | 0.0007                           | -0.0107                  | FAIL                                | PASS                        |
| ('12 V', 'voltage right after start minus after 20 min (V)', '0.05–0.45')                                                       | 0.0                              | 0.255                    | WARN                                | PASS                        |
| ('12 V', 'voltage wobble inside a trip (std, V)', '0.06–0.25')                                                                  | 0.02                             | 0.072                    | FAIL                                | PASS                        |
| ('coolant', 'healthy trips > 15 min that never reach 70 °C (%)', '≤ 10')                                                        | 4.6                              | 5.4                      | PASS                                | PASS                        |
| ('coolant', 'median warm-up to 70 °C, outside 0..10 °C (s)', '281–687')                                                         | 267.0                            | 331.0                    | WARN                                | PASS                        |
| ('coolant', 'median warm-up to 70 °C, outside 10..20 °C (s)', '230–603')                                                        | 238.0                            | 284.0                    | PASS                                | PASS                        |
| ('coolant', 'median warm-up to 70 °C, outside 20..45 °C (s)', '179–494')                                                        | 182.0                            | 219.0                    | PASS                                | PASS                        |
| ('coolant', 'running coolant, per-car median (°C), middle 80% of cars', '80–97')                                                | 88–93                            | 83–96                    | PASS                                | PASS                        |
| ('false alarms', 'healthy cars that ever get a tyre light (%)', 'info only')                                                    | 100.0                            | 69.3                     | info                                | info                        |
| ('false alarms', 'healthy cars with a weak-battery warning (%)', '≤ 5')                                                         | 29.5                             | 5.7                      | FAIL                                | WARN                        |
| ('false alarms', 'healthy cars with any engine code (%)', '≤ 5')                                                                | 11.4                             | 4.5                      | FAIL                                | PASS                        |
| ('false alarms', 'share of healthy driving time with tyre light on (%)', '≤ 12 (NHTSA: 11.8% of TPMS cars had a tyre 25% low)') | 2.3                              | 1.9                      | PASS                                | PASS                        |
| ('possible values', 'coolant jumps > 3 °C in 1 s (%)', '~0 (real sensors)')                                                     | 0.0003                           | 0.0                      | PASS                                | PASS                        |
| ('possible values', 'rows outside physical limits (%)', '0')                                                                    | 0.0                              | 0.0                      | PASS                                | PASS                        |

## hidden-clue check (before onset): OK (63 s)

|    | fault                   | features               |   pre_onset_trips |   healthy_trips |   cars |   auc | fleet              |
|---:|:------------------------|:-----------------------|------------------:|----------------:|-------:|------:|:-------------------|
|  0 | all faults              | health signs + context |              3774 |            2138 |     94 | 0.447 | fleet-v0.2-rebuild |
|  1 | all faults              | health signs only      |              3774 |            2138 |     94 | 0.443 | fleet-v0.2-rebuild |
|  2 | alternator_weakening    | health signs + context |               527 |            1978 |     11 | 0.432 | fleet-v0.2-rebuild |
|  3 | alternator_weakening    | health signs only      |               527 |            1978 |     11 | 0.442 | fleet-v0.2-rebuild |
|  4 | battery_aging           | health signs + context |               655 |            2106 |     13 | 0.372 | fleet-v0.2-rebuild |
|  5 | battery_aging           | health signs only      |               655 |            2106 |     13 | 0.381 | fleet-v0.2-rebuild |
|  6 | cooling_degradation     | health signs + context |               433 |            3375 |     12 | 0.461 | fleet-v0.2-rebuild |
|  7 | cooling_degradation     | health signs only      |               433 |            3375 |     12 | 0.468 | fleet-v0.2-rebuild |
|  8 | ect_sensor_intermittent | health signs + context |               397 |            1672 |     12 | 0.397 | fleet-v0.2-rebuild |
|  9 | ect_sensor_intermittent | health signs only      |               397 |            1672 |     12 | 0.444 | fleet-v0.2-rebuild |
| 10 | injector_leak           | health signs + context |               393 |            1849 |     12 | 0.388 | fleet-v0.2-rebuild |
| 11 | injector_leak           | health signs only      |               393 |            1849 |     12 | 0.421 | fleet-v0.2-rebuild |
| 12 | slow_tire_leak          | health signs + context |               663 |            2657 |     12 | 0.36  | fleet-v0.2-rebuild |
| 13 | slow_tire_leak          | health signs only      |               663 |            2657 |     12 | 0.325 | fleet-v0.2-rebuild |
| 14 | thermostat_stuck_open   | health signs + context |               348 |            1478 |     11 | 0.455 | fleet-v0.2-rebuild |
| 15 | thermostat_stuck_open   | health signs only      |               348 |            1478 |     11 | 0.451 | fleet-v0.2-rebuild |
| 16 | vacuum_leak             | health signs + context |               358 |            2166 |     11 | 0.347 | fleet-v0.2-rebuild |
| 17 | vacuum_leak             | health signs only      |               358 |            2166 |     11 | 0.342 | fleet-v0.2-rebuild |
|  0 | all faults              | health signs + context |              6912 |            3527 |    185 | 0.532 | fleet-v0.3         |
|  1 | all faults              | health signs only      |              6912 |            3527 |    185 | 0.519 | fleet-v0.3         |
|  2 | alternator_weakening    | health signs + context |              1152 |            4569 |     22 | 0.536 | fleet-v0.3         |
|  3 | alternator_weakening    | health signs only      |              1152 |            4569 |     22 | 0.56  | fleet-v0.3         |
|  4 | battery_aging           | health signs + context |               901 |            3107 |     22 | 0.522 | fleet-v0.3         |
|  5 | battery_aging           | health signs only      |               901 |            3107 |     22 | 0.507 | fleet-v0.3         |
|  6 | cooling_degradation     | health signs + context |               789 |            3766 |     20 | 0.539 | fleet-v0.3         |
|  7 | cooling_degradation     | health signs only      |               789 |            3766 |     20 | 0.525 | fleet-v0.3         |
|  8 | ect_sensor_intermittent | health signs + context |               523 |            3084 |     21 | 0.438 | fleet-v0.3         |
|  9 | ect_sensor_intermittent | health signs only      |               523 |            3084 |     21 | 0.456 | fleet-v0.3         |
| 10 | injector_leak           | health signs + context |               752 |            3179 |     21 | 0.516 | fleet-v0.3         |
| 11 | injector_leak           | health signs only      |               752 |            3179 |     21 | 0.526 | fleet-v0.3         |
| 12 | maf_sensor_drift        | health signs + context |               720 |            3452 |     20 | 0.533 | fleet-v0.3         |
| 13 | maf_sensor_drift        | health signs only      |               720 |            3452 |     20 | 0.563 | fleet-v0.3         |
| 14 | slow_tire_leak          | health signs + context |               849 |            3865 |     21 | 0.435 | fleet-v0.3         |
| 15 | slow_tire_leak          | health signs only      |               849 |            3865 |     21 | 0.44  | fleet-v0.3         |
| 16 | thermostat_stuck_open   | health signs + context |               610 |            3074 |     18 | 0.515 | fleet-v0.3         |
| 17 | thermostat_stuck_open   | health signs only      |               610 |            3074 |     18 | 0.508 | fleet-v0.3         |
| 18 | vacuum_leak             | health signs + context |               616 |            3517 |     20 | 0.537 | fleet-v0.3         |
| 19 | vacuum_leak             | health signs only      |               616 |            3517 |     20 | 0.555 | fleet-v0.3         |

## anomaly-first baseline: OK (52 s)

|    | folder             | mode             |   episodes |   caught_pct |   caught_when_code_set_pct |   alarms_before_onset_per_episode |   right_system_pct |   false_alarms_per_1000h |   healthy_hours |   median_days_before_code |
|---:|:-------------------|:-----------------|-----------:|-------------:|---------------------------:|----------------------------------:|-------------------:|-------------------------:|----------------:|--------------------------:|
|  0 | fleet-v0.2-rebuild | fleet normal     |        104 |         35.6 |                       51.6 |                              0.18 |               81.1 |                    21.08 |             807 |                      -2.4 |
|  1 | fleet-v0.2-rebuild | own-car baseline |        104 |         38.5 |                       58.1 |                              0.06 |               92.5 |                     8.68 |             807 |                      -0.8 |
|  2 | fleet-v0.3         | fleet normal     |        208 |         34.1 |                       49.6 |                              0.05 |               93   |                    11.45 |            1484 |                      -3.1 |
|  3 | fleet-v0.3         | own-car baseline |        208 |         41.3 |                       60.6 |                              0.01 |               88.4 |                    12.8  |            1484 |                       0   |

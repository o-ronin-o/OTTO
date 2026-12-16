# sample-v0.1 vs fleet-v0.2-rebuild vs fleet-v0.3

Same checks, same real references (`fleet_checks.py`). Pre-fault views leave out the false-alarm checks.

| group           | check                                                    | real_reference                                      | v0.1 healthy car (1 car)   | v0.1 pre-fault (8 cars)   | v0.2-rebuild healthy cars (44)   | v0.2-rebuild pre-fault (60 cars)   | v0.3 healthy cars (88)   | v0.3 pre-fault (60 cars)   |
|:----------------|:---------------------------------------------------------|:----------------------------------------------------|:---------------------------|:--------------------------|:---------------------------------|:-----------------------------------|:-------------------------|:---------------------------|
| 12 V            | running voltage, per-car median (V), middle 80% of cars  | 13.3–14.32                                          | 14.06–14.06 (PASS)         | 14.04–14.39 (PASS)        | 14.03–14.44 (PASS)               | 14.04–14.43 (PASS)                 | 13.77–14.35 (PASS)       | 13.81–14.45 (PASS)         |
| 12 V            | start dip seen at 1 Hz, median (V)                       | 10.49–11.94                                         | 10.74 (PASS)               | 10.79 (PASS)              | 10.62 (PASS)                     | 10.63 (PASS)                       | 10.89 (PASS)             | 10.89 (PASS)               |
| 12 V            | voltage change per °C warmer (V/°C)                      | -0.016–-0.005                                       | 0.0 (FAIL)                 | -0.0018 (FAIL)            | 0.0007 (FAIL)                    | -0.0002 (FAIL)                     | -0.0107 (PASS)           | -0.0114 (PASS)             |
| 12 V            | voltage right after start minus after 20 min (V)         | 0.05–0.45                                           | 0.0 (WARN)                 | 0.0 (WARN)                | 0.0 (WARN)                       | 0.0 (WARN)                         | 0.255 (PASS)             | 0.255 (PASS)               |
| 12 V            | voltage wobble inside a trip (std, V)                    | 0.06–0.25                                           | 0.02 (FAIL)                | 0.02 (FAIL)               | 0.02 (FAIL)                      | 0.02 (FAIL)                        | 0.072 (PASS)             | 0.076 (PASS)               |
| coolant         | healthy trips > 15 min that never reach 70 °C (%)        | ≤ 10                                                | 0.0 (PASS)                 | 0.0 (PASS)                | 4.6 (PASS)                       | 5.6 (PASS)                         | 5.4 (PASS)               | 7.5 (PASS)                 |
| coolant         | median warm-up to 70 °C, outside 0..10 °C (s)            | 281–687                                             | 198.0 (WARN)               | 253.0 (WARN)              | 267.0 (WARN)                     | 289.0 (PASS)                       | 331.0 (PASS)             | 319.0 (PASS)               |
| coolant         | median warm-up to 70 °C, outside 10..20 °C (s)           | 230–603                                             | too few (n/a)              | 232.0 (PASS)              | 238.0 (PASS)                     | 245.0 (PASS)                       | 284.0 (PASS)             | 270.0 (PASS)               |
| coolant         | median warm-up to 70 °C, outside 20..45 °C (s)           | 179–494                                             | too few (n/a)              | too few (n/a)             | 182.0 (PASS)                     | 184.0 (PASS)                       | 219.0 (PASS)             | 206.0 (PASS)               |
| coolant         | running coolant, per-car median (°C), middle 80% of cars | 80–97                                               | 93–93 (PASS)               | 89–93 (PASS)              | 88–93 (PASS)                     | 87–92 (PASS)                       | 83–96 (PASS)             | 84–96 (PASS)               |
| false alarms    | healthy cars that ever get a tyre light (%)              | info only                                           | 100.0 (info)               | —                         | 100.0 (info)                     | —                                  | 69.3 (info)              | —                          |
| false alarms    | healthy cars with a weak-battery warning (%)             | ≤ 5                                                 | 0.0 (PASS)                 | —                         | 29.5 (FAIL)                      | —                                  | 5.7 (WARN)               | —                          |
| false alarms    | healthy cars with any engine code (%)                    | ≤ 5                                                 | 0.0 (PASS)                 | —                         | 11.4 (FAIL)                      | —                                  | 4.5 (PASS)               | —                          |
| false alarms    | share of healthy driving time with tyre light on (%)     | ≤ 12 (NHTSA: 11.8% of TPMS cars had a tyre 25% low) | 5.4 (PASS)                 | —                         | 2.3 (PASS)                       | —                                  | 1.9 (PASS)               | —                          |
| possible values | coolant jumps > 3 °C in 1 s (%)                          | ~0 (real sensors)                                   | 0.0 (PASS)                 | 0.0 (PASS)                | 0.0003 (PASS)                    | 0.0003 (PASS)                      | 0.0 (PASS)               | 0.0001 (PASS)              |
| possible values | rows outside physical limits (%)                         | 0                                                   | 0.0 (PASS)                 | 0.0 (PASS)                | 0.0 (PASS)                       | 0.0 (PASS)                         | 0.0 (PASS)               | 0.0 (PASS)                 |

## Verdict counts

| dataset                          |   FAIL |   PASS |   WARN |
|:---------------------------------|-------:|-------:|-------:|
| v0.1 healthy car (1 car)         |      2 |      9 |      2 |
| v0.1 pre-fault (8 cars)          |      2 |      7 |      2 |
| v0.2-rebuild healthy cars (44)   |      4 |      9 |      2 |
| v0.2-rebuild pre-fault (60 cars) |      2 |      9 |      1 |
| v0.3 healthy cars (88)           |      0 |     14 |      1 |
| v0.3 pre-fault (60 cars)         |      0 |     12 |      0 |

## Does it look like a real logger?

| dataset            |   voltage held (% of seconds) |   coolant flicker (% of seconds) |
|:-------------------|------------------------------:|---------------------------------:|
| real carOBD dongle |                          83.7 |                             0    |
| OTTO sample-v0.1   |                          13.9 |                             0.23 |
| OTTO v0.2-rebuild  |                          13.9 |                             0.17 |
| OTTO v0.3          |                          85   |                             0.11 |

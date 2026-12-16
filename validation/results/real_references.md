# Reference numbers measured on real cars

## Warm-up to 70 °C after a cold start (seconds)

| outside °C | trips | 25% | median | 75% | never reached % | from |
|---|---|---|---|---|---|---|
| 0..10 | 13 | 402 | 429 | 458 | 15.4 | kia, levin, opel |
| 10..20 | 177 | 329 | 366 | 402 | 0.6 | kia, levin, opel |
| 20..45 | 401 | 256 | 292 | 329 | 0.2 | brazil, carobd, kia, levin, opel |

## Running coolant temperature, per car (°C)

- carobd: {'carobd_etios': 87.0}
- opel: {'opel_corsa_12': 96.0}
- kia: {'kia_soul': 84.0}
- apmonitor: {'chrysler_pacifica_36': 89.0}
- levin: {'levin_2': 81.0, 'levin_43': 82.0, 'levin_45': 91.0, 'levin_47': 89.0, 'levin_53': 91.0}
- brazil: {'brazil_car2': 88.0, 'brazil_car3': 89.0}

## Charging voltage

| dataset | per-car running median (V) | wobble in a trip (V) | start boost (V) | V per °C |
|---|---|---|---|---|
| carobd | 13.69 | 0.106 | 0.405 | -0.0154 |
| opel | 14.10 | 0.075 | 0.1 | -0.0098 |
| apmonitor | 14.20 | 0.112 | 0.0 | nan |
| levin | 14.22, 14.18, 13.70, 14.00, 14.00, 12.88, 14.20, 13.70 | 0.218 | 0.1 | 0.0006 |
| brazil | 13.60, 13.40, 14.00 | 0.142 | 0.0 | 0.0063 |

## Fuel trims on healthy cars (warm, running)

| dataset | car | long-term median % | long-term IQR % | short-term std % | 95% of abs(total) % |
|---|---|---|---|---|---|
| carobd | carobd_etios | -0.78 | 2.34 | 3.43 | 7.8 |
| opel | opel_corsa_12 | 14.06 | 11.72 | 10.53 | 53.9 |
| opel | note: this car has a real intake leak (validation/liu_check + earlier mass balance), so its trims are not healthy | | | | |
| kia | kia_soul | 3.1 | 1.6 | 3.11 | 9.4 |
| brazil | skipped (not believable): brazil_car1, brazil_car2, brazil_car3 | | | | |

Lowest voltage within 5 s of a start at 1 Hz (carOBD, 10/25/50/75/90%): [10.17, 10.49, 11.07, 11.94, 12.1]

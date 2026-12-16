# Step 1–2: repository audit (written before the fixes)

## What was run
| Check | Result |
|---|---|
| `otto_injector_v0_2` tests | 33 passed |
| `scenario_generator` tests | 240 passed (earlier run) |
| `scenario_generator/tests/test_fault_labels,py` | **never ran** (comma in the file name). Renamed to `.py`: 13 of 18 failed because the test helper was older than the code (`AppliedFault` gained a required `severity`). Helper updated: **18 of 18 pass**. |
| Rebuild of `fleet-v0.2` from public VED with the unchanged code | Runs in about 11 minutes (16 cores). **Does not match the tracked `episodes.csv`.** |

## Reproducibility problem (important)
The rebuild uses the same 148 cars, but **which car gets which fault is different** (only 59% of the shared faulty cars got the same fault) and the healthy-car code counts move a lot (battery warning on 7 vs 13 healthy cars).

Why: the fault draw is "blocked" on each car's average outside temperature, highway share and hours. Those come from the VED files and the **weather file**. The weather file used here came from the older `otto_data_pipeline` folder; the teammates probably used a newer download. A tiny difference in one input reshuffles the whole allocation.

Fix suggested (not forced on the team): commit the allocation (`vehicles.csv`) and a checksum of the inputs (VED archives, weather file, package versions) next to every released dataset, and let `build_sample.py` reuse a saved allocation if one exists. Done for the new `fleet-v0.3`.

The rebuilt data is kept as `output/fleet-v0.2-rebuild` (not tracked). The tracked `output/fleet-v0.2` files were left untouched.

## Physics / labelling problems found in `otto/simulate.py`
| # | Problem | Evidence | Planned fix |
|---|---|---|---|
| 1 | Lean/rich fuel-trim formula divides the leak by the **true** air, but the engine computer only knows the **measured** air. A full leak gives +35% trim instead of about +54%. | Mass balance; LiU engine bench (4 mm and 6 mm leaks); Opel Corsa | trim = leak / measured air |
| 2 | Vacuum leak flow is the same at every load. A real leak shrinks when the throttle opens (less vacuum) and is near zero at full load. | LiU bench: leak flow roughly flat at light load, near 0 at full load | scale leak by available vacuum (from engine load) |
| 3 | Lean/rich code rule: +25% for 60 s on one trip. | GM official monitor table: filtered long-term trim ≥ +29% (≤ −28% rich), at least 35 s of data, **2 trips** | use the GM-style rule |
| 4 | Cooling fault too weak: at full severity only about +2 °C. | Our model run on real Toyota and Opel drives | radiator + fan lose up to 85%, calibrated so a full fault overheats under load |
| 5 | Battery "weak" rule fixed at 9.6 V for every temperature. | Industry load-test table: 9.6 V at 21 °C down to 8.5 V at −18 °C | temperature-adjusted limit |
| 6 | Charging voltage is flat at the set point with almost no noise (0.02 V). Real cars: higher right after the start, about 0.01 V lower per °C, noise 0.08–0.11 V, set points 13.5–14.3 V. | carOBD, Opel, Levin (29 cars) | start boost, temperature slope, realistic noise, wider set-point range |
| 7 | Tyres are only topped up after a warning, so 41–44 of 44 healthy cars get a tyre warning. | NHTSA TPMS study: 11.8% of TPMS-equipped cars had a tyre 25% low at a random check | owners top up from time to time; target a realistic share |
| 8 | Thermostat code rule uses "never got within 15 °C of the thermostat during a whole trip". | GM rule: must reach thermostat − 11 °C (− 31 °C when cold outside) within about 1,000 s of driving, 2 trips | GM-style timed rule |

## Analysis notebooks (`ts_analysis`)
Found in the earlier review, documented, not rewritten (they need the team's data):
- Matrix Profile window sizes m = 5 / 10 are **seconds** on 1 Hz data, not 25 / 50 minutes as the text says.
- About 75% of the "fault" verdicts are on windows that are not labelled faulty.
- Time-to-detection numbers in `MP_as_a_judge.md` have no code that produces them.
- One EDA coolant score uses information from the label (leak of the answer into the inputs).

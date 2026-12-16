# OTTO validation work: plan (written before any change)

Branch: `validation` only. Nothing goes to `main`.

## Goal
Make the fault data realistic and backed by evidence before showing it to an engine professor.
Every claim should end up with a number that can be checked again later.

## Ground rules
- VED (and eVED where useful) stays the base data. Real cars from other datasets are only used to **check** and **tune** our physics, never mixed into VED.
- Each real dataset is split in two: one half for tuning, one half kept untouched for the final check.
- Old dataset `fleet-v0.2` is kept as it is. The fixed version gets a new name (`fleet-v0.3`) so both can be compared.
- Large data files stay out of git (they go in `data/` folders, already ignored). Scripts that download them are tracked.
- Every step writes a short markdown note in `validation/` before the code is changed.

## Steps
1. **Rebuild fleet-v0.2 from VED** with the unchanged code. Checks that the pipeline still runs and gives the same result as the tracked `episodes.csv` (reproducibility).
2. **Audit the repository.** Run all tests, read the injector code, list errors. Known items so far:
   - vacuum and injector leak fuel-trim formula divides by the wrong airflow (trim too small)
   - cooling fault too weak (about +2 °C at full severity)
   - battery "won't crank" rule at 9.6 V is not reliable
   - healthy charging voltage band narrower and higher than real cars
   - tyre pressure only topped up after a warning (41 of 44 healthy cars get a tyre warning)
   - a test file named `test_fault_labels,py` (comma) never runs
   - Matrix Profile window sizes are seconds, not minutes; time-to-detection numbers have no code; one EDA score leaks the answer into the inputs
3. **Collect outside data** (download scripts + a data catalogue): carOBD, Opel Corsa, LiU engine bench, Kia Soul, AutoSense, KIT, plus anything new found by a wider search. Also papers and reference numbers (battery cranking, tyre pressure loss, thermostat behaviour, fuel-trim limits, code-setting rules).
4. **Validation layer** (`validation/` package + one command that runs everything):
   - physics checks against real cars: coolant warm-up, running temperature, charging voltage, start voltage dip, fuel trim shape for leaks
   - "is it possible" checks on generated data (values in range, rates of change possible, signals agree with each other)
   - "fingerprint" check: can a classifier tell injected trips from real ones before the fault should be visible? (should be near coin-flip)
   - healthy-car false alarm rates and fault detection rates
   - unknown-fault test on the LiU engine (leave one fault out)
5. **Tuning** of physics parameters on the tuning half of the real data, checked on the other half.
6. **Fixes** to the injector, each with a test, then build `fleet-v0.3`.
7. **Extend the data**: more cars and more variety per car (several fault draws per car, car-to-car spread taken from real data, gradual and sudden faults, new faults where the evidence supports them).
8. **Modelling tries**: a simple "learn normal, flag what is different" detector on VED data, with per-fault detection rate, false alarms and warning time, plus suggestions for the main models.
9. **Final report** in plain language with all datasets, papers, fixes, checks and metrics.

## What "done" looks like
- `python -m validation.run_all` runs every check locally and writes a scorecard.
- `FINAL_REPORT.md` explains every change and every number in simple words.
- Everything committed and pushed to `origin/validation`.

# Step 7: extending the data (plan, written before the code)

## Problem
148 real VED cars, 104 of them with exactly one fault, about 13 cars per fault. Too few cars per fault to train and test
a model fairly, and every faulty car tells only one story.

## What is added
1. **Replicas** (`"replicas": K` in the config). Every eligible VED car is simulated K times. Each copy gets:
   - its own car parameters (thermostat, battery size, charging set point, tyre habits, ...), drawn from the
     ranges measured on real cars, so copies behave like different cars of the same model;
   - its own fault (or none), onset and speed of progression;
   - the **same fold** as the real car, so a model is never tested on a copy of a car it was trained on.

   Copy 0 keeps the real VED car id. Other copies get id `10000 + 10 × car + copy`. Trip ids are prefixed with the copy id.
2. **Ninth fault: MAF sensor drift** (code P0101). The air-flow sensor under-reads by up to 30%. Fuel trims go lean at
   **every** load (a vacuum leak is lean mostly at idle). Backed by the LiU engine bench (airflow sensor ±5–15%
   faults) and by repair practice (dirty MAF reads low). Gives the "same symptom, different cause" case that an
   anomaly-first model must learn to separate.
3. **Reproducibility**: the dataset folder gets `allocation.csv` (who got what) and `inputs.json` (checksums of the VED
   archives, weather file, static file and package versions). A saved allocation can be reused by
   `"allocation_file"` so the same assignment is kept even if an input changes slightly.

## What is not done (and why)
- No trips from different cars are mixed into one car: each car's real driving and its real fuel trims belong
  together.
- No new signals are invented from scratch. Every new car still drives real VED trips.

## Config
`otto_injector_v0_2/config/fleet_v0_3.json`: physics `v0.3`, nine faults, 2 replicas, about 296 cars.

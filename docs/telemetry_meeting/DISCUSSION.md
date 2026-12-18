# Vehicle telemetry task: discussion notes for the meeting items

These notes prepare the discussion of the five items from the vehicle telemetry meeting. Each section gives:
- what we already have;
- the options;
- a recommendation;
- open questions for the group.

The evidence behind the numbers is in `validation/FINAL_REPORT.md` on the `validation` branch.

| # | Item | Owner(s) | Where it stands |
|---|---|---|---|
| 1 | List vehicle telemetry datasets | David, Omar, Mostafa | Done as a first version: `vehicle_telemetry_datasets.xlsx` (25 datasets, 19 reference sources) |
| 2 | List the anomalies to be classified | Mostafa | Proposal below (section 2) |
| 3 | Fault injection process | Mohamed Yossry | Working pipeline (fleet-v0.3); open choices below (section 3) |
| 4 | Feature engineering | Omar, Eyad | Proposal below (section 4) |
| 5 | Machine learning approach | Omar | Options and a recommendation below (section 5) |

---

## 1. Datasets (summary of the spreadsheet)

**What we found:**
- **No public dataset follows passenger cars as real faults develop over months.** That's why we simulate faults
  on top of real driving.
- **Our base is VED:** 383 real cars driving for a year in Michigan. It has real speed, rpm, airflow, fuel trims and
  weather, but no coolant, battery voltage or faults.
- **Seven real-dongle datasets** (carOBD, Opel, Kia, Levin, Itabira, APMonitor, plus KIT, which is not used yet)
  give us reference numbers for what real cars and real dongles look like.
- **One real engine with measured faults** (LiU-ICE: intake leaks and sensor errors) lets us check the fault physics
  and test detectors on faults they never saw.

**To decide:**
- Who reviews the six "Found - not used yet" datasets? The most promising are KIT (more real coolant data), eVED
  (road slope) and the Zenodo "Automotive Faults" set, which might have labels.
- The spreadsheet has "Reviewed by" and "Team notes" columns for this.

---

## 2. Which anomalies should the system recognise?

### 2.1 Proposal: detect "abnormal" first, then name the system

A fixed list of faults is a closed world: a classifier trained on 8 or 9 faults will force any new problem into one
of them. So we propose two levels:

1. **Is this car behaving abnormally?** Compare it with its own normal and with similar cars. This works even for
   faults we never simulated.
2. **Which system is it, and what's the likely cause?** Choose from the system list below, plus "unknown".

### 2.2 Candidate list

Each row is something a 1 Hz OBD dongle can or cannot see.

| System | Anomaly | What a dongle sees | Trouble code | Visible at 1 Hz? | In OTTO now? |
|---|---|---|---|---|---|
| Cooling | Thermostat stuck open | Slow warm-up, low running coolant | P0128 | Yes | Yes |
| Cooling | Cooling loss (radiator, fan, low coolant) | Running coolant creeps up under load or heat | P0217 | Yes, in hot / heavy driving | Yes |
| Cooling | Coolant sensor intermittent | Coolant jumps to −40 °C for seconds | P0119 | Yes | Yes |
| Air / fuel | Intake (vacuum) leak | Fuel trims go positive, mostly at idle | P0171 | Yes | Yes |
| Air / fuel | Leaking injector | Fuel trims go negative | P0172 | Yes | Yes |
| Air / fuel | Airflow sensor (MAF) drift | Trims positive at every load | P0101 | Yes, only on cars with a MAF | Yes |
| Air / fuel | Manifold-pressure sensor (MAP) fault | Pressure doesn't match rpm and throttle | P0106 | Yes | No (LiU has real examples) |
| Air / fuel | Weak fuel pump or clogged fuel filter | Trims positive at high load only | P0171 | Partly | No |
| Air / fuel | Slow oxygen sensor | Needs oxygen-sensor values | P0133 | Only if those values are logged | No |
| Exhaust | Catalyst wearing out | Needs the rear oxygen sensor | P0420 | Only if logged | No |
| Ignition | Misfire | Needs misfire counters or fast rpm | P0300 | No at 1 Hz (maybe from monitor results, OBD mode 06) | No |
| Electrical | Battery ageing | Lower rest voltage, deeper start dip | (OTTO warning) | Yes | Yes |
| Electrical | Alternator weakening | Running voltage sags | P0562 | Yes | Yes |
| Electrical | Overcharging | Running voltage too high | P0563 | Yes | No (easy to add) |
| Electrical | Parasitic drain while parked | Rest voltage falls over days | — | Yes, if the dongle stays powered | No |
| Tyres | Slow leak | Tyre pressures (not standard OBD) or the warning light | TPMS | Only on some cars | Yes (needs rework, see 3.4) |
| Brakes | Pad wear | Not measured; estimated from braking energy | — | Estimate only | Yes, as a hidden estimate |
| Data | Logger or sensor glitches, dropouts | Impossible values, gaps | — | Yes | Partly |

**Dropped:** a clogged air filter. On cars with an airflow sensor it barely changes the fuel trims, so a dongle
can't see it.

### 2.3 Things that look abnormal but are normal (must not raise alarms)

- **Weather:** cold mornings (slow warm-up, low voltage), hot days (higher coolant, A/C load).
- **Driving:** short trips that never warm up; hills, towing and heavy loads.
- **Season:** fuel trims drift a few percent between winter and summer.
- **Learning periods:** a new battery or a computer reset changes the baseline.
- **Fuel:** ethanol blends change the trims.

### 2.4 Questions for the group

1. Do we agree on "detect abnormal, then name the system", with an "unknown" option?
2. Which candidates do we add next? We suggest: MAP sensor fault (LiU gives real data), overcharging, and parasitic
   drain. All three are cheap and visible on any dongle.
3. Do misfire, oxygen-sensor and catalyst faults matter to Valeo? They need extra values logged.
4. Do we treat data-quality problems (glitches, dropouts) as their own class?

---

## 3. Fault injection process

### 3.1 How it works now (fleet-v0.3, `otto_injector_v0_2`)

1. **Real driving:** take each VED car's real trips (speed, rpm, airflow, load, outside temperature), one row per
   second.
2. **Real weather:** add hourly weather from the nearest station.
3. **Missing signals from physics:**
   - coolant (heat model with a thermostat);
   - 12 V system (battery charge, alternator, start dip);
   - tyres (gas law, slow natural loss, owner top-ups);
   - fuel trims (the engine computer correcting the air/fuel mix).
4. **Inject faults at their physical cause, not at the symptom.** For example, a hole lets extra air in, and the trims
   react because the physics says so. Faults grow over km or days (straight or curved), and some get repaired.
5. **Set trouble codes with the real rules**, on the true values. Example: GM's lean-code rule is +29 % trim for 35 s
   on two trips in a row.
6. **Make it look like a real dongle:** copy real sensor noise from a real car (carOBD), then apply that logger's
   refresh rate and step size.

**Fleet design:**
- Each real car appears twice, with different settings and a different fault (or none).
- 30 % of cars stay healthy, as a control group.
- Copies of the same real car always stay in the same train/test fold.

### 3.2 Evidence that it's realistic (`validation/FINAL_REPORT.md`)

- **Realism checks:** 14 of 15 checks against real cars pass, and 1 is a warning. The original sample passed 9.
- **Can a classifier tell it from real data?**
  - Voltage is now as hard to tell from the real car as the real car is from itself (AUC 0.39 vs 0.45).
  - Coolant can still be told apart (0.80 vs 0.59).
- **No hidden clues:** a model can't guess which car will get a fault before it starts (AUC 0.53; 0.5 is ideal).
- **Leak physics:** checked against a real engine with 4 mm and 6 mm holes (LiU).

### 3.3 Open choices

| Question | Options | Our suggestion |
|---|---|---|
| How strong is a "full" fault? | Our estimates now; confirm with the combustion-engine professor | Ask the professor (list in FINAL_REPORT section 9) |
| How do faults grow? | Straight line, curve, sudden step, on/off (intermittent) | Keep all four; add "sudden" for alternator and pump failures |
| More than one fault per car? | One at a time; or two at once sometimes | Add a few two-fault cars to test the "which system" step |
| Fault timing | Random, or tied to stress (heat, short trips, mileage) | Tie battery and cooling faults to stress; that makes them more realistic |
| Coolant model | One coolant lump (now); or two loops (engine, then radiator) | Two loops: fixes the remaining coolant giveaways |
| Road slope | Flat (now); or slope from eVED | Use eVED: it matters for load, coolant and brakes |

### 3.4 Gaps to close before training on it

- **Only produce what a dongle can read.**
  - Tyre pressures aren't standard OBD; most cars only show a warning light.
  - Many cars have no airflow sensor.
  - Trouble codes are read as "pending", then "stored".
- **Mix logger types across cars,** and add dropouts and reconnects, so models don't learn one dongle's habits.
- **Test on real healthy dongle logs:** every alarm on those is a false alarm.

### 3.5 Questions for the group

1. Should the injector stay in `otto_injector_v0_2`, or merge with `scenario_generator`?
2. Who takes the two-part coolant model and the eVED road slope?
3. Do we freeze fleet-v0.3 as the shared training set until the professor has reviewed it?

---

## 4. Feature engineering

### 4.1 Principles

1. **Only dongle-readable inputs.** Never use the hidden simulator values (true coolant, battery charge, pad
   thickness) or the labels.
2. **Compare with what's expected, not with a fixed number.** A raw coolant of 85 °C means little; "8 °C below what
   this car normally reaches in this weather after this many minutes" means a lot.
3. **Compare each car with its own history**, and also with similar cars. A car's own history misses faults it had
   from day one.
4. **Account for context:** outside temperature, trip length, engine load, idle share, time since the last trip.
5. **Avoid leaks:**
   - keep the same car (and its copies) in one fold;
   - compare trips from the same season (our first hidden-clue test was fooled by winter vs summer);
   - never use time-to-code as an input.

### 4.2 Feature proposals by system

| System | Feature (per trip unless stated) | How | Points to |
|---|---|---|---|
| Cooling | Warm-up time to 70 °C, compared with what's expected for this weather | Expected time from the car's own healthy trips or a small model | Thermostat |
| Cooling | Running coolant, compared with the car's normal | Median after 20 min, minus own baseline | Thermostat (low), cooling loss (high) |
| Cooling | Coolant rise per unit of load in hot conditions | Slope of coolant against load when outside > 25 °C | Cooling loss |
| Cooling | Coolant jumps and impossible values | Count of drops > 20 °C in 1 s | Sensor fault |
| Air / fuel | Total trim at idle and at cruise | Short-term plus long-term trim, split by load | Leak (idle only), injector (negative), MAF (all loads) |
| Air / fuel | Trim against airflow slope | Fit trim against airflow per trip | Tells a leak from MAF drift |
| Air / fuel | Measured against expected airflow | Expected from rpm, manifold pressure and temperature | MAF drift, MAP fault |
| Electrical | Running voltage, compared with the car's set point | Median at rpm > 700, after 10 min | Alternator (low), overcharge (high) |
| Electrical | Rest voltage and start dip | Before the crank and the lowest value within 5 s | Battery ageing |
| Electrical | Voltage recovery after the start | Time to get back within 0.2 V of the running level | Battery ageing |
| Tyres | Spread between corners, and the slope over days | Lowest corner minus the median of the other three | Slow leak |
| All | Days since the last trip, trip length, share of time idling, outside temperature | Context inputs (not health signs) | Normalisation |

### 4.3 At what time scale?

| Scale | Good for | Existing work |
|---|---|---|
| Seconds (15-s windows) | Sensor glitches, sudden events | Matrix Profile judge (`ts_analysis/MP`) |
| 5-minute windows | Short patterns within a trip | `windows_5min.csv` |
| Per trip | Most health signs above | `validation/anomaly_baseline.py` (8 health signs) |
| Per day / per week | Slow faults; checking that an alarm persists | Not built yet; needed because VED cars drive rarely |

**Suggestion:** use per-trip health signs as the main features, roll them up per day for persistence, and keep
second-level windows for glitches.

### 4.4 Note on the existing residual models (`ts_analysis/feature_outputs/M1_metrics.csv`)

These models were run on the 8-car sample, holding out one car at a time.
- **Working well:** predicting coolant from context (R² ≈ 0.99).
- **Mixed:** start dip (median R² 0.44, ranging from −0.43 to 0.74 across held-out cars).
- **Not working:** fuel trims (R² negative for every car). Trims depend mostly on each car's own offset and the
  season, so they need a per-car baseline rather than a fleet model.

### 4.5 Questions for the group

1. Do we agree on per-trip health signs plus a per-day roll-up as the shared feature table?
2. Who builds the "expected warm-up for this weather" and "expected airflow" models?
3. Should feature code live in one shared module, so the survival, Matrix Profile and anomaly work all use the same
   features?

---

## 5. Machine learning approach

### 5.1 What has been tried

| Approach | Question it answers | Result so far | Where |
|---|---|---|---|
| Survival models (Cox, random survival forest, gradient boosting, LSTM) | "How many km or days until the trouble code?" | Best concordance index (C-index) about 0.63 (LSTM) on fleet-v0.2 | `ts_analysis/survival_time_analysis` |
| Matrix Profile judge | "Does this window look unusual for this car?" No training needed | Five window-level faults | `ts_analysis/MP` |
| Anomaly-first baseline (own-car normal, 3 unusual trips in a row) | "Is this car abnormal, and in which system?" | Catches 41 % of fault episodes (61 % of those that end in a code); right system 88 %; 12.8 false alarms per 1000 h | `validation/anomaly_baseline.py` |
| "Learn normal only" detector on a real engine | Same, on real faults | 72 of 76 real faults found, 0 of 2 healthy runs flagged | `validation/liu_check.py` |

12.8 false alarms per 1000 h is about **4–6 per car per year**: too many for a product, but a fair baseline to beat.

### 5.2 Options

| Option | Pros | Cons |
|---|---|---|
| A. Supervised classifier (one class per fault) | Simple, high scores on simulated data | Can't handle unseen faults; learns the simulator's quirks |
| B. Anomaly detection only | Finds unseen faults; needs no fault labels | Says "abnormal" but not what or how urgent |
| C. Survival / time-to-code only | Gives urgency | Needs a known fault type; weak so far (C-index 0.63) |
| **D. Two or three stages (suggested)** | Each stage does one job; works with unseen faults | More parts to build and test |

### 5.3 Suggested design (option D)

1. **Detector:**
   - Learn each car's normal in its first 1–2 weeks, and also compare with similar cars.
   - Raise a flag when health signs stay off for several **days**, not trips.
   - Methods to compare: residual scores (now), Matrix Profile, isolation forest, a small autoencoder.
2. **System namer:**
   - When a flag is raised, the pattern of which signs moved gives the system (cooling / air-fuel / electrical /
     tyres / unknown).
   - This step can be trained on simulated faults, because it only has to rank systems, not find faults.
3. **Urgency:**
   - For the named system, a survival model estimates time to the trouble code or to a breakdown.
   - The existing survival work plugs in here, with the shared features.

### 5.4 How we score every model (same for everyone)

- **Data splits:** always by car, with the replicas of a car kept together. Report on the held-out folds.
- **Metrics:**
  - share of fault episodes caught, per fault;
  - false alarms per 1000 healthy driving hours;
  - days of warning before the trouble code;
  - share of alarms that name the right system.
- **Real-data checks:**
  - no (or very few) alarms on the real healthy dongle logs (carOBD, Levin, Itabira);
  - an alarm on the Opel, which has a real intake leak;
  - LiU real faults found.

### 5.5 Questions for the group

1. Do we agree on the three-stage design, or prefer one model?
2. What false-alarm rate is acceptable for Valeo? This sets the alarm limits.
3. Is the survival model's target "trouble code fires" or "breakdown / repair"? We only simulate the first.
4. Who owns the shared evaluation script, so all models are scored the same way?

---

## 6. Proposed next steps

| Step | Suggested owner | Depends on |
|---|---|---|
| Review the six "Found - not used yet" datasets in the spreadsheet | David, Omar, Mostafa | — |
| Agree on the anomaly list (section 2) and add MAP fault, overcharging, parasitic drain | Mostafa, Mohamed Yossry | Item 2 decision |
| Two-part coolant model; dongle-readable signals only; eVED slope | Mohamed Yossry, Mostafa | — |
| Shared feature module (section 4) | Omar, Eyad | Item 4 decision |
| Shared evaluation script (section 5.4) | Omar | — |
| Run the detector on the real healthy dongle logs | Mostafa | Feature module |
| Send the fault-strength questions to the combustion-engine professor | Mostafa | — |

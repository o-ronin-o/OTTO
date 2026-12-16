# Step 6: simulator fixes (plan, written before editing `otto/simulate.py`)

All changes are behind one switch, `physics_version` in the config (`"v0.2"` = old behaviour, `"v0.3"` = fixed).
The old dataset can still be rebuilt exactly as before, and the two versions can be compared side by side.

| # | Change | Why (evidence) | How it is checked |
|---|---|---|---|
| F1 | Fuel trim = leak ÷ **measured** air (was ÷ true air) | Mass balance; LiU bench: 4 mm leak needs +36%, 6 mm +44% at light load | new unit test; LiU comparison |
| F2 | Vacuum leak shrinks as the throttle opens (flow through a hole depends on the vacuum) | LiU bench: flat at light load, near 0 at full load; standard orifice-flow formula | unit test: leak at 95% load < 25% of leak at idle |
| F3 | Lean/rich codes: filtered total trim ≥ +29% (≤ −28%) for ≥ 35 s on **2 trips in a row** | GM monitor table 13OBDG03 (P0171 / P0172) | unit test; healthy false-alarm rate |
| F4 | Thermostat code: GM-style timed test. Coolant must reach thermostat − 11 °C (− 31 °C when −7..10 °C outside) before a time limit (436–1002 s, counted only while airflow ≥ 11 g/s); 2 trips | GM table 13OBDG03 (P0128) | unit test; healthy false-alarm rate |
| F5 | Cooling fault stronger: radiator and fan lose up to 85% (was 65%) | full fault gave only about +2 °C on real drives | overheating reachable on hot / heavy drives |
| F6 | Weak-battery rule uses the temperature-adjusted load-test limit (9.6 V at 21 °C ... 8.5 V at −18 °C) | battery load-test table (Schumacher, RockAuto, Jet manuals) | healthy weak-battery warnings ≤ 5% |
| F7 | Charging voltage: per-car set point 13.55–14.25 V, higher just after the start (+0.05..0.45 V, fading over 5–15 min), −0.006..−0.016 V per °C, realistic jumps and drift, 0.02 V steps | carOBD, Opel, Levin, APMonitor | scorecard + fingerprint test |
| F8 | Tyres: about a third of owners top up every 25–60 days without waiting for the light | NHTSA TPMS study (11.8% of TPMS cars had a tyre 25% low) | share of healthy time with tyre light |

Also:
- Allocation and input checksums saved with the dataset (reproducibility).
- Optional extension: `replicas` (several independent fault draws per real VED car, kept in the same fold) and a ninth fault, **MAF sensor drift** (P0101), backed by the LiU bench data. See `03_EXTENSION_PLAN.md`.

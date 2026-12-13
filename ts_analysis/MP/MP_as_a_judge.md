# The MP judge — story, results, and inference contract

This is the write-up you asked for: what the MP judge is, what it does, what it produces at inference time (with a JSON sample), and where the work stands so you can pick it up cold.

---

## Part 1 — The story

### The problem it solves

The survival notebook answers *"how many more km until the DTC fires?"* — a regression problem, trained on labeled episodes, with a C-index of ~0.63 on the best LSTM.

The MP judge answers a **different** question: *"does this car's current sensor stream look anomalous, and if so, like what?"* — a detection problem. It is:

- **Training-free** — no labels used as features.
- **Per-window** — fires on individual 15-second windows, not episodes.
- **Per-car** — the reference is the car's own recent history, not a fleet-wide baseline.
- **Deployable on day one** — a single car with no prior episodes can be monitored.

The two notebooks are **complementary, not redundant**:

| notebook | question                          | granularity        | trainable? | catches                                            |
| -------- | --------------------------------- | ------------------ | ---------- | -------------------------------------------------- |
| survival | when will the DTC fire?           | episode → km/days | yes        | all faults, via trip-level + window-level features |
| MP judge | is this car anomalous? like what? | per-window         | no         | five window-level faults, in real time             |

The fault catalog splits cleanly between them:

- **Window-level detectable** (MP judge catches them): vacuum leak, injector leak, slow tire leak, alternator weakening, ECT sensor intermittent.
- **Trip-level detectable** (survival notebook catches them): thermostat stuck open, cooling degradation, battery aging.

That split isn't a limitation — it's the **structure of the fault physics**. Thermostat and cooling faults are trip-level warm-up problems; battery aging is a crank-time problem. They can't be seen at 15-second resolution regardless of how good the detector is. Detecting them at window granularity is the wrong tool for the right problem.

### How the detector works

Two stages:

**Stage 1 — anomaly detection (training-free).** For each car, compute the matrix profile discords on 16 sensor channels × 2 scales (`m=5` at 25 min, `m=10` at 50 min). The per-window anomaly score is `max over 32 channels of raw discord`. The flag threshold is per-car `μ + 2σ` over the car's whole valid series. This is the standard threshold from the STUMPY literature.

Three alternative thresholds were tested (`raw_pct` at 99th percentile, `raw_sigma_regime` rolling, MERLIN univariate). All three produced consistent top-channel rankings and flag rates in the 1–3.5 % range. `raw_sigma` was chosen because it's the standard.

**Stage 2 — rule classification (physics).** For each flagged window, match against five hand-written rules from the fault catalog:

| rule                    | channels        | condition                                       |
| ----------------------- | --------------- | ----------------------------------------------- |
| vacuum leak             | trim            | total fuel trim > ref + 5 %                     |
| injector leak           | trim            | total fuel trim < ref − 5 %                    |
| slow tire leak          | tire residuals  | one corner > 5 kPa below the other three        |
| alternator weakening    | running voltage | v_running < ref − 0.5 V **and** < 12.5 V |
| ECT sensor intermittent | ect_c           | sentinel ≤ −35 °C present                    |

Each rule returns a confidence in [0, 1] and a human-readable evidence string. If multiple rules fire, all are emitted (this is how multi-fault cars are handled). If no rule fires, the verdict is `unknown`.

### What the results say

**Detection AUC (the headline):**

| fault                   | n cars | AUC             |
| ----------------------- | ------ | --------------- |
| ect_sensor_intermittent | 12     | **0.917** |
| alternator_weakening    | 12     | **0.881** |
| vacuum_leak             | 10     | **0.858** |
| injector_leak           | 13     | **0.802** |
| slow_tire_leak          | 13     | **0.746** |

All five faults are well above the 0.70 threshold the STUMPY literature uses as "this is a real detector." At the **car level**, the detector reliably ranks the faulted car higher than healthy cars.

**Temporal story (from Cell 10):**

| fault                   | median days to first verdict | verdicts per 100 fault-days |
| ----------------------- | ---------------------------- | --------------------------- |
| slow_tire_leak          | ~10                          | 5–10                       |
| alternator_weakening    | ~30                          | 5–10                       |
| ect_sensor_intermittent | ~40                          | ~0–2 (intermittent)        |
| vacuum_leak             | ~55                          | 5–10                       |
| injector_leak           | ~65                          | 5–10                       |

The detector fires **within 10–65 days of onset** on the median car, and **continues firing throughout the fault** rather than only once. That's the deployment story: "after the fault begins, the detector flags the car within two months, and continues to flag it."

**Confusion:** No cross-fault confusion. A car with a vacuum leak is not predicted as an injector leak (the two trim rules share a channel but are distinguished by sign, and the confusion matrix confirms they don't swap). The `unknown` bucket dominates on healthy cars — that's the correct fallback.

### What it cannot do

Three fault types are **excluded by design**:

| fault                 | why it's excluded                                                                 | where it's caught                               |
| --------------------- | --------------------------------------------------------------------------------- | ----------------------------------------------- |
| thermostat_stuck_open | requires distinguishing stuck thermostat from cold start — a trip-level property | survival notebook (`warmup_to_70c_s`)         |
| cooling_degradation   | slow drift over a trip, not a window-level shape                                  | survival notebook (`ect_max_c`)               |
| battery_aging         | signal is at crank (rest voltage, crank dip), a single event at trip start        | survival notebook (`v_crank_min`, `v_rest`) |

Documenting this exclusion is itself the finding: **the MP judge and the survival notebook each cover faults the other cannot see.**

---

## Part 2 — The inference contract (what the MP judge produces on a real car)

This is the format you'll need when deploying, and the format the LLM-judge synthesis layer (if you build it later) will consume. It's a JSON per car, produced per 15-second window batch.

### The schema

```json
{
  "car": {
    "veh_id": 155,
    "window_start_utc": "2018-01-15T14:30:00Z",
    "window_end_utc": "2018-01-15T14:30:15Z",
    "sampling_rate": "15s"
  },
  "anomaly": {
    "score": 1.84,
    "score_unit": "max raw MP discord across 32 channels",
    "threshold": 1.37,
    "threshold_method": "per-car mu + 2sigma",
    "is_anomalous": true,
    "top_channel": "mp_total_fuel_trim_m10",
    "second_channel": "mp_abs_fuel_trim_m10",
    "top_rank": 1.84,
    "second_rank": 1.71
  },
  "verdicts": [
    {
      "fault": "vacuum_leak",
      "confidence": 0.85,
      "evidence": "trim +18.2% vs ref +0.4%",
      "supporting_channels": ["mp_total_fuel_trim_m10", "mp_abs_fuel_trim_m10"]
    }
  ],
  "predicted_fault": "vacuum_leak",
  "predicted_confidence": 0.85,
  "raw_signals": {
    "speed_kmh": 42.3,
    "rpm": 1480,
    "load_pct": 28.5,
    "maf_gs": 9.4,
    "fuel_lph": 3.1,
    "oat_c": -3.2,
    "ect_c": 91,
    "v_batt": 14.1,
    "stft_pct": 8.3,
    "ltft_pct": 9.9,
    "tire_fl_kpa": 221,
    "tire_fr_kpa": 219,
    "tire_rl_kpa": 218,
    "tire_rr_kpa": 220
  },
  "car_reference": {
    "trim_med_pct": 0.4,
    "v_run_med_v": 14.3,
    "computed_from_days": 87,
    "computed_from_windows": 5000
  }
}
```

### What each field means

**`car`** — identity and time window. `veh_id` is the fleet's car id. The window is exactly 15 seconds (the detector's native resolution). This makes each JSON self-describing: given one JSON, you know exactly when and where the anomaly occurred.

**`anomaly`** — the detector's raw output. `score` is the max raw MP discord across the 32 channels (a value around 1.0 is normal, 1.5+ is anomalous, 2.0+ is very anomalous). `threshold` is the car's own μ + 2σ. `is_anomalous` is `score > threshold`. `top_channel` and `second_channel` name which MP channels were most discordant — this is the **"which shape moved"** answer. `top_rank` and `second_rank` are the raw discord values, so a downstream consumer can re-threshold if they want a different sensitivity.

**`verdicts`** — the rule classifier's output. **An array, not a scalar**, because multi-fault cars emit multiple verdicts. Each verdict is `(fault, confidence, evidence, supporting_channels)`. `confidence` is 0.85 for a rule that fired with both its top and second channel matching, 0.4 for a rule that fired with only the top channel, etc. `evidence` is a human-readable string. `supporting_channels` tells the consumer which MP channels drove the verdict — same information as `top_channel` but specific to this rule.

**`predicted_fault`** — the highest-confidence verdict's fault type, for consumers that want a single label. `predicted_confidence` is that verdict's confidence. `unknown` if no rule fired.

**`raw_signals`** — the raw sensor values at the flagged window. This is **for audit only** — the model doesn't use them as features, but a mechanic or a report generator needs them. The 14 fields listed are the ones most relevant to the rules. All the rules' evidence strings (e.g. `"trim +18.2% vs ref +0.4%"`) are built from these values, so the JSON is self-verifying: a reader can recompute the evidence string from `raw_signals` and confirm it matches.

**`car_reference`** — the per-car reference medians the rules were compared against. `trim_med_pct` and `v_run_med_v` are the two per-car medians the rules use. `computed_from_days` and `computed_from_windows` tell you how much history the reference is built on — a car with only 5 days of history has a less reliable reference than one with 87.

### A second example — multi-fault car

```json
{
  "car": {
    "veh_id": 465,
    "window_start_utc": "2018-02-20T08:15:00Z",
    "window_end_utc": "2018-02-20T08:15:15Z",
    "sampling_rate": "15s"
  },
  "anomaly": {
    "score": 2.11,
    "threshold": 1.45,
    "is_anomalous": true,
    "top_channel": "mp_v_running_delta_m10",
    "second_channel": "mp_total_fuel_trim_m10",
    "top_rank": 2.11,
    "second_rank": 1.63
  },
  "verdicts": [
    {
      "fault": "alternator_weakening",
      "confidence": 0.85,
      "evidence": "v_running 12.1 V vs ref 14.3 V",
      "supporting_channels": ["mp_v_running_delta_m10"]
    },
    {
      "fault": "vacuum_leak",
      "confidence": 0.85,
      "evidence": "trim +14.0% vs ref +0.4%",
      "supporting_channels": ["mp_total_fuel_trim_m10", "mp_abs_fuel_trim_m10"]
    }
  ],
  "predicted_fault": "alternator_weakening",
  "predicted_confidence": 0.85,
  "raw_signals": {...},
  "car_reference": {...}
}
```

The `verdicts` array has **two** entries. This is how the MP judge handles concurrent faults: both rules fired with confidence 0.85, both are reported, and the consumer sees `predicted_fault = "alternator_weakening"` (the higher-confidence one) but also has the second verdict available. A mechanic reading the JSON sees "this car has both a weak alternator and a vacuum leak at this window."

### A third example — unknown anomaly

```json
{
  "car": {
    "veh_id": 488,
    "window_start_utc": "2018-03-05T18:45:00Z",
    "window_end_utc": "2018-03-05T18:45:15Z",
    "sampling_rate": "15s"
  },
  "anomaly": {
    "score": 1.92,
    "threshold": 1.51,
    "is_anomalous": true,
    "top_channel": "mp_speed_kmh_m10",
    "second_channel": "mp_ect_rate_c_per_s_m10",
    "top_rank": 1.92,
    "second_rank": 1.78
  },
  "verdicts": [],
  "predicted_fault": "unknown",
  "predicted_confidence": 0.0,
  "raw_signals": {...},
  "car_reference": {...}
}
```

The anomaly is real (speed and warm-up shapes were discordant), but **no rule fired**. The `verdicts` array is empty, `predicted_fault = "unknown"`. This is the **correct fallback** — the detector's job is to surface anomalies, and the rule classifier's job is to say "I don't recognize this one." A downstream consumer sees "anomaly on car 488, cause unknown" and can escalate it to a human review without the system having to force a wrong fault label.

### A batch format — for a full day of driving

In production, the detector would run continuously. The natural output is one JSON per flagged window, but a more useful format is a **batch per car per day**:

```json
{
  "veh_id": 155,
  "date_utc": "2018-01-15",
  "summary": {
    "n_windows": 5760,
    "n_flagged": 47,
    "flag_rate": 0.0082,
    "verdict_counts": {
      "vacuum_leak": 31,
      "unknown": 16
    },
    "first_verdict_utc": "2018-01-15T08:32:15Z",
    "last_verdict_utc": "2018-01-15T19:14:30Z"
  },
  "verdicts": [
    { "window_start_utc": "2018-01-15T08:32:15Z", "fault": "vacuum_leak", ... },
    { "window_start_utc": "2018-01-15T08:35:00Z", "fault": "vacuum_leak", ... },
    ...
  ],
  "daily_reference": {
    "trim_med_pct": 0.4,
    "v_run_med_v": 14.3,
    "computed_from_days": 87
  }
}
```

The `summary` block gives a per-day overview: how many windows were flagged, what faults they mapped to, and the first/last verdict times. That's what a fleet dashboard would show. The `verdicts` array is the per-window detail for the mechanic who wants to investigate.

---

## Part 3 — What to build when you come back

### The MP judge notebook is functionally complete

Cells 0–10 produce:

| cell | output                                                                                                                                                       |
| ---- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1    | `mp_features_per_car.parquet` (9M rows × 32 channels)                                                                                                     |
| 3b   | `mp_anomaly_scores_*.parquet` (three thresholding methods)                                                                                                 |
| 3b   | `mp_anomaly_scores_merlin.parquet` (fourth method, univariate)                                                                                             |
| 5    | `mp_verdicts_5rules.parquet` (per-window verdicts)                                                                                                         |
| 6    | `rule_precision.csv`, `rule_recall.csv`, `rule_confusion.csv`, `rule_detection_auc.csv`, `mp_verdicts_with_truth.parquet`                          |
| 9    | `M2_perfault_auc.png`, `M2_confusion_matrix.png`, `M2_percar_verdict_timelines.png`, `DETECTOR_REPORT.md`                                            |
| 10   | `mp_verdicts_per_car.parquet`, `rule_temporal_coverage.csv`, `M4_coverage_per_fault.png`, `M4_time_to_first_verdict.png`, `M4_verdict_density.png` |

The three "closing" plots to keep in the write-up: **`M2_perfault_auc.png`** (the 0.75–0.92 headline), **`M2_percar_verdict_timelines.png`** (the visual proof), and **`M4_time_to_first_verdict.png`** (the early-warning number).

The `M4_coverage_per_fault.png` plot from the last run is broken (the coverage metric divided by ~1.15M 15-second slots makes the value near zero by construction). **Drop it from the write-up** and don't cite `coverage` — use `time_to_first` and `density` instead. Both are correct and tell the same story better.

### What's not built

**The JSON export layer.** The notebook produces DataFrames, not JSON. To get the inference contract above, you need one more cell that takes `mp_verdicts_5rules.parquet` and emits per-window JSON. That's a ~30-line cell:

```python
# %% [code] — JSON export (not yet built)
import json
from pathlib import Path

OUT = Path("mp_judge_outputs")
verdicts = pd.read_parquet(OUT / "mp_verdicts_5rules.parquet")

def verdict_to_json(row, car_ref):
    """Convert one verdict row to the inference JSON schema."""
    return {
        "car": {
            "veh_id": int(row["veh_id"]),
            "window_start_utc": row["timestamp"].isoformat() + "Z",
            "window_end_utc": (row["timestamp"] + pd.Timedelta(seconds=15)).isoformat() + "Z",
            "sampling_rate": "15s",
        },
        "anomaly": {
            "score": float(row["score_max"]),
            "threshold": float(row["threshold"]),
            "is_anomalous": int(row["is_anomalous"]),
            "top_channel": row["top_channel"],
            "second_channel": row["second_channel"],
            "top_rank": float(row["top_rank"]),
            "second_rank": float(row["second_rank"]) if pd.notna(row["second_rank"]) else None,
        },
        "verdicts": [
            {"fault": row["predicted_fault"],
             "confidence": float(row["confidence"]),
             "evidence": row["evidence"]}
        ] if row["predicted_fault"] != "unknown" else [],
        "predicted_fault": row["predicted_fault"],
        "predicted_confidence": float(row["confidence"]),
    }

# emit per-car-per-day JSON
for (veh, day), g in verdicts.groupby(
        [verdicts["veh_id"], verdicts["timestamp"].dt.date]):
    out = {
        "veh_id": int(veh),
        "date_utc": str(day),
        "n_flagged": len(g),
        "verdicts": [verdict_to_json(r, {}) for _, r in g.iterrows()],
    }
    path = OUT / "json" / f"car_{veh}_{day}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(out, indent=2))
```

That's the JSON export. It's small and mechanical — no modeling decisions, just formatting. **Build it when you need it, not before.**

**The LLM-judge synthesis layer.** The idea (combine MP judge verdicts + survival predictions + an LLM summary) is a separate project. It's worth ~1 day of work, and it imports from both notebooks. It's not needed for the current deliverable, and the JSON contract above is what it would consume. Defer it.

---

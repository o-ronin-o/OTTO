"""Stage 5 - Fault episodes, labels, 5-minute windows and trip summaries."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .faults import FaultSpec

WINDOW_SIGNALS = ["speed_kmh", "rpm", "load_pct", "maf_gs", "fuel_lph", "stft_pct", "ltft_pct", "oat_c",
                  "ect_c", "v_batt", "tire_fl_kpa", "tire_fr_kpa", "tire_rl_kpa", "tire_rr_kpa"]


def _contains(fault_types: pd.Series, name: str) -> np.ndarray:
    return fault_types.str.split("+").map(lambda s: name in s).to_numpy(bool)


def episodes(car: pd.DataFrame, faults: list[FaultSpec], events: list[dict]) -> list[dict]:
    """One row per planned fault: onset, first own warning after onset, repair, end of data, outcome.

    outcome: event | censored | masked (the code was already on at onset) | not_started
    """
    t, odo = car["timestamp"], car["odo_km"]
    out = []
    for f in faults:
        ep = dict(veh_id=int(car["veh_id"].iloc[0]), fault_type=f.type, dtc=f.dtc, onset=pd.NaT, onset_odo_km=np.nan,
                  code_time=pd.NaT, code_odo_km=np.nan, repair_time=pd.NaT, data_end=t.iloc[-1],
                  outcome="not_started", km_observed=np.nan, days_observed=np.nan, max_level=0.0)
        idx = np.flatnonzero(_contains(car["fault_type"], f.type))
        if len(idx):
            i, j = idx[0], idx[-1]
            ep.update(onset=t.iloc[i], onset_odo_km=odo.iloc[i], max_level=float(car["fault_level"].iloc[idx].max()))
            if j < len(car) - 1:                      # levels never fall, so only a repair removes a fault
                ep["repair_time"] = t.iloc[j + 1]
            mine = [e for e in events if e["code"] == f.dtc and e["event"] in ("dtc_set", "dtc_cleared")]
            earlier = [e for e in mine if e["timestamp"] < t.iloc[i]]
            if earlier and earlier[-1]["event"] == "dtc_set":
                ep["outcome"], end = "masked", i
            else:
                own = [e for e in mine if e["event"] == "dtc_set" and t.iloc[i] <= e["timestamp"] <= t.iloc[j]]
                if own:
                    ep.update(outcome="event", code_time=pd.Timestamp(own[0]["timestamp"]), code_odo_km=own[0]["odo_km"])
                    end = int(np.searchsorted(t.to_numpy(), np.datetime64(ep["code_time"])))
                else:
                    ep["outcome"], end = "censored", j
            if ep["outcome"] != "masked":
                ep["km_observed"] = round(float(odo.iloc[end] - odo.iloc[i]), 2)
                ep["days_observed"] = round((t.iloc[end] - t.iloc[i]).total_seconds() / 86400, 3)
        out.append(ep)
    return out


def time_to_dtc(car: pd.DataFrame, eps: list[dict]) -> pd.DataFrame:
    """Per-row survival labels. Only a fault's own warning, raised at or after its onset, counts.

    km_to_dtc / days_to_dtc: time to that warning (0 once raised). Censored rows have dtc_censored=1 and
    km_to_censor / days_to_censor. dtc_masked rows are excluded from time-to-event.
    """
    n = len(car)
    t, odo = car["timestamp"].to_numpy(), car["odo_km"].to_numpy()
    cols = {k: np.full(n, np.nan) for k in ["km_to_dtc", "days_to_dtc", "km_to_censor", "days_to_censor"]}
    flags = {k: np.zeros(n, dtype=np.int8) for k in ["dtc_censored", "post_dtc", "dtc_masked"]}
    day = np.timedelta64(1, "D")
    for ep in eps:
        if ep["outcome"] == "not_started":
            continue
        has = _contains(car["fault_type"], ep["fault_type"])
        if ep["outcome"] == "masked":
            flags["dtc_masked"][has] = 1
        elif ep["outcome"] == "event":
            t_code = np.datetime64(ep["code_time"])
            for key, val in [("km_to_dtc", np.clip(ep["code_odo_km"] - odo, 0, None)),
                             ("days_to_dtc", np.clip((t_code - t) / day, 0, None))]:
                cols[key] = np.where(has, np.fmin(cols[key], val), cols[key])
            flags["post_dtc"][has & (t >= t_code)] = 1
        else:
            j = np.flatnonzero(has)[-1]
            for key, val in [("km_to_censor", odo[j] - odo), ("days_to_censor", (t[j] - t) / day)]:
                cols[key] = np.where(has, np.fmin(cols[key], val), cols[key])
            flags["dtc_censored"][has] = 1
    return pd.DataFrame({**{k: np.round(v, 5) for k, v in cols.items()}, **flags})


def make_windows(ts: pd.DataFrame, window_s: int) -> pd.DataFrame:
    """Non-overlapping windows inside each trip (same shape as EngineAD: 300 x signals)."""
    ts = ts.copy()
    ts["_k"] = ts.groupby("trip_id").cumcount() // window_s
    full = ts.groupby(["trip_id", "_k"])["_k"].transform("size") == window_s
    ts = ts[full]
    g = ts.groupby(["veh_id", "trip_id", "_k"], sort=False)
    agg = g[WINDOW_SIGNALS].agg(["mean", "std", "min", "max"])
    agg.columns = [f"{a}_{b}" for a, b in agg.columns]
    lab = g.agg(window_start=("timestamp", "first"), fold=("fold", "first"), odo_km=("odo_km", "first"),
                fault_level_max=("fault_level", "max"),
                fault_type=("fault_type", lambda s: s.mode().iat[0]),
                any_dtc=("dtc_code", lambda s: int((s != "").any())),
                km_to_dtc_min=("km_to_dtc", "min"),
                dtc_censored=("dtc_censored", "max"),
                post_dtc=("post_dtc", "max"), dtc_masked=("dtc_masked", "max"),
                sensor_fault_s=("is_sensor_fault", "sum"),
                nuisance_s=("is_nuisance_event", "sum"))
    out = lab.join(agg).reset_index().rename(columns={"_k": "window_idx"})
    out.insert(2, "window_id", out["trip_id"] + "_w" + out["window_idx"].astype(str))
    out["label_anomalous"] = (out["fault_level_max"] > 0.2).astype(int)
    out["early_warning_eval"] = ((out["post_dtc"] == 0) & (out["dtc_masked"] == 0)).astype(int)
    return out.round({c: 3 for c in out.select_dtypes("number")})


def trip_summary(ts: pd.DataFrame, trips: pd.DataFrame) -> pd.DataFrame:
    g = ts.groupby("trip_id", sort=False)
    s = g.agg(veh_id=("veh_id", "first"), start=("timestamp", "first"), duration_s=("timestamp", "size"),
              distance_km=("speed_kmh", lambda v: v.sum() / 3600), mean_speed_kmh=("speed_kmh", "mean"),
              oat_mean_c=("oat_c", "mean"), mean_fuel_lph=("fuel_lph", "mean"),
              ect_max_c=("ect_c", "max"), ltft_mean_pct=("ltft_pct", "mean"),
              v_batt_running_mean=("v_batt", lambda v: v.iloc[1:].mean()),
              tire_min_kpa=("tire_fl_kpa", "min"),
              fault_type=("fault_type", lambda s: s.mode().iat[0]), fault_level_max=("fault_level", "max"),
              dtc_codes=("dtc_code", lambda s: "|".join(sorted({c for x in s for c in x.split("|") if c}))),
              fold=("fold", "first"))
    tire_cols = ["tire_fl_kpa", "tire_fr_kpa", "tire_rl_kpa", "tire_rr_kpa"]
    s["tire_min_kpa"] = g[tire_cols].min().min(axis=1)
    # time for the coolant reading to first reach 70 C (seconds), NaN if never
    def warm(x):
        hit = np.flatnonzero(x.to_numpy() >= 70)
        return float(hit[0]) if len(hit) else np.nan
    s["warmup_to_70c_s"] = g["ect_c"].apply(warm)
    s = s.reset_index().merge(trips[["trip_id", "parked_before_s", "fuel_source", "maf_source", "trim_source", "oat_source",
                                     "v_rest", "v_crank_min", "max_coolant_true_c"]], on="trip_id", how="left")
    return s.round({c: 3 for c in s.select_dtypes("number")})

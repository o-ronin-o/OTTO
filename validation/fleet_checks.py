"""Realism scorecard for a generated OTTO fleet (output/<dataset_version>).

Each check compares the synthetic data with a reference taken from real cars (carOBD, Opel, Kia, Levin) or from a
published source (NHTSA, GM monitor tables, battery load-test table). Every row has: what is measured, the real
reference, OTTO's value, and pass / warn / fail.
"""
from __future__ import annotations

import glob
import os

import numpy as np
import pandas as pd

LABEL_COLS = ["fault_type", "fault_level", "dtc_code", "km_to_dtc", "days_to_dtc", "dtc_censored", "km_to_censor",
              "days_to_censor", "post_dtc", "dtc_masked", "is_sensor_fault", "is_nuisance_event", "maintenance_event"]


def load_fleet(folder: str, cols=None, cars=None) -> pd.DataFrame:
    files = sorted(glob.glob(os.path.join(folder, "timeseries_1hz", "car_*.parquet")))
    if cars is not None:
        files = [f for f in files if int(os.path.basename(f)[4:-8]) in set(cars)]
    return pd.concat([pd.read_parquet(f, columns=cols) for f in files], ignore_index=True)


def _row(group, check, real, otto, ok, note=""):
    return dict(group=group, check=check, real_reference=real, otto=otto, verdict=ok, note=note)


def _verdict(x, lo, hi, warn_margin=0.0):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "n/a"
    if lo <= x <= hi:
        return "PASS"
    if lo - warn_margin <= x <= hi + warn_margin:
        return "WARN"
    return "FAIL"


def scorecard(folder: str, real_refs: dict | None = None) -> pd.DataFrame:
    """real_refs: numbers measured on the real datasets (see real_references()); defaults are from this study."""
    R = real_refs or refs_from_real()
    veh = pd.read_csv(os.path.join(folder, "vehicles.csv"))
    trips = pd.read_csv(os.path.join(folder, "trips.csv"), parse_dates=["start"])
    healthy_ids = set(veh.loc[veh["condition"] == "none", "veh_id"])
    cols = ["veh_id", "trip_id", "timestamp", "speed_kmh", "rpm", "oat_c", "ect_c", "v_batt", "tire_fl_kpa",
            "tire_fr_kpa", "tire_rl_kpa", "tire_rr_kpa", "stft_pct", "ltft_pct", "fault_level", "dtc_code",
            "is_sensor_fault", "hidden_coolant_true_c"]
    h = load_fleet(folder, cols, healthy_ids)
    h["t_s"] = h.groupby("trip_id").cumcount()
    rows = []

    # ---------------- impossible values (all healthy rows)
    bad = ((h["ect_c"] < -40) | (h["ect_c"] > 130) | (h["v_batt"] < 6) | (h["v_batt"] > 16.5)
           | (h[["tire_fl_kpa", "tire_fr_kpa", "tire_rl_kpa", "tire_rr_kpa"]].lt(0).any(axis=1))
           | (h["stft_pct"].abs() > 100) | (h["ltft_pct"].abs() > 100)).mean() * 100
    rows.append(_row("possible values", "rows outside physical limits (%)", "0", round(bad, 4), _verdict(bad, 0, 0.001)))
    d_ect = h.groupby("trip_id")["hidden_coolant_true_c"].diff().abs()
    jump = (d_ect > 3).mean() * 100
    rows.append(_row("possible values", "coolant jumps > 3 °C in 1 s (%)", "~0 (real sensors)", round(jump, 4),
                     _verdict(jump, 0, 0.01)))

    # ---------------- coolant
    tr = trips[trips["veh_id"].isin(healthy_ids)]
    w = tr.dropna(subset=["warmup_to_70c_s"])
    cold = tr[(tr["duration_s"] > 900)]
    for lo, hi, ref in R["warmup_bands"]:
        g = w[(w["oat_mean_c"] >= lo) & (w["oat_mean_c"] < hi)]
        med = float(g["warmup_to_70c_s"].median()) if len(g) >= 10 else np.nan
        rows.append(_row("coolant", f"median warm-up to 70 °C, outside {lo}..{hi} °C (s)", f"{ref[0]}–{ref[1]}",
                         round(med, 0) if med == med else "too few", _verdict(med, *ref, warn_margin=120)))
    run = h[(h["t_s"] > 1200) & (h["rpm"] > 500)]
    per_car = run.groupby("veh_id")["ect_c"].median()
    rows.append(_row("coolant", "running coolant, per-car median (°C), middle 80% of cars",
                     f"{R['ect_run'][0]}–{R['ect_run'][1]}",
                     f"{per_car.quantile(.1):.0f}–{per_car.quantile(.9):.0f}",
                     _verdict(per_car.median(), *R["ect_run"])))
    nr = 1 - cold["ect_max_c"].ge(70).mean()
    rows.append(_row("coolant", "healthy trips > 15 min that never reach 70 °C (%)", f"≤ {R['never_warm_pct']}",
                     round(nr * 100, 1), _verdict(nr * 100, 0, R["never_warm_pct"], 5)))

    # ---------------- 12 V
    r = h[(h["rpm"] > 700) & (h["t_s"] > 600)]
    car_v = r.groupby("veh_id")["v_batt"].median()
    rows.append(_row("12 V", "running voltage, per-car median (V), middle 80% of cars",
                     f"{R['v_run'][0]}–{R['v_run'][1]}", f"{car_v.quantile(.1):.2f}–{car_v.quantile(.9):.2f}",
                     _verdict(car_v.median(), *R["v_run"])))
    sd = r.groupby("trip_id")["v_batt"].std().median()
    rows.append(_row("12 V", "voltage wobble inside a trip (std, V)", f"{R['v_std'][0]}–{R['v_std'][1]}", round(sd, 3),
                     _verdict(sd, *R["v_std"], 0.02)))
    a = h[(h["rpm"] > 700)]
    first = a[a["t_s"].between(10, 60)].groupby("trip_id")["v_batt"].median()
    later = a[a["t_s"] > 1200].groupby("trip_id")["v_batt"].median()
    boost = (first - later).dropna().median()
    rows.append(_row("12 V", "voltage right after start minus after 20 min (V)", f"{R['v_boost'][0]}–{R['v_boost'][1]}",
                     round(boost, 3), _verdict(boost, *R["v_boost"], 0.05)))
    tm = r.groupby("trip_id").agg(v=("v_batt", "median"), t=("oat_c", "mean")).dropna()
    slope = np.polyfit(tm["t"], tm["v"], 1)[0] if len(tm) > 30 else np.nan
    rows.append(_row("12 V", "voltage change per °C warmer (V/°C)", f"{R['v_slope'][0]}–{R['v_slope'][1]}",
                     round(slope, 4), _verdict(slope, *R["v_slope"], 0.003)))
    dip = tr["v_crank_min"].median()
    rows.append(_row("12 V", "start dip seen at 1 Hz, median (V)", f"{R['crank'][0]}–{R['crank'][1]}", round(dip, 2),
                     _verdict(dip, *R["crank"], 0.4)))

    # ---------------- warnings on healthy cars
    ev = pd.read_csv(os.path.join(folder, "events.csv"))
    ev = ev[ev["veh_id"].isin(healthy_ids) & (ev["event"] == "dtc_set")]
    engine_codes = ["P0128", "P0217", "P0171", "P0172", "P0562", "P0119"]
    share = ev[ev["code"].isin(engine_codes)]["veh_id"].nunique() / len(healthy_ids) * 100
    rows.append(_row("false alarms", "healthy cars with any engine code (%)", f"≤ {R['healthy_engine_code_pct']}",
                     round(share, 1), _verdict(share, 0, R["healthy_engine_code_pct"], 5)))
    b = ev[ev["code"] == "OTTO_BATT_WEAK"]["veh_id"].nunique() / len(healthy_ids) * 100
    rows.append(_row("false alarms", "healthy cars with a weak-battery warning (%)", f"≤ {R['healthy_batt_pct']}",
                     round(b, 1), _verdict(b, 0, R["healthy_batt_pct"], 5)))
    tp = h["dtc_code"].fillna("").str.contains("TPMS_LOW").mean() * 100
    rows.append(_row("false alarms", "share of healthy driving time with tyre light on (%)",
                     f"≤ {R['tpms_time_pct']} (NHTSA: 11.8% of TPMS cars had a tyre 25% low)", round(tp, 1),
                     _verdict(tp, 0, R["tpms_time_pct"], 4)))
    tc = ev[ev["code"] == "TPMS_LOW"]["veh_id"].nunique() / len(healthy_ids) * 100
    rows.append(_row("false alarms", "healthy cars that ever get a tyre light (%)", "info only", round(tc, 1), "info"))
    return pd.DataFrame(rows)


def refs_from_real(path=None) -> dict:
    """Targets built from validation/results/real_references.json (measured by real_checks.py).

    Real warm-up data comes from small engines (1.2-1.6 L) in mild weather, VED cars are bigger and drove through
    Michigan winters, so warm-up targets are wide: 0.7 x the real 25th percentile to 1.5 x the real 75th percentile.
    """
    import json
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "results", "real_references.json")
    r = dict(DEFAULT_REFS)
    if not os.path.exists(path):
        return r
    j = json.load(open(path))
    r["warmup_bands"] = [(b["lo"], b["hi"], (round(0.7 * b["q25"]), round(1.5 * b["q75"]))) for b in j["warmup_bands"]]
    meds = [v for d in j["voltage"].values() for v in d["per_car_median"].values() if v > 13.0]   # 12.88 = stale logger value
    r["v_run"] = (round(min(meds) - 0.1, 2), round(max(meds) + 0.1, 2))
    if j.get("crank_dips_1hz"):
        q = j["crank_dips_1hz"]
        r["crank"] = (q[1], q[3])
    return r


# Fallback targets (same sources, rounded); real_references.json overrides them when present
DEFAULT_REFS = dict(
    warmup_bands=[(0, 10, (280, 690)), (10, 20, (230, 600)), (20, 45, (180, 500))],
    ect_run=(80, 97), never_warm_pct=10, v_run=(13.6, 14.3), v_std=(0.06, 0.25), v_boost=(0.05, 0.45),
    v_slope=(-0.016, -0.005), crank=(10.5, 11.9), healthy_engine_code_pct=5, healthy_batt_pct=5, tpms_time_pct=12)

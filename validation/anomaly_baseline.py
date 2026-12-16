"""Anomaly-first baseline on an OTTO fleet: learn what NORMAL looks like, flag anything that is not, then say which
system looks wrong. No fault is ever shown to the detector, so every fault is an "unknown" fault to it.

Per trip, a few physical health signs are computed from the dongle-visible signals only:
    trim_idle / trim_cruise   fuel trim (short + long) at idle and at cruise, warm engine      -> air / fuel
    ect_run                   running coolant temperature after 15 min                         -> cooling
    ect_rise                  coolant rise in the first 10 min of a cold start                 -> cooling
    ect_jumps                 impossible 1-second coolant jumps                                -> coolant sensor
    v_run                     running charging voltage                                         -> charging
    v_crank                   lowest voltage at the engine start                               -> battery
    tyre_spread               lowest tyre vs the car's other tyres (%)                         -> tyres
Each sign is turned into a "how unusual" score using healthy cars of the TRAINING folds only (context, such as outside
temperature, is taken out with a small model fitted on those healthy trips). Scores are smoothed per car over trips;
an alarm needs the smoothed score past the limit for 3 trips in a row. The limit is set so healthy training cars get
about 1 false alarm per 1000 driving hours.

Metrics (test folds only):
    detection rate per fault (episode counts as caught if an alarm starts after onset, before repair / end of data)
    how much earlier than the trouble code the alarm came (days; positive = earlier)
    false alarms per 1000 driving hours on healthy test cars
    right system named (the alarm's sign belongs to the faulty system)
Run: python -m validation.anomaly_baseline <fleet folder> [--test-fold k]
"""
from __future__ import annotations

import argparse
import glob
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "results")

SIGNS = {"trim_idle": "air_fuel", "trim_cruise": "air_fuel", "ect_run": "cooling", "ect_rise": "cooling",
         "ect_jumps": "coolant_sensor", "v_run": "charging", "v_crank": "battery", "tyre_spread": "tyres"}
FAMILY = {"thermostat_stuck_open": "cooling", "cooling_degradation": "cooling", "battery_aging": "battery",
          "alternator_weakening": "charging", "vacuum_leak": "air_fuel", "injector_leak": "air_fuel",
          "maf_sensor_drift": "air_fuel", "slow_tire_leak": "tyres", "ect_sensor_intermittent": "coolant_sensor"}
ALSO_OK = {"battery": {"charging"}, "charging": {"battery"}, "coolant_sensor": {"cooling"}}  # neighbouring systems
CONTEXT = ["oat", "speed", "dur_min"]
COLS = ["veh_id", "trip_id", "timestamp", "speed_kmh", "rpm", "load_pct", "stft_pct", "ltft_pct", "oat_c", "ect_c",
        "v_batt", "tire_fl_kpa", "tire_fr_kpa", "tire_rl_kpa", "tire_rr_kpa", "fault_type", "fault_level"]


def trip_signs(path: str) -> pd.DataFrame:
    c = pd.read_parquet(path, columns=COLS)
    rows = []
    for trip, g in c.groupby("trip_id", sort=False):
        if len(g) < 120:
            continue
        t = np.arange(len(g))
        on = g["rpm"].to_numpy() > 400
        ect = g["ect_c"].to_numpy(float)
        v = g["v_batt"].to_numpy(float)
        trim = (g["stft_pct"].fillna(0) + g["ltft_pct"].fillna(0)).to_numpy(float)
        warm = ect > 75
        idle = warm & on & (g["speed_kmh"].to_numpy() < 1)
        cruise = warm & on & (g["load_pct"].to_numpy() > 45)
        r = dict(veh_id=g["veh_id"].iloc[0], trip_id=trip, start=g["timestamp"].iloc[0], dur_min=len(g) / 60,
                 oat=float(np.nanmedian(g["oat_c"])), speed=float(g["speed_kmh"].mean()),
                 fault_type=g["fault_type"].iloc[-1], fault_level=float(g["fault_level"].max()))
        r["trim_idle"] = float(np.nanmedian(trim[idle])) if idle.sum() >= 30 else np.nan
        r["trim_cruise"] = float(np.nanmedian(trim[cruise])) if cruise.sum() >= 30 else np.nan
        r["ect_run"] = float(np.nanmedian(ect[(t > 900) & on])) if len(g) > 1200 else np.nan
        r["ect0"] = float(ect[0])
        r["ect_rise"] = float(ect[600] - ect[0]) if len(g) > 600 and ect[0] < 40 else np.nan
        r["ect_jumps"] = float(np.sum(np.abs(np.diff(ect)) > 8))
        r["v_run"] = float(np.nanmedian(v[(t > 300) & on])) if len(g) > 600 else np.nan
        r["v_crank"] = float(np.nanmin(v[:5]))
        tyres = g[["tire_fl_kpa", "tire_fr_kpa", "tire_rl_kpa", "tire_rr_kpa"]].median().to_numpy(float)
        r["tyre_spread"] = float(100 * (tyres.min() / np.median(tyres) - 1)) if np.isfinite(tyres).all() else np.nan
        rows.append(r)
    return pd.DataFrame(rows)


def load_signs(folder: str, workers=6) -> pd.DataFrame:
    cache = os.path.join(folder, "_trip_signs.parquet")
    if os.path.exists(cache):
        return pd.read_parquet(cache)
    files = sorted(glob.glob(os.path.join(folder, "timeseries_1hz", "car_*.parquet")))
    with ProcessPoolExecutor(workers) as ex:
        df = pd.concat(list(ex.map(trip_signs, files, chunksize=4)), ignore_index=True)
    df.to_parquet(cache, index=False)
    return df


BASELINE_TRIPS = 10


def _residual(df: pd.DataFrame, s: str, m, ctx, self_baseline: bool) -> pd.Series:
    """Sign minus what the context (weather, trip type) predicts. With self_baseline, also minus the car's own usual
    value, learned from its first BASELINE_TRIPS trips that have this sign (what a dongle learns after plug-in)."""
    ok = df[s].notna()
    res = df.loc[ok, s] - m.predict(df.loc[ok, ctx])
    if self_baseline:
        k = res.groupby(df.loc[ok, "veh_id"]).cumcount()
        base = res[k < BASELINE_TRIPS].groupby(df.loc[ok & True, "veh_id"][k < BASELINE_TRIPS]).median()
        res = (res - df.loc[ok, "veh_id"].map(base))[k >= BASELINE_TRIPS]
    return res


def fit_normal(train: pd.DataFrame, self_baseline=False) -> dict:
    """Per sign: context model (outside temp, speed, trip length; plus start coolant for the rise), and the sorted
    healthy residuals used to rank how unusual a new value is."""
    train = train.sort_values(["veh_id", "start"])
    norm = {}
    for s in SIGNS:
        d = train.dropna(subset=[s])
        if len(d) < 200:
            continue
        ctx = CONTEXT + (["ect0"] if s == "ect_rise" else [])
        m = HistGradientBoostingRegressor(max_iter=150, max_depth=3, random_state=0).fit(d[ctx], d[s])
        norm[s] = (m, ctx, np.sort(_residual(train, s, m, ctx, self_baseline).dropna().to_numpy()))
    return norm


def _rank_score(x: np.ndarray, ref: np.ndarray) -> np.ndarray:
    """How unusual x is among healthy residuals, as a normal score (0 = typical, +-3 = 1 in ~700). Rank based, so a
    few extreme healthy trips (a winter stop-and-go trip that never warms up) cannot stretch the scale."""
    from scipy.stats import norm as N
    lo = np.searchsorted(ref, x, side="left")
    hi = np.searchsorted(ref, x, side="right")
    q = ((lo + hi) / 2 + 0.5) / (len(ref) + 1)
    return N.ppf(np.clip(q, 1e-5, 1 - 1e-5))


def score(df: pd.DataFrame, norm: dict, alpha=0.3, self_baseline=False) -> pd.DataFrame:
    df = df.sort_values(["veh_id", "start"]).copy()
    for s, (m, ctx, ref) in norm.items():
        res = _residual(df, s, m, ctx, self_baseline)
        z = pd.Series(np.nan, index=df.index)
        z[res.index] = _rank_score(res.to_numpy(), ref)
        df["z_" + s] = z
        # smooth per car over trips (trips without this sign keep the last value)
        df["e_" + s] = df.groupby("veh_id")["z_" + s].transform(lambda x: x.ewm(alpha=alpha, ignore_na=True).mean())
    return df


def alarms(df: pd.DataFrame, limit: float, persist=3) -> pd.DataFrame:
    """Alarm starts: smoothed |score| of any sign past `limit` for `persist` trips in a row (per car)."""
    e = df[[c for c in df.columns if c.startswith("e_")]].abs()
    over = e.gt(limit)
    out = []
    for veh, idx in df.groupby("veh_id").groups.items():
        o = over.loc[idx]
        run = o.any(axis=1).astype(int).groupby((~o.any(axis=1)).cumsum()).cumsum()
        start = (run == persist)
        for i in run.index[start.to_numpy()]:
            sign = e.loc[i].idxmax()[2:]
            out.append(dict(veh_id=veh, time=df.at[i, "start"], sign=sign, family=SIGNS[sign],
                            score=float(e.loc[i].max())))
    return pd.DataFrame(out, columns=["veh_id", "time", "sign", "family", "score"])


def evaluate(folder: str, test_fold: int | None = None, target_fa=1.0, self_baseline=False) -> dict:
    veh = pd.read_csv(os.path.join(folder, "vehicles.csv"))
    eps = pd.read_csv(os.path.join(folder, "episodes.csv"), parse_dates=["onset", "code_time", "repair_time", "data_end"])
    df = load_signs(folder)
    df = df.merge(veh[["veh_id", "fold", "condition"]], on="veh_id")
    folds = sorted(df["fold"].unique()) if test_fold is None else [test_fold]
    rows_ep, fa_rows, al_all = [], [], []
    for k in folds:
        tr, te = df[df["fold"] != k], df[df["fold"] == k]
        norm = fit_normal(tr[tr["condition"] == "none"], self_baseline)
        tr_s = score(tr[tr["condition"] == "none"], norm, self_baseline=self_baseline)
        hours_tr = tr_s["dur_min"].sum() / 60
        # pick the limit that gives ~target_fa false alarms per 1000 h on healthy TRAINING cars
        limit = 3.0
        for lim in np.arange(1.0, 4.01, 0.05):
            if len(alarms(tr_s, lim)) / hours_tr * 1000 <= target_fa:
                limit = lim
                break
        te_s = score(te, norm, self_baseline=self_baseline)
        al = alarms(te_s, limit)
        al["fold"] = k
        al_all.append(al)
        hv = te_s[te_s["condition"] == "none"]
        fa_rows.append(dict(fold=k, limit=limit, healthy_hours=hv["dur_min"].sum() / 60,
                            healthy_alarms=int(al["veh_id"].isin(hv["veh_id"].unique()).sum())))
        for _, e in eps[eps["veh_id"].isin(te["veh_id"].unique())].iterrows():
            end = e["repair_time"] if pd.notna(e["repair_time"]) else e["data_end"]
            a = al[(al["veh_id"] == e["veh_id"]) & (al["time"] >= e["onset"]) & (al["time"] <= end)]
            pre = al[(al["veh_id"] == e["veh_id"]) & (al["time"] < e["onset"])]
            fam = FAMILY.get(e["fault_type"], "?")
            first = a.iloc[0] if len(a) else None
            code_set = int(e["outcome"] == "event")
            rows_ep.append(dict(veh_id=e["veh_id"], fault_type=e["fault_type"], fold=k, outcome=e["outcome"],
                                caught=int(first is not None), alarms_before_onset=len(pre), code_set=code_set,
                                caught_if_code=int(first is not None) if code_set else None,
                                right_system=None if first is None else int(first["family"] == fam
                                                                           or first["family"] in ALSO_OK.get(fam, set())),
                                any_alarm_right_system=int(any((a["family"] == fam) | a["family"].isin(ALSO_OK.get(fam, set())))),
                                days_before_code=None if first is None or pd.isna(e["code_time"])
                                else (e["code_time"] - first["time"]).total_seconds() / 86400))
    ep = pd.DataFrame(rows_ep)
    fa = pd.DataFrame(fa_rows)
    per_fault = ep.groupby("fault_type").agg(
        episodes=("caught", "size"), caught_pct=("caught", lambda x: round(100 * x.mean(), 1)),
        code_set=("code_set", "sum"),
        caught_when_code_set_pct=("caught_if_code", lambda x: round(100 * x.dropna().mean(), 1) if x.notna().any() else np.nan),
        right_system_pct=("right_system", lambda x: round(100 * x.dropna().mean(), 1) if x.notna().any() else np.nan),
        median_days_before_code=("days_before_code", lambda x: round(x.dropna().median(), 1) if x.notna().any() else np.nan),
        caught_before_code_pct=("days_before_code", lambda x: round(100 * (x.dropna() > 0).mean(), 1) if x.notna().any() else np.nan),
    ).reset_index()
    summary = dict(folder=os.path.basename(folder.rstrip("/\\")), mode="own-car baseline" if self_baseline else "fleet normal",
                   episodes=len(ep), caught_pct=round(100 * ep["caught"].mean(), 1),
                   caught_when_code_set_pct=round(100 * ep["caught_if_code"].dropna().mean(), 1),
                   alarms_before_onset_per_episode=round(ep["alarms_before_onset"].mean(), 2),
                   right_system_pct=round(100 * ep["right_system"].dropna().mean(), 1),
                   false_alarms_per_1000h=round(fa["healthy_alarms"].sum() / fa["healthy_hours"].sum() * 1000, 2),
                   healthy_hours=round(fa["healthy_hours"].sum(), 0),
                   median_days_before_code=round(ep["days_before_code"].dropna().median(), 1))
    return dict(summary=summary, per_fault=per_fault, episodes=ep, false_alarms=fa, alarms=pd.concat(al_all))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--test-fold", type=int, default=None)
    ap.add_argument("--self-baseline", action="store_true")
    a = ap.parse_args()
    r = evaluate(a.folder, a.test_fold, self_baseline=a.self_baseline)
    os.makedirs(RES, exist_ok=True)
    tag = r["summary"]["folder"] + ("_self" if a.self_baseline else "_fleet")
    r["per_fault"].to_csv(os.path.join(RES, f"anomaly_{tag}_per_fault.csv"), index=False)
    r["episodes"].to_csv(os.path.join(RES, f"anomaly_{tag}_episodes.csv"), index=False)
    pd.DataFrame([r["summary"]]).to_csv(os.path.join(RES, f"anomaly_{tag}_summary.csv"), index=False)
    print(r["summary"])
    print(r["per_fault"].to_string())
    print(r["false_alarms"].to_string())


if __name__ == "__main__":
    main()

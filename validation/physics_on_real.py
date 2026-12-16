"""Run OTTO's own simulator on real cars' drives and compare what it generates with what the car really logged.

Same driving in, two outputs: the real coolant / voltage, and OTTO's simulated coolant / voltage.
Any gap is a modelling error of the simulator (not of the driving), which is exactly what we want to measure.

Used for: coolant warm-up check, running-temperature check, charging-voltage check, and parameter tuning
(on a 'tune' half of the trips, scored on the untouched 'test' half).
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "otto_injector_v0_2"))

from otto.harmonize import GASOLINE_AFR, GASOLINE_DENSITY_G_PER_L  # noqa: E402
from otto.simulate import car_params, simulate_car  # noqa: E402
from otto.faults import FaultSpec  # noqa: E402



def split_half(trips: list[str], seed: int = 7) -> tuple[set, set]:
    """Deterministic 50/50 split of trip names into tune / test halves."""
    rng = np.random.default_rng(seed)
    t = sorted(trips)
    m = rng.random(len(t)) < 0.5
    return {x for x, k in zip(t, m) if k}, {x for x, k in zip(t, m) if not k}


def cold_start_trips(d: pd.DataFrame, min_s=600, max_start_c=45.0) -> pd.DataFrame:
    """Trips that start with a cold engine and last long enough to warm up."""
    g = d.groupby("trip")
    first = g["ect_c"].apply(lambda s: s.dropna().iloc[0] if s.notna().any() else np.nan)
    dur = g["t_s"].max()
    ok = first.index[(first < max_start_c) & (dur >= min_s)]
    return d[d["trip"].isin(ok)]


def to_otto(trip: pd.DataFrame, ambient_c: float, start_ect_c: float, max_s: int | None = None):
    """One real trip -> (ts, trips) in the format simulate_car expects."""
    t = trip.dropna(subset=["rpm", "speed_kmh"]).copy()
    if max_s:
        t = t[t["t_s"] <= max_s]
    n = len(t)
    maf = t["maf_gs"].ffill().fillna(0.0).clip(lower=0).to_numpy()
    ts = pd.DataFrame(dict(
        veh_id=1, trip_id=1,
        timestamp=pd.Timestamp("2020-01-01 08:00") + pd.to_timedelta(np.arange(n), unit="s"),
        speed_kmh=t["speed_kmh"].to_numpy(float), rpm=t["rpm"].to_numpy(float), maf_gs=maf,
        fuel_lph=maf / GASOLINE_AFR / GASOLINE_DENSITY_G_PER_L * 3600,
        load_pct=t["load_pct"].fillna(30).to_numpy(float),
        stft_pct=t["stft_pct"].to_numpy(float), ltft_pct=t["ltft_pct"].to_numpy(float),
        oat_c=np.full(n, float(ambient_c))))
    # the simulator starts the coolant at the first second's outside temperature: use the real start temperature
    ts.loc[0, "oat_c"] = float(start_ect_c)
    trips = pd.DataFrame(dict(trip_id=[1], parked_before_s=[8 * 3600.0], maf_source=["ved"], fuel_source=["derived_maf"],
                              trim_source=["ved"]))
    return ts, trips, t


def simulate_trip(trip: pd.DataFrame, disp_l: float, ambient_c: float, start_ect_c: float, overrides: dict | None = None,
                  faults: list[FaultSpec] | None = None, seed: int = 1, max_s: int | None = 3600, physics: str = "v0.3",
                  car_seed: int | None = None):
    """car_seed: fixes the car's parameters (one car over many trips); seed still varies the per-trip noise."""
    ts, trips, t = to_otto(trip, ambient_c, start_ect_c, max_s)
    p = car_params(seed if car_seed is None else car_seed, 1, pd.Series(dict(displacement_l=disp_l, weight_lb=2800.0)), physics=physics)
    p.update(overrides or {})
    gen, _, lat = simulate_car(ts, trips, p, faults or [], seed, trims_real=True, pad_wear_k=1e-9, repairs=False)
    return t.reset_index(drop=True), gen, lat


def ambient_guess(trip: pd.DataFrame) -> float:
    """Outside temperature for a trip: logged ambient if any, else the cold-start coolant temperature, else low intake temp."""
    if trip["amb_c"].notna().any():
        return float(trip["amb_c"].median())
    ect0 = trip["ect_c"].dropna()
    if len(ect0) and ect0.iloc[0] < 40:
        return float(ect0.iloc[0])
    iat = trip["iat_c"].dropna()
    return float(iat.quantile(0.05)) if len(iat) else 20.0


def time_to(x: np.ndarray, t: np.ndarray, level: float) -> float:
    k = np.argmax(x >= level)
    return float(t[k]) if x[k] >= level else np.nan


def coolant_scores(real: pd.DataFrame, gen: pd.DataFrame, level=70.0) -> dict:
    t = real["t_s"].to_numpy() - real["t_s"].iloc[0]
    r = real["ect_c"].ffill().to_numpy()
    s = gen["hidden_coolant_true_c"].to_numpy()
    ok = ~np.isnan(r)
    late = t > max(t[-1] - 300, 0.6 * t[-1])
    return dict(rmse=float(np.sqrt(np.mean((s[ok] - r[ok]) ** 2))), bias=float(np.mean(s[ok] - r[ok])),
                t_real=time_to(r, t, level), t_sim=time_to(s, t, level),
                end_real=float(np.nanmedian(r[late])), end_sim=float(np.median(s[late])), dur=float(t[-1]))


def evaluate_coolant(d: pd.DataFrame, disp_l: float, trips: set | None = None, overrides=None, faults=None,
                     max_trips=200, max_s=3600, physics="v0.3") -> pd.DataFrame:
    cold = cold_start_trips(d)
    names = sorted(cold["trip"].unique())
    if trips is not None:
        names = [x for x in names if x in trips]
    names = names[:max_trips]
    rows = []
    for name in names:
        tr = cold[cold["trip"] == name]
        start = float(tr["ect_c"].dropna().iloc[0])
        real, gen, lat = simulate_trip(tr, disp_l, ambient_guess(tr), start, overrides, faults, max_s=max_s, physics=physics)
        sc = coolant_scores(real, gen)
        sc.update(trip=name, ambient=ambient_guess(tr), start=start,
                  p0128=int(any(e["code"] == "P0128" and e["event"] == "dtc_set" for e in lat.events)))
        rows.append(sc)
    return pd.DataFrame(rows)


def summarize_coolant(r: pd.DataFrame) -> dict:
    both = r.dropna(subset=["t_real", "t_sim"])
    err = (both["t_sim"] - both["t_real"]) / both["t_real"] * 100
    return dict(trips=len(r), rmse_c=round(r["rmse"].median(), 2),
                warmup_err_pct=round(err.median(), 1), warmup_abs_err_pct=round(err.abs().median(), 1),
                end_temp_diff_c=round((r["end_sim"] - r["end_real"]).median(), 2),
                reached_real=int(r["t_real"].notna().sum()), reached_sim=int(r["t_sim"].notna().sum()))

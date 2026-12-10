"""
Matrix Profile computation for OTTO telemetry.

Extracted from the notebook so joblib's loky process backend can pickle
the worker function. Functions here must be importable by name from any
worker process, so this file must be on sys.path (i.e. in the same folder
as the notebook).

The MP computation is expensive (~10 min for 148 cars at full resolution);
the returned DataFrame is cached to disk by the caller. This module itself
does not cache.
"""
from __future__ import annotations

import glob
import os
from pathlib import Path

import numpy as np
import pandas as pd
import stumpy

CORNERS = ["fl", "fr", "rl", "rr"]

# 17 deployment channels — sensor + engineered only, no labels, no ids
DEPLOYMENT_CHANNELS = (
    ["speed_kmh", "rpm", "load_pct", "maf_gs", "fuel_lph", "oat_c"]
    + [f"tire_{p}_residual" for p in CORNERS]
    + ["total_fuel_trim", "abs_fuel_trim",
       "ect_clean", "ect_rate_c_per_s",
       "v_batt", "v_running_delta"]
)


def compute_car_mp(car_df: pd.DataFrame, channels, scales=(5, 10)):
    """
    Per-channel Matrix Profile for one car.

    STUMPY's stump returns an (n_subseq, 4) array where n_subseq = n - m + 1.
    Column 0 is the matrix profile value. Subsequence i covers windows i..i+m-1,
    so to align the profile to the *last window of each subsequence* we write it
    into a length-n array starting at index m-1. The first (m-1) entries are
    filled with the first valid value (causal) so every row has a profile value.

    Returns {(channel, m): np.ndarray of length len(car_df)}.
    """
    car_df = car_df.sort_values("timestamp").reset_index(drop=True)
    n = len(car_df)
    out = {}
    n_skipped = 0
    for ch in channels:
        x = car_df[ch].astype(float).fillna(0).to_numpy()
        if np.std(x) < 1e-6:
            for m in scales:
                out[(ch, m)] = np.full(n, np.nan)
            n_skipped += len(scales)
            continue
        for m in scales:
            if n < 2 * m:
                out[(ch, m)] = np.full(n, np.nan)
                n_skipped += 1
                continue
            try:
                P = stumpy.stump(x, m=m)             # (n - m + 1, 4)
                prof_short = P[:, 0].astype(float)   # matrix profile values
                if np.all(np.isnan(prof_short)):
                    out[(ch, m)] = np.full(n, np.nan)
                    n_skipped += 1
                    continue
                # align to window index: subsequence i ends at window i+m-1
                prof_full = np.full(n, np.nan)
                prof_full[m-1:] = prof_short
                # fill the leading m-1 entries with the first valid value
                first_valid = float(np.nanmax(prof_short))
                prof_full[:m-1] = first_valid
                out[(ch, m)] = prof_full
            except Exception:
                out[(ch, m)] = np.full(n, np.nan)
                n_skipped += 1
    return out


def compute_one_car(veh: int, in_ts: Path) -> tuple[int, pd.DataFrame]:
    """
    Load one car's parquet, recompute the 6 engineered channels the rules
    depend on (tire residual, total/abs fuel trim, ect_clean, ect_rate,
    v_running_delta), compute the MP at m=5 and m=10, and return the
    per-row feature DataFrame for that car.

    `in_ts` must be the folder containing car_<veh>.parquet.
    """
    f = Path(in_ts) / f"car_{veh}.parquet"
    g = pd.read_parquet(f).sort_values("timestamp").reset_index(drop=True)

    ALPHA, T_REF = 0.77, 20.0
    for pos in CORNERS:
        g[f"tire_{pos}_norm"] = g[f"tire_{pos}_kpa"] - ALPHA * (g["oat_c"] - T_REF)
    for pos in CORNERS:
        others = [p for p in CORNERS if p != pos]
        med = g[[f"tire_{p}_norm" for p in others]].median(axis=1)
        g[f"tire_{pos}_residual"] = g[f"tire_{pos}_norm"] - med

    g["total_fuel_trim"] = g["stft_pct"].fillna(0) + g["ltft_pct"].fillna(0)
    g["abs_fuel_trim"] = g["total_fuel_trim"].abs()

    g["is_crank"] = (
        g.groupby("trip_id")["timestamp"]
         .transform(lambda s: (s - s.min()).dt.total_seconds()) <= 5
    )
    g["v_running"] = g["v_batt"].where((g["rpm"] > 1000) & (~g["is_crank"]))
    base = (
        g.sort_values("timestamp")
         .set_index("timestamp")
         .groupby("veh_id")["v_running"]
         .rolling("14D", min_periods=30).quantile(0.90)
         .groupby(level=0).shift(1)
         .groupby(level=0).ffill()
         .groupby(level=0).bfill()
         .reset_index()
         .rename(columns={"v_running": "v_running_baseline_car"})
    )
    g = g.merge(base, on=["veh_id", "timestamp"], how="left")
    g["v_running_delta"] = g["v_running"] - g["v_running_baseline_car"]

    g["ect_dropout"] = (g["ect_c"] <= -35).astype(int)
    g["ect_clean"] = g["ect_c"].where(g["ect_dropout"] == 0)
    grp = g.groupby("trip_id", sort=False)
    g["ect_diff15"] = grp["ect_clean"].diff(15) / 15.0
    warm = grp["ect_clean"].shift(7) < 80
    driving = g["speed_kmh"] > 1.0
    g["ect_rate_c_per_s"] = g["ect_diff15"].where(warm & driving)

    mp_dict = compute_car_mp(g, DEPLOYMENT_CHANNELS, scales=(5, 10))

    d = {"veh_id": veh, "timestamp": g["timestamp"].values}
    for (ch, m), prof in mp_dict.items():
        d[f"mp_{ch}_m{m}"] = prof
    return veh, pd.DataFrame(d)


def list_cars(in_ts: Path) -> list[int]:
    files = sorted(glob.glob(str(Path(in_ts) / "car_*.parquet")))
    return [int(os.path.basename(f).replace("car_", "").replace(".parquet", ""))
            for f in files]
"""Stage 1 - Harmonize VED into one schema at 1 Hz.

VED rows are irregular: each row usually carries only a few signals. We:
  1. keep gasoline (ICE) vehicles only, using the static file,
  2. map VED column names to the OTTO schema,
  3. resample every trip onto a 1 Hz grid (interpolating only short gaps),
  4. derive fuel rate / MAF when the logger did not record them (flagged in trip provenance),
  5. attach absolute timestamps so parked time between trips is known.
"""
from __future__ import annotations

import glob
import os
import re

import numpy as np
import pandas as pd

# VED column prefix -> OTTO name (VED headers carry units in brackets, e.g. "Vehicle Speed[km/h]")
VED_COLUMNS = {
    "DayNum": "daynum",
    "VehId": "veh_id",
    "Trip": "ved_trip",
    "Timestamp(ms)": "t_ms",
    "Latitude": "lat",
    "Longitude": "lon",
    "Vehicle Speed": "speed_kmh",
    "MAF": "maf_gs",
    "Engine RPM": "rpm",
    "Absolute Load": "load_pct",
    "OAT": "oat_c",
    "Fuel Rate": "fuel_lph",
    "Short Term Fuel Trim Bank 1": "stft_pct",
    "Long Term Fuel Trim Bank 1": "ltft_pct",
}
SIGNALS = ["speed_kmh", "maf_gs", "rpm", "load_pct", "oat_c", "fuel_lph", "stft_pct", "ltft_pct", "lat", "lon"]

SPEED_MAX_GAP_S = 60.0
GASOLINE_AFR = 14.7
GASOLINE_DENSITY_G_PER_L = 745.0
# Ann Arbor monthly mean temperature (deg C), used only when a trip has no OAT at all.
ANN_ARBOR_MONTHLY_C = {1: -4.5, 2: -3.0, 3: 1.5, 4: 8.0, 5: 14.5, 6: 20.0,
                       7: 22.5, 8: 21.5, 9: 17.5, 10: 10.5, 11: 4.0, 12: -1.5}


def _map_columns(cols):
    mapping = {}
    for c in cols:
        base = re.sub(r"\[.*?\]", "", c).strip()
        if base in VED_COLUMNS:
            mapping[c] = VED_COLUMNS[base]
    return mapping


def load_static(raw_dir: str, static_file: str) -> pd.DataFrame:
    st = pd.read_excel(os.path.join(raw_dir, static_file))
    st = st.rename(columns={"VehId": "veh_id", "Vehicle Type": "vehicle_type", "Vehicle Class": "vehicle_class",
                            "Engine Configuration & Displacement": "engine", "Transmission": "transmission",
                            "Drive Wheels": "drive_wheels", "Generalized_Weight": "weight_lb"})
    st["displacement_l"] = st["engine"].astype(str).str.extract(r"(\d+\.\d+)L")[0].astype(float)
    st["weight_lb"] = pd.to_numeric(st["weight_lb"], errors="coerce")
    return st


def week_files(raw_dir: str, max_weeks=None):
    files = sorted(glob.glob(os.path.join(raw_dir, "**", "VED_*_week.csv"), recursive=True))
    return files[:max_weeks] if max_weeks else files


def count_rows_per_vehicle(files) -> pd.Series:
    counts = None
    for f in files:
        c = pd.read_csv(f, usecols=["VehId"])["VehId"].value_counts()
        counts = c if counts is None else counts.add(c, fill_value=0)
    return counts.sort_values(ascending=False)


def load_vehicles(files, veh_ids) -> pd.DataFrame:
    parts = []
    for f in files:
        df = pd.read_csv(f, low_memory=False)
        df = df[df["VehId"].isin(veh_ids)]
        if len(df):
            mapping = _map_columns(df.columns)
            parts.append(df.rename(columns=mapping)[list(mapping.values())])
    return pd.concat(parts, ignore_index=True)


def _resample_signal(t_src, x_src, grid, max_gap):
    ok = ~np.isnan(x_src)
    if ok.sum() == 0:
        return np.full(grid.shape, np.nan)
    ts, xs = t_src[ok], x_src[ok]
    if len(ts) == 1:
        out = np.full(grid.shape, xs[0])
        near = np.abs(grid - ts[0])
    else:
        out = np.interp(grid, ts, xs)
        # distance from each grid point to the nearest real observation
        idx = np.clip(np.searchsorted(ts, grid), 1, len(ts) - 1)
        near = np.minimum(np.abs(grid - ts[idx - 1]), np.abs(grid - ts[idx]))
    out[near > max_gap] = np.nan
    return out


def harmonize(raw: pd.DataFrame, static: pd.DataFrame, origin: str, min_trip_s: int, max_gap: float):
    """Return (timeseries_1hz, trips) for the given raw VED rows."""
    origin_ts = pd.Timestamp(origin)
    st = static.set_index("veh_id")
    rows, trips = [], []
    for (veh, trip), g in raw.groupby(["veh_id", "ved_trip"], sort=False):
        g = g.sort_values("t_ms")
        t = g["t_ms"].to_numpy(float) / 1000.0
        dur = t.max() - t.min()
        if dur < min_trip_s:
            continue
        grid = np.arange(np.floor(t.min()), np.floor(t.max()) + 1.0)
        out = {s: _resample_signal(t, g[s].to_numpy(float), grid, max_gap) if s in g else np.full(grid.shape, np.nan)
               for s in SIGNALS}
        # VED logs speed mostly on change, so steady cruising leaves long gaps: bridge them instead of
        # zero-filling (zero-filling created "0 km/h at 2,200 rpm" rows and fake braking events).
        spd = _resample_signal(t, g["speed_kmh"].to_numpy(float), grid, SPEED_MAX_GAP_S)
        out["speed_kmh"] = pd.Series(spd).ffill().fillna(0.0).to_numpy()

        disp = st.at[veh, "displacement_l"] if veh in st.index else 2.0
        prov = {"fuel_source": "ved", "maf_source": "ved", "trim_source": "ved", "oat_source": "ved"}
        # MAF: derive from RPM x load x displacement when missing (absolute load ~ air mass per stroke).
        if np.isnan(out["maf_gs"]).mean() > 0.5:
            out["maf_gs"] = out["load_pct"] / 100 * disp * out["rpm"] / 2 / 60 * 1.18
            prov["maf_source"] = "derived_rpm_load"
        # Fuel rate: derive from MAF at stoichiometric when missing.
        if np.isnan(out["fuel_lph"]).mean() > 0.5:
            out["fuel_lph"] = out["maf_gs"] / GASOLINE_AFR / GASOLINE_DENSITY_G_PER_L * 3600
            prov["fuel_source"] = "derived_maf"
        if np.isnan(out["stft_pct"]).mean() > 0.5 or np.isnan(out["ltft_pct"]).mean() > 0.5:
            prov["trim_source"] = "synthetic_baseline"
        for s in ["rpm", "load_pct", "maf_gs", "fuel_lph"]:
            out[s] = pd.Series(out[s]).ffill().bfill().fillna(0.0).to_numpy()

        daynum = float(g["daynum"].iloc[0])
        start = (origin_ts + pd.to_timedelta(daynum - 1.0, unit="D")).round("s")
        # OAT is logged sparsely; carry it within the trip. Trips with none are filled by the weather join.
        out["oat_c"] = pd.Series(out["oat_c"]).ffill().bfill().to_numpy()

        df = pd.DataFrame(out)
        df.insert(0, "veh_id", int(veh))
        df.insert(1, "ved_trip", int(trip))
        df.insert(2, "timestamp", start + pd.to_timedelta(grid - grid[0], unit="s"))
        rows.append(df)
        trips.append({"veh_id": int(veh), "ved_trip": int(trip), "start": start,
                      "end": start + pd.Timedelta(seconds=float(grid[-1] - grid[0])),
                      "duration_s": int(len(grid)), **prov})
    ts = pd.concat(rows, ignore_index=True)
    trips = pd.DataFrame(trips).sort_values(["veh_id", "start"]).reset_index(drop=True)
    ts = ts.merge(trips[["veh_id", "ved_trip", "start"]], on=["veh_id", "ved_trip"])
    ts = ts.sort_values(["veh_id", "start", "timestamp"]).drop(columns="start").reset_index(drop=True)
    trips["trip_id"] = trips["veh_id"].astype(str) + "_" + trips["ved_trip"].astype(str)
    ts["trip_id"] = ts["veh_id"].astype(str) + "_" + ts["ved_trip"].astype(str)
    trips["parked_before_s"] = (trips["start"] - trips.groupby("veh_id")["end"].shift()).dt.total_seconds()
    return ts, trips

"""Stage 1b - Weather join (Meteostat hourly, station 72537 = Detroit Metro airport, ~30 km from Ann Arbor).

Meteostat bulk columns: date, hour(UTC), temp, dwpt, rhum, prcp, snow, wdir, wspd, wpgt, pres, tsun, coco.
Also used to clean outside-air temperature: most VED cars never log OAT, and some log heat-soaked values
(e.g. 39 C in February). Rule: keep VED OAT when it agrees with the station within 12 C, else use the station.
Data license: Meteostat CC BY-NC 4.0 (fine for academic use).
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from .harmonize import ANN_ARBOR_MONTHLY_C

COLS = ["date", "hour", "temp", "dwpt", "rhum", "prcp", "snow", "wdir", "wspd", "wpgt", "pres", "tsun", "coco"]
OAT_MAX_DISAGREEMENT_C = 12.0
OAT_MAX_DISAGREEMENT_NO_STATION_C = 20.0


def load_station(path: str, start, end) -> pd.DataFrame:
    w = pd.read_csv(path, header=None, names=COLS)
    utc = pd.to_datetime(w["date"]) + pd.to_timedelta(w["hour"], unit="h")
    w["hour_local"] = utc.dt.tz_localize("UTC").dt.tz_convert("America/Detroit").dt.tz_localize(None)
    w = w[(w["hour_local"] >= pd.Timestamp(start) - pd.Timedelta(days=1)) &
          (w["hour_local"] <= pd.Timestamp(end) + pd.Timedelta(days=1))]
    w = w.set_index("hour_local")[["temp", "rhum", "prcp", "wspd"]].sort_index()
    w = w[~w.index.duplicated()].asfreq("h").interpolate(limit=3)
    return w


def join(ts: pd.DataFrame, trips: pd.DataFrame, station_csv: str):
    if not os.path.exists(station_csv):
        print("  (no weather file - using monthly climatology for missing OAT)")
        month = ts["timestamp"].dt.month.map(ANN_ARBOR_MONTHLY_C)
        # without a station, only reject readings that are clearly impossible for the month
        ts["oat_c"] = ts["oat_c"].where((ts["oat_c"] - month).abs() <= OAT_MAX_DISAGREEMENT_NO_STATION_C, month)
        ts["precip_mm_h"] = ts["rel_humidity_pct"] = ts["wind_kmh"] = np.nan
        return ts, trips
    w = load_station(station_csv, ts["timestamp"].min(), ts["timestamp"].max())
    hour = ts["timestamp"].dt.floor("h")
    wj = w.reindex(hour)
    st_temp = wj["temp"].to_numpy()
    ved = ts["oat_c"].to_numpy()
    use_ved = ~np.isnan(ved) & (np.abs(ved - st_temp) <= OAT_MAX_DISAGREEMENT_C)
    ts["oat_c"] = np.where(use_ved, ved, st_temp)
    ts["oat_c"] = ts["oat_c"].fillna(ts["timestamp"].dt.month.map(ANN_ARBOR_MONTHLY_C))
    ts["precip_mm_h"] = np.nan_to_num(wj["prcp"].to_numpy(), nan=0.0)
    ts["rel_humidity_pct"] = wj["rhum"].to_numpy()
    ts["wind_kmh"] = wj["wspd"].to_numpy()
    share = pd.Series(use_ved).groupby(ts["trip_id"].to_numpy()).mean()
    trips["oat_source"] = trips["trip_id"].map(lambda t: "ved" if share.get(t, 0) > 0.9
                                               else "weather_station" if share.get(t, 0) < 0.1 else "ved+station")
    return ts, trips

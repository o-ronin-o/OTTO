"""Score the original sample-v0.1 with the same realism scorecard as fleet-v0.2-rebuild and fleet-v0.3.

    python -m validation.compare_v01 [--v01 PATH_TO/sample-v0.1]

sample-v0.1 (8 cars, built before the team's injector) lives outside this repo, by default in
../../otto_data_pipeline/output/sample-v0.1 next to the repo folder. It is only read, never changed.

v0.1 has a single healthy car, so it is scored two ways:
  healthy car   : the one healthy car, as the fleet scorecard does for every fleet
  pre-fault     : all 8 cars, only trips before any fault started (fault_level_max == 0)
The fleets are scored on their healthy cars (the normal scorecard) and on the same pre-fault view, so the
comparison is like for like. In the pre-fault view the false-alarm checks are left out: the cars are not healthy
cars, so their trouble codes are not false alarms.

Two extra "does it look like a real logger" numbers are compared with the real carOBD dongle:
  voltage held     : share of running seconds where the voltage reading did not change (real loggers refresh slowly)
  coolant flicker  : share of running seconds where coolant reverses direction second to second
Writes results/compare_v01.csv and results/compare_v01.md.
"""
from __future__ import annotations

import argparse
import os
import shutil
import tempfile

import numpy as np
import pandas as pd

from . import fleet_checks as fc

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RES = os.path.join(HERE, "results")
DEFAULT_V01 = os.path.normpath(os.path.join(ROOT, "..", "..", "otto_data_pipeline", "output", "sample-v0.1"))
FLEETS = {"v0.2-rebuild": os.path.join(ROOT, "otto_injector_v0_2", "output", "fleet-v0.2-rebuild"),
          "v0.3": os.path.join(ROOT, "otto_injector_v0_2", "output", "fleet-v0.3")}
COLS = ["veh_id", "trip_id", "timestamp", "speed_kmh", "rpm", "oat_c", "ect_c", "v_batt", "tire_fl_kpa",
        "tire_fr_kpa", "tire_rl_kpa", "tire_rr_kpa", "stft_pct", "ltft_pct", "fault_level", "dtc_code",
        "is_sensor_fault", "hidden_coolant_true_c"]
PRE_FAULT_CARS = 60          # fleets: pre-fault view uses the first 60 cars that have such trips (memory)


def _adapter(work, src, keep_trips, all_cars_healthy, sub):
    """Small folder with vehicles / trips / events CSVs; the time series is served by a patched load_fleet."""
    d = os.path.join(work, sub)
    os.makedirs(d, exist_ok=True)
    veh = pd.read_csv(os.path.join(src, "vehicles.csv"))
    if "condition" not in veh:                         # v0.1 names faults in injected_faults
        veh["condition"] = np.where(veh["injected_faults"].eq("none"), "none", "faulty")
    if all_cars_healthy:
        veh["condition"] = "none"
    veh.to_csv(os.path.join(d, "vehicles.csv"), index=False)
    tr = pd.read_csv(os.path.join(src, "trips.csv"))
    tr[tr["trip_id"].isin(keep_trips)].to_csv(os.path.join(d, "trips.csv"), index=False)
    ev = pd.read_csv(os.path.join(src, "events.csv"))
    (ev.iloc[0:0] if all_cars_healthy else ev).to_csv(os.path.join(d, "events.csv"), index=False)
    return d


def _score(name, folder, ts, pre_fault):
    orig = fc.load_fleet
    fc.load_fleet = lambda f, cols=None, cars=None: (ts[ts["veh_id"].isin(cars)] if cars is not None else ts)[cols]
    try:
        s = fc.scorecard(folder)
    finally:
        fc.load_fleet = orig
    if pre_fault:
        s = s[s["group"] != "false alarms"]
    s.insert(0, "dataset", name)
    return s


def logger_stats(ts, v="v_batt", trip="trip_id"):
    r = ts[ts["rpm"] > 700]
    dv = r.groupby(trip)[v].diff().abs().dropna()
    e = r.groupby(trip)["ect_c"].diff()
    return {"voltage held (% of seconds)": round((dv == 0).mean() * 100, 1),
            "coolant flicker (% of seconds)": round(((e.shift(1) * e) < 0).mean() * 100, 2)}


def main(v01=DEFAULT_V01):
    if not os.path.exists(os.path.join(v01, "timeseries_1hz.parquet")):
        raise FileNotFoundError(f"sample-v0.1 not found at {v01} (pass --v01)")
    work = tempfile.mkdtemp(prefix="otto_v01_")
    out, stats = [], []
    try:
        ts = pd.read_parquet(os.path.join(v01, "timeseries_1hz.parquet"), columns=COLS)
        tr = pd.read_csv(os.path.join(v01, "trips.csv"))
        out.append(_score("v0.1 healthy car (1 car)", _adapter(work, v01, tr["trip_id"], False, "v01_h"), ts, False))
        pre = tr.loc[tr["fault_level_max"].eq(0), "trip_id"]
        t = ts[ts["trip_id"].isin(pre)]
        out.append(_score("v0.1 pre-fault (8 cars)", _adapter(work, v01, pre, True, "v01_p"), t, True))
        stats.append({"dataset": "OTTO sample-v0.1", **logger_stats(t)})

        for name, folder in FLEETS.items():
            if not os.path.exists(os.path.join(folder, "vehicles.csv")):
                continue
            veh = pd.read_csv(os.path.join(folder, "vehicles.csv"))
            healthy = veh.loc[veh["condition"] == "none", "veh_id"]
            out.append(_score(f"{name} healthy cars ({len(healthy)})", folder,
                              fc.load_fleet(folder, COLS, healthy), False))
            trf = pd.read_csv(os.path.join(folder, "trips.csv"))
            pre = trf.loc[trf["fault_level_max"].eq(0), "trip_id"]
            cars = sorted(trf.loc[trf["trip_id"].isin(pre), "veh_id"].unique())[:PRE_FAULT_CARS]
            t = fc.load_fleet(folder, COLS, cars)
            t = t[t["trip_id"].isin(pre)]
            out.append(_score(f"{name} pre-fault ({len(cars)} cars)", _adapter(work, folder, pre, True, name), t, True))
            stats.append({"dataset": f"OTTO {name}", **logger_stats(t)})
    finally:
        shutil.rmtree(work, ignore_errors=True)

    try:
        from . import datasets as D
        real = D.load_carobd()
        stats.insert(0, {"dataset": "real carOBD dongle", **logger_stats(real, v="volt", trip="trip")})
    except FileNotFoundError:
        pass

    res = pd.concat(out, ignore_index=True)
    os.makedirs(RES, exist_ok=True)
    res.to_csv(os.path.join(RES, "compare_v01.csv"), index=False)
    res["cell"] = res["otto"].astype(str) + " (" + res["verdict"] + ")"
    order = list(dict.fromkeys(res["dataset"]))
    wide = res.pivot_table(index=["group", "check", "real_reference"], columns="dataset", values="cell",
                           aggfunc="first").reindex(columns=order).reset_index().fillna("—")
    counts = res[res["verdict"].isin(["PASS", "WARN", "FAIL"])].groupby("dataset")["verdict"] \
        .value_counts().unstack(fill_value=0).reindex(order).fillna(0).astype(int)
    lines = ["# sample-v0.1 vs fleet-v0.2-rebuild vs fleet-v0.3", "", "Same checks, same real references "
             "(`fleet_checks.py`). Pre-fault views leave out the false-alarm checks.", "",
             wide.to_markdown(index=False), "", "## Verdict counts", "", counts.to_markdown(), "",
             "## Does it look like a real logger?", "", pd.DataFrame(stats).to_markdown(index=False), ""]
    with open(os.path.join(RES, "compare_v01.md"), "w", encoding="utf8") as f:
        f.write("\n".join(lines))
    return wide, counts, pd.DataFrame(stats)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--v01", default=DEFAULT_V01)
    w, c, s = main(ap.parse_args().v01)
    with pd.option_context("display.width", 250, "display.max_columns", 20):
        print(c.to_string())
        print(s.to_string(index=False))

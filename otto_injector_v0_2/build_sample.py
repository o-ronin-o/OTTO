"""Build the OTTO fleet dataset (stages 1-5) from VED.

Usage (from the otto_data_pipeline folder):
    python build_sample.py config/fleet_v0_2.json
"""
from __future__ import annotations

import glob
import json
import os
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from otto import allocate as A
from otto import harmonize as H
from otto import labels as LB
from otto import report
from otto import weather as W
from otto.faults import CATALOG, ORIGINAL_FAULTS, FaultSpec
from otto.dongle import emulate
from otto.texture import apply as apply_texture, load_bank
from otto.simulate import brake_power_w, car_params, simulate_car

ROOT = os.path.dirname(os.path.abspath(__file__))
BATCH = 40
TIRE_COLS = ["tire_fl_kpa", "tire_fr_kpa", "tire_rl_kpa", "tire_rr_kpa"]

COLUMN_ORDER = [
    # identity / time
    "veh_id", "trip_id", "timestamp", "odo_km", "fold",
    # real VED driving signals
    "lat", "lon", "speed_kmh", "rpm", "load_pct", "maf_gs", "fuel_lph", "stft_pct", "ltft_pct", "oat_c",
    # weather context (Meteostat hourly, Detroit Metro)
    "precip_mm_h", "rel_humidity_pct", "wind_kmh",
    # generated signals (physics models + injected faults)
    "ect_c", "v_batt", *TIRE_COLS,
    # labels
    "fault_type", "fault_level", "dtc_code", "km_to_dtc", "days_to_dtc", "dtc_censored", "km_to_censor",
    "days_to_censor", "post_dtc", "dtc_masked", "is_sensor_fault", "is_nuisance_event", "maintenance_event",
    # hidden simulator state - ground truth only, NOT model inputs
    "hidden_coolant_true_c", "hidden_batt_soc", "hidden_batt_health", "hidden_pad_front_mm", "hidden_pad_rear_mm",
]


def ensure_extracted(raw_dir: str):
    if H.week_files(raw_dir):
        return
    import py7zr
    for arc in sorted(glob.glob(os.path.join(raw_dir, "VED_DynamicData_Part*.7z"))):
        print(f"  extracting {os.path.basename(arc)} ...")
        with py7zr.SevenZipFile(arc, "r") as z:
            z.extractall(os.path.join(raw_dir, "extracted"))


def prepare(cfg, work):
    """Stage 1: harmonize every eligible gasoline car and cache it, one file per car."""
    raw_dir = os.path.join(ROOT, cfg["ved"]["raw_dir"])
    ensure_extracted(raw_dir)
    static = H.load_static(raw_dir, cfg["ved"]["static_file"])
    files = H.week_files(raw_dir, cfg["ved"]["max_weeks"])
    ids = sorted(static.loc[static["vehicle_type"] == "ICE", "veh_id"])
    sel = cfg["selection"]
    if sel["n_cars"]:
        counts = H.count_rows_per_vehicle(files)
        ids = counts[counts.index.isin(ids)].index[: sel["n_cars"]].tolist()
    print(f"  {len(files)} weekly files, {len(ids)} gasoline cars")
    cov, energy = [], {}
    for k in range(0, len(ids), BATCH):
        raw = H.load_vehicles(files, ids[k:k + BATCH])
        ts, trips = H.harmonize(raw, static, cfg["ved"]["daynum_origin"], sel["min_trip_seconds"], sel["max_interp_gap_s"])
        del raw
        ts, trips = W.join(ts, trips, os.path.join(ROOT, cfg["weather"]["station_csv"]))
        for v, car in ts.groupby("veh_id", sort=False):
            ctrips = trips[trips["veh_id"] == v]
            if len(ctrips) < sel["min_trips"] or len(car) / 3600 < sel["min_drive_hours"]:
                continue
            car = car.reset_index(drop=True)
            car.to_parquet(os.path.join(work, f"ts_{v}.parquet"), index=False)
            ctrips.to_parquet(os.path.join(work, f"trips_{v}.parquet"), index=False)
            cov.append(A.car_covariates(car, ctrips))
            row = static.set_index("veh_id").loc[v]
            mass = row["weight_lb"] * 0.4536 + 80 if pd.notna(row["weight_lb"]) else 1670
            energy[v] = (brake_power_w(car["speed_kmh"].to_numpy(), car["trip_id"].to_numpy(), mass).sum()
                         / max(car["speed_kmh"].sum() / 3600, 1))
        print(f"  harmonized {min(k + BATCH, len(ids))}/{len(ids)}", flush=True)
    # Calibrate brake wear so a median car uses 8 mm of front pad in ~50,000 km.
    pad_wear_k = 8.0 / (0.7 * np.median(list(energy.values())) * 50000)
    return static.set_index("veh_id"), pd.DataFrame(cov), pad_wear_k


_BANKS = {}


def _bank(path):
    if path not in _BANKS:
        if not os.path.exists(path):
            raise FileNotFoundError(f"{path}: build it with `python -m validation.build_texture --all-trips`")
        _BANKS[path] = load_bank(path)
    return _BANKS[path]


def build_car(job):
    """Stages 2-5 for one car."""
    cfg, work, out_dir, info, static_row, pad_wear_k = job
    v, seed = info["veh_id"], cfg["seed"]
    src = int(info.get("src_veh_id", v))          # replicas reuse the real VED car's driving under a new id
    car = pd.read_parquet(os.path.join(work, f"ts_{src}.parquet"))
    ctrips = pd.read_parquet(os.path.join(work, f"trips_{src}.parquet")).reset_index(drop=True)
    if src != v:
        car["veh_id"], ctrips["veh_id"] = v, v
        car["trip_id"] = f"{v}_" + car["trip_id"].astype(str)
        ctrips["trip_id"] = f"{v}_" + ctrips["trip_id"].astype(str)
    p = car_params(seed, v, static_row, physics=cfg.get("physics_version", "v0.2"))
    if cfg.get("texture_bank"):
        p["v_noise_scale"] = 0.0           # copied real texture replaces the model's own voltage noise
    al = cfg["allocation"]
    faults = A.make_spec(v, info["condition"], cfg["fault_progression"], al["exp_shape_frac"], seed)
    gen, trip_add, latches = simulate_car(car, ctrips, p, faults, seed, info["trims_real"], pad_wear_k)

    # observability: could this car's driving ever raise the code? (full severity from the start, never repaired)
    observable = {}
    for f in faults:
        step = FaultSpec(f.type, onset=0.0, ramp=0.0, shape="step", clock=f.clock, tire=f.tire)
        _, _, trial = simulate_car(car, ctrips, p, [step], seed, info["trims_real"], pad_wear_k, repairs=False)
        observable[f.type] = int(any(e["event"] == "dtc_set" and e["code"] == f.dtc for e in trial.events))

    # attribution: did the healthy twin raise the same code during this episode anyway?
    twin_events = simulate_car(car, ctrips, p, [], seed, info["trims_real"], pad_wear_k)[2].events if faults else []

    glitch = gen.pop("_logger_glitch").to_numpy().astype(bool)
    car = car.drop(columns=[c for c in gen.columns if c in car.columns])
    car = pd.concat([car, gen], axis=1)
    car.loc[glitch, ["speed_kmh", "rpm"]] = 0.0
    car["fold"] = info["fold"]
    eps = LB.episodes(car, faults, latches.events)
    car = pd.concat([car, LB.time_to_dtc(car, eps)], axis=1)
    for e, f in zip(eps, faults):
        end = e["code_time"] + pd.Timedelta(days=7) if e["outcome"] == "event" else \
            (e["repair_time"] if pd.notna(e["repair_time"]) else e["data_end"])
        e["twin_also_fired"] = int(e["outcome"] in ("event", "censored") and any(
            x["event"] == "dtc_set" and x["code"] == f.dtc and e["onset"] <= x["timestamp"] <= end for x in twin_events))
        e.update(fold=info["fold"], observable=observable[f.type], clock=f.clock, planned_onset=f.onset,
                 planned_ramp=f.ramp, shape=f.shape, tire=f.tire)
    if cfg.get("texture_bank"):                # real sensor texture copied from carOBD (otto/texture.py)
        car = apply_texture(car, _bank(os.path.join(ROOT, cfg["texture_bank"])), seed=v)
    if cfg.get("dongle_profile"):              # what an OBD logger would record (refresh rate, step size); the
        car = emulate(car, cfg["dongle_profile"], seed=v)   # ECU-side logic above already ran on the true values
    car = car[COLUMN_ORDER].round({"lat": 6, "lon": 6, "speed_kmh": 1, "rpm": 0, "load_pct": 1, "fuel_lph": 3,
                                   "oat_c": 1, "rel_humidity_pct": 0, "wind_kmh": 1})
    car.to_parquet(os.path.join(out_dir, "timeseries_1hz", f"car_{v}.parquet"), index=False)
    ctrips = ctrips.merge(trip_add, on="trip_id")
    vehicle = dict(**info, vehicle_class=static_row["vehicle_class"], engine=static_row["engine"],
                   transmission=static_row["transmission"],
                   injected_faults="; ".join(f"{f.type}({f.shape}, onset {f.onset:g} {f.clock}, ramp {f.ramp:g}"
                                             + (f", tire={f.tire}" if f.tire else "") + ")" for f in faults) or "none",
                   distance_km=round(car["odo_km"].iloc[-1] - car["odo_km"].iloc[0], 1),
                   record_days=round((car["timestamp"].iloc[-1] - car["timestamp"].iloc[0]).total_seconds() / 86400, 1),
                   **{f"param_{k}": val for k, val in p.items()})
    return dict(vehicle=vehicle, events=latches.events, episodes=eps,
                windows=LB.make_windows(car, cfg["window_seconds"]), trips=LB.trip_summary(car, ctrips),
                tires=car.groupby("trip_id")[TIRE_COLS].min())


def healthy_code_rates(vehicles, events):
    """How often each warning fires on cars with no injected fault."""
    h = vehicles[vehicles["condition"] == "none"]
    ev = events[events["veh_id"].isin(h["veh_id"]) & (events["event"] == "dtc_set")]
    hours = max(h["drive_hours"].sum(), 1e-9)
    codes = [v["dtc"] for v in CATALOG.values()] + ["BRAKE_WEAR"]
    return pd.DataFrame([dict(code=c, healthy_cars_with_code=int(ev.loc[ev["code"] == c, "veh_id"].nunique()),
                              healthy_cars=len(h), sets_per_1000_h=round(1000 * (ev["code"] == c).sum() / hours, 2))
                         for c in codes])


def make_plan(cfg, cov):
    """Fault / fold allocation. Replica r > 0 of real car c gets id 10000 + 10 c + r, its own condition, c's fold."""
    al = cfg["allocation"]
    if cfg.get("allocation_file"):
        return pd.read_csv(os.path.join(ROOT, cfg["allocation_file"]))
    faults = cfg.get("faults", ORIGINAL_FAULTS)
    base = A.allocate(cov, al["healthy_frac"], al["n_folds"], cfg["seed"], faults)
    base["src_veh_id"], base["replica"] = base["veh_id"], 0
    plans = [base]
    for r in range(1, int(cfg.get("replicas", 1))):
        pr = A.allocate(cov, al["healthy_frac"], al["n_folds"], cfg["seed"] + 1000 * r, faults)
        pr["src_veh_id"], pr["replica"] = pr["veh_id"], r
        pr["veh_id"] = 10000 + 10 * pr["src_veh_id"] + r
        pr["fold"] = pr["src_veh_id"].map(base.set_index("veh_id")["fold"])     # never split copies of one car
        plans.append(pr)
    return pd.concat(plans, ignore_index=True)


def write_inputs_manifest(cfg, out_dir):
    """Checksums of every input and package versions, so a dataset can be rebuilt bit for bit."""
    import hashlib
    import platform

    def sha(path):
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
        return h.hexdigest()
    raw = os.path.join(ROOT, cfg["ved"]["raw_dir"])
    files = sorted(glob.glob(os.path.join(raw, "*.7z"))) + [os.path.join(raw, cfg["ved"]["static_file"]),
                                                             os.path.join(ROOT, cfg["weather"]["station_csv"])]
    man = dict(config=cfg, files={os.path.relpath(f, ROOT): sha(f) for f in files if os.path.exists(f)},
               python=platform.python_version(), numpy=np.__version__, pandas=pd.__version__)
    json.dump(man, open(os.path.join(out_dir, "inputs.json"), "w"), indent=1)


def main(cfg_path: str):
    t0 = time.time()
    cfg = json.load(open(cfg_path))
    out_dir = os.path.join(ROOT, "output", cfg["dataset_version"])
    work = os.path.join(out_dir, "_work")
    shutil.rmtree(out_dir, ignore_errors=True)
    os.makedirs(work)
    os.makedirs(os.path.join(out_dir, "timeseries_1hz"))

    print("[1/3] Harmonizing VED")
    static, cov, pad_wear_k = prepare(cfg, work)
    print("[2/3] Allocating faults")
    plan = make_plan(cfg, cov)
    plan.to_csv(os.path.join(out_dir, "allocation.csv"), index=False)
    write_inputs_manifest(cfg, out_dir)
    print(f"  {len(plan)} cars: {plan['condition'].value_counts().to_dict()}")

    print("[3/3] Simulating, labelling, writing")
    jobs = [(cfg, work, out_dir, info, static.loc[int(info.get("src_veh_id", info["veh_id"]))], pad_wear_k)
            for info in plan.to_dict("records")]
    with ProcessPoolExecutor(cfg.get("workers") or os.cpu_count()) as pool:
        results = []
        for r in pool.map(build_car, jobs):
            results.append(r)
            if len(results) % 20 == 0 or len(results) == len(jobs):
                print(f"  {len(results)}/{len(jobs)} cars  ({time.time() - t0:.0f}s)", flush=True)

    windows = pd.concat([r["windows"] for r in results], ignore_index=True)
    trips = pd.concat([r["trips"] for r in results], ignore_index=True)
    tires = pd.concat([r["tires"] for r in results])
    events = pd.DataFrame([e for r in results for e in r["events"]]).sort_values(["veh_id", "timestamp"], kind="stable")
    episodes = pd.DataFrame([e for r in results for e in r["episodes"]])
    vehicles = pd.DataFrame([r["vehicle"] for r in results])
    healthy = healthy_code_rates(vehicles, events)
    for name, df in [("windows_5min", windows), ("trips", trips), ("events", events), ("episodes", episodes),
                     ("vehicles", vehicles), ("healthy_code_rates", healthy)]:
        df.to_csv(os.path.join(out_dir, f"{name}.csv"), index=False)

    def load_car(v):
        return pd.read_parquet(os.path.join(out_dir, "timeseries_1hz", f"car_{v}.parquet"))

    # Small CSV preview: for a few cars, the first trip and the trip where the first warning fires.
    keep = []
    for v in vehicles.groupby("condition").head(1)["veh_id"]:
        car = load_car(v)
        ids = [car["trip_id"].iloc[0]]
        on = car.loc[car["dtc_code"] != "", "trip_id"]
        keep.append(car[car["trip_id"].isin(ids + on.head(1).tolist())])
    pd.concat(keep).to_csv(os.path.join(out_dir, "timeseries_1hz_preview.csv"), index=False)

    report.write_all(out_dir, cfg, load_car, trips, tires, windows, events, vehicles, episodes, healthy)
    shutil.rmtree(work)
    print(f"Done in {time.time() - t0:.0f}s -> {out_dir}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "config", "fleet_v0_2.json"))

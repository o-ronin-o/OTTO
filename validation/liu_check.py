"""Checks against the LiU-ICE engine test-bench data (Jung et al. 2024, arXiv 2408.13269): a real 1.6 L turbo petrol
engine run on WLTP / FTP-75 with known, measured faults: intake leaks (4 mm, 6 mm holes) and +-5/10/15 % bias on the
air-mass-flow (waf), intake-manifold-pressure (pim) and intercooler-pressure (pic) sensors.

1. Leak physics: how much extra air enters through the hole vs manifold pressure, compared with the isentropic orifice
   law that OTTO v0.3 uses (otto.simulate.leak_vacuum_factor), and the fuel trim the leak would need.
2. Anomaly-first detection: models of normal engine behaviour trained only on a healthy run; residuals scored on a
   different healthy run (false alarms) and on every fault run (detections). No fault is shown in training, so every
   fault here is an "unknown" fault for the detector.
Output: validation/results/liu_*.csv and liu_check.md. Run: python -m validation.liu_check
"""
from __future__ import annotations

import io
import os
import sys
import zipfile

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "otto_injector_v0_2"))
from otto.simulate import leak_vacuum_factor  # noqa: E402

ZIP = os.path.join(HERE, "data", "external", "liu.zip")
OUT = os.path.join(HERE, "results")
RADS_TO_RPM = 60 / (2 * np.pi)


def load(z: zipfile.ZipFile, name: str) -> pd.DataFrame:
    d = pd.read_csv(io.BytesIO(z.read(name)))
    d["sec"] = d["time"].astype(int)
    d = d.groupby("sec").mean(numeric_only=True).reset_index(drop=True)       # 20 Hz bench -> 1 Hz like OBD
    d["rpm"] = d["engine_speed"] * RADS_TO_RPM
    d["pr"] = d["intake_manifold_pressure"] / d["ambient_pressure"]
    d["pic_r"] = d["Intercooler_pressure"] / d["ambient_pressure"]        # pressures relative to the weather's
    d["air_n"] = d["air_mass_flow"] / (d["ambient_pressure"] / 101325)   # air pressure (ambient correction)
    # speed-density "air the cylinders should be breathing": p_im * rpm / T  (scale fitted on healthy data)
    d["sd_air"] = d["intake_manifold_pressure"] * d["rpm"] / d["intercooler_temperature"]
    return d


def fault_times(z):
    txt = z.read("ftp75city2_fault_time.txt").decode().splitlines()[1:]
    return {ln.split()[0]: float(ln.split()[1]) for ln in txt if ln.strip()}


def _air_per_fuel(d: pd.DataFrame, bins) -> pd.DataFrame:
    st = (d["throttle_position"].diff().abs() < 0.5) & (d["pr"] < 1.0) & (d["injected_fuel_mass"] > 0)
    r = d["air_mass_flow"] / (d["injected_fuel_mass"] * d["rpm"])          # metered air per unit of fuel
    g = pd.DataFrame(dict(r=r[st], maf=d.loc[st, "air_mass_flow"], b=pd.cut(d.loc[st, "pr"], bins)))
    return g.groupby("b", observed=True).agg(ratio=("r", "median"), maf=("maf", "median"), n=("r", "size"))


def leak_physics(runs: dict) -> pd.DataFrame:
    """Fuel mass balance (no model needed): in closed loop the engine burns fuel for ALL the air it breathes, but the
    MAF only meters the air that passed it. So the share of air that came through the leak is
    1 - (metered air per fuel on the leak run) / (metered air per fuel on the healthy runs), per manifold-pressure bin.
    Precision: the two healthy WLTP runs agree within ~3 % of each other in every bin."""
    bins = [0.15, 0.25, 0.35, 0.45, 0.6, 0.75, 0.9, 1.0]
    a, b = _air_per_fuel(runs["wltp_NF"], bins), _air_per_fuel(runs["wltp_NF_2"], bins)
    healthy = (a["ratio"] + b["ratio"]) / 2
    rows = []
    for name in ["wltp_f_iml_4mm", "wltp_f_iml_6mm"]:
        g = _air_per_fuel(runs[name], bins)
        share = 1 - g["ratio"] / healthy
        t = pd.DataFrame(dict(run=name, pr_mid=[i.mid for i in g.index], share=share.values,
                              leak_gs=(1000 * g["maf"] * share / (1 - share)).values, n=g["n"].values))
        rows.append(t)
    r = pd.concat(rows, ignore_index=True)
    r["healthy_runs_disagree_pct"] = r["pr_mid"].map(
        {i.mid: round(100 * (b["ratio"][i] / a["ratio"][i] - 1), 1) for i in a.index})
    # orifice law shape (OTTO v0.3) scaled to each run's leak at light load (pr 0.25-0.35)
    r["orifice_law"] = [leak_vacuum_factor(100 * pr) for pr in r["pr_mid"]]
    for name in ["wltp_f_iml_4mm", "wltp_f_iml_6mm"]:
        m = r["run"] == name
        ref = r[m & (r["pr_mid"] == 0.3)]
        r.loc[m, "orifice_pred_gs"] = r.loc[m, "orifice_law"] * float(ref["leak_gs"].iloc[0] / ref["orifice_law"].iloc[0])
    # fuel trim the ECU would need if it trusted the MAF: (true air / metered air - 1), in %
    r["needed_trim_pct"] = 100 * (1 / (1 - r["share"]) - 1)
    return r


MODELS = {  # residual models of normal behaviour: target <- inputs (pressures relative to ambient)
    "maf": ("air_n", ["pr", "rpm", "intercooler_temperature", "throttle_position"]),
    "map": ("pr", ["air_n", "rpm", "throttle_position", "pic_r"]),
    "pic": ("pic_r", ["pr", "air_n", "rpm", "wastegate_position"]),
}
RUN_ALARM_SHARE = 0.20
TRAIN_SETS = {"A": ["wltp_NF", "ftp75city2_NF"], "B": ["wltp_NF_2", "ftp75city2_NF"]}   # held-out healthy: NF_2 / NF


def detect(runs: dict, faults_t: dict, train_names: list[str], window=30, persist=20) -> pd.DataFrame:
    train = pd.concat([runs[n] for n in train_names], ignore_index=True)
    models, limits = {}, {}
    for key, (y, xs) in MODELS.items():
        m = HistGradientBoostingRegressor(max_iter=300, random_state=0).fit(train[xs], train[y])
        models[key] = m
    def scores(d):
        out = {}
        for key, (y, xs) in MODELS.items():
            r = (d[y] - models[key].predict(d[xs])) / (d[y].abs().rolling(window, 1).mean() + 1e-9)
            out[key] = r.rolling(window, 1).mean()
        return pd.DataFrame(out)
    # alarm limits from the healthy training runs' own spread (in-sample, so made 2x wider)
    s_train = pd.concat([scores(runs[n]) for n in train_names])
    for key in MODELS:
        limits[key] = 2.0 * s_train[key].abs().quantile(0.995)
    rows = []
    for name, d in runs.items():
        if name in train_names:
            continue
        s = scores(d)
        over = pd.concat([s[k].abs() > limits[k] for k in MODELS], axis=1)
        flag = over.any(axis=1).rolling(persist, 1).sum() >= persist          # must persist for 20 s
        start = faults_t.get(name, 0.0) if "_f_" in name else 0.0
        after = d.index >= start
        first = flag[after].idxmax() if flag[after].any() else None
        which = over[flag].sum().idxmax() if flag.any() else ""
        kind = "healthy" if "_NF" in name else name.split("_f_")[1].rsplit("_", 1)[0]
        rows.append(dict(run=name, kind=kind, healthy=int("_NF" in name), flagged=int(flag[after].any()),
                         flagged_share=round(float(flag[after].mean()), 3),
                         first_flag_s=None if first is None else round(float(first - start), 0),
                         strongest_residual=which))
    return pd.DataFrame(rows)


def main():
    os.makedirs(OUT, exist_ok=True)
    z = zipfile.ZipFile(ZIP)
    names = [n for n in z.namelist() if n.endswith(".csv") and "__MACOSX" not in n]
    runs = {n[:-4]: load(z, n) for n in names}
    ft = fault_times(z)
    lp = leak_physics(runs)
    det = pd.concat([detect(runs, ft, tn).assign(train=k) for k, tn in TRAIN_SETS.items()], ignore_index=True)
    lp.to_csv(os.path.join(OUT, "liu_leak_physics.csv"), index=False)
    det.to_csv(os.path.join(OUT, "liu_detection.csv"), index=False)
    det["size"] = det["run"].str.extract(r"_(\d+mm|\d{3})$")[0]
    det["fault_size"] = det["size"].map({"085": "15%", "115": "15%", "090": "10%", "110": "10%", "095": "5%",
                                         "105": "5%", "4mm": "leak 4 mm", "6mm": "leak 6 mm"}).fillna("healthy")
    det["run_alarm"] = (det["flagged_share"] > RUN_ALARM_SHARE).astype(int)   # run-level decision
    by_size = det.groupby("fault_size").agg(runs=("run", "size"), run_alarms=("run_alarm", "sum"),
                                            flagged_seconds_median=("flagged_share", "median")).reset_index()
    summ = det.groupby(["train", "kind"]).agg(runs=("run", "size"), flagged=("flagged", "sum"),
                                              flagged_seconds=("flagged_share", "median")).reset_index()
    with open(os.path.join(OUT, "liu_check.md"), "w", encoding="utf8") as f:
        f.write("# LiU engine bench checks\n\n## 1. Leak physics\n\n")
        f.write(lp.round(3).to_markdown(index=False))
        f.write("\n\n## 2. Normal-only anomaly detector (no fault seen in training)\n\n")
        f.write("Two training sets (A, B), each two healthy runs; the third healthy run is held out.\n\n")
        f.write(f"Run-level rule: alarm when more than {RUN_ALARM_SHARE:.0%} of a run's seconds are flagged.\n\n")
        f.write(by_size.to_markdown(index=False) + "\n\n")
        f.write(summ.to_markdown(index=False) + "\n\n" + det.drop(columns="size").to_markdown(index=False))
    print(lp.round(3).to_string())
    print(det.to_string())
    print(summ.to_string())
    print(by_size.to_string())


if __name__ == "__main__":
    main()

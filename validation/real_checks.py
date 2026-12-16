"""Measure reference numbers on real cars, used as targets by fleet_checks.scorecard and by the tuning.

Writes validation/results/real_references.json and real_references.md.
"""
from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd

from . import datasets as D

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "results")


def warmups(d: pd.DataFrame, level=70.0) -> pd.DataFrame:
    """Cold starts (engine started below 40 °C and close to its own intake temperature) and their time to `level`."""
    out = []
    for (car, trip), g in d.groupby(["car", "trip"], sort=False):
        e = g["ect_c"].dropna()
        if len(e) < 30 or e.iloc[0] >= 40 or g["t_s"].max() < 900:
            continue
        iat0 = g["iat_c"].dropna()
        amb = float(g["amb_c"].median()) if g["amb_c"].notna().any() else float(e.iloc[0])
        if len(iat0) and abs(iat0.iloc[0] - e.iloc[0]) > 12:
            continue   # engine not fully cold-soaked
        k = np.argmax(e.to_numpy() >= level)
        t = float(g.loc[e.index[k], "t_s"] - g["t_s"].iloc[0]) if e.iloc[k] >= level else np.nan
        out.append(dict(car=car, trip=trip, ambient=amb, t_to_level=t, reached=e.max() >= level))
    return pd.DataFrame(out)


def voltage_profile(d: pd.DataFrame) -> dict:
    r = d[(d["rpm"] > 700) & d["volt"].notna()]
    if len(r) < 1000:
        return {}
    late = r[r["t_s"] > 600]
    per_car = late.groupby("car")["volt"].median()
    std = late.groupby("trip")["volt"].std().median()
    first = r[r["t_s"].between(10, 60)].groupby("trip")["volt"].median()
    lat = r[r["t_s"] > 1200].groupby("trip")["volt"].median()
    tm = late.groupby("trip").agg(v=("volt", "median"), t=("iat_c", "median")).dropna()
    slope = float(np.polyfit(tm["t"], tm["v"], 1)[0]) if len(tm) > 20 and tm["t"].std() > 2 else np.nan
    return dict(per_car_median=per_car.round(2).to_dict(), within_trip_std=round(float(std), 3),
                start_boost=round(float((first - lat).dropna().median()), 3), slope_per_c=round(slope, 4))


def fuel_trims(d: pd.DataFrame) -> dict:
    """Healthy-car fuel trims, warm engine and running. Cars whose trims are not believable (decoder garbage such as
    a flat -100 %, or a stuck value) are skipped and listed."""
    r = d[(d["rpm"] > 500) & (d["t_s"] > 300) & d["ltft_pct"].notna()]
    out, skipped = {}, []
    for car, g in r.groupby("car"):
        lt, st = g["ltft_pct"], g["stft_pct"].dropna()
        if len(g) < 600 or lt.abs().median() > 25 or (lt.abs() >= 99).mean() > 0.02 or lt.nunique() < 4:
            skipped.append(car)
            continue
        out[car] = dict(ltft_median=round(float(lt.median()), 2), ltft_iqr=round(float(lt.quantile(.75) - lt.quantile(.25)), 2),
                        stft_std=round(float(st.std()), 2) if len(st) else None,
                        total_p95_abs=round(float((lt + g["stft_pct"].fillna(0)).abs().quantile(0.95)), 1))
    return dict(cars=out, skipped=skipped)


def crank_dips(d: pd.DataFrame) -> list[float]:
    """Lowest voltage seen within 5 s of an engine start, at the logger's own rate (1 Hz)."""
    out = []
    for _, g in d.groupby("trip", sort=False):
        rpm, v = g["rpm"].to_numpy(), g["volt"].to_numpy()
        for i in np.where((rpm[:-1] == 0) & (rpm[1:] > 0))[0] + 1:
            if i > 3:
                w = v[max(0, i - 5): i + 6]
                if np.isfinite(w).any():
                    out.append(float(np.nanmin(w)))
    return out


def main():
    os.makedirs(RES, exist_ok=True)
    refs, lines = {}, ["# Reference numbers measured on real cars", ""]
    all_w, volts, ects, trims = [], {}, {}, {}
    for name in D.available():
        if name == "levin":
            p = os.path.join(HERE, "data", "levin_1hz.parquet")
            d = pd.read_parquet(p) if os.path.exists(p) else D.load("levin")
        else:
            d = D.load(name)
        w = warmups(d)
        if len(w):
            w["source"] = name
            all_w.append(w)
        vp = voltage_profile(d)
        if vp:
            volts[name] = vp
        ft = fuel_trims(d)
        if ft["cars"] or ft["skipped"]:
            trims[name] = ft
        run = d[(d["t_s"] > 1200) & (d["rpm"] > 500) & d["ect_c"].between(40, 130)]
        if len(run):
            ects[name] = run.groupby("car")["ect_c"].median().round(1).to_dict()
        if name == "carobd":
            refs["crank_dips_1hz"] = np.round(np.quantile(crank_dips(d), [0.1, 0.25, 0.5, 0.75, 0.9]), 2).tolist()
    W = pd.concat(all_w, ignore_index=True)
    W.to_csv(os.path.join(RES, "real_warmups.csv"), index=False)
    bands = []
    for lo, hi in [(-30, 0), (0, 10), (10, 20), (20, 45)]:
        g = W[(W["ambient"] >= lo) & (W["ambient"] < hi)]
        if len(g) >= 5:
            q = g["t_to_level"].quantile([0.25, 0.5, 0.75])
            bands.append(dict(lo=lo, hi=hi, n=len(g), q25=round(q[0.25]), median=round(q[0.5]), q75=round(q[0.75]),
                              never_pct=round(100 * (1 - g["reached"].mean()), 1), sources=sorted(g["source"].unique())))
    refs.update(warmup_bands=bands, voltage=volts, running_coolant=ects, fuel_trims=trims)
    json.dump(refs, open(os.path.join(RES, "real_references.json"), "w"), indent=1, default=float)
    lines += ["## Warm-up to 70 °C after a cold start (seconds)", "", "| outside °C | trips | 25% | median | 75% | never reached % | from |",
              "|---|---|---|---|---|---|---|"]
    lines += [f"| {b['lo']}..{b['hi']} | {b['n']} | {b['q25']} | {b['median']} | {b['q75']} | {b['never_pct']} | {', '.join(b['sources'])} |"
              for b in bands]
    lines += ["", "## Running coolant temperature, per car (°C)", ""]
    lines += [f"- {k}: {v}" for k, v in ects.items()]
    lines += ["", "## Charging voltage", "", "| dataset | per-car running median (V) | wobble in a trip (V) | start boost (V) | V per °C |",
              "|---|---|---|---|---|"]
    lines += [f"| {k} | {', '.join(f'{x:.2f}' for x in v['per_car_median'].values())} | {v['within_trip_std']} | {v['start_boost']} | {v['slope_per_c']} |"
              for k, v in volts.items()]
    lines += ["", "## Fuel trims on healthy cars (warm, running)", "",
              "| dataset | car | long-term median % | long-term IQR % | short-term std % | 95% of abs(total) % |",
              "|---|---|---|---|---|---|"]
    for k, v in trims.items():
        lines += [f"| {k} | {c} | {x['ltft_median']} | {x['ltft_iqr']} | {x['stft_std']} | {x['total_p95_abs']} |"
                  for c, x in v["cars"].items()]
        if k == "opel":
            lines += ["| opel | note: this car has a real intake leak (validation/liu_check + earlier mass balance), so its trims are not healthy | | | | |"]
        if v["skipped"]:
            lines += [f"| {k} | skipped (not believable): {', '.join(map(str, v['skipped']))} | | | | |"]
    if "crank_dips_1hz" in refs:
        lines += ["", f"Lowest voltage within 5 s of a start at 1 Hz (carOBD, 10/25/50/75/90%): {refs['crank_dips_1hz']}"]
    open(os.path.join(RES, "real_references.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("\n".join(lines))
    return refs


if __name__ == "__main__":
    main()

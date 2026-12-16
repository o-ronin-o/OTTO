"""Tune the coolant warm-up model on real cold starts, with a fair tune / test split.

For each real car (carOBD Toyota Etios 1.5, Opel Corsa 1.2, Kia Soul 1.6) its cold-start trips are split 50/50.
The simulator is driven by each trip's own logged rpm / speed / airflow and compared with the logged coolant.
  1. per car: the thermostat setting is read from the tune half (the warm running temperature differs per car),
  2. shared: heat-to-coolant share and engine thermal mass are grid-searched on the tune halves of all cars,
  3. everything is scored on the untouched test halves, before (fleet defaults) and after.
Output: validation/results/coolant_tuning.csv and .md. Run: python -m validation.tune_coolant
"""
from __future__ import annotations

import itertools
import os

import numpy as np
import pandas as pd

from . import datasets as D
from . import physics_on_real as P

OUT = os.path.join(os.path.dirname(__file__), "results")
CARS = {"carobd": 80, "opel": 80, "kia": 20}          # max trips per half (Opel has 489 cold starts; keep it fast)
HCF = [0.22, 0.26, 0.30, 0.34]
MASS = [0.7, 0.85, 1.0, 1.2]
DEFAULT = dict(heat_to_coolant_frac=0.305, mass_scale=1.0)   # middle of the fleet's draws


def overrides(disp, hcf, mass_scale, thermostat=None):
    o = dict(heat_to_coolant_frac=hcf, thermal_mass_j_per_k=(15e3 + 12e3 * disp) * mass_scale)
    if thermostat is not None:
        o["thermostat_c"] = thermostat
    return o


def score(d, disp, trips, o, n):
    r = P.evaluate_coolant(d, disp, trips=trips, overrides=o, max_trips=n, physics="v0.3")
    return r, P.summarize_coolant(r)


def main():
    os.makedirs(OUT, exist_ok=True)
    data, halves, thermo = {}, {}, {}
    for name, n in CARS.items():
        d = D.load(name)
        car = d["car"].iloc[0]
        disp = D.DISPLACEMENT_L[car]
        cold = P.cold_start_trips(d)
        tune, test = P.split_half(list(cold["trip"].unique()))
        data[name], halves[name] = (d, disp), (tune, test)
        # running temperature of the warm engine on tune trips -> thermostat setting (opens ~2 C below running temp)
        dt = d[d["trip"].isin(tune)]
        warm = dt[dt["t_s"] > 900].groupby("trip")["ect_c"].median().dropna()
        thermo[name] = round(float(warm.median()) - 1.0, 1) if len(warm) else None
        print(name, "thermostat from tune half:", thermo[name], flush=True)

    grid = []
    for hcf, ms in itertools.product(HCF, MASS):
        tot = []
        for name, n in CARS.items():
            (d, disp), (tune, _) = data[name], halves[name]
            _, s = score(d, disp, tune, overrides(disp, hcf, ms, thermo[name]), n)
            tot.append(dict(car=name, hcf=hcf, mass=ms, **s))
        g = pd.DataFrame(tot)
        loss = float(np.average(g["warmup_abs_err_pct"], weights=g["trips"]) + 2 * np.average(g["rmse_c"], weights=g["trips"]))
        grid.append(dict(hcf=hcf, mass=ms, loss=round(loss, 2)))
        print(grid[-1], flush=True)
    grid = pd.DataFrame(grid).sort_values("loss")
    best = grid.iloc[0]

    # per car: warm-up speed (heat-to-coolant share, thermal mass fixed) fitted on the tune half
    per_car = {}
    for name, n in CARS.items():
        (d, disp), (tune, _) = data[name], halves[name]
        fits = []
        for hcf in [0.22, 0.25, 0.28, 0.31, 0.34, 0.37]:
            _, s_ = score(d, disp, tune, overrides(disp, hcf, 1.0, thermo[name]), n)
            fits.append((abs(s_["warmup_err_pct"]) + 2 * s_["rmse_c"], hcf))
        per_car[name] = min(fits)[1]
        print(name, "per-car heat share:", per_car[name], flush=True)

    rows = []
    for name, n in CARS.items():
        (d, disp), (_, test) = data[name], halves[name]
        for label, o in [("before (fleet defaults)", overrides(disp, DEFAULT["heat_to_coolant_frac"], 1.0)),
                         ("shared tuned + own thermostat", overrides(disp, best["hcf"], best["mass"], thermo[name])),
                         ("own thermostat + own warm-up speed", overrides(disp, per_car[name], 1.0, thermo[name]))]:
            _, s = score(d, disp, test, o, n)
            rows.append(dict(car=name, setting=label, **s))
    res = pd.DataFrame(rows)
    res.to_csv(os.path.join(OUT, "coolant_tuning.csv"), index=False)
    grid.to_csv(os.path.join(OUT, "coolant_tuning_grid.csv"), index=False)
    with open(os.path.join(OUT, "coolant_tuning.md"), "w", encoding="utf8") as f:
        f.write("# Coolant model tuning (scored on held-out test trips)\n\n")
        f.write(f"Best shared setting: heat-to-coolant share {best['hcf']}, thermal mass x{best['mass']}.\n")
        f.write(f"Thermostat per car (from tune half): {thermo}\n")
        f.write(f"Heat-to-coolant share per car (from tune half, thermal mass x1): {per_car}\n\n")
        f.write(res.to_markdown(index=False))
    print(res.to_string())
    return res, grid, thermo


if __name__ == "__main__":
    main()

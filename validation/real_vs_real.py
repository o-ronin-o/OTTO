"""Real-vs-real baseline for the fingerprint test: what AUC does the same test give when BOTH sides are real?

Two real cars are never AUC 0.5 against each other: different engines, thermostats, batteries, loggers and drivers.
That AUC is the honest target for "OTTO vs a real car". Each comparison uses the same per-trip features and the same
classifier as fingerprint.py, but trips are NOT paired (each side drives its own trips), so driving differences also
count. OTTO itself is scored against these floors in texture_eval.py (on trips the texture bank never saw).

Run: python -m validation.real_vs_real
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold, cross_val_predict

from . import datasets as D
from . import fingerprint as F

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "results")
MAX_TRIPS = 120
GROUPS = {"all": None, "coolant": "ect_", "voltage": "v_"}


def real_rows(d: pd.DataFrame, label: str, max_trips=MAX_TRIPS) -> pd.DataFrame:
    rows = []
    for trip, g in d.groupby("trip", sort=True):
        g = g[g["rpm"].notna() & g["speed_kmh"].notna()]
        g = g[g["t_s"] - g["t_s"].iloc[0] <= 3600] if len(g) else g
        if len(g) < 600 or g["ect_c"].notna().sum() < 300 or g["volt"].notna().sum() < 300:
            continue
        t = g["t_s"].to_numpy() - g["t_s"].iloc[0]
        on = g["rpm"].to_numpy() > 500
        f = F.trip_features(g["ect_c"].to_numpy(), np.where(on, g["volt"].to_numpy(), np.nan), t)
        if f:
            rows.append(dict(side=label, trip=f"{label}:{trip}", **f))
        if len(rows) >= max_trips:
            break
    return pd.DataFrame(rows)


def auc(a: pd.DataFrame, b: pd.DataFrame, only=None, seed=0) -> float:
    X = pd.concat([a.assign(y=0), b.assign(y=1)], ignore_index=True).dropna(axis=1, how="any")
    feats = [c for c in X.columns if c not in ("side", "trip", "y", "simulated") and (only is None or c.startswith(only))]
    clf = RandomForestClassifier(300, min_samples_leaf=3, random_state=seed, n_jobs=-1)
    p = cross_val_predict(clf, X[feats], X["y"], groups=X["trip"], cv=GroupKFold(5), method="predict_proba")[:, 1]
    return round(float(roc_auc_score(X["y"], p)), 3)


def main():
    car = D.load("carobd")
    ref = real_rows(car, "carobd", max_trips=10_000)
    # carOBD against itself: odd vs even trips (same car, same logger) = the floor of this test
    half_a, half_b = ref.iloc[::2], ref.iloc[1::2]
    # carOBD early months vs late months (same car, seasons change)
    early, late = ref.iloc[: len(ref) // 2], ref.iloc[len(ref) // 2:]
    others = {"Opel Corsa (ELM327, 37 s refresh)": real_rows(D.load("opel"), "opel"),
              "Levin car 43 (China)": real_rows(pd.read_parquet(os.path.join(HERE, "data", "levin_1hz.parquet"))
                                                .query("car == 'levin_43'"), "levin43"),
              "Itabira car 2 (Brazil, phone app)": real_rows(D.load("brazil").query("car == 'brazil_car2'"), "brazil2")}
    tests = [("carOBD vs carOBD (odd vs even trips)", half_a, half_b),
             ("carOBD early vs late months", early, late)]
    tests += [(f"carOBD vs {k}", ref.iloc[:MAX_TRIPS], v) for k, v in others.items()]
    rows = []
    for name, a, b in tests:
        r = dict(comparison=name, trips=f"{len(a)} vs {len(b)}")
        for g, only in GROUPS.items():
            r[f"auc_{g}"] = auc(a, b, only)
        rows.append(r)
    out = pd.DataFrame(rows)
    os.makedirs(RES, exist_ok=True)
    out.to_csv(os.path.join(RES, "real_vs_real.csv"), index=False)
    return out


if __name__ == "__main__":
    print(main().to_string())

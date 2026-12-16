"""Hidden-clue check: before a fault starts, a faulty car must look exactly like a healthy one.

Trips of faulty cars BEFORE the fault's onset are compared with trips of healthy cars, using the same per-trip health
signs as the anomaly baseline plus the trip context. A classifier (cars never split across folds) tries to tell them
apart. AUC about 0.5 = no hidden clue. Clearly above 0.5 = the simulator (or the car allocation) leaves a trace that a
model could learn instead of the fault itself.
Run: python -m validation.leakage_check <fleet folder>
"""
from __future__ import annotations

import os
import sys

import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold, cross_val_predict

from .anomaly_baseline import SIGNS, load_signs

RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")


def source_car(veh_id: pd.Series) -> pd.Series:
    """Replica ids are 10000 + 10 * real car + copy. Copies of one VED car drive the same trips, so they must stay
    in the same fold, otherwise the classifier recognises the driving instead of anything fault-related."""
    return veh_id.where(veh_id < 10000, (veh_id - 10000) // 10)


def month_matched(healthy: pd.DataFrame, target: pd.DataFrame, seed=0) -> pd.DataFrame:
    hm, tm = healthy["start"].dt.to_period("M"), target["start"].dt.to_period("M")
    want = tm.value_counts(normalize=True)
    have = hm.value_counts()
    n = int(min((have.reindex(want.index).fillna(0) / want).min(), len(healthy)))
    parts = [healthy[hm == m].sample(int(round(n * w)), random_state=seed) for m, w in want.items() if round(n * w) > 0]
    return pd.concat(parts) if parts else healthy.iloc[:0]


def run(folder: str) -> pd.DataFrame:
    veh = pd.read_csv(os.path.join(folder, "vehicles.csv"))
    eps = pd.read_csv(os.path.join(folder, "episodes.csv"), parse_dates=["onset"])
    df = load_signs(folder).merge(veh[["veh_id", "condition"]], on="veh_id")
    first_onset = eps.groupby("veh_id")["onset"].min()
    df["onset"] = df["veh_id"].map(first_onset)
    pre = df[(df["condition"] != "none") & (df["start"] < df["onset"] - pd.Timedelta(days=1))]
    healthy = df[df["condition"] == "none"]
    feats = list(SIGNS) + ["oat", "speed", "dur_min"]
    rows = []
    for name, part in [("all faults", pre)] + list(pre.groupby("condition")):
        # trips before an onset come mostly from the first months of a car's record (winter), healthy trips from the
        # whole year: compare against healthy trips from the same calendar months, or season alone gives it away
        X = pd.concat([part.assign(y=1), month_matched(healthy, part).assign(y=0)], ignore_index=True)
        if X["y"].sum() < 50:
            continue
        for label, cols in [("health signs + context", feats), ("health signs only", list(SIGNS))]:
            p = cross_val_predict(HistGradientBoostingClassifier(max_iter=200, random_state=0), X[cols], X["y"],
                                  groups=source_car(X["veh_id"]), cv=GroupKFold(5), method="predict_proba")[:, 1]
            rows.append(dict(fault=name, features=label, pre_onset_trips=int(X["y"].sum()), healthy_trips=int((X["y"] == 0).sum()),
                             cars=int(part["veh_id"].nunique()), auc=round(roc_auc_score(X["y"], p), 3)))
    out = pd.DataFrame(rows)
    os.makedirs(RES, exist_ok=True)
    out.to_csv(os.path.join(RES, f"leakage_{os.path.basename(folder.rstrip('/'))}.csv"), index=False)
    return out


if __name__ == "__main__":
    print(run(sys.argv[1]).to_string())

"""Fingerprint test: can a classifier tell OTTO's simulated signals from a real car's logged signals?

Same real drive -> two versions of the coolant and voltage traces: the real ones and OTTO's simulation driven by
that drive's own speed / rpm / airflow. Trip-level shape features are computed on both and a classifier tries to
tell them apart, with both versions of a trip always in the same fold.

AUC 0.5 = indistinguishable (ideal). AUC 1.0 = the simulation has an obvious fingerprint.
The feature importances say which property gives it away.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import GroupKFold, cross_val_predict
from sklearn.metrics import roc_auc_score

from . import physics_on_real as P  # puts the injector on sys.path
from . import datasets as D
from otto.dongle import emulate  # noqa: E402
from otto.texture import apply as apply_texture  # noqa: E402


def trip_features(ect: np.ndarray, volt: np.ndarray, t: np.ndarray) -> dict:
    f = {}
    e = pd.Series(ect).ffill().to_numpy()
    if np.isfinite(e).sum() > 60:
        e0 = e[np.isfinite(e)][0]
        k5 = min(len(e) - 1, 300)
        f["ect_rise_5min"] = e[k5] - e0
        f["ect_end"] = np.nanmedian(e[-120:])
        warm = e[t > 900] if (t > 900).sum() > 60 else e[-60:]
        f["ect_warm_std"] = np.nanstd(warm)
        f["ect_warm_range"] = np.nanpercentile(warm, 95) - np.nanpercentile(warm, 5)
        f["ect_change_share"] = np.mean(np.abs(np.diff(e)) > 0)
        f["ect_overshoot"] = np.nanmax(e) - f["ect_end"]
    v = pd.Series(volt).ffill().to_numpy()
    run = np.isfinite(v)
    if run.sum() > 60:
        vv = v[run]
        f["v_median"] = np.median(vv)
        f["v_std"] = np.std(vv[min(len(vv) - 1, 60):])
        f["v_boost"] = np.median(vv[10:60]) - np.median(vv[-300:]) if len(vv) > 400 else 0.0
        dv = np.diff(vv)
        f["v_change_share"] = np.mean(np.abs(dv) > 0.005)
        ch = np.abs(dv) > 0.005
        # how often a change is followed by another change the next second (logger refresh pattern). Replaces the
        # lag-1 autocorrelation of the changes, which on held values is ~ -mean^2/var: the sign of the trip's drift.
        f["v_change_after_change"] = float(ch[1:][ch[:-1]].mean()) if ch[:-1].sum() >= 5 else 0.0
    return f


def run(name="carobd", max_trips=120, overrides=None, seed=0, physics="v0.3", data=None, only=None, dongle=None,
        texture=None, trips=None, one_car=False) -> dict:
    """dongle: name of an otto.dongle profile applied to the simulated signals (None = raw simulator output).
    texture: an otto.texture bank; copied real texture replaces the model's own voltage noise.
    trips: only use these trip names (e.g. the test half, so a texture bank built on the tune half is scored fairly).
    one_car: every simulated trip uses the SAME car (fixed parameters and noise level), like the one real car;
    otherwise each trip draws a new random car, which itself gives the simulation away."""
    if texture is not None:
        overrides = {**(overrides or {}), "v_noise_scale": 0.0}
    d = D.load(name) if data is None else data
    rows = []
    for k, (trip, g) in enumerate(d.groupby("trip", sort=True)):
        if len(rows) >= 2 * max_trips:
            break
        if trips is not None and trip not in trips:
            continue
        g = g[g["rpm"].notna() & g["speed_kmh"].notna()]
        if len(g) < 600 or g["ect_c"].notna().sum() < 300 or g["volt"].notna().sum() < 300:
            continue
        car = g["car"].iloc[0]
        start = float(g["ect_c"].dropna().iloc[0])
        real, gen, _ = P.simulate_trip(g, D.DISPLACEMENT_L[car], P.ambient_guess(g), start, overrides, max_s=3600,
                                       seed=1 + k, physics=physics, car_seed=1 if one_car else None)
        if texture is not None:
            gen = apply_texture(gen.assign(trip_id=1, rpm=real["rpm"].to_numpy()), texture, seed=k,
                                scale=1.0 if one_car else None)
        if dongle:
            gen = emulate(gen.assign(trip_id=1), dongle, seed=k)
        t = real["t_s"].to_numpy() - real["t_s"].iloc[0]
        on = real["rpm"].to_numpy() > 500
        fr = trip_features(real["ect_c"].to_numpy(), np.where(on, real["volt"].to_numpy(), np.nan), t)
        fs = trip_features(gen["ect_c"].to_numpy(), np.where(on, gen["v_batt"].to_numpy(), np.nan), t)
        if len(fr) == len(fs) and fr:
            rows += [dict(trip=trip, simulated=0, **fr), dict(trip=trip, simulated=1, **fs)]
    X = pd.DataFrame(rows).dropna(axis=1, how="any")
    feats = [c for c in X.columns if c not in ("trip", "simulated") and (only is None or c.startswith(only))]
    clf = RandomForestClassifier(300, min_samples_leaf=3, random_state=seed, n_jobs=-1)
    folds = min(5, X["trip"].nunique())
    p = cross_val_predict(clf, X[feats], X["simulated"], groups=X["trip"], cv=GroupKFold(folds), method="predict_proba")[:, 1]
    auc = roc_auc_score(X["simulated"], p)
    clf.fit(X[feats], X["simulated"])
    imp = pd.Series(clf.feature_importances_, feats).sort_values(ascending=False)
    gap = X.groupby("simulated")[feats].median().T
    gap.columns = ["real", "otto"]
    return dict(table=X, feats=feats, dataset=name, trips=X["trip"].nunique(), auc=round(float(auc), 3), importance=imp.round(3),
                medians=gap.round(3))



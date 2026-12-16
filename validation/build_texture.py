"""Build the texture bank (real minus noise-free physics, same drives) used by otto.texture.

Two banks (data/ folders are not tracked: they are derived from the carOBD dataset):
  validation/data/texture_carobd_tune.npz        TUNE half of the carOBD trips only, for the fingerprint test, which
                                                 is scored on the other half (texture_eval.py)
  otto_injector_v0_2/data/texture_carobd.npz     all carOBD trips, for the fleet build ("texture_bank" in the config)
Run: python -m validation.build_texture [--all-trips]
"""
from __future__ import annotations

import argparse
import os

import numpy as np

from . import datasets as D
from . import physics_on_real as P
from otto import texture as TX  # noqa: E402  (physics_on_real puts the injector on sys.path)

HERE = os.path.dirname(os.path.abspath(__file__))
BANK = os.path.join(HERE, "data", "texture_carobd_tune.npz")
BANK_ALL = os.path.join(HERE, "..", "otto_injector_v0_2", "data", "texture_carobd.npz")
# carOBD's own settings, all fitted on the tune half: thermostat and warm-up speed (tune_coolant), charging set point
# and start boost (matched to the real running median and boost); temperature slope inside the measured -0.010..-0.015
OWN_CAR = {"thermostat_c": 86.0, "heat_to_coolant_frac": 0.28, "alt_setpoint_v": 13.9, "v_boost": 0.415,
           "v_temp_coef": -0.012}
NOISE_FREE = {**OWN_CAR, "v_noise_scale": 0.0}


def usable_trips(d):
    g = d.groupby("trip").agg(n=("t_s", "size"), e=("ect_c", "count"), v=("volt", "count"))
    return sorted(g.index[(g.n >= 600) & (g.e >= 300) & (g.v >= 300)])


def residuals(d, trips):
    disp = D.DISPLACEMENT_L["carobd_etios"]
    v_res, e_res = [], []
    for name in trips:
        tr = d[d["trip"] == name]
        start = float(tr["ect_c"].dropna().iloc[0])
        real, gen, _ = P.simulate_trip(tr, disp, P.ambient_guess(tr), start, NOISE_FREE, max_s=3600)
        t = real["t_s"].to_numpy() - real["t_s"].iloc[0]
        rv = real["volt"].ffill().to_numpy() - gen["v_batt"].to_numpy()
        rv[(t <= 600) | (real["rpm"].to_numpy() <= 500)] = np.nan       # skip the start boost and engine-off
        re = real["ect_c"].ffill().to_numpy() - gen["hidden_coolant_true_c"].to_numpy()
        re[(t <= 900) | (real["ect_c"].ffill().to_numpy() < 80) | (gen["hidden_coolant_true_c"].to_numpy() < 80)] = np.nan
        v_res.append(rv)
        e_res.append(re)
    return v_res, e_res


def build(all_trips=False, path=None):
    path = path or (BANK_ALL if all_trips else BANK)
    d = D.load("carobd")
    names = usable_trips(d)
    tune, test = P.split_half(names)
    use = names if all_trips else sorted(tune)
    v_res, e_res = residuals(d, use)
    vc, ec = TX.make_chunks(v_res, TX.V_BLOCK_S), TX.make_chunks(e_res, TX.ECT_BLOCK_S, TX.ECT_SMOOTH_S, detrend_s=TX.ECT_DETREND_S)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    TX.save_bank(path, vc, ec, source=f"carOBD {'all' if all_trips else 'tune-half'} trips ({len(use)})")
    return dict(path=path, trips=len(use), v_chunks=len(vc), ect_chunks=len(ec), test_trips=sorted(test),
                v_std=float(np.std(np.concatenate(vc))) if vc else None,
                ect_std=float(np.std(np.concatenate(ec))) if ec else None)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--all-trips", action="store_true", help="use every carOBD trip (for the fleet build)")
    r = build(ap.parse_args().all_trips)
    print({k: v for k, v in r.items() if k != "test_trips"})

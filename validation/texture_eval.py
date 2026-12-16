"""Score texture copying on carOBD trips the texture bank never saw (test half).

Rows: model noise with a new random car per trip (the old test), model noise with carOBD's own fitted settings
(one car), copied real texture with the same settings, and the floor (real odd vs real even test trips).
Columns: paired AUC (same drives) and unpaired AUC (OTTO on even trips vs real odd trips), for all / coolant /
voltage features. Writes results/texture_eval.csv. Run: python -m validation.texture_eval
"""
from __future__ import annotations

import os

import pandas as pd

from . import build_texture as B
from . import datasets as D
from . import fingerprint as F
from . import physics_on_real as P
from . import real_vs_real as RR
from otto import texture as TX  # noqa: E402

RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
GROUPS = [("all", None), ("coolant", "ect_"), ("voltage", "v_")]


def _unpaired(X, only):
    sim, real = X[X.simulated == 1], X[X.simulated == 0]
    tl = sorted(real.trip.unique())
    ev, od = set(tl[::2]), set(tl[1::2])
    a = real[real.trip.isin(od)].drop(columns="simulated")
    b = sim[sim.trip.isin(ev)].drop(columns="simulated").assign(trip=lambda x: "otto:" + x.trip.astype(str))
    return RR.auc(a, b, only), real, ev, od


def main(rebuild=True):
    d = D.load("carobd")
    _, test = P.split_half(B.usable_trips(d))
    if rebuild:
        B.build()
    bank = TX.load_bank(B.BANK)
    setups = [("model noise, new random car each trip", dict(overrides={"thermostat_c": 86.0})),
              ("model noise, carOBD's own settings", dict(overrides=B.OWN_CAR, one_car=True)),
              ("copied real texture, carOBD's own settings", dict(overrides=B.OWN_CAR, one_car=True, texture=bank))]
    rows = []
    for name, kw in setups:
        r = dict(setup=name)
        for g, only in GROUPS:
            fp = F.run("carobd", max_trips=200, data=d, dongle="carobd", trips=set(test), only=only, **kw)
            r[f"paired_{g}"] = fp["auc"]
            r[f"unpaired_{g}"], real, ev, od = _unpaired(fp["table"], only)
            if g == "all":
                r["top_giveaways"] = ", ".join(fp["importance"].head(3).index)
        rows.append(r)
    a = real[real.trip.isin(od)].drop(columns="simulated")
    b = real[real.trip.isin(ev)].drop(columns="simulated").assign(trip=lambda x: "b:" + x.trip.astype(str))
    rows.append(dict(setup="FLOOR: real vs real (same car, same test trips)",
                     **{f"unpaired_{g}": RR.auc(a, b, o) for g, o in GROUPS}))
    out = pd.DataFrame(rows)
    os.makedirs(RES, exist_ok=True)
    out.to_csv(os.path.join(RES, "texture_eval.csv"), index=False)
    return out


if __name__ == "__main__":
    pd.set_option("display.width", 250)
    print(main().to_string())

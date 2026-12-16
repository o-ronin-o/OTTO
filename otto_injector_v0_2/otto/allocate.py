"""Stage 1c - Randomise fault conditions and cross-validation folds over cars.

Assignment uses only pre-injection covariates for blocking and never looks at whether a car's driving
would show a fault well.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .faults import CATALOG, FaultSpec

BLOCK_COVARIATES = ["drive_hours", "highway_frac", "mean_oat_c"]
DAY_CLOCK = {"battery_aging", "alternator_weakening", "slow_tire_leak"}


def car_covariates(ts: pd.DataFrame, trips: pd.DataFrame) -> dict:
    return dict(veh_id=int(ts["veh_id"].iloc[0]), n_trips=len(trips), drive_hours=len(ts) / 3600,
                highway_frac=float((ts["speed_kmh"] > 65).mean()), mean_oat_c=float(ts["oat_c"].mean()),
                trims_real=bool((trips["trim_source"] == "ved").mean() > 0.5))


def allocate(cov: pd.DataFrame, healthy_frac: float, n_folds: int, seed: int, faults: list[str] | None = None) -> pd.DataFrame:
    """Add block, condition ('none' or a fault type) and fold to one-row-per-car covariates."""
    rng = np.random.default_rng([seed, 1])
    c = cov.sort_values("veh_id").reset_index(drop=True)
    bits = [c["trims_real"].astype(int)] + [(c[k] > c[k].median()).astype(int) for k in BLOCK_COVARIATES]
    c["block"] = ["".join(map(str, b)) for b in zip(*bits)]

    n = len(c)
    n_healthy = int(round(healthy_frac * n))
    faults = list(rng.permutation(list(faults or CATALOG)))
    base, extra = divmod(n - n_healthy, len(faults))
    counts = {"none": n_healthy, **{f: base + (k < extra) for k, f in enumerate(faults)}}
    # spread every condition evenly along one sequence, so any run of cars (a block) gets a near-proportional mix
    slots = []
    for name, k in counts.items():
        offset = rng.random()
        slots += [((j + offset) / k, name) for j in range(k)]
    c["_r"] = rng.random(n)
    order = c.sort_values(["block", "_r"]).index
    c.loc[order, "condition"] = [name for _, name in sorted(slots)]

    c["_r"] = rng.random(n)
    order = c.sort_values(["condition", "trims_real", "_r"]).index
    relabel = rng.permutation(n_folds)
    c.loc[order, "fold"] = relabel[np.arange(n) % n_folds]
    c["fold"] = c["fold"].astype(int)
    return c.drop(columns="_r")


def make_spec(veh: int, condition: str, progression: dict, exp_frac: float, seed: int) -> list[FaultSpec]:
    """Onset and ramp in real km / days, drawn without looking at the length of the car's record."""
    if condition == "none":
        return []
    rng = np.random.default_rng([seed, veh, 100])
    clock = "days" if condition in DAY_CLOCK else "km"
    rg = progression[clock]
    return [FaultSpec(type=condition, clock=clock,
                      onset=round(float(rng.uniform(*rg["onset"])), 1), ramp=round(float(rng.uniform(*rg["ramp"])), 1),
                      shape="exp" if rng.random() < exp_frac else "linear",
                      tire=str(rng.choice(["fl", "fr", "rl", "rr"])) if condition == "slow_tire_leak" else None)]

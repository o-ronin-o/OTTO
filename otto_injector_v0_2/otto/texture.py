"""Copy real sensor "texture" (the part of a real signal that the physics does not explain) onto simulated signals.

For each real trip, the noise-free physics is run on the same drive; real minus simulated is kept. What is left is
everything the model leaves out: electrical loads switching, regulator behaviour, thermostat hunting, sensor noise.
Random chunks of it (the level of each chunk removed, so the car's own set point and thermostat stay in charge) are
added to simulated trips. The dongle profile (otto.dongle) is applied after this.

    bank = load_bank("data/texture_carobd.npz")            # built by: python -m validation.build_texture
    df = apply(df, bank, seed=veh_id)                      # columns v_batt, ect_c, rpm, trip_id

Fault effects are untouched: they come from the physics (level shifts, slow trends), and chunks have their level and
slow trend removed. The ECU-side logic (codes) runs on the physics before the texture, like a real ECU that sees its
own sensors and not the dongle's copy.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

V_BLOCK_S = 300        # voltage chunk length (s)
ECT_BLOCK_S = 600      # coolant chunk length (s)
DETREND_S = 120        # slow trend removed from every chunk (rolling median window, s)
ECT_SMOOTH_S = 31      # coolant residual smoothing before banking (s)
ECT_DETREND_S = 240    # coolant: slower trend removed (real thermostat hunting cycles last minutes)


def _detrend(x: np.ndarray, window: int | None = DETREND_S) -> np.ndarray:
    """Remove the chunk's level, and with `window` also its slow trend (None: level only)."""
    s = pd.Series(x)
    if window is None:
        return (s - s.median()).to_numpy()
    return (s - s.rolling(window, center=True, min_periods=10).median()).to_numpy()


def make_chunks(residuals: list[np.ndarray], block: int, smooth_s: int = 0,
                detrend_s: int | None = DETREND_S) -> list[np.ndarray]:
    """Cut residual series into chunks of `block` seconds with no gaps, level and slow trend removed.
    smooth_s: rolling-mean window applied first. Used for coolant: the real logger's 1 C rounding would otherwise be
    copied too, and the dongle rounds again (double rounding makes the reading flicker)."""
    out = []
    for r in residuals:
        r = np.asarray(r, float)
        if smooth_s:
            r = pd.Series(r).rolling(smooth_s, center=True, min_periods=smooth_s).mean().to_numpy()
        for k in range(0, len(r) - block + 1, block // 2):         # half-overlapping chunks
            c = r[k:k + block]
            if np.isfinite(c).all():
                out.append(_detrend(c, detrend_s).astype(np.float32))
    return out


def save_bank(path: str, v_chunks: list[np.ndarray], ect_chunks: list[np.ndarray], source: str):
    np.savez_compressed(path, v=np.stack(v_chunks), ect=np.stack(ect_chunks), source=source)


def load_bank(path: str) -> dict:
    z = np.load(path, allow_pickle=False)
    return dict(v=z["v"], ect=z["ect"], source=str(z["source"]))


def _texture(n: int, chunks: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    block = chunks.shape[1]
    k = int(np.ceil(n / block))
    pick = chunks[rng.integers(0, len(chunks), k)]
    tex = pick.reshape(-1)[:n].astype(float)
    return np.nan_to_num(tex)


def apply(df: pd.DataFrame, bank: dict, seed: int = 0, trip_col: str = "trip_id", scale: float | None = None) -> pd.DataFrame:
    """Add copied texture to v_batt (engine running, not the crank second) and ect_c (fading in from 70 to 80 C)."""
    out = df.copy()
    rng = np.random.default_rng(seed)
    car_scale = float(np.exp(rng.normal(0, 0.25))) if scale is None else scale    # some cars are noisier
    trips = out[trip_col].to_numpy() if trip_col in out else np.zeros(len(out))
    starts = np.r_[0, np.where(trips[1:] != trips[:-1])[0] + 1, len(out)]
    v = out["v_batt"].to_numpy(float).copy() if "v_batt" in out else None
    e = out["ect_c"].to_numpy(float).copy() if "ect_c" in out else None
    rpm = out["rpm"].to_numpy(float) if "rpm" in out else np.full(len(out), 1000.0)
    for a, b in zip(starts[:-1], starts[1:]):
        n = b - a
        if v is not None and len(bank["v"]):
            on = rpm[a:b] > 400
            on[0] = False                                   # keep the crank dip as simulated
            v[a:b] += np.where(on, car_scale * _texture(n, bank["v"], rng), 0.0)
        if e is not None and len(bank["ect"]):
            w = np.clip((e[a:b] - 70.0) / 10.0, 0.0, 1.0)  # hunting only exists once the thermostat works
            e[a:b] += w * _texture(n, bank["ect"], rng)
    if v is not None:
        out["v_batt"] = v
    if e is not None:
        out["ect_c"] = e
    return out

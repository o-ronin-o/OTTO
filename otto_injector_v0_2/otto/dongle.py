"""Dongle emulation: turn OTTO's per-second signals into what a given OBD logger would actually record.

Physics in simulate.py produces the car's signals. Real loggers then add their own fingerprint:
  - each signal (PID) is refreshed only every few seconds (slow PIDs: every 30-40 s on a busy ELM327),
  - values are held between refreshes,
  - values come in fixed steps (1 C for coolant, ~0.02 V or 0.1 V for voltage, 0.78% for fuel trims).

Profiles below were measured on real logs (validation/real_checks.py, fingerprint.py):
  carobd      Carloop logger on a Toyota Etios (carOBD dataset): voltage refreshed every 2 s, 0.0196 V steps
  elm327_slow ELM327 + python-OBD polling in three groups (Opel Corsa dataset): coolant / voltage every ~37 s, 0.1 V
  ideal       every signal every second (what simulate.py outputs)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# signal -> (refresh period s, step size, dead band). The dead band is how far the true value must move away from
# the shown value before the shown value changes (removes flicker between two neighbouring steps).
PROFILES = {
    "ideal": {},
    "carobd": {"v_batt": (2, 0.0196, 0.015), "ect_c": (1, 1.0, 0.8), "stft_pct": (1, 0.78125, 0.0),
               "ltft_pct": (1, 0.78125, 0.0)},
    "elm327_slow": {"v_batt": (37, 0.1, 0.0), "ect_c": (37, 1.0, 0.0), "stft_pct": (1, 0.78125, 0.0),
                    "ltft_pct": (1, 0.78125, 0.0), "maf_gs": (1, 0.01, 0.0)},
}


def _dead_band(x: np.ndarray, band: float, starts: np.ndarray) -> np.ndarray:
    y = x.copy()
    is_start = np.zeros(len(x), bool)
    is_start[starts] = True
    shown = np.nan
    for i in range(len(x)):
        if is_start[i] or not np.isfinite(shown) or abs(x[i] - shown) >= band:
            shown = x[i]
        y[i] = shown
    return y


def emulate(df: pd.DataFrame, profile: str = "carobd", trip_col: str = "trip_id", seed: int = 0) -> pd.DataFrame:
    """Return a copy of df (1 row per second) with the profile's refresh and step size applied per trip."""
    spec = PROFILES[profile]
    out = df.copy()
    rng = np.random.default_rng(seed)
    trips = out[trip_col].to_numpy() if trip_col in out else np.zeros(len(out))
    starts = np.r_[0, np.where(trips[1:] != trips[:-1])[0] + 1]
    pos = np.arange(len(out)) - np.repeat(starts, np.diff(np.r_[starts, len(out)]))
    for col, (period, step, band) in spec.items():
        if col not in out:
            continue
        x = out[col].to_numpy(float)
        if band > 0:
            x = _dead_band(x, band, starts)
        if step:
            x = np.round(x / step) * step
        if period > 1:
            phase = rng.integers(0, period, len(starts))
            ph = np.repeat(phase, np.diff(np.r_[starts, len(out)]))
            fresh = (pos + ph) % period == 0
            fresh[starts] = True
            idx = np.where(fresh, np.arange(len(x)), -1)
            idx = np.maximum.accumulate(idx)
            x = x[idx]
        out[col] = np.round(x, 4)
    return out

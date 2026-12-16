"""Stage 4 - Fault catalog and fault "life stories".

A fault is injected at its physical cause (e.g. radiator effectiveness, unmetered air),
never as a bump on one sensor. The simulator in simulate.py turns the per-second fault
level computed here into signal changes, and DTCs fire from rule-based OBD-II-style monitors,
not from the fault level directly.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# type -> (warning code it ends in, cause injected, signals it moves, where it shows)
CATALOG = {
    "thermostat_stuck_open": dict(
        dtc="P0128", cause="thermostat valve held partly open",
        signals="ect_c (slow warm-up, low running temp), fuel_lph",
        shows="cold weather, highway"),
    "cooling_degradation": dict(
        dtc="P0217", cause="radiator + fan effectiveness reduced (leak / clog / weak fan)",
        signals="ect_c (running temp creeps up, overshoots under load)",
        shows="heat, high load, traffic"),
    "battery_aging": dict(
        dtc="OTTO_BATT_WEAK", cause="12 V capacity loss + internal resistance growth",
        signals="v_batt (lower rest voltage, deeper crank dip, slower recovery)",
        shows="cold starts after short trips / long parking"),
    "alternator_weakening": dict(
        dtc="P0562", cause="regulator set-point and output current drop",
        signals="v_batt (running voltage sags, battery drains while driving)",
        shows="low RPM, high electrical load"),
    "vacuum_leak": dict(
        dtc="P0171", cause="unmetered air enters after the MAF sensor",
        signals="stft_pct/ltft_pct go positive, maf_gs reads low",
        shows="idle / low load, warm engine (closed loop)"),
    "injector_leak": dict(
        dtc="P0172", cause="unmetered fuel from a leaking injector",
        signals="stft_pct/ltft_pct go negative",
        shows="idle / low load, warm engine"),
    "slow_tire_leak": dict(
        dtc="TPMS_LOW", cause="extra air loss on one tire",
        signals="tire_*_kpa on one corner falls faster than the others",
        shows="always; worse-looking on cold mornings"),
    "ect_sensor_intermittent": dict(
        dtc="P0119", cause="coolant sensor connector going open-circuit",
        signals="ect_c drops to -40 for seconds while everything else is normal (sensor fault, not engine fault)",
        shows="random, increasingly frequent"),
    "maf_sensor_drift": dict(
        dtc="P0101", cause="contaminated MAF sensor under-reads the air (up to 30% at full severity)",
        signals="maf_gs reads low at every load, stft_pct/ltft_pct go positive at every load (unlike a vacuum leak)",
        shows="all loads; trims flat versus airflow"),
}
ORIGINAL_FAULTS = list(CATALOG)[:8]   # the eight faults of fleet-v0.2, in their original order
CONSUMABLES = {"brake_pads": dict(dtc="BRAKE_WEAR", cause="pad material worn by braking energy",
                                  signals="hidden_pad_*_mm (no sensor until the wear indicator)",
                                  shows="city driving, hills, hard braking")}


@dataclass(frozen=True)
class FaultSpec:
    """Immutable plan for one fault. Repair state lives inside the simulator, never here."""
    type: str
    onset: float          # km or days after the car's first record; may lie beyond the record
    ramp: float           # km or days from onset to full severity
    shape: str = "linear"  # linear | exp | step
    severity: float = 1.0
    clock: str = "km"     # km | days
    tire: str | None = None

    @property
    def dtc(self):
        return CATALOG[self.type]["dtc"]

    def levels(self, clock_values: np.ndarray) -> np.ndarray:
        """Fault level 0..severity for each row, from the car's km or day clock."""
        u = np.clip((clock_values - self.onset) / max(self.ramp, 1e-9), 0.0, 1.0)
        if self.shape == "exp":
            u = (np.exp(3 * u) - 1) / (np.exp(3) - 1)
        elif self.shape == "step":
            u = (clock_values >= self.onset).astype(float)
        return self.severity * u

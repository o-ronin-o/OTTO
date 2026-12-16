"""Regression check: in v0.2 mode the edited simulator must reproduce the original (git HEAD) simulator exactly.

Runs every original fault plus a healthy car in three climates through both versions and compares every output column
and every DTC event. Run from the repo root: python -m validation.regression_v02
"""
from __future__ import annotations

import os
import sys
import types


HERE = os.path.dirname(__file__)
INJ = os.path.join(HERE, "..", "otto_injector_v0_2")
sys.path[:0] = [INJ, os.path.join(INJ, "tests")]

from otto import simulate as NEW  # noqa: E402
from otto.faults import ORIGINAL_FAULTS, FaultSpec  # noqa: E402
from test_injector import STATIC, drive  # noqa: E402


def _load(name, path):
    """Load the saved original simulate.py; its package-relative imports point at today's otto package."""
    src = open(path, encoding="utf8").read().replace("from .", "from otto.")
    m = types.ModuleType(name)
    m.__file__ = path
    sys.modules[name] = m
    exec(compile(src, path, "exec"), m.__dict__)
    return m


def main() -> int:
    old = _load("simulate_v02_original", os.path.join(HERE, "logs", "simulate_v02_original.py"))
    ok = total = 0
    for oat in (-10.0, 8.0, 28.0):
        ts, tr = drive(12, dur=1500, oat=oat)
        for fault in [None] + ORIGINAL_FAULTS:
            faults = [] if fault is None else [FaultSpec(fault, 0, 0, shape="step")]
            a = old.simulate_car(ts, tr, old.car_params(7, 1, STATIC), faults, 7, False, 2e-9)
            b = NEW.simulate_car(ts, tr, NEW.car_params(7, 1, STATIC, physics="v0.2"), faults, 7, False, 2e-9)
            same = all(c in b[0] and a[0][c].equals(b[0][c]) for c in a[0].columns) and a[2].events == b[2].events
            total += 1
            ok += same
            if not same:
                print(f"DIFFERENT: fault={fault} oat={oat}")
    print(f"v0.2 regression: {ok}/{total} scenarios identical")
    return 0 if ok == total else 1


if __name__ == "__main__":
    sys.exit(main())

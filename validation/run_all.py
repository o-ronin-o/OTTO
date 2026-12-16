"""Run every OTTO validation check and write one scorecard: validation/results/SCORECARD.md

    python -m validation.run_all                       # all checks on fleet-v0.3 (and fleet-v0.2-rebuild if present)
    python -m validation.run_all --fleet output/fleet-v0.3 --quick     # skip the slow real-car tuning

Needs the external data (python -m validation.fetch_data) and a built fleet (python build_sample.py config/...).
Each step is independent: a step that cannot run (missing data) is reported as SKIPPED, not as a failure.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import os
import subprocess
import sys
import time
import traceback

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
INJ = os.path.join(ROOT, "otto_injector_v0_2")
RES = os.path.join(HERE, "results")


def step(name, fn, report):
    t0 = time.time()
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            out = fn()
        report.append((name, "OK", round(time.time() - t0), out))
    except FileNotFoundError as e:
        report.append((name, "SKIPPED", 0, f"missing input: {e}"))
    except Exception:  # noqa: BLE001
        report.append((name, "ERROR", round(time.time() - t0), traceback.format_exc(limit=3)))
    print(f"[{report[-1][1]:7s}] {name} ({report[-1][2]} s)", flush=True)


def unit_tests():
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests"], cwd=INJ, capture_output=True, text=True)
    last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-300:]
    if r.returncode:
        raise RuntimeError(last)
    return last


def regression():
    from . import regression_v02
    if regression_v02.main():
        raise RuntimeError("v0.2 output changed")
    return "v0.2 mode reproduces the original simulator exactly"


def scorecards(fleets):
    from . import fleet_checks as FC
    refs = FC.refs_from_real()
    out = []
    for f in fleets:
        s = FC.scorecard(f, refs)
        s.to_csv(os.path.join(RES, f"scorecard_{os.path.basename(f)}.csv"), index=False)
        out.append(s.assign(fleet=os.path.basename(f)))
    t = pd.concat(out)
    return t.pivot_table(index=["group", "check", "real_reference"], columns="fleet", values=["otto", "verdict"],
                         aggfunc="first")


def leakage(fleets):
    from . import leakage_check as L
    return pd.concat([L.run(f).assign(fleet=os.path.basename(f)) for f in fleets])


def anomaly(fleets):
    from . import anomaly_baseline as A
    rows = []
    for f in fleets:
        for sb in (False, True):
            rows.append(A.evaluate(f, self_baseline=sb)["summary"])
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fleet", action="append", help="fleet folder(s); default: output/fleet-v0.3 and -v0.2-rebuild")
    ap.add_argument("--quick", action="store_true", help="skip coolant tuning (about 20 min)")
    a = ap.parse_args()
    fleets = a.fleet or [os.path.join(INJ, "output", n) for n in ("fleet-v0.2-rebuild", "fleet-v0.3")]
    fleets = [f if os.path.isabs(f) else os.path.join(INJ, f) if not os.path.exists(f) else f for f in fleets]
    fleets = [f for f in fleets if os.path.exists(os.path.join(f, "vehicles.csv"))]
    os.makedirs(RES, exist_ok=True)
    sys.path.insert(0, INJ)
    report = []
    step("unit tests (injector)", unit_tests, report)
    step("v0.2 regression", regression, report)
    from . import real_checks, liu_check
    step("reference numbers from real cars", lambda: real_checks.main() and "results/real_references.md", report)
    from . import real_vs_real, texture_eval
    step("real vs real baseline (what two real cars score)", real_vs_real.main, report)
    step("fingerprint: OTTO vs real carOBD (held-out trips, copied texture)", texture_eval.main, report)
    if not a.quick:
        from . import tune_coolant
        step("coolant tuning (held-out trips)", lambda: tune_coolant.main()[0], report)
    step("LiU engine bench: leak physics + unknown-fault detector", lambda: (liu_check.main(), "results/liu_check.md")[1], report)
    if fleets:
        step("fleet scorecard vs real cars", lambda: scorecards(fleets), report)
        step("hidden-clue check (before onset)", lambda: leakage(fleets), report)
        step("anomaly-first baseline", lambda: anomaly(fleets), report)
    from . import compare_v01
    step("sample-v0.1 vs v0.2 vs v0.3 (same scorecard)", lambda: compare_v01.main()[1], report)
    lines = ["# OTTO validation scorecard", "", f"Fleets checked: {', '.join(os.path.basename(f) for f in fleets) or 'none'}", ""]
    for name, status, secs, out in report:
        lines += [f"## {name}: {status} ({secs} s)", ""]
        if isinstance(out, pd.DataFrame):
            lines += [out.to_markdown(), ""]
        elif out is not None:
            lines += ["```", str(out)[:3000], "```", ""]
    with open(os.path.join(RES, "SCORECARD.md"), "w", encoding="utf8") as f:
        f.write("\n".join(lines))
    print("written:", os.path.join(RES, "SCORECARD.md"))
    return 0 if all(s != "ERROR" for _, s, _, _ in report) else 1


if __name__ == "__main__":
    sys.exit(main())

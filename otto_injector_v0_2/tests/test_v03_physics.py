"""Tests for the evidence-based v0.3 physics (validation/02_FIXES_PLAN.md). Run: python -m pytest -q tests"""
import numpy as np
import pandas as pd

from otto.dongle import emulate
from otto.faults import FaultSpec
from otto.simulate import car_params, leak_vacuum_factor, load_test_limit_v, simulate_car
from test_injector import STATIC, drive


def run(ts, trips, faults, physics="v0.3", seed=7, **kw):
    return simulate_car(ts, trips, car_params(seed, 1, STATIC, physics=physics), faults, seed, False, 2e-9, **kw)


def full(ft):
    return [FaultSpec(ft, 0, 0, shape="step")]


def warm_trim(gen, ts, idle=True):
    m = (gen["hidden_coolant_true_c"] > 75) & ((ts["speed_kmh"] == 0) if idle else (ts["speed_kmh"] > 60))
    return float((gen.loc[m, "stft_pct"] + gen.loc[m, "ltft_pct"]).iloc[-200:].median())


def test_lean_trim_uses_measured_air():
    """Full vacuum leak = 35% of idle air. ECU sees 65%, so it must add ~54% fuel (capped at +50 by two +-25 trims)."""
    ts, tr = drive(6)
    new = warm_trim(run(ts, tr, full("vacuum_leak"))[0], ts)
    old = warm_trim(run(ts, tr, full("vacuum_leak"), physics="v0.2")[0], ts)
    assert new > 45 and old < 38


def test_leak_flow_falls_with_load():
    assert leak_vacuum_factor(20) == 1.0 and leak_vacuum_factor(50) == 1.0
    assert leak_vacuum_factor(99) < 0.25 * leak_vacuum_factor(30)   # isentropic orifice: ~35% at 97% load, ~21% at 99%
    assert all(leak_vacuum_factor(a) >= leak_vacuum_factor(b) for a, b in [(55, 70), (70, 85), (85, 99)])


def test_vacuum_leak_and_maf_drift_have_different_shapes():
    """Leak: lean mostly at idle. Dirty MAF: lean at every load. This is what lets a model tell them apart."""
    ts, tr = drive(6, speed=80.0)
    leak = run(ts, tr, full("vacuum_leak"))[0]
    maf = run(ts, tr, [FaultSpec("maf_sensor_drift", 0, 0, shape="step", severity=0.5)])[0]
    leak_gap = warm_trim(leak, ts, True) - warm_trim(leak, ts, False)
    maf_gap = warm_trim(maf, ts, True) - warm_trim(maf, ts, False)
    assert leak_gap > 15 and abs(maf_gap) < 6


def test_lean_code_needs_two_failing_trips():
    one, t1 = drive(1, dur=3000)
    two, t2 = drive(2, dur=3000)
    assert "P0171" not in run(one, t1, full("vacuum_leak"), repairs=False)[2].active
    assert "P0171" in run(two, t2, full("vacuum_leak"), repairs=False)[2].active


def test_battery_limit_follows_load_test_table():
    assert load_test_limit_v(21) == 9.6 and load_test_limit_v(-18) == 8.5
    temps = np.arange(-30, 40, 5)
    assert np.all(np.diff([load_test_limit_v(t) for t in temps]) >= 0)


def test_healthy_cold_start_is_not_a_weak_battery():
    ts, tr = drive(10, oat=-15.0, gap_h=14)
    assert "OTTO_BATT_WEAK" not in {e["code"] for e in run(ts, tr, [])[2].events}


def test_voltage_looks_like_a_real_logger():
    ts, tr = drive(4, dur=2400, oat=10.0)
    gen = run(ts, tr, [])[0]
    on = ts["rpm"] > 700
    t_in = ts.groupby("trip_id").cumcount()
    std = gen.loc[on & (t_in > 60)].groupby(ts["trip_id"])["v_batt"].std().median()
    early = gen.loc[on & t_in.between(10, 60), "v_batt"].median()
    late = gen.loc[on & (t_in > 1200), "v_batt"].median()
    shown = emulate(gen.assign(trip_id=ts["trip_id"].to_numpy()), "carobd")
    steps = np.abs(np.diff(shown.loc[on.to_numpy(), "v_batt"].to_numpy()))
    assert 0.03 < std < 0.3
    assert early > late
    assert np.mean(steps > 0.005) < 0.35     # real carOBD logger: the reading changes on ~15% of seconds


def test_dongle_refresh_and_steps():
    df = pd.DataFrame({"trip_id": [1] * 10 + [2] * 10, "v_batt": np.linspace(13.0, 14.0, 20),
                       "ect_c": np.linspace(20.0, 30.0, 20)})
    out = emulate(df, "elm327_slow")
    assert out.groupby("trip_id")["ect_c"].nunique().max() == 1     # refreshed once per 37 s: held all trip
    assert np.allclose(out["v_batt"] * 10, np.round(out["v_batt"] * 10))
    assert emulate(df, "ideal").equals(df)


def test_thermostat_code_is_timed_like_gm():
    cold, t1 = drive(6, oat=2.0, speed=45.0)
    assert "P0128" in run(cold, t1, full("thermostat_stuck_open"), repairs=False)[2].active
    assert "P0128" not in {e["code"] for e in run(cold, t1, [], repairs=False)[2].events}


def test_v02_physics_is_still_available():
    p = car_params(7, 1, STATIC, physics="v0.2")
    assert p["physics"] == "v0.2" and "v_boost" not in p and 14.0 <= p["alt_setpoint_v"] <= 14.5


def test_texture_keeps_physics_level_and_crank():
    from otto.texture import apply as apply_texture, make_chunks
    rng = np.random.default_rng(0)
    res = [np.cumsum(rng.normal(0, 0.02, 2000)) for _ in range(3)]
    bank = dict(v=np.stack(make_chunks(res, 300)), ect=np.stack(make_chunks(res, 600, 31, detrend_s=240)))
    n = 1800
    df = pd.DataFrame(dict(trip_id=1, rpm=np.r_[0.0, np.full(n - 1, 1500.0)], v_batt=np.r_[10.5, np.full(n - 1, 14.0)],
                           ect_c=np.r_[np.linspace(20, 69, 600), np.full(n - 600, 88.0)]))
    out = apply_texture(df, bank, seed=3)
    assert out["v_batt"].iloc[0] == 10.5                                  # crank dip untouched
    assert abs(out["v_batt"].iloc[1:].median() - 14.0) < 0.05             # the physics keeps the level
    assert out["v_batt"].iloc[1:].std() > 0.005
    assert np.allclose(out["ect_c"].iloc[:600], df["ect_c"].iloc[:600])  # no hunting before the thermostat works

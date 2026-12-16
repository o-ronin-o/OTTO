"""Invariants of the fault injector, on designed synthetic drive cycles. Run: python -m pytest -q tests"""
import numpy as np
import pandas as pd
import pytest

from otto import allocate as A
from otto import labels as LB
from otto.faults import CATALOG, FaultSpec
from otto.simulate import car_params, simulate_car

SIGNALS = ["ect_c", "v_batt", "stft_pct", "ltft_pct", "maf_gs", "load_pct", "fuel_lph",
           "tire_fl_kpa", "tire_fr_kpa", "tire_rl_kpa", "tire_rr_kpa", "_logger_glitch"]
STATIC = pd.Series(dict(displacement_l=2.0, weight_lb=3500))


def drive(n_trips=30, dur=1500, oat=-3.0, gap_h=20, speed=50.0, idle_maf=3.0, derived=False, fuel=None):
    rows, trips, t, prev = [], [], pd.Timestamp("2017-11-01"), None
    for k in range(n_trips):
        v = np.clip(speed + 0.6 * speed * np.sin(np.arange(dur) / 90), 0, None)
        v[(np.arange(dur) % 300) < 90] = 0
        maf = np.where(v == 0, idle_maf, 4 + v * 0.25)
        rows.append(pd.DataFrame(dict(
            veh_id=1, trip_id=f"1_{k}", timestamp=t + pd.to_timedelta(np.arange(dur), unit="s"), speed_kmh=v,
            rpm=np.where(v == 0, 750, 1000 + v * 18), load_pct=maf * 2, maf_gs=maf, fuel_lph=maf / 14.7 / 745 * 3600 if fuel is None else fuel,
            oat_c=oat, stft_pct=np.nan, ltft_pct=np.nan)))
        trips.append(dict(trip_id=f"1_{k}", parked_before_s=None if prev is None else (t - prev).total_seconds(),
                          maf_source="derived_rpm_load" if derived else "ved",
                          fuel_source="derived_maf" if derived else "ved"))
        prev = t + pd.Timedelta(seconds=dur)
        t = prev + pd.Timedelta(hours=gap_h)
    return pd.concat(rows, ignore_index=True), pd.DataFrame(trips)


def run(ts, trips, faults, seed=7, **kw):
    return simulate_car(ts, trips, car_params(seed, 1, STATIC), faults, seed, False, 2e-9, **kw)


def full(ft):
    return FaultSpec(ft, 0, 0, shape="step", tire="rl" if ft == "slow_tire_leak" else None)


def labelled(ts, gen, faults, lat):
    car = pd.concat([ts[["veh_id", "timestamp"]], gen], axis=1)
    eps = LB.episodes(car, faults, lat.events)
    return eps, LB.time_to_dtc(car, eps)


@pytest.mark.parametrize("ft", list(CATALOG))
def test_zero_severity_equals_healthy_twin(ft):
    ts, tr = drive(6)
    twin = run(ts, tr, [])[0]
    zero = run(ts, tr, [FaultSpec(ft, 0, 1, severity=0.0, tire="rl")])[0]
    pd.testing.assert_frame_equal(twin, zero)


def test_rerun_is_identical():
    ts, tr = drive()
    spec = [FaultSpec("vacuum_leak", 20, 100)]
    a, b = run(ts, tr, spec), run(ts, tr, spec)
    pd.testing.assert_frame_equal(a[0], b[0])
    assert a[2].events == b[2].events


def test_identical_before_onset_and_fault_stays_in_its_subsystem():
    ts, tr = drive(10)
    twin = run(ts, tr, [])[0]
    gen = run(ts, tr, [FaultSpec("ect_sensor_intermittent", 150, 50)], repairs=False)[0]
    first = int(np.argmax(gen["fault_level"].to_numpy() > 0))
    assert first > 0
    pd.testing.assert_frame_equal(twin.iloc[:first][SIGNALS], gen.iloc[:first][SIGNALS])
    others = [s for s in SIGNALS if s != "ect_c"]
    pd.testing.assert_frame_equal(twin[others], gen[others])


CYCLES = {
    "thermostat_stuck_open": dict(oat=-6.0, speed=45.0),
    "cooling_degradation": dict(oat=38.0, speed=25.0, fuel=10.0),
    "battery_aging": dict(oat=-18.0, dur=900),
    "alternator_weakening": dict(),
    "vacuum_leak": dict(),
    "injector_leak": dict(),
    "slow_tire_leak": dict(),
    "ect_sensor_intermittent": dict(),
    "maf_sensor_drift": dict(),
}


@pytest.mark.parametrize("ft", list(CATALOG))
def test_every_code_can_fire(ft):
    ts, tr = drive(**CYCLES[ft])
    lat = run(ts, tr, [full(ft)], repairs=False)[2]
    assert any(e["code"] == CATALOG[ft]["dtc"] and e["event"] == "dtc_set" for e in lat.events)


@pytest.mark.parametrize("idle_maf", [2.0, 6.0, 12.0])
@pytest.mark.parametrize("ft", ["vacuum_leak", "injector_leak"])
def test_leak_codes_fire_for_any_engine_size(ft, idle_maf):
    ts, tr = drive(6, idle_maf=idle_maf)
    assert CATALOG[ft]["dtc"] in run(ts, tr, [full(ft)], repairs=False)[2].active


def test_battery_code_self_clears():
    cold, t1 = drive(8, dur=300, oat=-20.0, gap_h=24 * 30)
    warm, t2 = drive(8, dur=1800, oat=25.0)
    shift = cold["timestamp"].iloc[-1] - warm["timestamp"].iloc[0] + pd.Timedelta(days=2)
    warm["timestamp"] += shift
    warm["trip_id"] += "b"
    t2["trip_id"] += "b"
    t2.loc[0, "parked_before_s"] = 2 * 86400
    ts, tr = pd.concat([cold, warm], ignore_index=True), pd.concat([t1, t2], ignore_index=True)
    # v0.3 counts standby drain for at most 4 days of a gap (VED gaps are mostly logger-off time), so the low charge
    # of a long-parked car is given directly here
    p = car_params(7, 1, STATIC)
    p["soc_start"] = 0.15
    lat = simulate_car(ts, tr, p, [], 7, False, 2e-9, repairs=False)[2]
    assert any(e["code"] == "OTTO_BATT_WEAK" for e in lat.events)
    assert "OTTO_BATT_WEAK" not in lat.active


def test_code_before_onset_is_masked_not_zero():
    car = pd.DataFrame(dict(veh_id=1, timestamp=pd.date_range("2017-11-01", periods=100, freq="D"),
                            odo_km=np.arange(100) * 10.0, fault_type=["none"] * 50 + ["slow_tire_leak"] * 50,
                            fault_level=[0.0] * 50 + [0.5] * 50))
    f = [FaultSpec("slow_tire_leak", 50, 10, clock="days", tire="rl")]
    ev = lambda d, kind: dict(code="TPMS_LOW", event=kind, timestamp=car.timestamp[d], odo_km=d * 10.0)
    for events, outcome in [([ev(10, "dtc_set")], "masked"),
                            ([ev(10, "dtc_set"), ev(20, "dtc_cleared")], "censored"),
                            ([ev(10, "dtc_set"), ev(20, "dtc_cleared"), ev(70, "dtc_set")], "event")]:
        eps = LB.episodes(car, f, events)
        lab = LB.time_to_dtc(car, eps).iloc[50:]
        assert eps[0]["outcome"] == outcome
        if outcome == "masked":
            assert lab.km_to_dtc.isna().all() and lab.dtc_masked.all()
        elif outcome == "censored":
            assert lab.dtc_censored.all() and lab.km_to_censor.iloc[0] == 490
        else:
            assert lab.km_to_dtc.iloc[0] == 200 and lab.post_dtc.sum() == 30


def test_end_to_end_labels_never_zero_before_code():
    ts, tr = drive()
    f = [FaultSpec("vacuum_leak", 50, 150)]
    gen, _, lat = run(ts, tr, f)
    eps, lab = labelled(ts, gen, f, lat)
    assert eps[0]["outcome"] == "event"
    assert (lab.loc[(gen.fault_level > 0) & (lab.post_dtc == 0), "days_to_dtc"] > 0).all()


def test_derived_signals_keep_their_identity_under_vacuum_leak():
    ts, tr = drive(3, derived=True)
    gen = run(ts, tr, [full("vacuum_leak")])[0]
    assert (gen.maf_gs < ts.maf_gs - 0.5).all()
    np.testing.assert_allclose(gen.load_pct / gen.maf_gs, 2.0, rtol=0.01)
    np.testing.assert_allclose(gen.fuel_lph / gen.maf_gs, 3600 / 14.7 / 745, rtol=0.01)


def test_real_trims_are_kept_when_open_loop():
    ts, tr = drive(2)
    ts["stft_pct"], ts["ltft_pct"] = 3.0, -2.0
    gen = simulate_car(ts, tr, car_params(7, 1, STATIC), [], 7, True, 2e-9)[0]
    assert (gen.stft_pct == 3.0).all() and (gen.ltft_pct == -2.0).all()


@pytest.mark.parametrize("n", [12, 60, 148, 264])
def test_allocation_is_balanced(n):
    r = np.random.default_rng(n)
    cov = pd.DataFrame(dict(veh_id=range(n), drive_hours=r.random(n), highway_frac=r.random(n),
                            mean_oat_c=r.random(n), trims_real=r.random(n) < 0.15))
    plan = A.allocate(cov, 0.3, 5, 42)
    c = plan.condition.value_counts()
    assert c["none"] == round(0.3 * n)
    assert c.drop("none").max() - c.drop("none").min() <= 1
    table = pd.crosstab(plan.condition, plan.fold)
    assert (table.max(axis=1) - table.min(axis=1)).max() <= 1
    pd.testing.assert_frame_equal(plan, A.allocate(cov, 0.3, 5, 42))

"""Stages 2-4 - Fill missing signals with physics models and inject faults at their cause.

One pass per car, second by second, carrying state across trips and parked periods:
  coolant thermal model   -> ect_c            (thermostat, radiator, fan; fuel power as heat input)
  12 V battery/alternator -> v_batt           (state of charge, crank dip, charge acceptance)
  tires (gas law + leaks) -> tire_*_kpa       (temperature-corrected, slow natural loss, top-ups)
  brake pads              -> hidden_pad_*_mm  (wear proportional to braking energy)
  fuel trims              -> stft/ltft        (closed-loop ECU compensation of lean/rich faults)

Model parameters are physically plausible defaults. In the full pipeline the coolant and
battery models get a learned residual fitted on KIT / Opel OBD logs (see README, TODO).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .faults import CATALOG, FaultSpec
from .harmonize import GASOLINE_AFR, GASOLINE_DENSITY_G_PER_L

FUEL_LHV_W_PER_LPH = 8900.0      # 1 L/h of gasoline ~ 8.9 kW chemical power
TIRE_NATURAL_LOSS_KPA_DAY = 0.27  # ~8 kPa (1.2 psi) per month
TIRE_LEAK_KPA_DAY = 12.0          # extra loss at full slow-leak severity
TIRES = ["fl", "fr", "rl", "rr"]
LEAK_FRAC_OF_IDLE = 0.35   # a full-severity leak adds 35 % of this engine's idle air (or fuel)
ALT_OUTPUT_LOSS = 0.97     # share of alternator current lost at full severity
CLEAR_AFTER_PASSES = 3     # consecutive qualifying trips without a detection that clear a code
REPAIR_PROB = {"alternator_weakening": 1.0}   # a dead alternator cannot be ignored; others 0.5
STREAMS = ["params", "init", "trim", "drift", "volt", "sensor", "glitch", "service", "repair", "vjump", "tires"]
PHYSICS_VERSIONS = ("v0.2", "v0.3")   # v0.3 = fixes from validation/02_FIXES_PLAN.md; v0.2 = original behaviour

# v0.3 evidence-based constants (sources in validation/FINAL_REPORT.md)
COOLING_LOSS_MAX = {"v0.2": 0.65, "v0.3": 0.85}   # share of radiator + fan effect lost at full cooling fault
THERMOSTAT_STUCK_OPENING = {"v0.2": 0.5, "v0.3": 0.8}   # valve opening held at full thermostat fault (v0.2 too weak for the GM timed test)
LEAN_TRIM_LIMIT, RICH_TRIM_LIMIT = 29.0, -28.0      # GM P0171 / P0172: filtered long-term trim metric 1.29 / 0.72
TRIM_FAIL_SECONDS = 35                              # GM: >35 s of closed-loop data per trip before a decision
# GM P0128 (13OBDG03 supporting tables): time limit (s of driving with airflow >= 11 g/s) vs coolant at start
P0128_X = [-40, -28, -16, -4, 8, 20, 32, 44, 56, 68, 80]
P0128_PRIMARY = [1002, 1002, 1002, 1002, 1002, 938, 898, 836, 757, 639, 436]    # intake air 10..65 C, target thermostat-11
P0128_ALTERNATE = [716, 716, 716, 658, 599, 543, 491, 440, 304, 54, 0]          # intake air -7..10 C, target thermostat-31
# battery load test (half CCA, 15 s): minimum voltage vs battery temperature
LOAD_TEST_T = [-18, -12, -7, -1, 4, 10, 16, 21]
LOAD_TEST_V = [8.5, 8.7, 8.9, 9.1, 9.3, 9.4, 9.5, 9.6]
V_JUMP_PROB, V_JUMP_KEEP, V_JUMP_SD = 0.10, 0.6, 0.08   # electrical loads switching: jump chance per s, memory, size (V)
V_REG_MAX = 15.0
V_BOOST_TRIP_SD, V_LEVEL_TRIP_SD = 0.6, 0.06   # per-trip spread of the start boost (log) and level (V)
V_SLOW_SD, V_SLOW_TAU_S, V_FAST_SD = 0.08, 900.0, 0.006  # tuned on carOBD (validation/fingerprint.py)   # slow drift and per-second noise (V)
CHARGE_ACCEPT = {"v0.2": 0.25, "v0.3": 0.40}   # charge current per Ah x (1 - charge): v0.3 = 0.2 C at half charge (lead-acid)
PARK_DRAIN_MAX_S = 4 * 86400.0   # v0.3: standby drain counted for at most 4 days of a logging gap
MAF_DRIFT_MAX = 0.30    # MAF under-read at full maf_sensor_drift (LiU bench used 5-15%; dirty MAFs read 10-30% low)
MAF_RATIONALITY = 0.18  # P0101: filtered |MAF / modelled air - 1| beyond this for 60 s on 2 trips


def stream(seed: int, veh: int, name: str) -> np.random.Generator:
    """Independent random stream per (seed, car, purpose), so a fault never shifts another subsystem's noise."""
    return np.random.default_rng([seed, veh, STREAMS.index(name)])


def idle_flows(ts: pd.DataFrame) -> tuple[float, float]:
    """This engine's typical idle air (g/s) and fuel (L/h), from its own healthy driving."""
    idle = (ts["speed_kmh"] < 1) & ts["rpm"].between(500, 1100)
    if idle.sum() < 60:
        idle = ts["rpm"] > 300
    maf = float(ts.loc[idle, "maf_gs"].median())
    fuel = float(ts.loc[idle, "fuel_lph"].median())
    maf = maf if np.isfinite(maf) and maf > 0.5 else 3.0
    fuel = fuel if np.isfinite(fuel) and fuel > 0.2 else maf / GASOLINE_AFR / GASOLINE_DENSITY_G_PER_L * 3600
    return maf, fuel


def low_charge_drop_v(soc: float) -> float:
    """Extra terminal-voltage collapse of a deeply discharged lead-acid battery under load (uncalibrated)."""
    return 1.5 * max(0.0, (0.4 - soc) / 0.4) ** 2


def load_test_limit_v(temp_c: float) -> float:
    """Temperature-adjusted minimum cranking voltage of a healthy battery (industry load-test table)."""
    return float(np.interp(temp_c, LOAD_TEST_T, LOAD_TEST_V))


def leak_vacuum_factor(load_pct: float) -> float:
    """Flow through a fixed hole into the intake, relative to its idle (choked) flow.

    Manifold / outside pressure ratio is approximated by calculated load. Below 0.528 the flow is choked and does
    not depend on vacuum; above it the flow falls to zero at full load (isentropic orifice equation, gamma 1.4).
    """
    pr = min(1.0, max(0.2, load_pct / 100.0))
    if pr <= 0.528:
        return 1.0
    return math.sqrt(max(0.0, pr ** (2 / 1.4) - pr ** (2.4 / 1.4))) / 0.2585


def car_params(seed: int, veh: int, static_row: pd.Series, physics: str = "v0.3") -> dict:
    if physics not in PHYSICS_VERSIONS:
        raise ValueError(f"physics must be one of {PHYSICS_VERSIONS}")
    rng = stream(seed, veh, "params")
    disp = float(static_row.get("displacement_l") or 2.0)
    if not np.isfinite(disp):
        disp = 2.0
    weight_lb = static_row.get("weight_lb")
    mass = (float(weight_lb) if pd.notna(weight_lb) else 3500.0) * 0.4536 + 80.0
    cap = (50.0 if disp < 2.0 else 60.0 if disp < 3.2 else 70.0) * rng.uniform(0.9, 1.1)
    p = dict(
        displacement_l=disp, mass_kg=round(mass, 1),
        # coolant
        thermostat_c=round(rng.uniform(86, 92), 1), thermostat_band_c=6.0,
        thermal_mass_j_per_k=15e3 + 12e3 * disp, heat_to_coolant_frac=round(rng.uniform(0.28, 0.33), 3),
        k_closed_w_per_k=25.0, k_radiator_w_per_k=260.0 + 90.0 * disp, k_fan_w_per_k=250.0,
        # 12 V
        batt_capacity_ah=round(cap, 1), batt_health_start=round(rng.uniform(0.88, 1.0), 3),
        batt_r_new_ohm=0.007, alt_setpoint_v=round(rng.uniform(14.0, 14.5), 2),
        parked_drain_a=round(rng.uniform(0.02, 0.04), 3), soc_start=round(rng.uniform(0.75, 0.9), 3),
        # tires
        tire_placard_kpa=round(rng.uniform(220, 250), 0),
        # brakes
        pad_front_mm=round(rng.uniform(5.0, 11.0), 2), pad_rear_mm=round(rng.uniform(5.0, 9.0), 2),
        pad_wear_factor=round(rng.uniform(0.8, 1.2), 3),
        # misc
        odometer_start_km=round(rng.uniform(15000, 140000), 0),
        ltft_base_pct=round(rng.normal(0, 2.5), 2),
    )
    p["physics"] = physics
    if physics == "v0.3":
        # drawn after every v0.2 parameter, so the shared parameters keep their values in both versions
        p.update(
            alt_setpoint_v=round(rng.uniform(13.55, 14.25), 2),    # real cars: 13.6-14.2 V running median
            v_temp_coef=round(rng.uniform(-0.016, -0.006), 4),     # real cars: -0.010 and -0.015 V per C
            v_boost=round(rng.uniform(0.05, 0.65), 3),             # higher just after the start (real: 0.1-0.6 V)
            v_boost_tau_s=round(rng.uniform(300, 900), 0),
            careful_owner=bool(rng.random() < 0.35),               # checks tyre pressure without waiting for the light
            topup_every_days=round(rng.uniform(25, 60), 1),
            ecu_air_model_bias=round(rng.normal(0, 0.04), 4),      # error of the ECU's own airflow model (for P0101)
            v_noise_scale=round(float(np.exp(rng.normal(0, 0.35))), 3))  # some cars' voltage is busier than others
        # coolant, fitted on real cold starts (validation/tune_coolant.py): real cars run 81-96 C (carOBD 87, Opel 96,
        # Kia 84, Levin 81-91, Brazil 88-89) and warm up like a heat share of about 0.26-0.28
        p.update(thermostat_c=round(rng.uniform(82, 96), 1), heat_to_coolant_frac=round(rng.uniform(0.25, 0.31), 3))
    return p


def brake_power_w(speed_kmh: np.ndarray, trip_ids: np.ndarray, mass: float) -> np.ndarray:
    """Power going into the friction brakes, from deceleration beyond coasting losses."""
    v = pd.Series(speed_kmh / 3.6).rolling(3, center=True, min_periods=1).mean().to_numpy()
    decel = np.zeros_like(v)
    decel[1:] = v[:-1] - v[1:]
    decel[1:][trip_ids[1:] != trip_ids[:-1]] = 0.0
    coast = 0.3 + 0.00035 * v ** 2          # rolling + aero + engine braking (m/s^2)
    return mass * v * np.clip(decel - coast, 0, None)


class Latches:
    """Active warning codes and the event log."""

    def __init__(self, veh_id):
        self.active, self.passes, self.events, self.veh_id, self.text = {}, {}, [], veh_id, ""

    def log(self, ts, odo, event, code, source):
        self.events.append(dict(veh_id=self.veh_id, timestamp=ts, odo_km=round(odo, 2),
                                event=event, code=code, source=source))

    def set(self, code, ts, odo, source):
        self.passes[code] = 0
        if code not in self.active:
            self.active[code] = ts
            self.text = "|".join(sorted(self.active))
            self.log(ts, odo, "dtc_set", code, source)
            return True
        return False

    def clear(self, code, ts, odo, reason):
        if code in self.active:
            del self.active[code]
            self.text = "|".join(sorted(self.active))
            self.log(ts, odo, "dtc_cleared", code, reason)

    def end_trip(self, code, qualified, failed, ts, odo):
        """Self-clear after enough consecutive trips where the monitor ran and found nothing."""
        if code not in self.active:
            return
        if failed:
            self.passes[code] = 0
        elif qualified:
            self.passes[code] += 1
            if self.passes[code] >= CLEAR_AFTER_PASSES:
                self.clear(code, ts, odo, "passing_trips")


def simulate_car(ts: pd.DataFrame, trips: pd.DataFrame, p: dict, faults: list[FaultSpec],
                 seed: int, trims_real: bool, pad_wear_k: float, repairs: bool = True):
    """Return (per-second generated columns, per-trip summary, event log) for one car.

    Same inputs give the same output. With faults=[] this is the car's healthy twin: all noise is identical.
    """
    n = len(ts)
    veh = int(ts["veh_id"].iloc[0])
    speed = ts["speed_kmh"].to_numpy(float)
    rpm = ts["rpm"].to_numpy(float)
    maf = ts["maf_gs"].to_numpy(float)
    fuel = ts["fuel_lph"].to_numpy(float)
    oat = ts["oat_c"].to_numpy(float)
    stft_src = ts["stft_pct"].to_numpy(float)
    ltft_src = ts["ltft_pct"].to_numpy(float)
    tstamp = ts["timestamp"].to_numpy()
    trip_arr = ts["trip_id"].to_numpy()

    load = ts["load_pct"].to_numpy(float)
    odo = p["odometer_start_km"] + np.cumsum(speed) / 3600.0
    days = (ts["timestamp"] - ts["timestamp"].iloc[0]).dt.total_seconds().to_numpy() / 86400.0
    by_type = {f.type: f for f in faults}
    if len(by_type) != len(faults):
        raise ValueError("at most one fault of each type per car")
    lev = {ft: np.zeros(n) for ft in CATALOG}
    for f in faults:
        lev[f.type] = f.levels(odo - odo[0] if f.clock == "km" else days)
    leak_tire = by_type["slow_tire_leak"].tire if "slow_tire_leak" in by_type else None
    idle_maf, idle_fuel = idle_flows(ts)

    # ---- all randomness is drawn up front, indexed by second or by trip ----
    n_trips = len(trips)
    r = {name: stream(seed, veh, name) for name in STREAMS[1:]}
    z_trim, z_volt = r["trim"].standard_normal(n), r["volt"].standard_normal(n)
    z_drift = r["drift"].standard_normal(n_trips)
    u_sensor, len_sensor = r["sensor"].random(n), r["sensor"].integers(1, 5, n)
    u_glitch, len_glitch = r["glitch"].random(n), r["glitch"].integers(1, 4, n)
    u_service = r["service"].random((n_trips, 8))      # delays and decisions for events set in that trip
    u_refill = r["service"].random((n_trips, 4))       # pressures if serviced before that trip
    u_pads = r["service"].random((n_trips, 2))
    u_repair = r["repair"].random((len(CATALOG), 2))   # (repair at all?, delay) per fault type
    v3 = p.get("physics", "v0.2") == "v0.3"
    u_vjump, z_vjump, z_vslow = r["vjump"].random(n), r["vjump"].standard_normal(n), r["vjump"].standard_normal(n)
    u_tirecheck = r["tires"].random(n_trips)
    z_vtrip = r["vjump"].standard_normal((n_trips, 2))   # v0.3: per-trip start boost and electrical-load level

    pb = brake_power_w(speed, trip_arr, p["mass_kg"])

    out = {k: np.empty(n) for k in ["ect_c", "v_batt", "stft_pct", "ltft_pct", "maf_gs",
                                     "tire_fl_kpa", "tire_fr_kpa", "tire_rl_kpa", "tire_rr_kpa",
                                     "hidden_coolant_true_c", "hidden_batt_soc", "hidden_batt_health",
                                     "hidden_pad_front_mm", "hidden_pad_rear_mm", "load_pct", "fuel_lph"]}
    out_dtc = np.empty(n, dtype=object)
    out_sensor = np.zeros(n, dtype=np.int8)
    out_nuis = np.zeros(n, dtype=np.int8)
    out_glitch = np.zeros(n, dtype=np.int8)
    out_maint = np.empty(n, dtype=object)
    out_maint[:] = ""

    # ---- state ----
    T = None
    soc = p["soc_start"]
    batt_h = p["batt_health_start"]
    placard = p["tire_placard_kpa"]
    u_init = r["init"].random(4)
    tire_n = {t: placard + 101.3 - 12 * u_init[k] for k, t in enumerate(TIRES)}   # absolute kPa referenced to 20 C
    tire_heat = 0.0
    pad_f, pad_r = p["pad_front_mm"], p["pad_rear_mm"]
    ltft_cell = {"idle": 0.0, "offidle": 0.0}
    stft_noise = 0.0
    ltft_drift = 0.0
    fan_on = False
    tpms_low_count = 0
    repair_decided = set()
    p0128_streak = 0
    trim_streak = {"P0171": 0, "P0172": 0}         # v0.3: consecutive failing trips (GM 2-trip rule)
    maf_streak = 0
    v_level, v_slow = 0.0, 0.0                     # v0.3: voltage jumps and slow drift
    a_vslow = math.exp(-1 / V_SLOW_TAU_S)
    next_topup_day = p.get("topup_every_days", 1e9) * (0.3 + 0.7 * u_tirecheck[0]) if v3 else 1e9
    scheduled = []          # (timestamp, action, payload)
    lat = Latches(veh)
    trip_rows = []

    trip_index = trips.set_index("trip_id")
    idx_by_trip = ts.groupby("trip_id", sort=False).indices
    for k_trip, trip_id in enumerate(trips["trip_id"]):
        rows = idx_by_trip[trip_id]
        i0 = rows[0]
        tr = trip_index.loc[trip_id]
        parked = tr["parked_before_s"] if pd.notna(tr["parked_before_s"]) else 8 * 3600.0
        Ta0 = oat[i0]
        start_ts = tstamp[i0]

        # ---- parked period ----
        T = Ta0 if T is None else Ta0 + (T - Ta0) * math.exp(-parked / (1.8 * 3600))
        tire_heat *= math.exp(-parked / 2400.0)
        # v0.3: a long gap in a VED log mostly means the logger was off, not that the car stood still (VED cars log
        # about 12-25 h of driving a year). Standby drain is only counted for the first PARK_DRAIN_MAX_S of a gap.
        drain_s = min(parked, PARK_DRAIN_MAX_S) if v3 else parked
        soc = max(0.02, soc - p["parked_drain_a"] * drain_s / 3600.0 / (p["batt_capacity_ah"] * batt_h))
        for t in TIRES:
            leak = TIRE_LEAK_KPA_DAY * lev["slow_tire_leak"][i0] if t == leak_tire else 0.0
            tire_n[t] -= (TIRE_NATURAL_LOSS_KPA_DAY + leak) * parked / 86400.0
        ltft_drift += 0.15 * z_drift[k_trip]

        # v0.3: some owners check tyres regularly, without waiting for the warning light
        if v3 and p.get("careful_owner") and days[i0] >= next_topup_day:
            scheduled.append((start_ts, "tires_topped_up", None))
            next_topup_day = days[i0] + p["topup_every_days"] * (0.7 + 0.6 * u_tirecheck[k_trip])

        # ---- maintenance that happened while parked ----
        maint = []
        for ev in [e for e in scheduled if e[0] <= start_ts]:
            scheduled.remove(ev)
            _, action, payload = ev
            if action in ("tires_topped_up", "tire_repaired"):
                for k, t in enumerate(TIRES):
                    tire_n[t] = placard + 101.3 - 3 + 8 * u_refill[k_trip, k]
                if action == "tire_repaired":
                    lev["slow_tire_leak"][i0:] = 0.0
                lat.clear("TPMS_LOW", start_ts, odo[i0], action)
            elif action in ("battery_replaced", "battery_recharged"):
                if action == "battery_replaced":
                    lev["battery_aging"][i0:] = 0.0
                    batt_h = 1.0
                soc = 0.95
                lat.clear("OTTO_BATT_WEAK", start_ts, odo[i0], action)
            elif action == "brake_pads_replaced":
                pad_f, pad_r = 10.5 + 1.5 * u_pads[k_trip, 0], 8.5 + 1.5 * u_pads[k_trip, 1]
                lat.clear("BRAKE_WEAR", start_ts, odo[i0], action)
            elif action == "repair":
                lev[payload][i0:] = 0.0
                if payload == "alternator_weakening":
                    soc = 0.9
                lat.clear(CATALOG[payload]["dtc"], start_ts, odo[i0], f"repaired_{payload}")
            label = action if action != "repair" else f"repair_{payload}"
            lat.log(start_ts, odo[i0], "maintenance", label, "scheduled")
            maint.append(label)
        out_maint[i0] = "|".join(maint)

        # ---- engine start: rest voltage and crank dip ----
        if lev["battery_aging"][i0] > 0:
            batt_h = p["batt_health_start"] - (p["batt_health_start"] - 0.30) * lev["battery_aging"][i0]
        f_temp = min(1.0, max(0.6, 1 + 0.008 * (Ta0 - 25)))
        # bigger batteries have lower internal resistance; resistance grows with age and cold
        R = p["batt_r_new_ohm"] * (55.0 / p["batt_capacity_ah"]) * (1 + 2.0 * (1 - batt_h)) * (1 + 0.6 * (1 - f_temp))
        ocv = 11.9 + 0.75 * soc
        i_crank = (140 + 3 * max(0.0, 15 - Ta0)) * math.sqrt(p["displacement_l"] / 2.0)
        v_crank = ocv - i_crank * R - 0.35 * (1 - soc)
        if v3:
            v_crank -= low_charge_drop_v(soc)   # a deeply discharged battery collapses under the starter load too
        v_rest = ocv
        soc -= i_crank * 1.2 / 3600 / (p["batt_capacity_ah"] * batt_h)
        crank_limit = load_test_limit_v(Ta0) if v3 else 9.6
        crank_failed = v_crank < crank_limit
        if crank_failed and lat.set("OTTO_BATT_WEAK", start_ts, odo[i0], f"crank_voltage<{crank_limit:.1f}V") and repairs \
                and not any(e[1].startswith("battery_") for e in scheduled):
            # the owner reacts to the warning; whether the battery was really worn only decides replace vs recharge
            replace = lev["battery_aging"][i0] > 0 and u_service[k_trip, 0] < 0.7
            delay = 3 + 9 * u_service[k_trip, 1] if replace else 1 + 6 * u_service[k_trip, 1]
            scheduled.append((start_ts + pd.Timedelta(days=float(delay)),
                              "battery_replaced" if replace else "battery_recharged", None))

        # ---- per-second loop ----
        sensor_episodes, dropout_left, p0217_s, p0171_s, p0172_s, p0562_s = 0, 0, 0, 0, 0, 0
        glitch_left = 0
        max_T, idle_closed_s = -99.0, 0
        hit = {"P0217": False, "P0171": False, "P0172": False, "P0562": False, "P0101": False}
        tire_min_frac = 9.0
        trim_filt, trim_acc = 0.0, {"P0171": 0, "P0172": 0}
        maf_err_filt, maf_acc, maf_ran = 0.0, 0, 0
        # v0.3 GM-style thermostat test: enabled on a soaked engine, timed by driving with airflow >= 11 g/s
        ect0 = T
        t_stat = Ta0 >= -7 and parked >= 3600 and ect0 <= (74.5 if Ta0 >= 10 else 54.5)
        t_target = p["thermostat_c"] - (11.0 if Ta0 >= 10 else 31.0)
        t_limit = float(np.interp(ect0, P0128_X, P0128_PRIMARY if Ta0 >= 10 else P0128_ALTERNATE))
        t_air_s, t_result = 0, None          # None = test not finished this trip; True = passed; False = failed
        maf_derived = tr.get("maf_source") == "derived_rpm_load"
        if v3:
            # real trips of one car differ: the start boost depends on how much charge the start took and how long
            # the car stood; lights, fan, heater and A/C shift the level (carOBD: boost 0-0.6 V from trip to trip)
            trip_boost = p["v_boost"] * math.exp(V_BOOST_TRIP_SD * z_vtrip[k_trip, 0] - V_BOOST_TRIP_SD ** 2 / 2)
            trip_level = V_LEVEL_TRIP_SD * z_vtrip[k_trip, 1]
        fuel_derived = tr.get("fuel_source") == "derived_maf"
        for i in rows:
            v_kmh = speed[i]
            Ta = oat[i]
            # coolant
            L_th, L_cd = lev["thermostat_stuck_open"][i], lev["cooling_degradation"][i]
            Q = fuel[i] * FUEL_LHV_W_PER_LPH * p["heat_to_coolant_frac"] if rpm[i] > 300 else 0.0
            opening = min(1.0, max(0.0, (T - p["thermostat_c"]) / p["thermostat_band_c"]))
            opening = max(opening, THERMOSTAT_STUCK_OPENING[p.get("physics", "v0.2")] * L_th)
            spd = 0.35 + 0.65 * min(v_kmh, 100.0) / 100.0
            if T > p["thermostat_c"] + 10:
                fan_on = True
            elif T < p["thermostat_c"] + 6:
                fan_on = False
            cool = 1 - COOLING_LOSS_MAX[p.get("physics", "v0.2")] * L_cd
            k = p["k_closed_w_per_k"] + opening * p["k_radiator_w_per_k"] * spd * cool + (p["k_fan_w_per_k"] * cool if fan_on else 0.0)
            T += (Q - k * (T - Ta)) / p["thermal_mass_j_per_k"]
            max_T = max(max_T, T)
            if v3 and t_stat and t_result is None:
                if T >= t_target:
                    t_result = True
                else:
                    t_air_s += maf[i] >= 11.0
                    if t_air_s >= t_limit:
                        t_result = False
            p0217_s = p0217_s + 1 if T > 113 else 0
            if p0217_s >= 10:
                hit["P0217"] = True
                lat.set("P0217", tstamp[i], odo[i], "coolant>113C")

            # fuel trims (closed loop once the engine is warm)
            closed = T > 70 and rpm[i] > 400
            maf_true = maf[i]
            leak_gs = LEAK_FRAC_OF_IDLE * idle_maf * lev["vacuum_leak"][i]
            inj_lph = LEAK_FRAC_OF_IDLE * idle_fuel * lev["injector_leak"][i]
            drift = MAF_DRIFT_MAX * lev["maf_sensor_drift"][i]
            if v3:
                # the hole passes less air as the throttle opens; the ECU only knows the air the MAF measured
                leak_gs *= leak_vacuum_factor(load[i])
                base = max(maf_true, idle_maf)
                needed = 100 * (base / max((base - leak_gs) * (1 - drift), 0.1) - 1) - 100 * inj_lph / max(fuel[i], idle_fuel)
            else:
                needed = 100 * (leak_gs / max(maf_true, idle_maf) - inj_lph / max(fuel[i], idle_fuel))
            cell = "idle" if maf_true < 2 * idle_maf else "offidle"
            idle_closed_s += closed and cell == "idle"
            stft_noise = 0.9 * stft_noise + 0.9 * z_trim[i]
            real = trims_real and not np.isnan(stft_src[i]) and not np.isnan(ltft_src[i])
            ltft_base = ltft_src[i] if real else p["ltft_base_pct"] + ltft_drift
            if closed:
                ltft_cell[cell] += (needed - ltft_cell[cell]) / 180.0
            # what long-term trim can still hold; once it saturates, short-term trim carries the rest
            learned = max(-25.0, min(25.0, ltft_base + ltft_cell[cell])) - max(-25.0, min(25.0, ltft_base))
            corr = max(-25.0, min(25.0, needed - learned)) if closed else 0.0
            if real:
                stft = stft_src[i] + corr                                  # keep what the car really logged
            else:
                stft = stft_noise + corr if closed else 0.0
            ltft = ltft_base + learned
            out["stft_pct"][i], out["ltft_pct"][i] = round(stft, 1), round(ltft, 1)
            total = stft + ltft
            if v3:
                # GM-style: filtered trim beyond the limit for >= 35 s on a trip fails it; 2 failing trips in a row set the code
                if closed:
                    trim_filt += (total - trim_filt) / 30.0
                    trim_acc["P0171"] += trim_filt >= LEAN_TRIM_LIMIT
                    trim_acc["P0172"] += trim_filt <= RICH_TRIM_LIMIT
                for code in ("P0171", "P0172"):
                    if trim_acc[code] >= TRIM_FAIL_SECONDS and not hit[code]:
                        hit[code] = True
                        if trim_streak[code] >= 1:
                            lim = LEAN_TRIM_LIMIT if code == "P0171" else RICH_TRIM_LIMIT
                            lat.set(code, tstamp[i], odo[i], f"filtered_trim_{lim:+.0f}%_2_trips")
            else:
                p0171_s = p0171_s + 1 if (closed and total > 25) else 0
                p0172_s = p0172_s + 1 if (closed and total < -25) else 0
                if p0171_s >= 60:
                    hit["P0171"] = True
                    lat.set("P0171", tstamp[i], odo[i], "fuel_trim_total>+25%")
                if p0172_s >= 60:
                    hit["P0172"] = True
                    lat.set("P0172", tstamp[i], odo[i], "fuel_trim_total<-25%")
            maf_read = max(maf_true - leak_gs, min(maf_true, 0.3)) * (1 - drift)
            if v3 and rpm[i] > 500 and maf_true >= 5.0:
                # P0101 rationality: the ECU compares the MAF with its own airflow model (small per-car model error)
                maf_err_filt += (maf_read / (maf_true * (1 + p.get("ecu_air_model_bias", 0.0))) - 1 - maf_err_filt) / 60.0
                maf_ran += 1
                maf_acc += abs(maf_err_filt) > MAF_RATIONALITY
                if maf_acc >= 60 and not hit["P0101"]:
                    hit["P0101"] = True
                    if maf_streak >= 1:
                        lat.set("P0101", tstamp[i], odo[i], "maf_vs_model>18%_2_trips")
            ratio = maf_read / maf_true if maf_true > 0 else 1.0
            out["maf_gs"][i] = round(maf_read, 2)
            # signals that harmonize.py derived from MAF (or MAF from load) must stay consistent with the reading
            out["load_pct"][i] = load[i] * ratio if maf_derived else load[i]
            out["fuel_lph"][i] = fuel[i] * ratio if fuel_derived else fuel[i]

            # 12 V battery + alternator
            L_alt = lev["alternator_weakening"][i]
            i_load = 18.0 + (8.0 if Ta < 5 else 0.0) + (6.0 if Ta > 25 else 0.0)
            i_alt_max = 100.0 * (0.5 + 0.5 * min(rpm[i], 2500.0) / 2500.0) * (1 - ALT_OUTPUT_LOSS * L_alt) if rpm[i] > 300 else 0.0
            if v3:
                # set point: higher just after the start, lower when warm (real cars: carOBD, Opel, Levin)
                v_reg = (p["alt_setpoint_v"] + p["v_temp_coef"] * (Ta - 20.0) + trip_level
                         + trip_boost * math.exp(-(i - i0) / p["v_boost_tau_s"]) - 1.8 * L_alt)
                v_reg = min(v_reg, V_REG_MAX)     # regulators cap the cold / start boost (real cars: 14.8-15.2 V)
            else:
                v_reg = p["alt_setpoint_v"] - 1.8 * L_alt
            cap_eff = p["batt_capacity_ah"] * batt_h
            ocv = 11.9 + 0.75 * soc
            i_acc = cap_eff * (CHARGE_ACCEPT[p.get("physics", "v0.2")] * (1 - soc) + 0.01)
            i_want = min((v_reg - ocv) / 0.08, i_acc)
            available = i_alt_max - i_load
            if i_want <= available:
                i_batt = i_want
                v = v_reg if i_batt >= 0 else ocv + i_batt * R
            else:
                i_batt = available
                v = ocv + i_batt * 0.08 if i_batt >= 0 else ocv + i_batt * R - low_charge_drop_v(soc)
            soc = min(1.0, max(0.02, soc + i_batt / 3600.0 / cap_eff))
            if v3:
                # electrical loads switching (jumps), slow drift, fast noise. The logger's refresh rate and step size
                # are added afterwards by otto.dongle (the same physics can then look like any dongle).
                ns = p.get("v_noise_scale", 1.0)
                if u_vjump[i] < V_JUMP_PROB:
                    v_level = V_JUMP_KEEP * v_level + math.sqrt(1 - V_JUMP_KEEP ** 2) * V_JUMP_SD * ns * z_vjump[i]
                v_slow = a_vslow * v_slow + math.sqrt(1 - a_vslow ** 2) * V_SLOW_SD * ns * z_vslow[i]
                v_meas = v_crank if i == i0 else v + v_level + v_slow + V_FAST_SD * ns * z_volt[i]
            else:
                v_meas = v_crank if i == i0 else v + 0.02 * z_volt[i]
            out["v_batt"][i] = round(v_meas, 2)
            p0562_s = p0562_s + 1 if (i != i0 and v_meas < 11.5) else 0
            if p0562_s >= 30:
                hit["P0562"] = True
                lat.set("P0562", tstamp[i], odo[i], "system_voltage<11.5V")

            # tires
            tire_heat += (14.0 * min(v_kmh, 120.0) / 100.0 - tire_heat) / 900.0
            T_tire = Ta + tire_heat
            low_now = []
            for t in TIRES:
                leak = TIRE_LEAK_KPA_DAY * lev["slow_tire_leak"][i] if t == leak_tire else 0.0
                tire_n[t] -= (TIRE_NATURAL_LOSS_KPA_DAY + leak) / 86400.0
                pk = tire_n[t] * (T_tire + 273.15) / 293.15 - 101.3
                out[f"tire_{t}_kpa"][i] = round(pk, 0)
                tire_min_frac = min(tire_min_frac, pk / placard)
                if pk < 0.75 * placard:
                    low_now.append(t)
            if low_now and lat.set("TPMS_LOW", tstamp[i], odo[i], "tire<75%_placard:" + ",".join(low_now)) and repairs:
                leaking = leak_tire in low_now and lev["slow_tire_leak"][i] > 0
                tpms_low_count += leaking
                fix = leaking and tpms_low_count >= 2 and u_service[k_trip, 2] < 0.8
                delay = 0.5 + (2.5 if fix else 3.5) * u_service[k_trip, 3]
                scheduled = [e for e in scheduled if not e[1].startswith("tire")]
                scheduled.append((tstamp[i] + pd.Timedelta(days=float(delay)), "tire_repaired" if fix else "tires_topped_up", None))
            if "TPMS_LOW" in lat.active and not lev["slow_tire_leak"][i] > 0:
                out_nuis[i] = 1     # cold-weather TPMS warning with no actual leak

            # brakes
            wear = pb[i] * pad_wear_k * p["pad_wear_factor"]
            pad_f -= 0.7 * wear
            pad_r -= 0.3 * wear * 0.8
            if min(pad_f, pad_r) < 3.0 and "BRAKE_WEAR" not in lat.active:
                lat.set("BRAKE_WEAR", tstamp[i], odo[i], "pad<3mm")
                if repairs:
                    scheduled.append((tstamp[i] + pd.Timedelta(days=float(5 + 15 * u_service[k_trip, 4])), "brake_pads_replaced", None))

            # ECT sensor output (true temperature vs what the sensor reports)
            ect_read = float(round(T))
            L_s = lev["ect_sensor_intermittent"][i]
            if dropout_left > 0:
                dropout_left -= 1
                ect_read, out_sensor[i] = -40.0, 1
            elif u_sensor[i] < 0.004 * L_s:
                dropout_left = int(len_sensor[i]) - 1
                sensor_episodes += 1
                ect_read, out_sensor[i] = -40.0, 1
                if sensor_episodes >= 3:
                    lat.set("P0119", tstamp[i], odo[i], "ECT_intermittent>=3_per_trip")
            out["ect_c"][i] = ect_read
            out["hidden_coolant_true_c"][i] = round(T, 2)

            # logger glitches (nuisance, not faults): speed/rpm drop to 0 for 1-3 s
            if glitch_left > 0:
                glitch_left -= 1
                out_nuis[i], out_glitch[i] = 1, 1
            elif u_glitch[i] < 1 / 3600:
                glitch_left = int(len_glitch[i]) - 1
                out_nuis[i], out_glitch[i] = 1, 1

            out["hidden_batt_soc"][i] = round(soc, 4)
            out["hidden_batt_health"][i] = round(batt_h, 4)
            out["hidden_pad_front_mm"][i] = round(pad_f, 3)
            out["hidden_pad_rear_mm"][i] = round(pad_r, 3)
            out_dtc[i] = lat.text

        # ---- end-of-trip monitors ----
        dur = len(rows)
        mean_speed = float(speed[rows].mean())
        end_ts, end_odo = tstamp[rows[-1]], odo[rows[-1]]
        if v3:
            qualifies, cold_run = t_result is not None, t_result is False
            for code in ("P0171", "P0172"):
                ran = idle_closed_s >= 120 or trim_acc[code] >= TRIM_FAIL_SECONDS
                trim_streak[code] = trim_streak[code] + 1 if hit[code] else (0 if ran else trim_streak[code])
            maf_streak = maf_streak + 1 if hit["P0101"] else (0 if maf_ran >= 300 else maf_streak)
        else:
            qualifies = dur > 900 and mean_speed > 25 and Ta0 > -7
            cold_run = qualifies and max_T < p["thermostat_c"] - 15
        if cold_run:
            p0128_streak += 1
            if p0128_streak >= 2:
                lat.set("P0128", end_ts, end_odo, "coolant_below_regulating_temp_2_trips" if not v3
                        else "coolant_below_thermostat_minus_11C_in_time_2_trips")
        elif qualifies:
            p0128_streak = 0
        # self-clearing: (monitor ran this trip, monitor failed this trip)
        for code, ran, failed in [
                ("P0128", qualifies, cold_run), ("P0217", dur > 600 and max_T > 80, hit["P0217"]),
                ("P0171", idle_closed_s >= 120, hit["P0171"]), ("P0172", idle_closed_s >= 120, hit["P0172"]),
                ("P0562", dur > 300, hit["P0562"]), ("OTTO_BATT_WEAK", v_crank >= crank_limit + 0.2, crank_failed),
                ("P0119", dur > 600, sensor_episodes >= 3), ("P0101", maf_ran >= 300, hit["P0101"]), ("TPMS_LOW", tire_min_frac > 0.78, tire_min_frac < 0.75)]:
            lat.end_trip(code, ran, failed, end_ts, end_odo)
        # once a fault's own warning is on, the owner may get it repaired some days later
        for k, ft in enumerate(CATALOG):
            if ft not in by_type or ft in ("battery_aging", "slow_tire_leak") or ft in repair_decided:
                continue
            if repairs and CATALOG[ft]["dtc"] in lat.active and lev[ft][rows[-1]] > 0:
                repair_decided.add(ft)
                if u_repair[k, 0] < REPAIR_PROB.get(ft, 0.5):
                    scheduled.append((end_ts + pd.Timedelta(days=float(5 + 15 * u_repair[k, 1])), "repair", ft))

        trip_rows.append(dict(trip_id=trip_id, v_rest=round(v_rest, 2), v_crank_min=round(v_crank, 2),
                              max_coolant_true_c=round(max_T, 1)))

    gen = pd.DataFrame(out)
    gen["odo_km"] = np.round(odo, 3)
    names = sorted(by_type)
    level = np.round(np.stack([lev[ft] for ft in names]), 4) if names else np.zeros((0, n))
    ftype = np.full(n, "", dtype=object)
    for ft, lv in zip(names, level):
        ftype = np.where(lv > 0, np.where(ftype == "", ft, ftype + "+" + ft), ftype)
    gen["fault_type"] = np.where(ftype == "", "none", ftype)
    gen["fault_level"] = level.max(axis=0) if names else 0.0
    gen["dtc_code"] = out_dtc
    gen["is_sensor_fault"] = out_sensor
    gen["is_nuisance_event"] = out_nuis
    gen["maintenance_event"] = out_maint
    gen["_logger_glitch"] = out_glitch
    return gen, pd.DataFrame(trip_rows), lat

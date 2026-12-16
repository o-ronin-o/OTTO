"""Load real-car OBD datasets into one common per-second table.

Every loader returns a DataFrame with these columns (NaN when a car does not log the signal):

    source, car, trip, t_s, timestamp, speed_kmh, rpm, maf_gs, maf_source, map_kpa, iat_c, amb_c,
    ect_c, volt, stft_pct, ltft_pct, load_pct

Raw files live in validation/data/external (ignored by git); `python -m validation.fetch_data` downloads them.
Archives are read straight from the zip, never extracted, and treated as data only.
"""
from __future__ import annotations

import io
import os
import zipfile

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
EXT = os.path.join(HERE, "data", "external")
COLS = ["source", "car", "trip", "t_s", "timestamp", "speed_kmh", "rpm", "maf_gs", "maf_source", "map_kpa",
        "iat_c", "amb_c", "ect_c", "volt", "stft_pct", "ltft_pct", "load_pct"]
R_AIR = 0.287  # kJ/(kg K)


def speed_density_maf(map_kpa, rpm, iat_c, disp_l, ve=0.80):
    """Air flow (g/s) estimated from intake pressure, rpm and air temperature, for cars that do not log MAF."""
    return map_kpa * disp_l * rpm / 120.0 / (R_AIR * (iat_c + 273.15)) * ve


def _finish(d: pd.DataFrame) -> pd.DataFrame:
    for c in COLS:
        if c not in d:
            d[c] = np.nan
    return d[COLS].reset_index(drop=True)


def _f_to_c(x):
    return (x - 32) * 5 / 9


# ------------------------------------------------------------------ carOBD (Toyota Etios 1.5, Brazil, 1 Hz)
CAROBD_DISP = 1.496


def load_carobd(path=None) -> pd.DataFrame:
    path = path or os.path.join(EXT, "carOBD.zip")
    z = zipfile.ZipFile(path)
    out = []
    for n in sorted(x for x in z.namelist() if x.endswith(".csv") and "/obdiidata/" in x):
        d = pd.read_csv(io.BytesIO(z.read(n)), index_col=False)   # rows end in a comma: index_col=False keeps columns aligned
        d.columns = [c.replace(" ()", "").strip() for c in d.columns]
        d = d.apply(pd.to_numeric, errors="coerce")
        trip = n.split("/")[-1][:-4]
        e = pd.DataFrame(dict(
            source="carOBD", car="carobd_etios", trip=trip, t_s=np.arange(len(d), dtype=float),
            speed_kmh=d["VEHICLE_SPEED"], rpm=d["ENGINE_RPM"], map_kpa=d["INTAKE_MANIFOLD_PRESSURE"],
            iat_c=d["INTAKE_AIR_TEMP"], ect_c=d["COOLANT_TEMPERATURE"].where(d["COOLANT_TEMPERATURE"].between(-39, 140)),
            volt=d["CONTROL_MODULE_VOLTAGE"], stft_pct=d["SHORT_TERM_FUEL_TRIM_BANK_1"],
            ltft_pct=d["LONG_TERM_FUEL_TRIM_BANK_1"], load_pct=d["ENGINE_LOAD"]))
        e["maf_gs"] = speed_density_maf(e["map_kpa"], e["rpm"], e["iat_c"], CAROBD_DISP)
        e["maf_source"] = "speed_density"
        out.append(e)
    return _finish(pd.concat(out, ignore_index=True))


# ------------------------------------------------------------------ Opel Corsa 1.2 (Poland?, ELM327, ~0.8 Hz)
OPEL_DISP = 1.229


def load_opel(path=None, resample_1hz=True) -> pd.DataFrame:
    path = path or os.path.join(EXT, "opel.zip")
    z = zipfile.ZipFile(path)
    use = ["timestamp", "segment_file", "RPM", "SPEED", "MAF", "INTAKE_PRESSURE", "INTAKE_TEMP", "COOLANT_TEMP",
           "ELM_VOLTAGE", "SHORT_FUEL_TRIM_1", "LONG_FUEL_TRIM_1", "ENGINE_LOAD"]
    d = pd.read_csv(z.open("dataset.csv"), usecols=use, low_memory=False)
    d["timestamp"] = pd.to_datetime(d["timestamp"], format="ISO8601", errors="coerce")
    d = d.dropna(subset=["timestamp"]).sort_values(["segment_file", "timestamp"])
    out = []
    for seg, g in d.groupby("segment_file", sort=False):
        g = g.set_index("timestamp")
        num = g.drop(columns="segment_file").apply(pd.to_numeric, errors="coerce")
        if resample_1hz:
            # slow PIDs (coolant, voltage) refresh about every 37 s: carry the last value forward, as a dongle would
            num = num.resample("1s").mean().interpolate(limit=3).ffill(limit=60)
        e = pd.DataFrame(dict(
            source="opel", car="opel_corsa_12", trip=str(seg), timestamp=num.index,
            speed_kmh=num["SPEED"].to_numpy(), rpm=num["RPM"].to_numpy(), maf_gs=num["MAF"].to_numpy(), maf_source="maf",
            map_kpa=num["INTAKE_PRESSURE"].to_numpy(), iat_c=num["INTAKE_TEMP"].to_numpy(),
            ect_c=num["COOLANT_TEMP"].to_numpy(), volt=num["ELM_VOLTAGE"].to_numpy(),
            stft_pct=num["SHORT_FUEL_TRIM_1"].to_numpy(), ltft_pct=num["LONG_FUEL_TRIM_1"].to_numpy(),
            load_pct=num["ENGINE_LOAD"].to_numpy()))
        e["t_s"] = (e["timestamp"] - e["timestamp"].iloc[0]).dt.total_seconds()
        out.append(e)
    return _finish(pd.concat(out, ignore_index=True))


# ------------------------------------------------------------------ Kia Soul (HCRL driving dataset, Korea, 1 Hz)
KIA_DISP = 1.6


def load_kia(path=None) -> pd.DataFrame:
    path = path or os.path.join(EXT, "kia_soul_hcrl.zip")
    z = zipfile.ZipFile(path)
    n = [i for i in z.infolist() if i.file_size and i.filename.endswith(".csv")][0]
    d = pd.read_csv(io.BytesIO(z.read(n)))
    trip = (d["Time(s)"].diff() < 0).cumsum()
    e = pd.DataFrame(dict(
        source="kia", car="kia_soul", trip=[f"{c}_{k}" for c, k in zip(d["Class"], trip)], t_s=d["Time(s)"].astype(float),
        speed_kmh=d["Vehicle_speed"], rpm=d["Engine_speed"], map_kpa=d["Intake_air_pressure"],
        ect_c=d["Engine_coolant_temperature"], stft_pct=d["Short_Term_Fuel_Trim_Bank1"],
        ltft_pct=d["Long_Term_Fuel_Trim_Bank1"], load_pct=d["Calculated_LOAD_value"]))
    e["maf_gs"] = speed_density_maf(e["map_kpa"], e["rpm"], 25.0, KIA_DISP)
    e["maf_source"] = "speed_density"
    return _finish(e)


# ------------------------------------------------------------------ APMonitor (2014 Ford Focus 2.0, 2021 Chrysler Pacifica 3.6, Utah/Iowa)
def _ap_pick(d, *keys):
    for c in d.columns:
        if all(k.lower() in c.lower() for k in keys):
            return pd.to_numeric(d[c], errors="coerce")
    return pd.Series(np.nan, index=d.index)


def load_apmonitor(folder=None) -> pd.DataFrame:
    folder = folder or os.path.join(EXT, "apmonitor")
    out = []
    files = [("auto_warmup.txt", "ford_focus_20", 2.0), ("automotive.txt", "ford_focus_20", 2.0),
             ("auto_iowa.txt", "chrysler_pacifica_36", 3.6)]
    for fname, car, disp in files:
        p = os.path.join(folder, fname)
        if not os.path.exists(p):
            continue
        d = pd.read_csv(p, encoding="utf-8-sig", low_memory=False)
        d.columns = [c.strip() for c in d.columns]
        t = _ap_pick(d, "time")
        spd = _ap_pick(d, "speed", "mph")
        if spd.isna().all():
            spd = _ap_pick(d, "speed", "km")
        else:
            spd = spd * 1.609344
        e = pd.DataFrame(dict(
            source="apmonitor", car=car, trip=fname.split(".")[0], t_s=t - t.iloc[0], speed_kmh=spd,
            rpm=_ap_pick(d, "rpm"), maf_gs=_ap_pick(d, "maf"), map_kpa=_ap_pick(d, "intake manifold"),
            iat_c=_f_to_c(_ap_pick(d, "intake air temp")), amb_c=_f_to_c(_ap_pick(d, "ambient air temp")),
            ect_c=_f_to_c(_ap_pick(d, "coolant", "℉")) if _ap_pick(d, "coolant", "℉").notna().any() else _f_to_c(_ap_pick(d, "coolant")),
            volt=_ap_pick(d, "control module voltage") if _ap_pick(d, "control module voltage").notna().any() else _ap_pick(d, "voltage"),
            stft_pct=_ap_pick(d, "short term fuel", "bank 1"), ltft_pct=_ap_pick(d, "long term fuel", "bank 1"),
            load_pct=_ap_pick(d, "load"), maf_source="maf"))
        if e["maf_gs"].isna().all():
            e["maf_gs"] = speed_density_maf(e["map_kpa"], e["rpm"], e["iat_c"].fillna(25), disp)
            e["maf_source"] = "speed_density"
        out.append(e)
    return _finish(pd.concat(out, ignore_index=True)) if out else _finish(pd.DataFrame())


# ------------------------------------------------------------------ Levin / Yun Solutions telematics (29 cars, India, 1 Hz, 2017)
def load_levin(path=None, max_rows=None) -> pd.DataFrame:
    """255 is the logger's 'no reading' marker in every byte-sized PID: turned into NaN."""
    path = path or os.path.join(EXT, "levin.zip")
    z = zipfile.ZipFile(path)
    use = ["timeStamp", "tripID", "battery", "cTemp", "iat", "imap", "maf", "rpm", "speed", "eLoad", "deviceID"]
    d = pd.read_csv(z.open("allcars.csv"), usecols=use, nrows=max_rows, low_memory=False)
    for c in ["battery", "cTemp", "iat", "imap", "maf", "rpm", "speed"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
        d.loc[d[c] == 255, c] = np.nan
    d.loc[d["rpm"] > 8000, "rpm"] = np.nan
    d.loc[(d["battery"] < 6) | (d["battery"] > 16.5), "battery"] = np.nan
    d["timestamp"] = pd.to_datetime(d["timeStamp"], errors="coerce")
    d = d.dropna(subset=["timestamp"]).sort_values(["deviceID", "tripID", "timestamp"])
    e = pd.DataFrame(dict(source="levin", car="levin_" + d["deviceID"].astype(str),
                          trip=d["deviceID"].astype(str) + "_" + d["tripID"].astype(str), timestamp=d["timestamp"],
                          speed_kmh=d["speed"], rpm=d["rpm"], maf_gs=d["maf"], maf_source="maf", map_kpa=d["imap"],
                          iat_c=d["iat"], ect_c=d["cTemp"], volt=d["battery"], load_pct=d["eLoad"]))
    e["t_s"] = (e["timestamp"] - e.groupby("trip")["timestamp"].transform("min")).dt.total_seconds()
    return _finish(e)


# ------------------------------------------------------------------ Itabira, Brazil (Torque Pro app logs, 3 cars, 1 Hz)
def load_brazil(path=None) -> pd.DataFrame:
    """Kaggle brunops2/obd-2-vehicular-dataset-trace: 355 trips of 3 cars in Itabira (MG, Brazil), 2022, logged with
    the Torque Pro phone app through an ELM327 adapter. No MAF (speed-density from MAP would need the unknown engine
    size), so it is used for reference values only (coolant, voltage, fuel trims), not to drive the simulator."""
    path = path or os.path.join(EXT, "brazil_itabira.zip")
    z = zipfile.ZipFile(path)
    cols = {"Id": "trip", "DeviceTime": "timestamp", "Vehicle": "car", "Speed(OBD)(KM/h)": "speed_kmh",
            "EngineRPM(RPM)": "rpm", "IntakeManifoldPressure(psi)": "map_psi", "EngineLoad(%)": "load_pct",
            "Voltage(OBDAdapter)(V)": "volt", "FuelTrimBank1ShortTerm(%)": "stft_pct",
            "FuelTrimBank1LongTerm(%)": "ltft_pct"}
    d = pd.read_csv(io.BytesIO(z.read("Dataset.csv")), sep=";", na_values=["-", ""], low_memory=False,
                    encoding="utf-8-sig")
    ect = [c for c in d.columns if c.startswith("EngineCoolantTemperature")][0]
    iat = [c for c in d.columns if c.startswith("IntakeAirTemperature")][0]
    d = d.rename(columns={**cols, ect: "ect_c", iat: "iat_c"})
    d["timestamp"] = pd.to_datetime(d["timestamp"], format="%d/%m/%Y %H:%M:%S", errors="coerce")
    d = d.dropna(subset=["timestamp"]).sort_values(["trip", "timestamp"])
    d["map_kpa"] = d["map_psi"] * 6.894757
    d["source"], d["maf_source"] = "brazil", "none"
    d["car"] = "brazil_car" + d["car"].astype(str)
    d["trip"] = "br_" + d["trip"].astype(str)
    d["t_s"] = d.groupby("trip")["timestamp"].transform(lambda s: (s - s.iloc[0]).dt.total_seconds())
    return _finish(d)


LOADERS = {"carobd": load_carobd, "opel": load_opel, "kia": load_kia, "apmonitor": load_apmonitor, "levin": load_levin, "brazil": load_brazil}
DISPLACEMENT_L = {"carobd_etios": CAROBD_DISP, "opel_corsa_12": OPEL_DISP, "kia_soul": KIA_DISP,
                  "ford_focus_20": 2.0, "chrysler_pacifica_36": 3.6}


def load(name: str) -> pd.DataFrame:
    return LOADERS[name]()


def available() -> list[str]:
    need = {"carobd": "carOBD.zip", "opel": "opel.zip", "kia": "kia_soul_hcrl.zip", "apmonitor": "apmonitor",
            "levin": "levin.zip", "brazil": "brazil_itabira.zip"}
    return [k for k, f in need.items() if os.path.exists(os.path.join(EXT, f))]

"""Charts + dataset card for the sample."""
from __future__ import annotations

import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from .faults import CATALOG, CONSUMABLES  # noqa: E402

SURFACE, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
S1, S2, S3, S4 = "#2a78d6", "#eb6834", "#1baf7a", "#6250d6"   # fixed categorical order
FAULT_FILL = "#c9c8c2"


def _style(ax, title, unit):
    ax.set_facecolor(SURFACE)
    ax.set_title(title, loc="left", fontsize=9.5, color=INK, pad=4)
    ax.set_ylabel(unit, fontsize=8, color=INK2)
    ax.tick_params(colors=INK2, labelsize=7.5, length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    for s in ax.spines.values():
        s.set_visible(False)


def _dtc_lines(axes, ev):
    for k, (_, e) in enumerate(ev.iterrows()):
        for ax in axes:
            ax.axvline(e["timestamp"], color=INK2, linewidth=0.8, linestyle=(0, (3, 2)))
        axes[0].annotate(f"{e['code']} set", (e["timestamp"], 1), xycoords=("data", "axes fraction"),
                         xytext=(3, 12 - 11 * (k % 2)), textcoords="offset points", fontsize=7.5, color=INK,
                         va="bottom", annotation_clip=False)


def car_chart(path, veh, vrow, trips, ev):
    t = trips.sort_values("start")
    x = pd.to_datetime(t["start"])
    fig, axes = plt.subplots(6, 1, figsize=(9, 10.5), sharex=True, facecolor=SURFACE,
                             gridspec_kw=dict(height_ratios=[1, 0.7, 1, 1, 1, 0.55], hspace=0.55))
    fig.suptitle(f"Car {veh}  ·  injected: {vrow['injected_faults']}", x=0.06, ha="left",
                 fontsize=10.5, color=INK, y=0.995)
    leg = dict(fontsize=7, frameon=False, loc="lower right", bbox_to_anchor=(1.0, 1.0), labelcolor=INK2,
               borderaxespad=0.2, handlelength=1.6)

    ax = axes[0]
    ax.plot(x, t["ect_max_c"], color=S1, lw=1.4, marker="o", ms=2.5)
    _style(ax, "Max coolant reading per trip", "°C")

    ax = axes[1]
    ax.plot(x, t["warmup_to_70c_s"] / 60, color=S1, lw=1.4, marker="o", ms=2.5)
    _style(ax, "Warm-up time to 70 °C (gaps = trip never warmed up)", "min")

    ax = axes[2]
    ax.plot(x, t["v_rest"], color=S1, lw=1.4, marker="o", ms=2.5, label="rest, before start")
    ax.plot(x, t["v_crank_min"], color=S2, lw=1.4, marker="o", ms=2.5, label="crank dip")
    ax.plot(x, t["v_batt_running_mean"], color=S3, lw=1.4, marker="o", ms=2.5, label="mean while driving")
    ax.axhline(9.6, color=INK2, lw=0.6)
    ax.annotate("9.6 V weak-battery line", (1.0, 9.6), xycoords=("axes fraction", "data"), xytext=(-2, 2),
                textcoords="offset points", fontsize=7, color=INK2, ha="right")
    _style(ax, "12 V battery per trip", "V")
    ax.legend(ncols=3, **leg)

    ax = axes[3]
    ax.plot(x, t["ltft_mean_pct"], color=S1, lw=1.4, marker="o", ms=2.5)
    ax.axhline(0, color=INK2, lw=0.6)
    _style(ax, "Long-term fuel trim, trip mean  ·  + = engine adding fuel (lean), − = removing (rich)", "%")

    ax = axes[4]
    tires = trips.attrs.get("tires")
    if tires is not None:
        for col, c, lab in zip(["tire_fl_kpa", "tire_fr_kpa", "tire_rl_kpa", "tire_rr_kpa"], [S1, S2, S3, S4],
                               ["FL", "FR", "RL", "RR"]):
            ax.plot(x, tires.loc[t["trip_id"], col].to_numpy(), color=c, lw=1.2, label=lab)
        ax.legend(ncols=4, **leg)
    _style(ax, "Tire pressure, trip minimum", "kPa")

    ax = axes[5]
    ax.fill_between(x, t["fault_level_max"], step="post", color=FAULT_FILL, linewidth=0)
    ax.set_ylim(0, 1.05)
    _style(ax, "Injected fault level (ground truth, 0 = healthy, 1 = full severity)", "level")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))

    _dtc_lines(axes, ev)
    fig.savefig(path, dpi=150, bbox_inches="tight", facecolor=SURFACE)
    plt.close(fig)


def zoom_chart(path, data, veh, title, lean=25):
    """1 Hz view of one late-fault trip: speed and total fuel trim on separate panels."""
    car = data[(data["veh_id"] == veh) & (data["fault_level"] > 0.6)]
    if car.empty:
        return False
    trip = car.groupby("trip_id").size().idxmax()
    d = data[data["trip_id"] == trip]
    tmin = (d["timestamp"] - d["timestamp"].iloc[0]).dt.total_seconds() / 60
    fig, axes = plt.subplots(3, 1, figsize=(9, 5.6), sharex=True, facecolor=SURFACE,
                             gridspec_kw=dict(hspace=0.45))
    fig.suptitle(title, x=0.06, ha="left", fontsize=10.5, color=INK, y=0.995)
    axes[0].plot(tmin, d["speed_kmh"], color=S1, lw=1)
    _style(axes[0], "Vehicle speed (real VED)", "km/h")
    axes[1].plot(tmin, d["stft_pct"] + d["ltft_pct"], color=S2, lw=1)
    axes[1].axhline(lean, color=INK2, lw=0.6)
    axes[1].annotate(f"+{lean} % → P0171", (0, lean), xytext=(2, 2), textcoords="offset points", fontsize=7, color=INK2)
    _style(axes[1], "Total fuel trim (short + long term)", "%")
    axes[2].plot(tmin, d["ect_c"], color=S3, lw=1)
    _style(axes[2], "Coolant reading (closed-loop trims start once warm)", "°C")
    axes[2].set_xlabel("minutes into trip", fontsize=8, color=INK2)
    fig.savefig(path, dpi=150, bbox_inches="tight", facecolor=SURFACE)
    plt.close(fig)
    return True


def write_all(out_dir, cfg, load_car, trips, tires, windows, events, vehicles, episodes, healthy):
    pdir = os.path.join(out_dir, "plots")
    os.makedirs(pdir, exist_ok=True)
    faulty = vehicles[vehicles["condition"] != "none"].groupby("condition").head(1)
    shown = pd.concat([vehicles[vehicles["condition"] == "none"].head(1), faulty])
    for _, v in shown.iterrows():
        t = trips[trips["veh_id"] == v["veh_id"]].copy()
        t.attrs["tires"] = tires
        ev = events[(events["veh_id"] == v["veh_id"]) & (events["event"] == "dtc_set")]
        car_chart(os.path.join(pdir, f"car_{v['veh_id']}_{v['condition']}.png"), v["veh_id"], v, t, ev)
    vac = episodes[(episodes["fault_type"] == "vacuum_leak") & (episodes["max_level"] > 0.6)]
    if len(vac):
        veh = vac["veh_id"].iloc[0]
        zoom_chart(os.path.join(pdir, "zoom_vacuum_leak_trip.png"), load_car(veh), veh,
                   "Vacuum leak, one trip at 1 Hz", lean=29 if cfg.get("physics_version") == "v0.3" else 25)
    _card(out_dir, cfg, windows, events, vehicles, episodes, healthy)


def _md_table(df):
    df = df.rename(columns=str)
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join(str(r[c]) for c in cols) + " |")
    return "\n".join(lines)


def _status(cfg):
    if cfg.get("physics_version", "v0.2") == "v0.3":
        return ("> Physics v0.3: coolant, 12 V, fuel-trim and tyre behaviour checked against real cars and a real engine bench, "
                "and code rules follow GM's OBD-II monitors (see `validation/FINAL_REPORT.md` on the validation branch). "
                f"Signals as recorded by the `{cfg.get('dongle_profile') or 'ideal'}` dongle profile. "
                "Fault progression is still accelerated, and some fault strengths are estimates.")
    return "> Fault progression is accelerated and the coolant, 12 V and tire models are **uncalibrated**."


def _card(out_dir, cfg, windows, events, vehicles, episodes, healthy):
    cat = pd.DataFrame([dict(fault=k, warning_code=v["dtc"], injected_cause=v["cause"], signals_moved=v["signals"])
                        for k, v in {**CATALOG, **CONSUMABLES}.items()])
    counts = pd.crosstab(vehicles["condition"], vehicles["fold"]).reset_index()
    outcome = pd.crosstab(episodes["fault_type"], episodes["outcome"])
    outcome["observable"] = episodes.groupby("fault_type")["observable"].sum()
    outcome["twin_also_fired"] = episodes.groupby("fault_type")["twin_also_fired"].sum()
    outcome["episodes"] = episodes.groupby("fault_type").size()
    txt = f"""# OTTO synthetic fault dataset - {cfg['dataset_version']}

Real VED driving, physics-model signals, faults injected at their cause. Seed {cfg['seed']}; same inputs give the same data.

{_status(cfg)}

Cars: {len(vehicles)} ({(vehicles['condition'] == 'none').sum()} healthy). Windows: {len(windows):,}.

## Files
`timeseries_1hz/` (one parquet per car, `pd.read_parquet` reads the folder), `timeseries_1hz_preview.csv`,
`windows_5min.csv`, `trips.csv`, `events.csv`, `episodes.csv`, `vehicles.csv`, `healthy_code_rates.csv`, `plots/`.

## Evaluation protocol
- {cfg['allocation']['n_folds']}-fold cross-validation by car (`fold`). Never split by window.
- Score early warning only on windows with `early_warning_eval = 1` (before the fault's own code, not masked).
- Time-to-event: use `episodes.csv`. `masked` and `not_started` episodes are excluded.
- Report metrics on all episodes and on those with `observable = 1`.
- Not model inputs: identifiers, GPS, `odo_km`, `timestamp`, all label columns, `maintenance_event`, `hidden_*`.

## Cars per condition and fold
{_md_table(counts)}

## Episode outcomes
`observable`: a full-severity, never-repaired trial on the same driving raises the code at least once.
`twin_also_fired`: the healthy twin raised the same code in the same period, so that warning may not be due to the fault.

{_md_table(outcome.reset_index())}

## Warning codes on healthy cars
{_md_table(healthy)}

## Fault catalog
{_md_table(cat)}
"""
    with open(os.path.join(out_dir, "DATASET_CARD.md"), "w", encoding="utf-8") as f:
        f.write(txt)

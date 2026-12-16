"""Download the external datasets used by the validation layer into validation/data/external (ignored by git).

Files that already exist are skipped. Archives are kept zipped; the loaders read them in place and never run anything
from them. Some sources need a manual download (login or click-through): the script prints where to get them.
Run from the repo root: python -m validation.fetch_data [name ...]
"""
from __future__ import annotations

import os
import sys
import urllib.request

EXT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "external")
KAGGLE = "https://www.kaggle.com/api/v1/datasets/download/"

SOURCES = {  # file name -> (url or None for manual, where to get it by hand)
    "carOBD.zip": ("https://github.com/eron93br/carOBD/archive/refs/heads/master.zip",
                   "https://github.com/eron93br/carOBD"),
    "opel.zip": (KAGGLE + "pedro2025/obd2-panel-opel-2012", "https://www.kaggle.com/datasets/pedro2025/obd2-panel-opel-2012"),
    "levin.zip": (KAGGLE + "yunlevin/levin-vehicle-telematics", "https://www.kaggle.com/datasets/yunlevin/levin-vehicle-telematics"),
    "brazil_itabira.zip": (KAGGLE + "brunops2/obd-2-vehicular-dataset-trace",
                           "https://www.kaggle.com/datasets/brunops2/obd-2-vehicular-dataset-trace"),
    "obdii-ds3.zip": (KAGGLE + "cephasax/obdii-ds3", "https://www.kaggle.com/datasets/cephasax/obdii-ds3"),
    "qasim_anomaly.zip": (KAGGLE + "qasimghumman/obd-ii-sensor-anomaly-and-failure-prediction-dataset",
                          "https://www.kaggle.com/datasets/qasimghumman/obd-ii-sensor-anomaly-and-failure-prediction-dataset"),
    "autosense.zip": ("https://github.com/AbouAbdallah-Lounis/AutoSense-Data-OBD-II-Dataset/archive/refs/heads/main.zip",
                      "https://github.com/AbouAbdallah-Lounis/AutoSense-Data-OBD-II-Dataset"),
    "liu.zip": ("https://vehsys.gitlab-pages.liu.se/diagnostic_competition/competition/training_data/trainingdata_2027.zip",
                "https://vehsys.gitlab-pages.liu.se/diagnostic_competition/"),
    "kia_soul_hcrl.zip": (None, "https://ocslab.hksecurity.net/Datasets/driving-dataset (form on the page)"),
    "apmonitor/auto_warmup.txt": ("https://apmonitor.com/pds/uploads/Main/auto_warmup.txt",
                                  "https://apmonitor.com/pds/index.php/Main/AutomotiveMonitoring"),
    "apmonitor/automotive.txt": ("https://apmonitor.com/pds/uploads/Main/automotive.txt", ""),
    "apmonitor/auto_iowa.txt": ("https://apmonitor.com/pds/uploads/Main/auto_iowa.txt", ""),
    "apmonitor/auto_trip.zip": ("https://apmonitor.com/pds/uploads/Main/auto_trip.zip", ""),
    "gm_obdg/13OBDG03.pdf": ("https://gsi.ext.gm.com/gmspo/mode6/pdf/2013/13OBDG03%20Engine%20Diagnostics.pdf",
                             "GM 2013 OBD-II engine diagnostics summary (thresholds for P0128, P0171/2, ...)"),
}


def fetch(name: str) -> str:
    path = os.path.join(EXT, name)
    if os.path.exists(path):
        return "already here"
    url, page = SOURCES[name]
    if url is None:
        return f"manual download: {page}"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "otto-validation/0.3"})
    try:
        with urllib.request.urlopen(req, timeout=600) as r, open(path + ".part", "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        os.replace(path + ".part", path)
        return f"downloaded ({os.path.getsize(path) / 1e6:.1f} MB)"
    except Exception as e:  # noqa: BLE001
        return f"failed ({e}); get it by hand: {page}"


if __name__ == "__main__":
    for n in sys.argv[1:] or SOURCES:
        print(f"{n:28s} {fetch(n)}")

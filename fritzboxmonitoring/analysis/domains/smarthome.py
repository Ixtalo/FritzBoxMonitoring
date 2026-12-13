"""Smart-home and DECT snapshot extractors."""

from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from fritzboxmonitoring.analysis.parsers.common import parse_json_entry, parse_number
from fritzboxmonitoring.analysis.storage.snapshot import single_row_frame, zip_extractor


SMARTHOME_COLUMNS = ["uid", "name", "category", "temperature", "target_temperature", "battery_pct", "connected"]


def _num(value: Any) -> float:
    return parse_number(value, fallback=float("nan"))


def _int(value: Any, default: int) -> int:
    number = _num(value)
    return default if np.isnan(number) else int(number)


def _smarthome_overview(overview: dict) -> list[dict]:
    units: dict[str, dict] = {}
    for unit in overview.get("units") or []:
        if isinstance(unit, dict):
            units.setdefault(unit.get("parentUid") or unit.get("deviceUid") or "", unit)
    rows = []
    for dev in overview.get("devices") or []:
        if not isinstance(dev, dict):
            continue
        interfaces = (units.get(dev.get("UID") or "") or {}).get("interfaces") or {}
        rows.append(
            {
                "uid": dev.get("UID") or dev.get("ain") or "",
                "name": dev.get("name") or "",
                "category": dev.get("productCategory") or "",
                "temperature": _num((interfaces.get("temperatureInterface") or {}).get("celsius")),
                "target_temperature": _num(
                    ((interfaces.get("thermostatInterface") or {}).get("setPointTemperature") or {}).get("celsius")
                ),
                "battery_pct": _num(dev.get("batteryValue")),
                "connected": bool(dev.get("isConnected")),
            }
        )
    return rows


def _smarthome_legacy(sh_dev: dict) -> list[dict]:
    rows = []
    for dev in parse_json_entry(sh_dev, "data", "devices") or []:
        if not isinstance(dev, dict) or not dev.get("displayName"):
            continue
        temp = target = float("nan")
        for unit in dev.get("units") or []:
            for skill in unit.get("skills") or []:
                if skill.get("type") == "SmartHomeTemperatureSensor":
                    temp = _num(skill.get("currentInCelsius"))
                elif skill.get("type") == "SmartHomeThermostat":
                    target = _num(skill.get("targetTemp"))
        rows.append(
            {
                "uid": dev.get("uid") or "",
                "name": dev.get("displayName") or "",
                "category": str(dev.get("category") or "").lower(),
                "temperature": temp,
                "target_temperature": target,
                "battery_pct": float("nan"),
                "connected": dev.get("masterConnectionState") == "CONNECTED",
            }
        )
    return rows


@zip_extractor("smarthome")
def extract_smarthome(entries: Any, ts: datetime) -> pd.DataFrame | None:
    """Extract the smart-home devices (one row per device).

    Prefers ``smarthome_overview.json`` (new firmware: temperature, set point, battery) and falls back
    to ``sh_dev.json`` (no battery information).

    :param entries: Parsed ZIP entries.
    :param ts: Snapshot time.
    :return: DataFrame with the columns of :data:`SMARTHOME_COLUMNS` or None.
    """
    overview = entries.get("smarthome_overview.json")
    rows = _smarthome_overview(overview) if isinstance(overview, dict) else []
    if not rows and isinstance(entries.get("sh_dev.json"), dict):
        rows = _smarthome_legacy(entries["sh_dev.json"])
    if not rows:
        return None
    return pd.DataFrame(rows, columns=SMARTHOME_COLUMNS, index=pd.DatetimeIndex([ts] * len(rows), name="datetime"))


@zip_extractor("dect")
def extract_dect(entries: Any, ts: datetime) -> pd.DataFrame | None:
    """Extract the DECT radio monitor (channel, interference, handsets).

    :param entries: Parsed ZIP entries.
    :param ts: Snapshot time.
    :return: One-row DataFrame or None.
    """
    moni = entries.get("dectMoni.json")
    data = parse_json_entry(moni, "data") if moni else None
    base = (data or {}).get("dectFBox")
    if not isinstance(base, dict):
        return None
    try:
        values = [float(x) for x in str(base.get("interference", "")).split(",") if x.strip()]
    except ValueError:
        values = []
    devices = data.get("devices") or []
    return single_row_frame(
        ts,
        {
            "channel": _int(base.get("channel"), -1),
            "interference_mean": float(np.mean(values)) if values else float("nan"),
            "interference_max": float(np.max(values)) if values else float("nan"),
            "handsets_connected": sum(1 for d in devices if isinstance(d, dict) and d.get("isConnected")),
            "handsets_total": len(devices),
        },
    )

"""System statistics (CPU, RAM, temperature) and energy monitoring analysis.

Data sources (unified):
- System: ZIP ``cpu.json`` / ``generic.json → cpu.result``, legacy HTML ``*_system_statistik.html``
- Energy: ZIP ``generic.json → power.result``, legacy HTML ``*_system_energie.html``
"""

from datetime import datetime
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from fritzboxmonitoring.analysis.parsers.common import parse_json_entry, parse_number
from fritzboxmonitoring.analysis.parsers.html_legacy import (
    parse_energy_html,
    parse_system_stat_html,
    produce_24h_index,
)
from fritzboxmonitoring.analysis.storage.snapshot import find_html, html_extractor, single_row_frame, zip_extractor


logger = logging.getLogger(__name__)

SYSTEM_COLUMNS = ["cpu_usage", "cpu_temperature", "ram_usage"]

# Mapping: HTML energy column names → canonical ZIP column names
_HTML_COLUMN_ALIASES = {
    "FRITZ!Box Gesamtsystem": "Gesamtsystem",
    "FRITZ!Box Hauptprozessor": "Hauptprozessor",
    "analoge FON-Anschlüsse": "FON",
    "USB-Geräte": "USB",
}

_ENERGY_FIELD_MAP = {
    "DSL": "rate_dspcum",
    "Gesamtsystem": "rate_sumcum",
    "Hauptprozessor": "rate_systemcum",
    "USB": "rate_usbhostcum",
    "WLAN": "rate_wlancum",
    "FON": "rate_abcum",
}


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    """Turn zero and negative samples into NaN."""
    return df.astype(float).where(df > 0)


def parse_cpu_data(data: dict, dt: datetime, step_seconds: float | None = None) -> pd.DataFrame | None:
    """Parse the comma-separated CPU/RAM/temperature strings of one snapshot.

    The FritzBox lists the NEWEST sample first. The sample grid ends at the snapshot time minus
    ``StatCurrentInterval`` (seconds elapsed in the still running sample), going back in
    ``step_seconds`` steps (default: 24 h divided by the number of samples).

    :param data: Dict with StatCPU, StatTemperature, StatRAMCacheUsed (and StatCurrentInterval).
    :param dt: Snapshot time (naive local time).
    :param step_seconds: Seconds per sample; derived from the array length if None.
    :return: DataFrame (ascending time index) with cpu_usage, cpu_temperature, ram_usage or None.
    """
    stat_cpu = data.get("StatCPU", "")
    if not stat_cpu:
        return None

    def to_array(key: str) -> np.ndarray:
        raw = str(data.get(key, "") or "").strip().strip(",")
        if not raw:
            return np.array([])
        return np.array([float(x) if x.strip() else np.nan for x in raw.split(",")])

    try:
        arrays = {
            "cpu_usage": to_array("StatCPU"),
            "cpu_temperature": to_array("StatTemperature"),
            "ram_usage": to_array("StatRAMCacheUsed"),
        }
        offset = float(data.get("StatCurrentInterval") or 0)
    except ValueError:
        return None

    n_max = len(arrays["cpu_usage"])
    if n_max == 0:
        return None
    step = step_seconds if step_seconds else 86400.0 / n_max
    end = pd.Timestamp(dt) - pd.Timedelta(seconds=offset)

    series = {}
    for key, arr in arrays.items():
        if len(arr) == 0:
            continue
        idx = (end - pd.to_timedelta(np.arange(len(arr)) * step, unit="s")).round("min")
        series[key] = pd.Series(arr[::-1], index=idx[::-1])
    df = pd.DataFrame(series)
    df = df[~df.index.duplicated(keep="last")]
    df.index.name = "datetime"
    return _clean(df).sort_index()


@zip_extractor("system")
def extract_system(entries, ts: datetime) -> pd.DataFrame | None:
    """Extract CPU/RAM/temperature history from a ZIP snapshot.

    :param entries: Parsed ZIP entries (cpu.json or generic.json).
    :param ts: Snapshot time.
    :return: DataFrame with cpu_usage, cpu_temperature, ram_usage or None.
    """
    cpu_data = entries.get("cpu.json")
    if not cpu_data:
        generic = entries.get("generic.json")
        cpu_data = parse_json_entry(generic, "cpu", "result") if generic else None
    if not cpu_data:
        return None
    return parse_cpu_data(cpu_data, ts)


def chart_data_to_dataframe(chart_data: dict[str, list[float]], dt: datetime) -> pd.DataFrame | None:
    """Convert HTML chart data (oldest value first) to a cleaned DataFrame.

    :param chart_data: Mapping column -> values.
    :param dt: Snapshot time.
    :return: DataFrame or None.
    """
    series_dict = {}
    for key, values in chart_data.items():
        if values:
            idx = produce_24h_index(dt, len(values))
            series_dict[key] = pd.Series(values, index=idx, dtype=float)
    if not series_dict:
        return None
    df = pd.DataFrame(series_dict)
    df = df[~df.index.duplicated(keep="last")]
    df.index.name = "datetime"
    return _clean(df)


@html_extractor("system")
def extract_system_html(directory: Path, ts: datetime) -> pd.DataFrame | None:
    """Extract CPU/RAM/temperature from a legacy HTML snapshot directory.

    :param directory: Snapshot directory.
    :param ts: Snapshot time.
    :return: DataFrame or None.
    """
    fp = find_html(directory, "system_statistik.html")
    if fp is None:
        return None
    chart_data = parse_system_stat_html(fp)
    return chart_data_to_dataframe(chart_data, ts) if chart_data else None


def extract_energy_row(power: dict | None) -> dict | None:
    """Convert ``generic.json → power.result`` to canonical energy columns.

    :param power: The ``power.result`` dict.
    :return: Mapping canonical name -> percent, or None.
    """
    if not power:
        return None
    result = {label: parse_number(power[key]) for label, key in _ENERGY_FIELD_MAP.items() if power.get(key) is not None}
    return result or None


@zip_extractor("energy")
def extract_energy(entries, ts: datetime) -> pd.DataFrame | None:
    """Extract energy consumption percentages from a ZIP snapshot.

    :param entries: Parsed ZIP entries.
    :param ts: Snapshot time.
    :return: One-row DataFrame (DSL, Gesamtsystem, Hauptprozessor, USB, WLAN, FON) or None.
    """
    generic = entries.get("generic.json")
    return single_row_frame(ts, extract_energy_row(parse_json_entry(generic, "power", "result") if generic else None))


@html_extractor("energy")
def extract_energy_html(directory: Path, ts: datetime) -> pd.DataFrame | None:
    """Extract energy consumption from a legacy HTML snapshot (canonical column names).

    :param directory: Snapshot directory.
    :param ts: Snapshot time.
    :return: One-row DataFrame or None.
    """
    fp = find_html(directory, "system_energie.html")
    row = parse_energy_html(fp) if fp else None
    if not row:
        return None
    return single_row_frame(ts, {_HTML_COLUMN_ALIASES.get(k, k): v for k, v in row.items()})

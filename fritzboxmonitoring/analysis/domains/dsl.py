"""DSL-specific analysis functions.

Data sources (unified):
- ZIP: dslOv.json → data.connectionData
- ZIP: dslStat.json → data.negotiatedValues[], data.errorCounters[]
- ZIP: dslGraph2.json → 168 hourly points (7 days) of crc/dtu/snr (ds+us) and resync
- ZIP: dslSpectrum.json → per-tone SNR/bit loading
- HTML (legacy): *dslinfo_info.html → dsRate, usRate, lineLength
- HTML (legacy): *dslinfo_dsl.html → Table1 (props), Table2 (errors)

The pure ``extract_*`` functions (registered in :mod:`.snapshot`) produce normalized snake_case
columns that are identical for ZIP and HTML sources. :class:`DSLAnalyzer` keeps the legacy
German-title column names for backwards compatibility.
"""

from datetime import datetime
import logging
from pathlib import Path
import re
from typing import Any

import numpy as np
import pandas as pd

from fritzboxmonitoring.analysis.parsers.common import parse_flag, parse_json_entry, parse_mbit, parse_number
from fritzboxmonitoring.analysis.parsers.html_legacy import (
    parse_dsl_errors_html,
    parse_dsl_info_html,
    parse_dsl_properties_html,
)
from fritzboxmonitoring.analysis.storage.snapshot import find_html, html_extractor, single_row_frame, zip_extractor


logger = logging.getLogger(__name__)


def _extract_counter(ec: list, idx: int, result: dict, fallback_title: str) -> None:
    """Extract a simple DS/US counter from errorCounters array."""
    if idx >= len(ec):
        return
    entry = ec[idx]
    title = entry.get("title", fallback_title)
    vals = entry.get("val", [{}])
    if vals and isinstance(vals[0], dict):
        ds = vals[0].get("ds")
        us = vals[0].get("us")
        if ds is not None:
            result[f"{title}_recv"] = parse_number(ds)
        if us is not None:
            result[f"{title}_sent"] = parse_number(us)


def _extract_pair(
    ec: list,
    title_idx: int,
    min1_idx: int,
    min15_idx: int,
    result: dict,
    fallback_title: str,
) -> None:
    """Extract 1min/15min counter pair from errorCounters array."""
    if title_idx >= len(ec):
        return
    title = ec[title_idx].get("title", fallback_title)
    for suffix, idx in [("1min", min1_idx), ("15min", min15_idx)]:
        if idx >= len(ec):
            continue
        vals = ec[idx].get("val", [{}])
        if vals and isinstance(vals[0], dict):
            ds = vals[0].get("ds")
            us = vals[0].get("us")
            if ds is not None:
                result[f"{title}_{suffix}_recv"] = parse_number(ds)
            if us is not None:
                result[f"{title}_{suffix}_sent"] = parse_number(us)


# =============================================================================
# Normalized extraction (used by the snapshot registry / Dataset)
# =============================================================================

# German title substring -> (column base name, unit suffix, is_flag)
_NEGOTIATED_MAP: list[tuple[str, str, str, bool]] = [
    ("DSLAM-Datenrate Max", "dslam_max", "_kbit", False),
    ("DSLAM-Datenrate Min", "dslam_min", "_kbit", False),
    ("Leitungskapazität", "capacity", "_kbit", False),
    ("Min Effektive Datenrate", "min_effective_rate", "_kbit", False),
    ("Aktuelle Datenrate", "rate", "_kbit", False),
    ("Nahtlose Ratenadaption", "sra", "", True),
    ("Trägertausch", "bitswap", "", True),
    ("Impulsstörungsschutz", "inp", "", False),
    ("G.INP", "ginp", "", True),
    ("Störabstandsmarge", "snr_margin", "_db", False),
    ("Leitungsdämpfung", "attenuation", "_db", False),
]

# German display labels for all normalized columns of ``dsl_negotiated``/``dsl_errors``/``dsl_connection``.
LABELS: dict[str, str] = {
    "ds_mbit": "Downstream [Mbit/s]",
    "us_mbit": "Upstream [Mbit/s]",
    "line_length_m": "Leitungslänge [m]",
    "es_ds": "Fehlersekunden (ES) Downstream",
    "es_us": "Fehlersekunden (ES) Upstream",
    "ses_ds": "Stark fehlerhafte Sekunden (SES) Downstream",
    "ses_us": "Stark fehlerhafte Sekunden (SES) Upstream",
}
_NEGOTIATED_LABELS = {
    "dslam_max": "DSLAM-Datenrate Max.",
    "dslam_min": "DSLAM-Datenrate Min.",
    "capacity": "Leitungskapazität",
    "min_effective_rate": "Min. effektive Datenrate",
    "rate": "Aktuelle Datenrate",
    "sra": "Nahtlose Ratenadaption",
    "bitswap": "Trägertausch (Bitswap)",
    "inp": "Impulsstörungsschutz (INP)",
    "ginp": "G.INP",
    "snr_margin": "Störabstandsmarge",
    "attenuation": "Leitungsdämpfung",
}
_UNIT_DISPLAY = {"_kbit": " [kbit/s]", "_db": " [dB]", "": ""}
for _needle, _base, _unit, _is_flag in _NEGOTIATED_MAP:
    for _d, _dname in (("ds", "Downstream"), ("us", "Upstream")):
        LABELS[f"{_base}_{_d}{_unit}"] = f"{_NEGOTIATED_LABELS[_base]} {_dname}{_UNIT_DISPLAY[_unit]}"
for _base, _label in [
    ("crc", "CRC-Fehler"),
    ("dtu_corr", "Korrigierte DTU"),
    ("dtu_uncorr", "Unkorrigierte DTU"),
]:
    for _win, _wname in (("1min", "pro Minute"), ("15min", "letzte 15 Minuten")):
        for _d, _dname in (("ds", "Downstream"), ("us", "Upstream")):
            LABELS[f"{_base}_{_win}_{_d}"] = f"{_label} {_wname} {_dname}"
LABELS.update(
    {
        "crc_ds": "CRC-Fehler pro Stunde Downstream",
        "crc_us": "CRC-Fehler pro Stunde Upstream",
        "dtu_ds": "DTU-Fehler pro Stunde Downstream",
        "dtu_us": "DTU-Fehler pro Stunde Upstream",
        "snr_ds": "Störabstand Downstream [dB]",
        "snr_us": "Störabstand Upstream [dB]",
        "resync": "Neusynchronisierungen",
    }
)

NEGOTIATED_COLUMNS = [c for c in LABELS if c.startswith(tuple(m[1] for m in _NEGOTIATED_MAP)) or c == "line_length_m"]
ERROR_COLUMNS = [c for c in LABELS if c.startswith(("es_", "ses_", "crc_1", "crc_15", "dtu_corr", "dtu_uncorr"))]
CONNECTION_COLUMNS = ["ds_mbit", "us_mbit", "line_length_m"]
GRAPH_COLUMNS = ["crc_ds", "crc_us", "dtu_ds", "dtu_us", "snr_ds", "snr_us", "resync"]


def _negotiated_spec(title: str) -> tuple[str, str, bool] | None:
    """Find (base, unit suffix, is_flag) for a German negotiated-value title."""
    for needle, base, unit, is_flag in _NEGOTIATED_MAP:
        if needle in title:
            return base, unit, is_flag
    return None


@zip_extractor("dsl_negotiated")
def extract_negotiated(entries, ts: datetime) -> pd.DataFrame | None:
    """Extract the negotiated DSL values with normalized column names.

    :param entries: Parsed ZIP entries.
    :param ts: Snapshot time.
    :return: One-row DataFrame (e.g. ``rate_ds_kbit``, ``snr_margin_us_db``, ``bitswap_ds``,
        ``line_length_m``) or None.
    """
    data = entries.get("dslStat.json")
    nv = parse_json_entry(data, "data", "negotiatedValues") if data else None
    if not nv or not isinstance(nv, list):
        return None
    row: dict[str, float] = {}
    for item in nv:
        if not isinstance(item, dict):
            continue
        title = item.get("title") or ""
        vals = item.get("val") or []
        value = vals[0] if vals else None
        if "Leitungslänge" in title:
            raw = value.get("ds") if isinstance(value, dict) else value
            if raw is not None:
                row["line_length_m"] = parse_number(raw)
            continue
        spec = _negotiated_spec(title)
        if spec is None or not isinstance(value, dict):
            continue
        base, unit, is_flag = spec
        for key, direction in (("ds", "ds"), ("us", "us")):
            raw = value.get(key)
            if raw is None:
                continue
            row[f"{base}_{direction}{unit}"] = parse_flag(raw) if is_flag else parse_number(raw)
    return single_row_frame(ts, row)


def normalize_negotiated_html(raw: dict) -> dict[str, float]:
    """Map the legacy HTML negotiated-value dict to the normalized column names.

    :param raw: Output of :func:`parse_dsl_properties_html` (``<title>_recv``/``_sent`` or ``<title>``).
    :return: Dict with the same columns as :func:`extract_negotiated`.
    """
    row: dict[str, float] = {}
    for key, value in raw.items():
        title, direction = key, "ds"
        if key.endswith("_recv"):
            title = key[: -len("_recv")]
        elif key.endswith("_sent"):
            title, direction = key[: -len("_sent")], "us"
        if "Leitungslänge" in title:
            row["line_length_m"] = float(value)
            continue
        spec = _negotiated_spec(title)
        if spec is None:
            continue
        base, unit, is_flag = spec
        row[f"{base}_{direction}{unit}"] = parse_flag(value) if is_flag else float(value)
    return row


@html_extractor("dsl_negotiated")
def extract_negotiated_html(directory: Path, ts: datetime) -> pd.DataFrame | None:
    """Extract the negotiated DSL values from a legacy HTML snapshot (normalized names).

    :param directory: Snapshot directory.
    :param ts: Snapshot time.
    :return: One-row DataFrame or None.
    """
    fp = find_html(directory, "dslinfo_dsl.html")
    raw = parse_dsl_properties_html(fp) if fp else None
    return single_row_frame(ts, normalize_negotiated_html(raw)) if raw else None


_ERROR_PAIRS = [(4, 5, 6, "crc"), (8, 9, 10, "dtu_corr"), (12, 13, 14, "dtu_uncorr")]


@zip_extractor("dsl_errors")
def extract_errors(entries, ts: datetime) -> pd.DataFrame | None:
    """Extract the DSL error counters with normalized column names.

    ``es_*``/``ses_*`` are counters since the last resync; ``crc_*``/``dtu_*`` are rates
    (per minute / last 15 minutes) reported by the FritzBox.

    :param entries: Parsed ZIP entries.
    :param ts: Snapshot time.
    :return: One-row DataFrame or None.
    """
    data = entries.get("dslStat.json")
    ec = parse_json_entry(data, "data", "errorCounters") if data else None
    if not ec or not isinstance(ec, list):
        return None

    def pair(idx: int) -> tuple[Any, Any]:
        if idx >= len(ec) or not isinstance(ec[idx], dict):
            return None, None
        vals = ec[idx].get("val") or [{}]
        v = vals[0] if isinstance(vals[0], dict) else {}
        return v.get("ds"), v.get("us")

    row: dict[str, float] = {}

    def put(name: str, idx: int) -> None:
        ds, us = pair(idx)
        if ds is not None:
            row[f"{name}_ds"] = parse_number(ds)
        if us is not None:
            row[f"{name}_us"] = parse_number(us)

    put("es", 1)
    put("ses", 2)
    for _title_idx, i1, i15, base in _ERROR_PAIRS:
        put(f"{base}_1min", i1)
        put(f"{base}_15min", i15)
    return single_row_frame(ts, row)


def normalize_errors_html(raw: dict) -> dict[str, float]:
    """Map the legacy HTML error-counter dict to the normalized column names.

    :param raw: Output of :func:`parse_dsl_errors_html`.
    :return: Dict with the same columns as :func:`extract_errors`.
    """
    row: dict[str, float] = {}
    for key, value in raw.items():
        direction = "ds" if key.endswith("_recv") else "us" if key.endswith("_sent") else None
        if direction is None:
            continue
        title = key.rsplit("_", 1)[0]
        window = ""
        for w in ("1min", "15min"):
            if title.endswith(f"_{w}"):
                window, title = f"_{w}", title[: -len(f"_{w}")]
        if "(SES)" in title:
            base = "ses"
        elif "(ES)" in title:
            base = "es"
        elif "CRC" in title:
            base = "crc"
        elif "DTU" in title:
            base = "dtu_uncorr" if re.search(r"unkorrigiert|nicht.korrigiert", title, re.IGNORECASE) else "dtu_corr"
        else:
            continue
        row[f"{base}{window}_{direction}"] = float(value)
    return row


@html_extractor("dsl_errors")
def extract_errors_html(directory: Path, ts: datetime) -> pd.DataFrame | None:
    """Extract the DSL error counters from a legacy HTML snapshot (normalized names).

    :param directory: Snapshot directory.
    :param ts: Snapshot time.
    :return: One-row DataFrame or None.
    """
    fp = find_html(directory, "dslinfo_dsl.html")
    raw = parse_dsl_errors_html(fp) if fp else None
    return single_row_frame(ts, normalize_errors_html(raw)) if raw else None


@zip_extractor("dsl_connection")
def extract_connection(entries, ts: datetime) -> pd.DataFrame | None:
    """Extract sync rates and line length from ``dslOv.json``.

    :param entries: Parsed ZIP entries.
    :param ts: Snapshot time.
    :return: One-row DataFrame with ds_mbit, us_mbit, line_length_m or None.
    """
    data = entries.get("dslOv.json")
    conn = parse_json_entry(data, "data", "connectionData") if data else None
    if not conn:
        return None
    row = {}
    ds = parse_mbit(conn.get("dsRate"))
    if ds is not None:
        row["ds_mbit"] = ds
    us = parse_mbit(conn.get("usRate"))
    if us is not None:
        row["us_mbit"] = us
    if conn.get("lineLength") is not None:
        row["line_length_m"] = parse_number(conn["lineLength"])
    return single_row_frame(ts, row)


@html_extractor("dsl_connection")
def extract_connection_html(directory: Path, ts: datetime) -> pd.DataFrame | None:
    """Extract sync rates and line length from a legacy HTML snapshot.

    :param directory: Snapshot directory.
    :param ts: Snapshot time.
    :return: One-row DataFrame or None.
    """
    fp = find_html(directory, "dslinfo_info.html")
    raw = parse_dsl_info_html(fp) if fp else None
    if not raw:
        return None
    names = {"dsRate_mbit": "ds_mbit", "usRate_mbit": "us_mbit", "lineLength_m": "line_length_m"}
    return single_row_frame(ts, {names[k]: float(v) for k, v in raw.items() if k in names})


_WEEKDAYS = ["mo", "tu", "we", "th", "fr", "sa", "su"]


@zip_extractor("dsl_graph")
def extract_graph(entries, ts: datetime) -> pd.DataFrame | None:
    """Extract the 7-day hourly graph data of ``dslGraph2.json``.

    Each series holds 168 points ``[weekday, hour, value]`` in ascending time order; the LAST point
    is the (still running) hour of the snapshot, so point ``i`` lies ``167 - i`` hours before it.
    ``snr`` values of 0 mean "no data" and become NaN.

    :param entries: Parsed ZIP entries.
    :param ts: Snapshot time.
    :return: DataFrame (hourly index) with the columns of :data:`GRAPH_COLUMNS` or None.
    """
    data = entries.get("dslGraph2.json")
    graph = parse_json_entry(data, "data") if data else None
    if not isinstance(graph, dict):
        return None
    sources = {
        "crc_ds": ("crc", "ds"),
        "crc_us": ("crc", "us"),
        "dtu_ds": ("dtu", "ds"),
        "dtu_us": ("dtu", "us"),
        "snr_ds": ("snr", "ds"),
        "snr_us": ("snr", "us"),
        "resync": ("resync", "no"),
    }
    last_hour = pd.Timestamp(ts).floor("h")
    cols: dict[str, pd.Series] = {}
    for col, (grp, sub) in sources.items():
        points = (graph.get(grp) or {}).get(sub)
        if not isinstance(points, list) or not points:
            continue
        try:
            values = [float(p[2]) for p in points]
        except (IndexError, TypeError, ValueError):
            continue
        idx = last_hour - pd.to_timedelta(np.arange(len(values))[::-1], unit="h")
        series = pd.Series(values, index=idx)
        cols[col] = series.where(series > 0) if grp == "snr" else series
    if not cols:
        return None
    df = pd.DataFrame(cols).reindex(columns=[c for c in GRAPH_COLUMNS if c in cols])
    df.index.name = "datetime"
    return df


@zip_extractor("dsl_spectrum")
def extract_spectrum(entries, ts: datetime) -> pd.DataFrame | None:
    """Extract the per-tone-group spectrum of one snapshot as ONE row of numpy arrays.

    :param entries: Parsed ZIP entries.
    :param ts: Snapshot time.
    :return: One-row DataFrame with object columns ``snr_raw``, ``bits``, ``max_bits`` (arrays) and
        scalars ``tones_per_value`` and ``tone_spacing_hz``; or None. Use :func:`spectrum_to_long`.
    """
    data = entries.get("dslSpectrum.json")
    ports = parse_json_entry(data, "data", "ports") if data else None
    if not ports or not isinstance(ports, list) or not isinstance(ports[0], dict):
        return None
    port = ports[0].get("ds") or ports[0].get("us")
    if not isinstance(port, dict) or not port.get("ACT_SNR_VALUES"):
        return None
    max_tone = port.get("MAX_SNR_TONE") or 0
    freq = port.get("MAX_SNR_FREQ") or 0
    return single_row_frame(
        ts,
        {
            "snr_raw": np.asarray(port["ACT_SNR_VALUES"], dtype=np.int16),
            "bits": np.asarray(port.get("ACT_BIT_VALUES") or [], dtype=np.int8),
            "max_bits": np.asarray(port.get("MAX_BIT_VALUES") or [], dtype=np.int8),
            "tones_per_value": int(port.get("TONES_PER_SNR_VALUE") or 16),
            "tone_spacing_hz": (freq / max_tone) if max_tone else 4312.5,
            "mode": port.get("MODE") or "",
        },
    )


def spectrum_to_long(row: pd.Series) -> pd.DataFrame:
    """Convert one ``dsl_spectrum`` row to a long per-tone-group frame.

    SNR is stored in 0.5 dB steps (value / 2 = dB, interpretation based on observed values);
    0 means "tone group not used" and becomes NaN.

    :param row: A row of the frame from :func:`extract_spectrum`.
    :return: DataFrame with tone_group, frequency_khz, snr_db, bits, max_bits.
    """
    snr = np.asarray(row["snr_raw"], dtype=float)
    n = len(snr)
    step_khz = row["tones_per_value"] * row["tone_spacing_hz"] / 1000.0

    def padded(arr) -> np.ndarray:
        arr = np.asarray(arr, dtype=float)
        return np.pad(arr, (0, max(0, n - len(arr))), constant_values=np.nan)[:n]

    return pd.DataFrame(
        {
            "tone_group": np.arange(n),
            "frequency_khz": np.arange(n) * step_khz,
            "snr_db": np.where(snr > 0, snr / 2.0, np.nan),
            "bits": padded(row["bits"]),
            "max_bits": padded(row["max_bits"]),
        }
    )


def error_deltas(df: pd.DataFrame, freq: str = "1h", columns: list[str] | None = None) -> pd.DataFrame:
    """Convert cumulative error counters to non-negative per-hour rates.

    Counters accumulate since the last resync. For every pair of consecutive snapshots the
    increment is ``new - old``; after a counter reset (``new < old``) the increment is the new
    value itself (never negative). The increment is divided by the elapsed hours and the resulting
    per-hour rates are averaged per ``freq`` interval (intervals without snapshots are NaN).

    :param df: Time-indexed frame of cumulative counters (e.g. ``Dataset.dsl_errors``).
    :param freq: Resample rule of the output, e.g. "1h" or "1D".
    :param columns: Columns to convert (default: all numeric columns).
    :return: DataFrame of increments per hour, indexed by interval start.
    """
    if df is None or df.empty:
        return pd.DataFrame()
    num = df.select_dtypes(include="number")
    if columns is not None:
        num = num[columns]
    num = num.sort_index()
    num = num[~num.index.duplicated(keep="last")]
    hours = pd.Series(num.index, index=num.index).diff().dt.total_seconds().div(3600.0)
    diff = num.diff()
    delta = diff.where(diff >= 0, num)  # counter reset -> the new value
    delta = delta.iloc[1:]
    hours = hours.iloc[1:]
    rate = delta.div(hours.where(hours > 0), axis=0)
    return rate.resample(freq).mean()

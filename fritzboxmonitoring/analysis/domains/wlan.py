"""WLAN-specific analysis functions.

Data sources (unified):
- ZIP: chan_environment.json → data.<band>.airtimedata (CSV, NEWEST value first), scanlist,
  usedChannel (new firmware, int) / usedChannels (old firmware, list or dict)
- HTML (legacy): *_wlan_funkkanal.html → SVG airtime paths (2.4 GHz only!) + channel info
"""

from dataclasses import dataclass, field
from datetime import datetime
import logging
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from fritzboxmonitoring.analysis.parsers.common import parse_json_entry, parse_number
from fritzboxmonitoring.analysis.parsers.html_legacy import (
    parse_wlan_airtime_html,
    parse_wlan_channel_html,
    produce_24h_index,
)
from fritzboxmonitoring.analysis.storage.snapshot import (
    epoch_to_local,
    find_html,
    html_extractor,
    single_row_frame,
    zip_extractor,
)


logger = logging.getLogger(__name__)

BAND_LABELS = {"24ghz": "2.4 GHz", "5ghz": "5 GHz"}
CHANNEL_COLUMNS = ["band", "channel", "mode"]
NEIGHBOR_COLUMNS = ["ssid", "mac", "channel", "band", "rssi"]


def parse_airtime_csv(airtime_str: str) -> pd.Series | None:
    """Parse the airtime CSV string ``end_ts,interval,count,rx:tx,...`` into a Series.

    The FritzBox lists the NEWEST sample first; the returned series is in ascending time order.

    :param airtime_str: CSV string from ``airtimedata``.
    :return: Series of airtime percent values or None if unparsable.
    """
    parts = airtime_str.split(",")
    if len(parts) < 4:
        return None

    try:
        timestamp = int(parts[0])
        interval = int(parts[1])
        _ = int(parts[2])
    except (ValueError, IndexError):
        return None

    values = []
    for part in parts[3:]:
        if ":" not in part:
            continue
        try:
            rx_str, tx_str = part.split(":", 1)
            values.append(round((int(rx_str) + int(tx_str)) / 2))
        except ValueError:
            values.append(0)

    if not values:
        return None

    end = pd.Timestamp(epoch_to_local(timestamp))
    idx = end - pd.to_timedelta(range(len(values)), unit="s") * interval
    series = pd.Series(values, index=idx, dtype=float)
    series.index.name = "datetime"
    return series.iloc[::-1]


def extract_airtime(entries: Any, ts: datetime, band: str) -> pd.DataFrame | None:
    """Extract the airtime history of one band from a ZIP snapshot.

    :param entries: Parsed ZIP entries.
    :param ts: Snapshot time (unused, the CSV carries its own end timestamp).
    :param band: Band key, ``"24ghz"`` or ``"5ghz"``.
    :return: DataFrame with ``airtime_pct`` or None.
    """
    data = entries.get("chan_environment.json")
    band_data = parse_json_entry(data, "data", band) if data else None
    if not isinstance(band_data, dict):
        return None
    airtime_str = band_data.get("airtimedata", "")
    if not airtime_str:
        return None
    series = parse_airtime_csv(airtime_str)
    return None if series is None else series.to_frame("airtime_pct")


@zip_extractor("airtime_24ghz")
def extract_airtime_24(entries: Any, ts: datetime) -> pd.DataFrame | None:
    """Extract 2.4 GHz airtime (see :func:`extract_airtime`)."""
    return extract_airtime(entries, ts, "24ghz")


@zip_extractor("airtime_5ghz")
def extract_airtime_5(entries: Any, ts: datetime) -> pd.DataFrame | None:
    """Extract 5 GHz airtime (see :func:`extract_airtime`)."""
    return extract_airtime(entries, ts, "5ghz")


@html_extractor("airtime_24ghz")
def extract_airtime_html(directory: Path, ts: datetime) -> pd.DataFrame | None:
    """Extract the (2.4 GHz only) airtime from a legacy HTML snapshot.

    :param directory: Snapshot directory.
    :param ts: Snapshot time.
    :return: DataFrame with ``airtime_pct`` or None.
    """
    fp = find_html(directory, "wlan_funkkanal.html")
    values = parse_wlan_airtime_html(fp) if fp else None
    if not values:
        return None
    series = pd.Series(values, index=produce_24h_index(ts, len(values)), dtype=float)
    series = series[~series.index.duplicated(keep="last")]
    series.index.name = "datetime"
    return series.to_frame("airtime_pct")


def _select_mode(mode_val: Any) -> str | None:
    """Map ``channelSelectMode`` to ``manual``/``auto``/None."""
    if mode_val == "manual":
        return "manual"
    return "auto" if mode_val is not None else None


def _used_channel(band_data: Any) -> int | None:
    """Get the used channel of a band (new ``usedChannel`` or old ``usedChannels``)."""
    if not isinstance(band_data, dict):
        return None
    channel: Any = band_data.get("usedChannel")
    if channel in (None, ""):
        used = band_data.get("usedChannels")
        if isinstance(used, list) and used:
            channel = used[0]
        elif isinstance(used, dict):
            channel = used.get("0")
    try:
        value = int(channel)
    except (TypeError, ValueError):
        return None
    return value or None


@zip_extractor("channels")
def extract_channels(entries: Any, ts: datetime) -> pd.DataFrame | None:
    """Extract the used channel of both bands from a ZIP snapshot.

    :param entries: Parsed ZIP entries.
    :param ts: Snapshot time.
    :return: DataFrame (index = snapshot time) with band, channel, mode, or None.
    """
    data = entries.get("chan_environment.json")
    chan_data = parse_json_entry(data, "data") if data else None
    if not chan_data:
        return None
    mode = _select_mode(chan_data.get("channelSelectMode"))
    rows = []
    for key, label in BAND_LABELS.items():
        channel = _used_channel(chan_data.get(key))
        if channel:
            rows.append({"band": label, "channel": channel, "mode": mode})
    if not rows:
        return None
    return pd.DataFrame(rows, index=pd.DatetimeIndex([ts] * len(rows), name="datetime"))


@html_extractor("channels")
def extract_channels_html(directory: Path, ts: datetime) -> pd.DataFrame | None:
    """Extract the used 2.4 GHz channel from a legacy HTML snapshot.

    :param directory: Snapshot directory.
    :param ts: Snapshot time.
    :return: DataFrame with band, channel, mode or None.
    """
    fp = find_html(directory, "wlan_funkkanal.html")
    result = parse_wlan_channel_html(fp) if fp else None
    if not result:
        return None
    return single_row_frame(ts, {"band": "2.4 GHz", "channel": result["channel"], "mode": result["mode"]})


def _band_of(network: dict) -> str:
    """Determine the band label of a scan list entry."""
    band_id = network.get("bandId")
    if band_id in BAND_LABELS:
        return BAND_LABELS[band_id]
    chan = parse_number(network.get("channel", network.get("chan", 0)))
    return "2.4 GHz" if chan <= 14 else "5 GHz"


def _scan_list(entries: Any) -> list | None:
    data = entries.get("chan_environment.json")
    scan_data = parse_json_entry(data, "data") if data else None
    if not scan_data:
        return None
    scan_list = scan_data.get("scanlist", scan_data.get("scanList"))
    return scan_list if isinstance(scan_list, list) else None


@zip_extractor("neighbors")
def extract_neighbors(entries: Any, ts: datetime) -> pd.DataFrame | None:
    """Extract the neighbouring WLAN networks of one snapshot (one row per network).

    :param entries: Parsed ZIP entries.
    :param ts: Snapshot time.
    :return: DataFrame with ssid, mac, channel, band, rssi (=nrssi) or None.
    """
    scan_list = _scan_list(entries)
    if not scan_list:
        return None
    rows = [
        {
            "ssid": n.get("ssid"),
            "mac": n.get("mac"),
            "channel": int(parse_number(n.get("channel", n.get("chan", 0)))),
            "band": _band_of(n),
            "rssi": n.get("nrssi"),
        }
        for n in scan_list
        if isinstance(n, dict)
    ]
    if not rows:
        return None
    return pd.DataFrame(rows, columns=NEIGHBOR_COLUMNS, index=pd.DatetimeIndex([ts] * len(rows), name="datetime"))


@zip_extractor("neighbors_count")
def extract_neighbor_count(entries: Any, ts: datetime) -> pd.DataFrame | None:
    """Count the neighbouring WLAN networks per band.

    :param entries: Parsed ZIP entries.
    :param ts: Snapshot time.
    :return: One-row DataFrame with total_networks, networks_2ghz, networks_5ghz or None.
    """
    scan_list = _scan_list(entries)
    if scan_list is None:
        return None
    bands = [_band_of(n) for n in scan_list if isinstance(n, dict)]
    return single_row_frame(
        ts,
        {
            "total_networks": len(scan_list),
            "networks_2ghz": bands.count("2.4 GHz"),
            "networks_5ghz": bands.count("5 GHz"),
        },
    )


TIMER_COLUMNS = ["mode", "kind", "on", "minute"]


@zip_extractor("wlan_timer")
def extract_wlan_timer(entries: Any, ts: datetime) -> pd.DataFrame | None:
    """Extract the WLAN time switch (night shut-off) configuration.

    Source ``dino_timermix_WLANTimer.json`` (new) or ``timermix_WLANTimer.json`` (old): a
    one-element list ``{"daily": [{"onOff": bool, "time": minute_of_day}], "timerMode": ...,
    "weekly": [{"onOff": bool, "time": minute_of_week}]}``.

    :param entries: Parsed ZIP entries.
    :param ts: Snapshot time.
    :return: DataFrame with mode ("daily"/"weekly"/other), kind, on (bool), minute (int) or None.
    """
    data = entries.get("dino_timermix_WLANTimer.json") or entries.get("timermix_WLANTimer.json")
    item = data[0] if isinstance(data, list) and data else data
    if not isinstance(item, dict):
        return None
    mode = item.get("timerMode") or ""
    rows = []
    for kind in ("daily", "weekly"):
        for p in item.get(kind) or []:
            try:
                rows.append({"mode": mode, "kind": kind, "on": bool(p["onOff"]), "minute": int(p["time"])})
            except (KeyError, TypeError, ValueError):
                continue
    if not rows:
        return None
    return pd.DataFrame(rows, columns=TIMER_COLUMNS, index=pd.DatetimeIndex([ts] * len(rows), name="datetime"))


@dataclass
class WlanTimer:
    """WLAN time switch: tells whether the WLAN is switched off at a given time."""

    mode: str = ""
    points: list[tuple[int, bool]] = field(default_factory=list)  # (minute, on), sorted

    @classmethod
    def from_frame(cls, df: pd.DataFrame | None) -> "WlanTimer":
        """Build the timer from the ``wlan_timer`` frame of ONE snapshot (or None = no timer).

        :param df: Frame from :func:`extract_wlan_timer`.
        :return: Timer (always on if there is no usable daily/weekly schedule).
        """
        if df is None or df.empty:
            return cls()
        mode = str(df["mode"].iloc[0])
        sub = df[df["kind"] == mode] if mode in ("daily", "weekly") else df.iloc[0:0]
        points = sorted((int(m), bool(o)) for m, o in zip(sub["minute"], sub["on"], strict=True))
        return cls(mode=mode, points=points)

    def is_off(self, when):
        """Check whether the WLAN is switched off.

        :param when: A datetime/Timestamp, or a DatetimeIndex (vectorised).
        :return: bool, or a boolean numpy array for an index.
        """
        if not self.points:
            return np.zeros(len(when), dtype=bool) if isinstance(when, pd.DatetimeIndex) else False
        times = np.array([m for m, _ in self.points])
        states = np.array([o for _, o in self.points])
        idx = when if isinstance(when, pd.DatetimeIndex) else pd.DatetimeIndex([when])
        minute = idx.hour * 60 + idx.minute
        if self.mode == "weekly":
            minute = idx.dayofweek * 1440 + minute
        pos = np.searchsorted(times, np.asarray(minute), side="right") - 1  # -1 wraps to the last point
        off = ~states[pos]
        return off if isinstance(when, pd.DatetimeIndex) else bool(off[0])

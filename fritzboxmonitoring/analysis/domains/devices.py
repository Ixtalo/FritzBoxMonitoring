"""Connected LAN/WLAN devices analysis.

Parsed from ``generic.json → landevice.result.landevice``.
"""

from datetime import datetime
import logging

import pandas as pd

from fritzboxmonitoring.analysis.parsers.common import parse_json_entry
from fritzboxmonitoring.analysis.storage.snapshot import epoch_to_local, single_row_frame, zip_extractor


logger = logging.getLogger(__name__)

DEVICE_COLUMNS = [
    "key",
    "mac",
    "name",
    "ip",
    "active",
    "online",
    "connection",
    "speed",
    "lastused",
    "vendor",
    "device_class",
]


def _device_connection(dev: dict) -> str:
    """Classify the connection medium of a landevice entry."""
    if dev.get("wlan_UIDs"):
        return "wlan"
    if dev.get("ethernetport"):
        return "lan"
    return "other"


def _device_vendor(dev: dict) -> str:
    vendor = dev.get("vendorname") or ""
    if vendor:
        return vendor
    manu = dev.get("manu_name") or ""
    return "" if manu == "0" else manu


def _epoch_or_nat(value) -> pd.Timestamp:
    try:
        ts = float(value)
    except (TypeError, ValueError):
        return pd.NaT
    return pd.Timestamp(epoch_to_local(ts)) if ts > 0 else pd.NaT


@zip_extractor("devices")
def extract_devices(entries, ts: datetime) -> pd.DataFrame | None:
    """Extract the LAN device table of one snapshot (one row per device).

    :param entries: Parsed ZIP entries.
    :param ts: Snapshot time.
    :return: DataFrame with the columns of :data:`DEVICE_COLUMNS` or None.
    """
    generic = entries.get("generic.json")
    devices = parse_json_entry(generic, "landevice", "result", "landevice") if generic else None
    if not isinstance(devices, list) or not devices:
        return None
    rows = []
    for d in devices:
        if not isinstance(d, dict):
            continue
        mac = d.get("mac") or ""
        try:
            speed = int(d.get("speed") or 0)
        except ValueError:
            speed = 0
        rows.append(
            {
                "key": mac or d.get("UID") or d.get("name") or "",
                "mac": mac,
                "name": d.get("name") or d.get("friendly_name") or "",
                "ip": d.get("ip") or "",
                "active": d.get("active") == "1",
                "online": d.get("online") == "1",
                "connection": _device_connection(d),
                "speed": speed,
                "lastused": _epoch_or_nat(d.get("lastused")),
                "vendor": _device_vendor(d),
                "device_class": d.get("device_class") or "",
            }
        )
    if not rows:
        return None
    return pd.DataFrame(rows, columns=DEVICE_COLUMNS, index=pd.DatetimeIndex([ts] * len(rows), name="datetime"))


@zip_extractor("devices_count")
def extract_devices_count(entries, ts: datetime) -> pd.DataFrame | None:
    """Count the connected devices of one snapshot.

    ``wlan`` and ``ethernet`` count ACTIVE devices only.

    :param entries: Parsed ZIP entries.
    :param ts: Snapshot time.
    :return: One-row DataFrame with total, active, online, wlan, ethernet or None.
    """
    generic = entries.get("generic.json")
    devices = parse_json_entry(generic, "landevice", "result", "landevice") if generic else None
    if not devices or not isinstance(devices, list):
        return None
    active = [d for d in devices if d.get("active") == "1"]
    return single_row_frame(
        ts,
        {
            "total": len(devices),
            "active": len(active),
            "online": sum(1 for d in devices if d.get("online") == "1"),
            "wlan": sum(1 for d in active if d.get("wlan_UIDs", "")),
            "ethernet": sum(1 for d in active if d.get("ethernetport", "")),
        },
    )


def device_churn(history: pd.DataFrame, freq: str = "ME", gone_after: pd.Timedelta | None = None) -> pd.DataFrame:
    """Count new and disappeared devices per period.

    A device is *new* in the period of its first appearance in the history and *disappeared* in the
    period it was last seen active, provided that this is more than ``gone_after`` before the end
    of the history.

    :param history: Long frame (``key``, ``active`` columns, snapshot index), e.g. ``Dataset.devices_history``.
    :param freq: Resample rule, e.g. "ME" or "MS".
    :param gone_after: Grace period before a device counts as gone (default 14 days).
    :return: DataFrame indexed by period with columns ``new`` and ``disappeared``.
    """
    if history is None or history.empty:
        return pd.DataFrame(columns=["new", "disappeared"])
    gone_after = gone_after if gone_after is not None else pd.Timedelta(days=14)
    first_seen = history.groupby("key").apply(lambda g: g.index.min(), include_groups=False)
    active = history[history["active"]]
    last_seen = active.groupby("key").apply(lambda g: g.index.max(), include_groups=False)
    last_seen = last_seen[last_seen < history.index.max() - gone_after]
    new = pd.Series(1, index=pd.DatetimeIndex(first_seen.values)).resample(freq).sum()
    gone = pd.Series(1, index=pd.DatetimeIndex(last_seen.values)).resample(freq).sum()
    out = pd.concat([new.rename("new"), gone.rename("disappeared")], axis=1).fillna(0).astype(int)
    return out.sort_index()

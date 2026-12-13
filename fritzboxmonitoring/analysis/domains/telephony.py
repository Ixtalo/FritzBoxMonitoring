"""Telephony (call list aggregates) snapshot extractor."""

from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from fritzboxmonitoring.analysis.parsers.common import parse_number
from fritzboxmonitoring.analysis.storage.snapshot import zip_extractor


# FritzBox call list types (verified against the fields: 4 is by far the most frequent for a
# handset, 1/2/3 for incoming; 3 = rejected is the least certain mapping).
CALL_TYPE_LABELS = {1: "eingehend", 2: "verpasst", 3: "abgewiesen", 4: "ausgehend"}
CALL_COLUMNS = ["id", "duration", "call_type", "call_type_label", "port_name"]


def _int(value: Any, default: int) -> int:
    number = parse_number(value, fallback=float("nan"))
    return default if np.isnan(number) else int(number)


def _parse_duration(text: Any) -> pd.Timedelta:
    """Parse ``H:MM`` into a Timedelta."""
    try:
        hours, minutes = str(text).split(":")
        return pd.Timedelta(hours=int(hours), minutes=int(minutes))
    except ValueError:
        return pd.NaT


@zip_extractor("calls")
def extract_calls(entries: Any, ts: datetime) -> pd.DataFrame | None:
    """Extract the call list WITHOUT personal data (no number, name, MSN, area).

    The list holds at most ~400 calls, so consecutive snapshots overlap; de-duplicate by ``id``.

    :param entries: Parsed ZIP entries (``dino_phonecalls.json`` or legacy ``phonecalls.json``).
    :param ts: Snapshot time.
    :return: DataFrame indexed by call time with the columns of :data:`CALL_COLUMNS` or None.
    """
    del ts
    data = entries.get("dino_phonecalls.json") or entries.get("phonecalls.json")
    calls = data.get("calls") if isinstance(data, dict) else data
    if not isinstance(calls, list):
        return None
    items = [c for c in calls if isinstance(c, dict)]
    when = pd.to_datetime([c.get("date") for c in items], format="%d.%m.%y %H:%M", errors="coerce")
    times, rows = [], []
    for c, ts_call in zip(items, when, strict=True):
        if pd.isna(ts_call):
            continue
        ctype = _int(c.get("call_type", c.get("type")), 0)
        times.append(ts_call)
        rows.append(
            {
                "id": _int(c.get("id"), -1),
                "duration": _parse_duration(c.get("duration")),
                "call_type": ctype,
                "call_type_label": CALL_TYPE_LABELS.get(ctype, "unbekannt"),
                "port_name": str(c.get("port_name") or "").replace("\xa0", " "),
            }
        )
    if not rows:
        return None
    return pd.DataFrame(rows, columns=CALL_COLUMNS, index=pd.DatetimeIndex(times, name="datetime"))

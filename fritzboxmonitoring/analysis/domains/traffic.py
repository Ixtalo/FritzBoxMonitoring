"""Internet traffic analysis.

Parsed from ``generic.json → inetstat.result.{Today,Yesterday,ThisWeek,LastWeek,ThisMonth,LastMonth,Total}``.
"""

from datetime import datetime, timedelta
import logging

import pandas as pd

from fritzboxmonitoring.analysis.parsers.common import parse_json_entry
from fritzboxmonitoring.analysis.storage.snapshot import epoch_to_local, single_row_frame, zip_extractor


logger = logging.getLogger(__name__)

GIB = 1024**3

# inetstat periods exposed as columns ``<period>_rx_gib`` / ``<period>_tx_gib``
TRAFFIC_PERIODS = {
    "Today": "today",
    "Yesterday": "yesterday",
    "ThisWeek": "this_week",
    "LastWeek": "last_week",
    "ThisMonth": "this_month",
    "LastMonth": "last_month",
    "Total": "total",
}


def _combine_bytes(entry: dict, prefix: str) -> int:
    """Combine High/Low 32-bit integers into a single 64-bit byte value.

    :param entry: Dict with keys like "BytesReceivedHigh", "BytesReceivedLow".
    :param prefix: Key prefix, e.g., "BytesReceived".
    :return: Combined 64-bit value.
    """
    high = int(entry.get(f"{prefix}High", 0))
    low = int(entry.get(f"{prefix}Low", 0))
    return high * (2**32) + low


@zip_extractor("traffic")
def extract_traffic(entries, ts: datetime) -> pd.DataFrame | None:
    """Extract the Internet traffic counters of one snapshot.

    Columns: ``<period>_rx_gib``, ``<period>_tx_gib``, ``<period>_conn_seconds`` for period in
    today, yesterday, this_week, last_week, this_month, last_month, total; ``box_time`` (the
    FritzBox ``TimeStamp`` as local datetime).

    :param entries: Parsed ZIP entries.
    :param ts: Snapshot time.
    :return: One-row DataFrame or None.
    """
    generic = entries.get("generic.json")
    inetstat = parse_json_entry(generic, "inetstat", "result") if generic else None
    if not isinstance(inetstat, dict):
        return None
    row: dict = {}
    for key, name in TRAFFIC_PERIODS.items():
        value = inetstat.get(key)
        entry = value[0] if isinstance(value, list) and value else None
        if not isinstance(entry, dict):
            row.update({f"{name}_rx_gib": float("nan"), f"{name}_tx_gib": float("nan")})
            row[f"{name}_conn_seconds"] = float("nan")
            continue
        row[f"{name}_rx_gib"] = _combine_bytes(entry, "BytesReceived") / GIB
        row[f"{name}_tx_gib"] = _combine_bytes(entry, "BytesSent") / GIB
        row[f"{name}_conn_seconds"] = float(entry.get("PhyConnTimeOutgoing", "nan"))
    if all(pd.isna(v) for v in row.values()):
        return None
    try:
        row["box_time"] = pd.Timestamp(epoch_to_local(float(inetstat["TimeStamp"])))
    except (KeyError, TypeError, ValueError):
        row["box_time"] = pd.NaT
    return single_row_frame(ts, row)


def monthly_traffic(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate per-snapshot traffic to one row per calendar month.

    ``this_month`` counters grow during the month, so the maximum per month is used. Months seen
    only through the ``last_month`` counter of a later snapshot are filled in (``last_month`` of a
    snapshot in month M belongs to month M-1).

    :param df: Frame from :func:`extract_traffic` (concatenated snapshots).
    :return: DataFrame indexed by month start with rx_gib, tx_gib, source ("this_month"/"last_month").
    """
    if df is None or df.empty or "this_month_rx_gib" not in df.columns:
        return pd.DataFrame(columns=["rx_gib", "tx_gib", "source"])
    month = df.index.to_period("M")

    this = (
        df[["this_month_rx_gib", "this_month_tx_gib"]]
        .set_axis(["rx_gib", "tx_gib"], axis=1)
        .groupby(month)
        .max()
        .dropna(how="all")
    )
    this["source"] = "this_month"

    last = (
        df[["last_month_rx_gib", "last_month_tx_gib"]].set_axis(["rx_gib", "tx_gib"], axis=1).groupby(month - 1).max()
    ).dropna(how="all")
    last = last[~last.index.isin(this.index)]
    last["source"] = "last_month"

    out = pd.concat([this, last]).sort_index()
    out.index = out.index.to_timestamp()
    out.index.name = "month"
    return out


def daily_traffic(df: pd.DataFrame) -> pd.DataFrame:
    """Derive daily traffic from the ``yesterday`` counters.

    A snapshot taken on day D carries the final traffic of day D-1, so the value is assigned to
    D-1; several snapshots of the same day are de-duplicated (maximum).

    :param df: Frame from :func:`extract_traffic` (concatenated snapshots).
    :return: DataFrame indexed by day with rx_gib, tx_gib.
    """
    if df is None or df.empty or "yesterday_rx_gib" not in df.columns:
        return pd.DataFrame(columns=["rx_gib", "tx_gib"])
    sub = df[["yesterday_rx_gib", "yesterday_tx_gib"]].set_axis(["rx_gib", "tx_gib"], axis=1).dropna(how="all")
    day = sub.index.normalize() - timedelta(days=1)
    out = sub.groupby(day).max().sort_index()
    out.index.name = "date"
    return out

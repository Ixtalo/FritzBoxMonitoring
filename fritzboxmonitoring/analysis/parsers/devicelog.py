"""Device log parsing and analysis.

Parse FritzBox device log entries, especially DSL sync loss events,
connection drops, and other notable events.
"""

from datetime import datetime
import logging
from pathlib import Path
import re
from typing import Literal

import numpy as np
import pandas as pd

from fritzboxmonitoring.analysis.parsers.common import read_gzip_text


logger = logging.getLogger(__name__)

# Common FritzBox log line pattern: "DD.MM.YY HH:MM:SS <message>"
LOG_LINE_PATTERN = re.compile(r"^(\d{2}\.\d{2}\.\d{2,4})\s+(\d{2}:\d{2}:\d{2})\s+(.+)$")

# Connection-related patterns
CONNECTION_PATTERNS = {
    "dsl_sync_lost": re.compile(r"DSL antwortet nicht|Keine DSL-Synchronisierung", re.IGNORECASE),
    "dsl_sync_start": re.compile(r"DSL-Synchronisierung beginnt", re.IGNORECASE),
    "dsl_available": re.compile(r"DSL ist verfügbar", re.IGNORECASE),
    "internet_connected": re.compile(r"Internetverbindung wurde erfolgreich hergestellt", re.IGNORECASE),
    "internet_disconnected": re.compile(r"Internetverbindung wurde getrennt", re.IGNORECASE),
    "ppp_timeout": re.compile(r"PPPoE-Fehler|Zeitüberschreitung bei der PPP", re.IGNORECASE),
}

# Pattern used in the notebook for counting sync loss events
DSL_SYNC_LOSS_FILTER = re.compile(r"DSL antwortet nicht \(Keine DSL-Synchronisierung\)")


AVAILABILITY_COLUMNS = ["observed_hours", "outage_hours", "availability_pct", "outages"]

_PERIOD_ALIASES = {
    "YE": "Y",
    "YS": "Y",
    "QE": "Q",
    "QS": "Q",
    "ME": "M",
    "MS": "M",
    "h": "h",
    "H": "h",
    "T": "min",
}


def _period_freq(rule: str) -> str:
    """Translate a resample offset alias (e.g. "ME") to a Period frequency (e.g. "M")."""
    match = re.fullmatch(r"(\d*)([A-Za-z]+)(-[A-Za-z]+)?", rule.strip())
    if not match:
        return rule
    count, base, anchor = match.groups()
    return f"{count}{_PERIOD_ALIASES.get(base, base)}{anchor or ''}"


def window_availability(
    span: tuple[pd.Timestamp, pd.Timestamp] | None,
    intervals: pd.DataFrame | None,
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    count_by: Literal["overlap", "begin"] = "overlap",
) -> dict | None:
    """Compute the availability of an arbitrary window from the outage intervals.

    :param span: Observation span of the device log (first, last entry).
    :param intervals: Outage intervals with ``begin``, ``end`` columns.
    :param start: Window start.
    :param end: Window end.
    :param count_by: Count outages overlapping the window ("overlap") or beginning in it ("begin").
    :return: Dict with the ``AVAILABILITY_COLUMNS`` keys; None without overlap of window and span.
    """
    if span is None:
        return None
    lo, hi = max(start, span[0]), min(end, span[1])
    if hi <= lo:
        return None
    if intervals is None or intervals.empty:
        begins = ends = np.array([], "datetime64[ns]")
    else:
        begins = pd.to_datetime(intervals["begin"]).to_numpy()
        ends = pd.to_datetime(intervals["end"]).to_numpy()
    return _window_stats(begins, ends, lo, hi, count_by)


def _window_stats(begins: np.ndarray, ends: np.ndarray, lo: pd.Timestamp, hi: pd.Timestamp, count_by: str) -> dict:
    """Compute availability figures for the (already clipped, non-empty) window ``[lo, hi]``."""
    lo64, hi64 = lo.to_datetime64(), hi.to_datetime64()
    overlap = np.clip(np.minimum(ends, hi64) - np.maximum(begins, lo64), np.timedelta64(0), None)
    outage_h = float(overlap.sum() / np.timedelta64(1, "h")) if len(overlap) else 0.0
    observed_h = (hi - lo).total_seconds() / 3600
    if count_by == "begin":
        count = int(((begins >= lo64) & (begins < hi64)).sum())
    else:
        count = int((overlap > np.timedelta64(0)).sum())
    return {
        "observed_hours": observed_h,
        "outage_hours": outage_h,
        "availability_pct": 100.0 * (1.0 - outage_h / observed_h),
        "outages": count,
    }


def availability_per_period(
    span: tuple[pd.Timestamp, pd.Timestamp] | None, intervals: pd.DataFrame, rule: str = "ME"
) -> pd.DataFrame:
    """Compute observed time, outage time and availability per period.

    :param span: Observation span (first, last log entry) or None.
    :param intervals: Outage intervals with ``begin``, ``end`` columns.
    :param rule: Pandas offset alias of the period.
    :return: DataFrame indexed by period start (see ``DeviceLogAnalyzer.get_availability_per_period``).
    """
    empty = pd.DataFrame(columns=AVAILABILITY_COLUMNS, index=pd.DatetimeIndex([], name="period"))
    if span is None or span[1] <= span[0]:
        return empty
    freq = _period_freq(rule)
    first, last = span
    rows = {}
    for period in pd.period_range(pd.Period(first, freq=freq), pd.Period(last, freq=freq)):
        res = window_availability(span, intervals, period.start_time, (period + 1).start_time, count_by="begin")
        if res is not None:
            rows[period.start_time] = res
    if not rows:
        return empty
    out = pd.DataFrame.from_dict(rows, orient="index", columns=AVAILABILITY_COLUMNS)
    out.index.name = "period"
    return out


def sync_loss_intervals_from_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate DSL sync loss intervals from a raw log DataFrame (index=timestamp, col=message).

    Pairs ``dsl_sync_lost`` with the subsequent ``internet_connected`` event, matching
    :meth:`DeviceLogAnalyzer.get_sync_loss_intervals`.
    """
    empty = pd.DataFrame(columns=["begin", "end", "duration"])
    if df is None or df.empty:
        return empty
    msg = df["message"].astype(str)
    lost = msg.str.contains(CONNECTION_PATTERNS["dsl_sync_lost"], regex=True)
    connected = msg.str.contains(CONNECTION_PATTERNS["internet_connected"], regex=True)
    mask = lost | connected
    if not mask.any():
        return empty
    intervals = []
    loss_start = None
    for ts, is_lost in zip(df.index[mask], lost[mask].to_numpy(), strict=True):
        if is_lost and loss_start is None:
            loss_start = ts
        elif not is_lost and loss_start is not None:
            intervals.append({"begin": loss_start, "end": ts, "duration": ts - loss_start})
            loss_start = None
    if not intervals:
        return empty
    out = pd.DataFrame(intervals)
    out.index = out["begin"]
    return out


class DeviceLogEntry:
    """A single parsed device log entry."""

    def __init__(self, timestamp: datetime, message: str):
        """Initialize log entry.

        :param timestamp: Parsed datetime of the log entry.
        :param message: Log message text.
        """
        self.timestamp = timestamp
        self.message = message

    def __repr__(self):
        """Get a string representation."""
        return f"DeviceLogEntry({self.timestamp}, {self.message[:50]}...)"


class DeviceLogAnalyzer:
    """Parse and analyze FritzBox device logs."""

    def __init__(self, log_lines: list[str] | None = None):
        """Initialize with log lines.

        :param log_lines: Pre-loaded log lines (optional, can load later).
        """
        self._entries: list[DeviceLogEntry] = []
        self._sorted: list[DeviceLogEntry] | None = None
        if log_lines:
            self.parse_lines(log_lines)

    @classmethod
    def from_gzip(cls, filepath: Path) -> "DeviceLogAnalyzer":
        """Create analyzer from a gzipped log file.

        :param filepath: Path to .gz log file.
        :return: Initialized DeviceLogAnalyzer.
        """
        logger.info("Loading log from '%s' ...", filepath)
        lines = read_gzip_text(filepath).splitlines(keepends=True)
        analyzer = cls()
        analyzer.parse_lines(lines)
        return analyzer

    @classmethod
    def from_file(cls, filepath: Path) -> "DeviceLogAnalyzer":
        """Create analyzer from a plain text log file.

        :param filepath: Path to log file.
        :return: Initialized DeviceLogAnalyzer.
        """
        lines = filepath.read_text(encoding="utf-8", errors="replace").splitlines()
        analyzer = cls()
        analyzer.parse_lines(lines)
        return analyzer

    def parse_lines(self, lines: list[str]) -> None:
        """Parse log lines into structured entries.

        Deduplicates lines automatically (like the notebook's `set()`).

        :param lines: Raw log file lines.
        """
        self._sorted = None
        seen = set()
        for line in lines:
            line = line.strip()  # noqa: PLW2901
            if not line or line in seen:
                continue
            seen.add(line)

            match = LOG_LINE_PATTERN.match(line)
            if not match:
                logger.debug("Could not parse log line: %s", line[:80])
                continue

            date_str, time_str, message = match.groups()
            try:
                # manual parsing is ~10x faster than strptime (the log has >100k lines)
                year = int(date_str[6:])
                if len(date_str) == 8:
                    year += 2000
                ts = datetime(
                    year,
                    int(date_str[3:5]),
                    int(date_str[:2]),
                    int(time_str[:2]),
                    int(time_str[3:5]),
                    int(time_str[6:]),
                )
                self._entries.append(DeviceLogEntry(ts, message))
            except ValueError as ex:
                logger.debug(
                    "Could not parse timestamp '%s %s': %s",
                    date_str,
                    time_str,
                    ex,
                )

    @property
    def entries(self) -> list[DeviceLogEntry]:
        """Get all parsed log entries, sorted by timestamp (cached until the next parse)."""
        if self._sorted is None:
            self._sorted = sorted(self._entries, key=lambda e: e.timestamp)
        return self._sorted

    def to_dataframe(self) -> pd.DataFrame:
        """Convert all entries to a DataFrame.

        :return: DataFrame with 'timestamp' index and 'message' column.
        """
        if not self._entries:
            return pd.DataFrame(columns=["message"])
        data = [{"timestamp": e.timestamp, "message": e.message} for e in self.entries]
        df = pd.DataFrame(data)
        df = df.set_index("timestamp")
        return df

    def filter_by_pattern(self, pattern: re.Pattern) -> list[DeviceLogEntry]:
        """Filter entries matching a regex pattern.

        :param pattern: Compiled regex pattern.
        :return: List of matching entries.
        """
        return [e for e in self.entries if pattern.search(e.message)]

    def get_sync_loss_event_series(self) -> pd.DataFrame:
        """Get sync loss events as a simple event series (1 per event).

        Matches the notebook: filter for "DSL antwortet nicht (Keine DSL-Synchronisierung)"
        and create a DataFrame with an 'event' column of ones.

        :return: DataFrame with DatetimeIndex and 'event' column (int8).
        """
        events = self.filter_by_pattern(DSL_SYNC_LOSS_FILTER)
        if not events:
            return pd.DataFrame(columns=["event"])

        timestamps = [e.timestamp for e in events]
        df = pd.DataFrame(
            np.ones(len(timestamps), dtype=np.int8),
            index=timestamps,
            columns=["event"],
        )
        df.index.name = "timestamp"
        return df

    def get_weekday_hour_counts(self) -> pd.DataFrame:
        """Get sync loss event counts grouped by weekday and hour.

        Produces the weekday x hour pivot table used for heatmaps.

        :return: DataFrame with weekday (0=Mon..6=Sun) as columns, hour as index.
        """
        df = self.get_sync_loss_event_series()
        if df.empty:
            return pd.DataFrame()

        df2 = df.copy()
        df2["weekday"] = df2.index.weekday
        df2["hour"] = df2.index.hour
        pivot = df2.groupby(["hour", "weekday"])["event"].sum().unstack(fill_value=0)
        # Ensure all weekdays present (0-6)
        for wd in range(7):
            if wd not in pivot.columns:
                pivot[wd] = 0
        pivot = pivot[sorted(pivot.columns)]
        return pivot

    def get_dsl_sync_loss_events(self) -> pd.DataFrame:
        """Extract all DSL connection events as a DataFrame.

        :return: DataFrame with DSL event timestamps and event types.
        """
        records = []
        for entry in self.entries:
            for event_type, pattern in CONNECTION_PATTERNS.items():
                if pattern.search(entry.message):
                    records.append(
                        {
                            "timestamp": entry.timestamp,
                            "event_type": event_type,
                            "message": entry.message,
                        }
                    )
                    break

        if not records:
            return pd.DataFrame(columns=["timestamp", "event_type", "message"])

        df = pd.DataFrame(records)
        df = df.set_index("timestamp").sort_index()
        return df

    def get_sync_loss_intervals(self) -> pd.DataFrame:
        """Calculate DSL sync loss intervals.

        Pairs "DSL antwortet nicht" with "Internetverbindung wurde erfolgreich hergestellt"
        (matching the notebook's logic).

        :return: DataFrame with start, end, and duration of each outage.
        """
        events = self.get_dsl_sync_loss_events()
        if events.empty:
            return pd.DataFrame(columns=["begin", "end", "duration"])

        intervals = []
        loss_start = None

        for ts, row in events.iterrows():
            if row["event_type"] == "dsl_sync_lost" and loss_start is None:
                loss_start = ts
            elif row["event_type"] == "internet_connected" and loss_start is not None:
                duration = ts - loss_start
                intervals.append(
                    {
                        "begin": loss_start,
                        "end": ts,
                        "duration": duration,
                    }
                )
                loss_start = None

        if not intervals:
            return pd.DataFrame(columns=["begin", "end", "duration"])

        df = pd.DataFrame(intervals)
        df.index = df["begin"]
        return df

    def get_duration_per_period(self, rule: str = "W-SUN") -> pd.Series:
        """Sum outage duration per time period.

        :param rule: Resample rule (e.g., "1W" for weekly, "ME" for monthly).
        :return: Series with summed timedelta per period.
        """
        intervals = self.get_sync_loss_intervals()
        if intervals.empty:
            return pd.Series(dtype="timedelta64[ns]")
        return intervals["duration"].resample(rule).sum()

    def get_log_span(self) -> tuple[pd.Timestamp, pd.Timestamp] | None:
        """Get the observation span: first and last log entry (any message).

        :return: (first, last) timestamps or None for an empty log.
        """
        entries = self.entries
        if not entries:
            return None
        return pd.Timestamp(entries[0].timestamp), pd.Timestamp(entries[-1].timestamp)

    def get_availability_stats(self) -> dict:
        """Calculate availability statistics (SLA check).

        The observation span is the full log span (first to last entry of ANY message), not the
        span between the first and last sync-loss event.

        :return: Dict with total_outage_hours, timespan_hours, availability_pct.
        """
        span = self.get_log_span()
        if span is None:
            return {"total_outage_hours": 0.0, "timespan_hours": 0.0, "availability_pct": 100.0}

        timespan_hours = (span[1] - span[0]).total_seconds() / 3600
        intervals = self.get_sync_loss_intervals()
        outage_hours = 0.0 if intervals.empty else intervals["duration"].sum().total_seconds() / 3600
        availability = 1.0 - (outage_hours / timespan_hours) if timespan_hours > 0 else 1.0

        return {
            "total_outage_hours": outage_hours,
            "timespan_hours": timespan_hours,
            "availability_pct": availability * 100,
        }

    def get_availability_per_period(self, rule: str = "ME") -> pd.DataFrame:
        """Calculate the availability per calendar period.

        Outages crossing a period border are SPLIT proportionally between the periods
        (``outage_hours``), while the outage is counted (``outages``) in the period of its begin.
        The first/last period only count the observed part of the log span.

        :param rule: Pandas offset alias, e.g. "YE", "ME", "W-SUN", "D".
        :return: DataFrame indexed by period start with observed_hours, outage_hours,
            availability_pct, outages.
        """
        return availability_per_period(self.get_log_span(), self.get_sync_loss_intervals(), rule)

    def get_daily_event_counts(self) -> pd.DataFrame:
        """Count DSL events per day.

        :return: DataFrame with daily event counts by type.
        """
        events = self.get_dsl_sync_loss_events()
        if events.empty:
            return pd.DataFrame()

        events_reset = events.reset_index()
        events_reset["date"] = events_reset["timestamp"].dt.date
        daily = events_reset.groupby(["date", "event_type"]).size().unstack(fill_value=0)
        daily.index = pd.to_datetime(daily.index)
        return daily

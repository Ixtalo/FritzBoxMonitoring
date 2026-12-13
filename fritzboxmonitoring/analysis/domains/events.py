"""Device log events: classification, resync rates, outages and the external IP history.

Built on :class:`~fritzboxmonitoring.analysis.parsers.devicelog.DeviceLogAnalyzer`. The messages of the
FritzBox event log are assigned to a German display category and a severity.
"""

from datetime import datetime
import json
import logging
from pathlib import Path
import re
from typing import Any

import numpy as np
import pandas as pd

from fritzboxmonitoring.analysis.parsers.common import read_gzip_text
from fritzboxmonitoring.analysis.parsers.devicelog import DeviceLogAnalyzer, availability_per_period
from fritzboxmonitoring.analysis.storage.snapshot import zip_extractor


logger = logging.getLogger(__name__)

# (category, severity, regex) - evaluated top-down, the first match wins.
_RULES: list[tuple[str, str, str]] = [
    ("DSL-Sync verloren", "error", r"DSL antwortet nicht|Keine DSL-Synchronisierung"),
    ("DSL-Training", "warning", r"DSL-Synchronisierung beginnt"),
    ("DSL verfügbar", "info", r"DSL ist verfügbar"),
    ("DSL-Datenrate angepasst", "info", r"Anpassung der DSL-Datenrate"),
    ("Zwangstrennung", "warning", r"Zwangstrennung"),
    ("IPv6-Präfix", "info", r"IPv6"),
    ("Internet verbunden", "info", r"Internetverbindung wurde erfolgreich hergestellt"),
    ("Internet getrennt", "warning", r"Internetverbindung wurde getrennt"),
    ("PPP-Timeout/PPPoE-Fehler", "error", r"PPPoE-Fehler|Zeitüberschreitung bei der PPP"),
    ("Anmeldung Anbieter fehlgeschlagen", "error", r"Anmeldung beim Internetanbieter ist fehlgeschlagen"),
    ("WLAN-Autokanal", "info", r"WLAN-Autokanal"),
    ("DFS/Radar", "warning", r"RADAR|Radar|Zero Wait DFS|bevorrechtigt"),
    ("WLAN sonstig", "info", r"WLAN"),
    ("Telefonie-Fehler", "warning", r"Internettelefonie|Anmeldung der Internetrufnummer"),
    ("Anmeldung Benutzeroberfläche", "info", r"Benutzeroberfläche"),
]
CATEGORIES = [c for c, _, _ in _RULES] + ["Sonstiges"]
EVENT_COLUMNS = ["message", "source", "category", "severity"]

_SOURCE_PATTERN = r"^\[(?P<source>[^\]]+)\]\s*"
_RATE_PATTERN = r"verfügbar.*?(?P<ds>\d+)/(?P<us>\d+)\s*kbit/s"


def classify_events(df: pd.DataFrame) -> pd.DataFrame:
    """Classify log messages into categories and severities.

    :param df: Frame with a ``message`` column and a timestamp index (``DeviceLogAnalyzer.to_dataframe``).
    :return: DataFrame with message (prefix stripped), source (``fritzboxNNNN`` or empty), category, severity.
    """
    if df is None or df.empty:
        return pd.DataFrame(columns=EVENT_COLUMNS, index=pd.DatetimeIndex([], name="timestamp"))
    raw = df["message"].astype(str)
    source = raw.str.extract(_SOURCE_PATTERN)["source"].fillna("")
    message = raw.str.replace(_SOURCE_PATTERN, "", regex=True)

    conditions = [message.str.contains(rx, regex=True).to_numpy() for _, _, rx in _RULES]
    category = np.select(conditions, [c for c, _, _ in _RULES], default="Sonstiges")
    severity_map = {c: s for c, s, _ in _RULES}
    severity = pd.Series(category).map(severity_map).fillna("info").to_numpy()
    # failed UI logins are noteworthy
    failed_login = (category == "Anmeldung Benutzeroberfläche") & message.str.contains(
        "fehlgeschlagen|nicht erfolgreich"
    )
    severity = np.where(failed_login, "warning", severity)

    out = pd.DataFrame(
        {"message": message.to_numpy(), "source": source.to_numpy(), "category": category, "severity": severity},
        index=df.index,
    )
    out.index.name = "timestamp"
    return out


def resync_rates(events: pd.DataFrame) -> pd.DataFrame:
    """Extract the negotiated rates from "DSL ist verfügbar (... mit X/Y kbit/s)" events.

    :param events: Output of :func:`classify_events`.
    :return: DataFrame indexed by timestamp with ds_kbit and us_kbit.
    """
    empty = pd.DataFrame(columns=["ds_kbit", "us_kbit"], index=pd.DatetimeIndex([], name="timestamp"), dtype=float)
    if events is None or events.empty:
        return empty
    sel = events[events["category"] == "DSL verfügbar"]
    if sel.empty:
        return empty
    rates = sel["message"].str.extract(_RATE_PATTERN).dropna().astype(float)
    rates.columns = ["ds_kbit", "us_kbit"]
    rates.index.name = "timestamp"
    return rates


def outage_intervals(analyzer: DeviceLogAnalyzer) -> pd.DataFrame:
    """Get the DSL outage intervals (sync lost -> Internet connected again).

    :param analyzer: Parsed device log.
    :return: DataFrame with begin, end, duration (index = begin).
    """
    return analyzer.get_sync_loss_intervals()


def availability(analyzer: DeviceLogAnalyzer, rule: str = "ME") -> pd.DataFrame:
    """Availability per period (see :meth:`DeviceLogAnalyzer.get_availability_per_period`).

    :param analyzer: Parsed device log.
    :param rule: Pandas offset alias, e.g. "YE" or "ME".
    :return: DataFrame with observed_hours, outage_hours, availability_pct, outages.
    """
    return availability_per_period(analyzer.get_log_span(), analyzer.get_sync_loss_intervals(), rule)


# --- external IP history (myip.log.gz) ---------------------------------------------------------

IP_COLUMNS = ["seq", "timestamp", "external_ip", "external_ipv6"]
_TS_PREFIX = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})")
_IP4 = re.compile(r"""["']external_ip["']\s*:\s*["']([^"']+)["']""")
_IP6 = re.compile(r"""["']external_ipv6["']\s*:\s*["']([^"']+)["']""")


def _parse_iso_local(value: object) -> pd.Timestamp:
    """Parse an ISO-8601 timestamp string as tz-naive local wall-clock time (or NaT)."""
    if not isinstance(value, str) or not value:
        return pd.NaT
    try:
        return pd.Timestamp(datetime.fromisoformat(value).replace(tzinfo=None))
    except ValueError:
        return pd.NaT


def load_ip_history(path: Path) -> pd.DataFrame:
    """Parse the external IP history log.

    Supports pure JSONL lines with an ISO-8601 ``timestamp`` field (current format from ``myip``
    and normalized history) as well as legacy lines like ``2020-05-21 22:44:31,806 INFO {dict}``,
    ``YYYY-MM-DD HH:MM:SS INFO {json}``, and plain JSON lines without timestamp (``NaT``).
    ``seq`` keeps the order of appearance; unparsable lines are skipped.

    :param path: Path to ``myip.log.gz``.
    :return: DataFrame with seq, timestamp, external_ip, external_ipv6 (one row per measurement).
    """
    empty = pd.DataFrame(columns=IP_COLUMNS)
    if not path.is_file():
        return empty
    text = read_gzip_text(path)
    rows = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("{"):
            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError:
                obj = None
            if isinstance(obj, dict):
                ip4 = obj.get("external_ip") or ""
                ip6 = obj.get("external_ipv6") or ""
                if not ip4 and not ip6:
                    continue
                rows.append(
                    {
                        "seq": len(rows),
                        "timestamp": _parse_iso_local(obj.get("timestamp")),
                        "external_ip": str(ip4),
                        "external_ipv6": str(ip6),
                    }
                )
                continue

        m4 = _IP4.findall(stripped)
        if not m4:
            continue
        m6 = _IP6.findall(stripped)
        ts_match = _TS_PREFIX.match(stripped)
        rows.append(
            {
                "seq": len(rows),
                "timestamp": pd.Timestamp(ts_match.group(1)) if ts_match else pd.NaT,
                "external_ip": m4[-1],
                "external_ipv6": m6[-1] if m6 else "",
            }
        )
    if not rows:
        return empty
    df = pd.DataFrame(rows, columns=IP_COLUMNS)
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    return df


def ip_changes(history: pd.DataFrame) -> pd.DataFrame:
    """Reduce the IP history to the rows where the IPv4 or IPv6 address changed.

    :param history: Output of :func:`load_ip_history`.
    :return: DataFrame with the same columns, first row and every change only.
    """
    if history is None or history.empty:
        return pd.DataFrame(columns=IP_COLUMNS)
    key = history["external_ip"] + "|" + history["external_ipv6"]
    return history[key != key.shift()].reset_index(drop=True)


def _eventlog_lines(entries: Any) -> list[str]:
    """Extract raw ``DD.MM.YY HH:MM:SS <msg>`` lines from ``dino_eventlog.json`` or TR-064 fallback."""
    raw = entries.get("dino_eventlog.json")
    if isinstance(raw, list):
        lines = [
            f"{item['date']} {item['time']} {item['msg']}"
            for item in raw
            if isinstance(item, dict)
            and isinstance(item.get("date"), str)
            and isinstance(item.get("time"), str)
            and isinstance(item.get("msg"), str)
        ]
        if lines:
            return lines
    tr064 = entries.get("tr064.json")
    if isinstance(tr064, dict):
        devlog = (tr064.get("DeviceInfo1") or {}).get("GetInfo", {}).get("NewDeviceLog")
        if isinstance(devlog, str) and devlog and devlog != "<REMOVED>":
            return devlog.splitlines()
    return []


@zip_extractor("eventlog")
def extract_eventlog(entries: Any, ts: datetime) -> pd.DataFrame | None:
    """Extract device log entries from ``dino_eventlog.json`` (or TR-064 fallback ``NewDeviceLog``).

    :param entries: Parsed ZIP entries.
    :param ts: Snapshot time (unused; each event carries its own timestamp).
    :return: DataFrame indexed by ``timestamp`` with column ``message``, or None.
    """
    del ts
    lines = _eventlog_lines(entries)
    if not lines:
        return None
    df = DeviceLogAnalyzer(lines).to_dataframe()
    return df if not df.empty else None

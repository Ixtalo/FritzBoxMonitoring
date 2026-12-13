"""Snapshot extraction: one pass over every data source, many pure extractors.

A *source* is either a ``*_fritzbox-data.zip`` archive (new format) or a legacy
directory ``YYYY-MM-DD_HHMMSS/`` holding captured HTML pages. Every source is opened
exactly once; all registered extractors then work on the already parsed content.

Extractors are pure functions registered by name:

- ZIP extractors: ``fn(entries: Mapping[str, Any], ts: datetime) -> DataFrame | None``.
  ``entries`` maps the JSON entry name (e.g. ``"dslOv.json"``) to its parsed content
  (parsed lazily on first access); ``ts`` is the snapshot time (naive local time).
- HTML extractors: ``fn(directory: Path, ts: datetime) -> DataFrame | None``.

Frames produced by a ZIP and an HTML extractor with the *same name* are concatenated
by :class:`~fritzboxmonitoring.analysis.dataset.Dataset`, so they must share columns.

All timestamps are naive local times (see :func:`epoch_to_local`).
"""

from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime
import json
import logging
import os
from pathlib import Path
import re
from typing import Any
import zipfile
from zoneinfo import ZoneInfo

import pandas as pd


logger = logging.getLogger(__name__)

# Bump whenever an extractor changes its output; invalidates all cached results.
EXTRACTOR_VERSION = 2

# Time zone of the FritzBox (legacy HTML file names and the device log use local time).
LOCAL_TZ = ZoneInfo(os.environ.get("FBMON_TZ", "Europe/Berlin"))

ZipExtractor = Callable[[Mapping[str, Any], datetime], "pd.DataFrame | None"]
HtmlExtractor = Callable[[Path, datetime], "pd.DataFrame | None"]

ZIP_EXTRACTORS: dict[str, ZipExtractor] = {}
HTML_EXTRACTORS: dict[str, HtmlExtractor] = {}

_DIRNAME_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{6}$")


def zip_extractor(name: str) -> Callable[[ZipExtractor], ZipExtractor]:
    """Register a ZIP extractor under a result name.

    :param name: Result name (key in the dict returned by :func:`extract_source`).
    :return: Decorator returning the function unchanged.
    """

    def decorator(fn: ZipExtractor) -> ZipExtractor:
        ZIP_EXTRACTORS[name] = fn
        return fn

    return decorator


def html_extractor(name: str) -> Callable[[HtmlExtractor], HtmlExtractor]:
    """Register a legacy-HTML extractor under a result name.

    :param name: Result name (key in the dict returned by :func:`extract_source`).
    :return: Decorator returning the function unchanged.
    """

    def decorator(fn: HtmlExtractor) -> HtmlExtractor:
        HTML_EXTRACTORS[name] = fn
        return fn

    return decorator


def epoch_to_local(ts: float) -> datetime:
    """Convert a UNIX timestamp to naive local (FritzBox) time.

    :param ts: Seconds since the epoch.
    :return: Naive datetime in :data:`LOCAL_TZ`.
    """
    return datetime.fromtimestamp(ts, UTC).astimezone(LOCAL_TZ).replace(tzinfo=None)


def parse_dirname_datetime(path: Path) -> datetime | None:
    """Parse the datetime of a legacy directory name ``YYYY-MM-DD_HHMMSS``.

    :param path: Directory path.
    :return: Datetime or None if the name does not match.
    """
    if not _DIRNAME_PATTERN.match(path.name):
        return None
    return datetime.strptime(path.name, "%Y-%m-%d_%H%M%S")


def is_legacy_dir(path: Path) -> bool:
    """Check whether a path is a legacy snapshot directory.

    :param path: Path to check.
    :return: True for directories named ``YYYY-MM-DD_HHMMSS``.
    """
    return path.is_dir() and bool(_DIRNAME_PATTERN.match(path.name))


def find_html(directory: Path, suffix: str) -> Path | None:
    """Find a legacy HTML file ``*_<suffix>`` in a snapshot directory.

    :param directory: Snapshot directory.
    :param suffix: File name suffix, e.g. ``"dslinfo_dsl.html"``.
    :return: First matching file or None.
    """
    return next(iter(sorted(directory.glob(f"*_{suffix}"))), None)


def snapshot_index(ts: datetime) -> pd.DatetimeIndex:
    """Build the one-element index used by per-snapshot frames.

    :param ts: Snapshot time.
    :return: DatetimeIndex named ``datetime``.
    """
    return pd.DatetimeIndex([ts], name="datetime")


def single_row_frame(ts: datetime, row: Mapping[str, Any] | None) -> pd.DataFrame | None:
    """Build a one-row frame indexed by the snapshot time.

    :param ts: Snapshot time.
    :param row: Column values; None or empty yields None.
    :return: One-row DataFrame or None.
    """
    if not row:
        return None
    return pd.DataFrame([dict(row)], index=snapshot_index(ts))


class ZipEntries(Mapping):
    """Lazy mapping ``entry name -> parsed JSON`` over an open ZIP archive."""

    def __init__(self, zf: zipfile.ZipFile):
        """Initialize with an open archive.

        :param zf: Open ZipFile (owned by the caller).
        """
        self._zf = zf
        self._names = {n for n in zf.namelist() if n.endswith(".json")}
        self._cache: dict[str, Any] = {}

    def __getitem__(self, name: str) -> Any:
        """Return the parsed JSON of an entry (None if unparsable)."""
        if name not in self._names:
            raise KeyError(name)
        if name not in self._cache:
            try:
                self._cache[name] = json.loads(self._zf.read(name))
            except (ValueError, zipfile.BadZipFile, OSError) as ex:
                logger.debug("Cannot parse '%s': %s", name, ex)
                self._cache[name] = None
        return self._cache[name]

    def __iter__(self) -> Iterator[str]:
        """Iterate over entry names."""
        return iter(self._names)

    def __len__(self) -> int:
        """Return the number of JSON entries."""
        return len(self._names)


def ensure_extractors_registered() -> None:
    """Import all modules that register extractors (idempotent)."""
    from fritzboxmonitoring.analysis import domains  # noqa: F401, PLC0415


def _run(extractors: Mapping[str, Callable], arg: Any, ts: datetime, out: dict[str, pd.DataFrame]) -> None:
    """Run extractors, collecting non-empty results; errors are logged, not raised."""
    for name, fn in extractors.items():
        try:
            df = fn(arg, ts)
        except Exception as ex:
            logger.debug("Extractor '%s' failed: %s", name, ex)
            continue
        if df is not None and not df.empty:
            out[name] = df


def extract_zip(path: Path) -> dict[str, pd.DataFrame]:
    """Extract all registered frames from one ZIP archive.

    :param path: ZIP file.
    :return: Mapping result name -> frame (always contains ``metadata`` when readable).
    """
    ensure_extractors_registered()
    out: dict[str, pd.DataFrame] = {}
    try:
        with zipfile.ZipFile(path) as zf:
            entries = ZipEntries(zf)
            meta = entries.get("metadata.json")
            if not isinstance(meta, dict) or "timestamp" not in meta:
                logger.warning("No usable metadata.json in '%s'", path.name)
                return out
            ts = epoch_to_local(float(meta["timestamp"]))
            _run(ZIP_EXTRACTORS, entries, ts, out)
    except (zipfile.BadZipFile, OSError) as ex:
        logger.warning("Cannot read '%s': %s", path, ex)
    return out


def extract_html_dir(path: Path) -> dict[str, pd.DataFrame]:
    """Extract all registered frames from one legacy HTML directory.

    :param path: Directory named ``YYYY-MM-DD_HHMMSS``.
    :return: Mapping result name -> frame (always contains ``metadata``).
    """
    ensure_extractors_registered()
    out: dict[str, pd.DataFrame] = {}
    ts = parse_dirname_datetime(path)
    if ts is None:
        return out
    _run(HTML_EXTRACTORS, path, ts, out)
    out["metadata"] = pd.DataFrame(
        {"epoch": [pd.Timestamp(ts).timestamp()], "failed_endpoints": [0]}, index=snapshot_index(ts)
    )
    return out


def extract_source(path: Path) -> dict[str, pd.DataFrame]:
    """Open one source (ZIP or legacy directory) once and run all extractors.

    :param path: ZIP file or legacy snapshot directory.
    :return: Mapping result name -> DataFrame.
    """
    if path.is_dir():
        return extract_html_dir(path)
    return extract_zip(path)

"""Snapshot metadata and firmware version extractors."""

from datetime import datetime
from typing import Any

import pandas as pd

from fritzboxmonitoring.analysis.parsers.common import parse_json_entry
from fritzboxmonitoring.analysis.storage.snapshot import single_row_frame, zip_extractor


@zip_extractor("metadata")
def extract_metadata(entries: Any, ts: datetime) -> pd.DataFrame | None:
    """Extract the snapshot metadata.

    :param entries: Parsed ZIP entries.
    :param ts: Snapshot time.
    :return: One-row DataFrame with epoch, failed_endpoints (count), program_version or None.
    """
    meta = entries.get("metadata.json")
    if not isinstance(meta, dict) or "timestamp" not in meta:
        return None
    failed = meta.get("failed_endpoints")
    return single_row_frame(
        ts,
        {
            "epoch": float(meta["timestamp"]),
            "failed_endpoints": len(failed) if isinstance(failed, (list, dict)) else 0,
            "program_version": str((meta.get("program") or {}).get("version") or ""),
        },
    )


@zip_extractor("firmware")
def extract_firmware(entries: Any, ts: datetime) -> pd.DataFrame | None:
    """Extract the firmware version of one snapshot.

    :param entries: Parsed ZIP entries.
    :param ts: Snapshot time.
    :return: One-row DataFrame with version and nspver (empty string if unknown) or None.
    """
    meta = entries.get("metadata.json") or {}
    version = str(parse_json_entry(meta, "fritzbox", "version") or "")
    data = entries.get("data.json")
    nspver = str(parse_json_entry(data, "data", "fritzos", "nspver") or "") if data else ""
    if not version and not nspver:
        return None
    return single_row_frame(ts, {"version": version, "nspver": nspver})

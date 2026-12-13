"""Snapshot extraction and per-source caching."""

from fritzboxmonitoring.analysis.storage.cache import SnapshotCache, default_cache_dir, source_signature
from fritzboxmonitoring.analysis.storage.snapshot import (
    EXTRACTOR_VERSION,
    HTML_EXTRACTORS,
    LOCAL_TZ,
    ZIP_EXTRACTORS,
    ensure_extractors_registered,
    epoch_to_local,
    extract_html_dir,
    extract_source,
    extract_zip,
    find_html,
    html_extractor,
    is_legacy_dir,
    parse_dirname_datetime,
    single_row_frame,
    snapshot_index,
    zip_extractor,
)


__all__ = [
    "EXTRACTOR_VERSION",
    "HTML_EXTRACTORS",
    "LOCAL_TZ",
    "ZIP_EXTRACTORS",
    "SnapshotCache",
    "default_cache_dir",
    "ensure_extractors_registered",
    "epoch_to_local",
    "extract_html_dir",
    "extract_source",
    "extract_zip",
    "find_html",
    "html_extractor",
    "is_legacy_dir",
    "parse_dirname_datetime",
    "single_row_frame",
    "snapshot_index",
    "source_signature",
    "zip_extractor",
]

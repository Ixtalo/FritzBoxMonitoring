"""Per-source cache of extracted snapshot frames.

Every source (ZIP archive or legacy HTML directory) is extracted once; the result is pickled in a
cache directory keyed by source path + ``mtime_ns`` + size + :data:`EXTRACTOR_VERSION`. Only new or
changed sources are extracted again, entries of removed sources are deleted, and unchanged cache
files are never rewritten.

The default cache directory lives on the RAM disk (``$TEMP``) to avoid SSD writes. The cache is
trusted local data (pickle), never load caches from untrusted locations.
"""

from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
import hashlib
import logging
import multiprocessing
import os
from pathlib import Path
import pickle
import tempfile
from typing import Any

import pandas as pd

from fritzboxmonitoring.analysis.storage import snapshot
from fritzboxmonitoring.analysis.storage.snapshot import EXTRACTOR_VERSION


logger = logging.getLogger(__name__)

_SRC_PREFIX = "src-"
_AUX_PREFIX = "aux-"


def default_cache_dir() -> Path:
    """Get the default cache directory (``<tempdir>/fbmon-cache``).

    :return: Cache directory path (not created).
    """
    return Path(tempfile.gettempdir()) / "fbmon-cache"


def source_signature(path: Path) -> tuple[int, int]:
    """Compute (mtime_ns, size) of a source; for directories the size is the sum of the HTML sizes.

    :param path: ZIP file or legacy snapshot directory.
    :return: Tuple (mtime_ns, size).
    """
    st = path.stat()
    if not path.is_dir():
        return st.st_mtime_ns, st.st_size
    total = 0
    latest = st.st_mtime_ns
    for f in path.glob("*.html"):
        fst = f.stat()
        total += fst.st_size
        latest = max(latest, fst.st_mtime_ns)
    return latest, total


def _name(prefix: str, key: str) -> str:
    return f"{prefix}{hashlib.sha1(key.encode(), usedforsecurity=False).hexdigest()[:24]}.pkl"


class SnapshotCache:
    """Pickle cache of per-source extraction results."""

    def __init__(self, cache_dir: Path | None = None):
        """Initialize the cache.

        :param cache_dir: Directory for cache files (default: :func:`default_cache_dir`).
        """
        self.cache_dir = Path(cache_dir) if cache_dir else default_cache_dir()

    # -- low level -------------------------------------------------------------------------

    def _header(self, path: Path, extra: str = "") -> dict[str, Any]:
        mtime_ns, size = source_signature(path)
        return {"version": EXTRACTOR_VERSION, "path": str(path), "mtime_ns": mtime_ns, "size": size, "extra": extra}

    def _read_file(self, file: Path, header: dict[str, Any]) -> Any | None:
        """Return the payload of a cache file if its header equals ``header``."""
        try:
            with file.open("rb") as fh:
                if pickle.load(fh) != header:
                    return None
                return pickle.load(fh)
        except (OSError, pickle.UnpicklingError, EOFError, AttributeError, ValueError, ImportError):
            return None

    def _write_file(self, file: Path, header: dict[str, Any], payload: Any) -> None:
        """Atomically write header + payload."""
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = file.with_suffix(f".tmp{os.getpid()}")
        with tmp.open("wb") as fh:
            pickle.dump(header, fh, protocol=pickle.HIGHEST_PROTOCOL)
            pickle.dump(payload, fh, protocol=pickle.HIGHEST_PROTOCOL)
        tmp.replace(file)

    def _read(self, file: Path, path: Path, extra: str = "") -> Any | None:
        """Return the cached payload if the header matches the current source state."""
        try:
            return self._read_file(file, self._header(path, extra))
        except OSError:
            return None

    def _write(self, file: Path, path: Path, payload: Any, extra: str = "") -> None:
        self._write_file(file, self._header(path, extra), payload)

    # -- merged blob (all sources at once) ----------------------------------------------------

    @staticmethod
    def sources_key(paths: Iterable[Path]) -> str:
        """Fingerprint of a set of sources (path, mtime, size of every source).

        :param paths: Sources.
        :return: Hex digest.
        """
        h = hashlib.sha1(usedforsecurity=False)
        for p in sorted(paths):
            mtime_ns, size = source_signature(p)
            h.update(f"{p}|{mtime_ns}|{size}\n".encode())
        return h.hexdigest()

    def read_blob(self, name: str, key: str) -> Any | None:
        """Read a blob stored with :meth:`write_blob` if it was written for the same ``key``.

        :param name: Blob name.
        :param key: Fingerprint, e.g. from :meth:`sources_key`.
        :return: Payload or None.
        """
        header = {"version": EXTRACTOR_VERSION, "blob": name, "key": key}
        return self._read_file(self.cache_dir / _name(_AUX_PREFIX, f"blob:{name}"), header)

    def write_blob(self, name: str, key: str, payload: Any) -> None:
        """Store a blob (replaces the previous blob of the same name).

        :param name: Blob name.
        :param key: Fingerprint the payload belongs to.
        :param payload: Picklable payload.
        """
        header = {"version": EXTRACTOR_VERSION, "blob": name, "key": key}
        self._write_file(self.cache_dir / _name(_AUX_PREFIX, f"blob:{name}"), header, payload)

    # -- sources -----------------------------------------------------------------------------

    def load_sources(
        self,
        paths: Iterable[Path],
        workers: int | None = None,
        extractor: Callable[[Path], dict[str, pd.DataFrame]] | None = None,
    ) -> dict[Path, dict[str, pd.DataFrame]]:
        """Load the extraction result of every source, extracting only what is not cached.

        :param paths: Sources (ZIP files / legacy directories).
        :param workers: Processes for the extraction of cache misses (None = automatic, 1 = in-process).
        :param extractor: Extraction function (default :func:`snapshot.extract_source`).
        :return: Mapping source path -> {name: DataFrame}. Vanished sources are skipped.
        """
        extractor = extractor or snapshot.extract_source
        paths = [p for p in paths if p.exists()]
        results: dict[Path, dict[str, pd.DataFrame]] = {}
        misses: list[Path] = []
        for p in paths:
            data = self._read(self.cache_dir / _name(_SRC_PREFIX, str(p)), p)
            if data is None:
                misses.append(p)
            else:
                results[p] = data

        if misses:
            logger.info("Extracting %d new/changed sources (%d cached)", len(misses), len(results))
            for p, data in zip(misses, self._extract(misses, workers, extractor), strict=True):
                results[p] = data
                self._write(self.cache_dir / _name(_SRC_PREFIX, str(p)), p, data)

        self._prune({_name(_SRC_PREFIX, str(p)) for p in paths})
        return results

    @staticmethod
    def _extract(
        paths: list[Path], workers: int | None, extractor: Callable[[Path], dict[str, pd.DataFrame]]
    ) -> list[dict[str, pd.DataFrame]]:
        if workers is None:
            workers = min(os.cpu_count() or 1, 8) if len(paths) > 16 else 1
        if workers <= 1 or len(paths) < 2:
            return [extractor(p) for p in paths]
        # never fork: the Streamlit server is multi-threaded and fork() may deadlock the children
        method = "forkserver" if "forkserver" in multiprocessing.get_all_start_methods() else "spawn"
        try:
            with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context(method)) as pool:
                return list(pool.map(extractor, paths, chunksize=max(1, len(paths) // (workers * 4))))
        except BrokenProcessPool as ex:
            # e.g. a calling script without ``if __name__ == "__main__"`` guard
            logger.warning("Process pool failed (%s), extracting %d sources serially", ex, len(paths))
            return [extractor(p) for p in paths]

    def _prune(self, keep: set[str]) -> None:
        """Delete cache entries of sources that no longer exist."""
        if not self.cache_dir.is_dir():
            return
        for f in self.cache_dir.glob(f"{_SRC_PREFIX}*.pkl"):
            if f.name not in keep:
                f.unlink(missing_ok=True)

    # -- single files (device log, IP log) ---------------------------------------------------

    def get_or_compute(self, name: str, path: Path | None, compute: Callable[[Path], Any]) -> Any | None:
        """Cache the result of ``compute(path)`` for a single input file.

        :param name: Logical name of the result (part of the cache key).
        :param path: Input file; None or missing yields None.
        :param compute: Function computing the (picklable) result from the file.
        :return: Cached or freshly computed result, or None if the file does not exist.
        """
        if path is None or not path.exists():
            return None
        file = self.cache_dir / _name(_AUX_PREFIX, f"{name}:{path}")
        data = self._read(file, path, extra=name)
        if data is None:
            data = compute(path)
            self._write(file, path, data, extra=name)
        return data

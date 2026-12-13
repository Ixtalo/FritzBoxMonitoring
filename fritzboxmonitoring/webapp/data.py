"""Cached data access of the web app.

The app runs as a long-lived service while cron collects new dumps, so the dataset
cache is keyed by a cheap data fingerprint (mtimes of the dump directory and the
device log): new data is picked up on the next page run without a manual reload.
"""

import logging
import os
from pathlib import Path
import time

import streamlit as st

from fritzboxmonitoring.analysis.dataset import Dataset
from fritzboxmonitoring.core.settings import AnalysisConfig
from fritzboxmonitoring.webapp.demo import DEFAULT_SEED, DemoDataset, build_demo_dataset


logger = logging.getLogger(__name__)

DEMO_ENV_VAR = "FBMON_DEMO"
DEMO_SEED_ENV_VAR = "FBMON_DEMO_SEED"
_TRUTHY = {"1", "true", "yes", "on"}


def is_demo_env() -> bool:
    """Return whether demo mode is enabled via the ``FBMON_DEMO`` environment variable.

    :return: True if ``FBMON_DEMO`` is set to a truthy value.
    """
    return os.environ.get(DEMO_ENV_VAR, "").strip().lower() in _TRUTHY


def demo_seed_env() -> int:
    """Return the demo seed configured via ``FBMON_DEMO_SEED`` (default: 42).

    :return: Non-negative integer seed.
    """
    raw = os.environ.get(DEMO_SEED_ENV_VAR, "").strip()
    if not raw:
        return DEFAULT_SEED
    try:
        return max(0, int(raw))
    except ValueError:
        logger.warning("Invalid %s=%r, falling back to default seed %d", DEMO_SEED_ENV_VAR, raw, DEFAULT_SEED)
        return DEFAULT_SEED


def get_demo_seed() -> int:
    """Return the active demo seed (session state or ``FBMON_DEMO_SEED``).

    :return: Integer seed.
    """
    return int(st.session_state.get("demo_seed", demo_seed_env()))


def is_demo_mode() -> bool:
    """Return whether the web app is currently running in demo mode.

    When ``FBMON_DEMO`` is enabled (e.g. ``fbmon web --demo``), demo mode is locked on
    so real data is never loaded.

    :return: True if demo mode is active.
    """
    if is_demo_env():
        return True
    return bool(st.session_state.get("demo_mode", False))


def _mtime_ns(path: Path | None) -> int:
    try:
        return path.stat().st_mtime_ns if path else 0
    except OSError:
        return 0


def data_fingerprint(config: AnalysisConfig) -> tuple[int, int]:
    """Cheap change indicator of the input data (two ``stat`` calls, no directory scan).

    A new or removed dump changes the mtime of the dump directory, appended log lines
    change the mtime of the log file.

    :param config: Analysis configuration.
    :return: Tuple of mtimes (0 for missing paths).
    """
    return _mtime_ns(config.pages_root_dir), _mtime_ns(config.log_file)


@st.cache_resource(show_spinner=False, max_entries=1)
def _load_cached(fingerprint: tuple[int, int]) -> Dataset:
    """Load the dataset for a data fingerprint (only the latest one is kept).

    :param fingerprint: Result of :func:`data_fingerprint` (cache key only).
    :return: Dataset.
    """
    del fingerprint  # cache key only
    # serial only: Streamlit replaces __main__, process pool children would re-run the app script;
    # `fbmon run` keeps the cache warm, so usually only a few new dumps are extracted here
    t0 = time.perf_counter()
    logger.info("Loading dataset ...")
    ds = Dataset.load(AnalysisConfig.from_env(), workers=1)
    logger.info("Dataset loaded in %.1f s", time.perf_counter() - t0)
    return ds


def load_dataset() -> Dataset:
    """Return the dataset, reloading it when the input data changed.

    :return: Dataset.
    :raises RuntimeError: If called while ``FBMON_DEMO`` is enabled.
    """
    if is_demo_env():
        raise RuntimeError("Refusing to load real dataset while FBMON_DEMO is enabled.")
    return _load_cached(data_fingerprint(AnalysisConfig.from_env()))


def dataset_key(ds: object) -> int:
    """Hashable key of a dataset instance for the figure caches (a reloaded dataset gets a new key).

    :param ds: Dataset.
    :return: Key.
    """
    return id(ds)


@st.cache_resource(show_spinner=False, max_entries=4)
def load_demo_dataset(seed: int = DEFAULT_SEED) -> DemoDataset:
    """Return the cached simulated demo dataset for ``seed``.

    :param seed: Random seed for reproducible demo data.
    :return: DemoDataset.
    """
    logger.info("Generating demo dataset (seed=%d) ...", seed)
    return build_demo_dataset(seed=seed)


def get_dataset():
    """Return the cached dataset (or the simulated demo dataset when demo mode is active).

    :return: Dataset (or a compatible object).
    """
    if is_demo_mode():
        return load_demo_dataset(get_demo_seed())
    return load_dataset()


def reload() -> None:
    """Drop all caches so that the next run loads the data again."""
    st.cache_resource.clear()
    st.cache_data.clear()

"""Shared core infrastructure (settings and logging)."""

from fritzboxmonitoring.core.logging import InterceptHandler, setup_logging
from fritzboxmonitoring.core.settings import (
    DEFAULT_TIMEOUT,
    PROJECT_ROOT,
    AnalysisConfig,
    Settings,
    load_settings,
    resolve_env_file,
    resolve_project_path,
)


__all__ = [
    "DEFAULT_TIMEOUT",
    "PROJECT_ROOT",
    "AnalysisConfig",
    "InterceptHandler",
    "Settings",
    "load_settings",
    "resolve_env_file",
    "resolve_project_path",
    "setup_logging",
]

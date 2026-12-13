"""Local conftest.py plugins contain directory-specific hook implementations.

https://docs.pytest.org/en/7.1.x/how-to/writing_plugins.html#localplugin
"""

# pylint: disable=missing-function-docstring, unused-argument, import-outside-toplevel

import os
from pathlib import Path

from loguru import logger
import pytest

from fritzboxmonitoring.core.settings import Settings


FB_VARS = (
    "FB_ADDRESS",
    "FB_USER",
    "FB_PASS",
    "FB_PASSWORD",
    "FB_USE_TLS",
    "FB_TIMEOUT",
    "FB_TLS_CERT",
    "FB_WEBAPI_URL",
    "FB_PAGESROOTDIR",
    "OUTPUT_DIR",
    "MAX_AGE_MINUTES",
    "WEBAPI_MAX_AGE_MINUTES",
    "TEMP",
    "OUTPUT_OWNER",
    "STALE_ALERT_HOURS",
    "DEBUG",
)


# make sure messages are given in English
os.environ["LANG"] = "en"
# unset any http proxies, direct connections are wished
os.unsetenv("HTTP_PROXY")
os.unsetenv("HTTPS_PROXY")
os.environ["NO_PROXY"] = "*"


def pytest_runtest_setup(item):  # pylint: disable=unused-argument
    """Pytest calls this to perform the setup phase for a test item.

    https://docs.pytest.org/en/7.1.x/reference/reference.html#pytest.hookspec.pytest_runtest_setup

    The default implementation runs setup() on item and all of its parents
    (which haven't been setup yet).
    This includes obtaining the values of fixtures required by the item
    (which haven't been obtained yet).
    """
    # check if we are actually in the test-file's sub-directory
    if os.getcwd() != Path(__file__).parent.resolve():
        # change (CWD) to PROJECTDIR/tests/
        os.chdir(Path(__file__).parent)


@pytest.fixture
def caplog(caplog):
    """Override caplog so that loguru records are propagated to it."""
    handler_id = logger.add(caplog.handler, format="{message}", level=0)
    yield caplog
    logger.remove(handler_id)


@pytest.fixture
def clean_env(monkeypatch):
    """Remove all FB_* (and DEBUG) variables from the environment. Not autouse."""
    for name in FB_VARS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def make_settings():
    """Factory for Settings with valid defaults; keyword arguments override them."""

    def _make(**overrides):
        return Settings(**{"address": "fb", "user": "u", "password": "p", "_env_file": None, **overrides})

    return _make

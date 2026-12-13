"""Unit tests for logging_setup."""

import logging
import sys

from loguru import logger
import pytest

from fritzboxmonitoring.core import logging as logging_setup


@pytest.fixture(autouse=True)
def restore_logger():
    """Restore a plain loguru/stdlib state after each test."""
    root_handlers = logging.root.handlers[:]
    root_level = logging.root.level
    yield
    logger.remove()
    logging.root.handlers[:] = root_handlers
    logging.root.setLevel(root_level)


class TestSetupLogging:
    """Tests for setup_logging."""

    def _capture_add(self, monkeypatch):
        calls = []
        monkeypatch.setattr(logger, "remove", lambda *a, **k: calls.append(("remove", a)))
        monkeypatch.setattr(logger, "add", lambda *a, **k: calls.append(("add", a, k)) or 1)
        return calls

    def test_default_level_info_stderr(self, monkeypatch):
        calls = self._capture_add(monkeypatch)
        logging_setup.setup_logging()
        assert calls[0][0] == "remove"
        adds = [c for c in calls if c[0] == "add"]
        assert adds[0][1][0] is sys.stderr
        assert adds[0][2]["level"] == "INFO"

    def test_debug_level(self, monkeypatch):
        calls = self._capture_add(monkeypatch)
        logging_setup.setup_logging(debug=True)
        adds = [c for c in calls if c[0] == "add"]
        assert adds[0][2]["level"] == "DEBUG"

    def test_debug_messages_filtered(self, capsys):
        logging_setup.setup_logging(debug=False)
        logger.debug("hidden-msg")
        logger.info("shown-msg")
        err = capsys.readouterr().err
        assert "hidden-msg" not in err
        assert "shown-msg" in err

    def test_debug_messages_shown(self, capsys):
        logging_setup.setup_logging(debug=True)
        logger.debug("dbg-msg")
        assert "dbg-msg" in capsys.readouterr().err


class TestIntercept:
    """Stdlib logging must be routed into loguru."""

    def test_stdlib_intercepted(self, capsys):
        logging_setup.setup_logging(debug=False)
        logging.getLogger("some.lib").warning("from-stdlib")
        assert "from-stdlib" in capsys.readouterr().err

    def test_intercept_handler_installed(self):
        logging_setup.setup_logging()
        assert any(type(h).__name__ == "InterceptHandler" for h in logging.root.handlers)

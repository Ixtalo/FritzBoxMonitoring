"""Logging setup: loguru to STDERR, standard logging routed into loguru."""

import logging
import sys

from loguru import logger


class InterceptHandler(logging.Handler):
    """Route standard-library logging records to loguru."""

    def emit(self, record: logging.LogRecord) -> None:
        """Forward one record to loguru."""
        try:
            level: str | int = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno
        frame, depth = logging.currentframe(), 2
        while frame and frame.f_code.co_filename == logging.__file__:
            frame = frame.f_back
            depth += 1
        logger.opt(depth=depth, exception=record.exc_info).log(level, record.getMessage())


def setup_logging(debug: bool = False) -> None:
    """Configure logging to STDERR (STDOUT is reserved for data)."""
    logger.remove()
    logger.add(
        sys.stderr,
        level="DEBUG" if debug else "INFO",
        format="{time:YYYY-MM-DD HH:mm:ss} {level: <8} {message}",
    )
    logging.basicConfig(handlers=[InterceptHandler()], level=0, force=True)

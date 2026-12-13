"""Common parsing utilities for FritzBox data.

Functions to extract structured data from HTML tables and JSON responses.
"""

import gzip
import io
import logging
from pathlib import Path
import re
from typing import Any
import zlib

import pandas as pd


logger = logging.getLogger(__name__)


def parse_html_table(html_content: str, table_index: int = 0, header_row: int = 0) -> pd.DataFrame | None:
    """Parse an HTML table into a DataFrame.

    :param html_content: Raw HTML string.
    :param table_index: Index of the table to extract (0-based).
    :param header_row: Row index to use as column headers.
    :return: DataFrame or None if table not found.
    """
    try:
        tables = pd.read_html(io.StringIO(html_content), header=header_row, flavor="lxml")
        if table_index < len(tables):
            return tables[table_index]
        logger.warning(
            "Table index %d out of range (found %d tables)",
            table_index,
            len(tables),
        )
    except ValueError as ex:
        logger.debug("No tables found in HTML: %s", ex)
    return None


def parse_json_entry(data: dict, *keys: str) -> Any:
    """Safely navigate nested dict keys.

    :param data: Source dictionary.
    :param keys: Sequence of keys to traverse.
    :return: Value at the nested key path, or None.

    Example::

        parse_json_entry(data, "pid_dslOv", "data", "sync", "ds")
    """
    current = data
    for key in keys:
        if isinstance(current, dict):
            current = current.get(key)
        else:
            return None
    return current


def parse_number(value: Any, fallback: float = 0.0) -> float:
    """Parse a number from various formats.

    Handles:
    - None -> fallback
    - int/float -> float
    - German locale: "1.234,56" -> 1234.56, "15,2" -> 15.2
    - English locale: "12.0" -> 12.0, "1,234.56" -> 1234.56, "1,234,567" -> 1234567.0
    - Strings with units: "15,2 dB" -> 15.2, "50000 kbit/s" -> 50000.0

    Heuristic for German vs English:
    - Both dot AND comma present: last separator determines decimal
      - comma last -> German ("1.234,56")
      - dot last -> English ("1,234.56")
    - Only comma(s) present, no dot:
      - Multiple commas -> English thousands separators ("1,234,567" -> 1234567)
      - Single comma -> German decimal separator ("15,2" -> 15.2)
    - Only dot(s) present, no comma:
      - Multiple dots -> German thousands separators ("1.234.567" -> 1234567)
      - Single dot -> English decimal separator ("12.0" -> 12.0)
    - Neither dot nor comma: plain integer

    :param value: Input value (string, int, float, or None).
    :param fallback: Value to return on parse failure.
    :return: Parsed float value.
    """
    if value is None:
        return fallback
    if isinstance(value, (int, float)):
        return float(value)

    text = str(value).strip()
    if not text:
        return fallback

    # Extract leading numeric portion (digits, dots, commas, minus sign)
    numeric_match = re.match(r"^([-\u2212]?\s*[\d.,]+)", text)
    if not numeric_match:
        return fallback

    num_str = numeric_match.group(1).replace(" ", "").replace("\u2212", "-")

    # Determine format and convert
    has_comma = "," in num_str
    has_dot = "." in num_str

    if has_comma and has_dot:
        # Both present: last one is the decimal separator
        last_comma = num_str.rfind(",")
        last_dot = num_str.rfind(".")
        if last_comma > last_dot:
            # German: "1.234,56" -> remove dots, replace comma with dot
            cleaned = num_str.replace(".", "").replace(",", ".")
        else:
            # English: "1,234.56" -> remove commas
            cleaned = num_str.replace(",", "")
    elif has_comma and not has_dot:
        # Only comma(s): check count
        comma_count = num_str.count(",")
        if comma_count > 1:
            # Multiple commas: English thousands separators ("1,234,567")
            cleaned = num_str.replace(",", "")
        else:
            # Single comma: German decimal separator ("15,2" or "1234,56")
            cleaned = num_str.replace(",", ".")
    elif has_dot and not has_comma:
        # Only dot(s): check count
        dot_count = num_str.count(".")
        if dot_count > 1:
            # Multiple dots: German thousands separator ("1.234.567")
            cleaned = num_str.replace(".", "")
        else:
            # Single dot: English decimal ("12.0", "8.5", "123.456")
            cleaned = num_str
    else:
        # No dots or commas: plain integer
        cleaned = num_str

    try:
        return float(cleaned)
    except ValueError:
        return fallback


_SPEED_PATTERN = re.compile(r"([\d.,]+)\s*Mbit/s", re.IGNORECASE)
_FLAG_TRUE = {"an", "ein", "on", "1", "yes", "ja"}


def parse_mbit(value: str | None) -> float | None:
    """Parse a (German-formatted) speed string like '256,25 Mbit/s' -> 256.25.

    :param value: Text containing the speed.
    :return: Speed in Mbit/s or None if empty/not found.
    """
    if not value:
        return None
    match = _SPEED_PATTERN.search(value)
    if not match:
        return None
    return parse_number(match.group(1))


def parse_flag(value: Any) -> float:
    """Convert ``an``/``aus``/0/1 (and similar) to 1.0/0.0."""
    return 1.0 if str(value).strip().lower() in _FLAG_TRUE else 0.0


def read_gzip_text(path: Path) -> str:
    """Read a (multi-member) gzip file leniently; return the decodable part."""
    raw = path.read_bytes()
    try:
        return gzip.decompress(raw).decode("utf-8", errors="replace")
    except (OSError, EOFError, zlib.error):
        # truncated/corrupt trailing member: salvage what can be read
        text = []
        try:
            with gzip.open(path, "rt", encoding="utf-8", errors="replace") as fh:
                text.extend(fh)
        except (OSError, EOFError, zlib.error):
            pass
        return "".join(text)

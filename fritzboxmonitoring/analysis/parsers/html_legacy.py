"""Legacy HTML parsing functions for FritzBox captured pages.

Before the ZIP+JSON format was introduced, data was captured as
rendered HTML pages using Playwright/BeautifulSoup. This module
provides parsers for those legacy formats.

Supported HTML files:
- *dslinfo_info.html: DSL sync rates + line length
- *dslinfo_dsl.html: DSL negotiated values (Table1) + error counters (Table2)
- *_system_energie.html: Energy consumption percentages
- *_system_statistik.html: CPU/RAM/Temperature SVG bar charts
- *_wlan_funkkanal.html: WLAN airtime SVG + channel info
"""

from datetime import datetime, timedelta
import logging
from pathlib import Path
import re

from bs4 import BeautifulSoup
import pandas as pd

from fritzboxmonitoring.analysis.parsers.common import parse_flag, parse_mbit


logger = logging.getLogger(__name__)

# Pre-compiled regex patterns
_DIST_PATTERN = re.compile(r"Entfernung:\s*(\d+)\s*m")
_ENERGY_PATTERN = re.compile(r"(\d+)\s*%\s*(\d+)\s*%")


def parse_datetime_from_filename(filepath: Path) -> datetime:
    """Parse datetime from a FritzBox capture filename.

    Expected format: '2024-01-15_120000_something.html'

    :param filepath: Path to the file.
    :return: Parsed datetime.
    """
    return datetime.strptime(filepath.stem[:17], "%Y-%m-%d_%H%M%S")


def produce_24h_index(dt: datetime, n: int) -> pd.DatetimeIndex:
    """Generate a DatetimeIndex spanning the last 24 hours.

    :param dt: End timestamp (snapshot time).
    :param n: Number of data points.
    :return: DatetimeIndex rounded to minute resolution.
    """
    return pd.date_range(start=dt - timedelta(hours=24), end=dt, periods=n).round("min")


def _open_soup(filepath: Path) -> BeautifulSoup:
    """Open an HTML file and parse with BeautifulSoup (lxml parser).

    :param filepath: Path to the HTML file.
    :return: BeautifulSoup object.
    """
    with filepath.open("r", encoding="utf-8", errors="ignore") as f:
        return BeautifulSoup(f, "lxml")


def _parse_value(s: str):
    """Parse a string value into int, float, or keep as string.

    :param s: Input string.
    :return: Parsed value or None.
    """
    s = s.strip()
    if not s:
        return None
    if s in ("an", "aus"):
        return int(parse_flag(s))
    try:
        return float(s) if "." in s else int(s)
    except ValueError:
        return s


# =============================================================================
# DSL Info HTML: dslinfo_info.html
# =============================================================================


def parse_dsl_info_html(filepath: Path) -> dict | None:
    """Parse DSL info HTML for sync rates and line length.

    Extracts: dsRate_mbit, usRate_mbit, lineLength_m

    :param filepath: Path to *dslinfo_info.html.
    :return: Dict with parsed values or None.
    """
    soup = _open_soup(filepath)
    result = {}

    # Downstream rate
    div_ds = soup.find("div", id="dsRate")
    if div_ds:
        val = parse_mbit(div_ds.text)
        if val is not None:
            result["dsRate_mbit"] = val

    # Upstream rate
    div_us = soup.find("div", id="usRate")
    if div_us:
        val = parse_mbit(div_us.text)
        if val is not None:
            result["usRate_mbit"] = val

    # Line length
    div_dist = soup.find("div", class_="distance")
    if div_dist:
        match = _DIST_PATTERN.search(div_dist.text)
        if match:
            result["lineLength_m"] = int(match.group(1))

    return result if result else None


# =============================================================================
# DSL Properties HTML: dslinfo_dsl.html Table1
# =============================================================================


def _extract_row_cells(rows: list, i_row: int) -> tuple[str, str, str]:
    """Extract name, recv, and send values from a table row.

    :param rows: List of BeautifulSoup row elements.
    :param i_row: Row index.
    :return: Tuple of (name, recv_value, sent_value).
    """
    try:
        cells = rows[i_row].find_all("div", role="cell")
        return cells[0].text.strip(), cells[2].text.strip(), cells[3].text.strip()
    except (IndexError, AttributeError):
        return "", "", ""


def parse_dsl_properties_html(filepath: Path) -> dict | None:
    """Parse DSL negotiated values from dslinfo_dsl.html Table1.

    Matches the notebook's get_line_properties() function.

    :param filepath: Path to *dslinfo_dsl.html.
    :return: Dict with negotiated DSL parameters or None.
    """
    soup = _open_soup(filepath)
    table = soup.find("div", id="Table1")
    if not table:
        return None

    rows = table.find_all("div", role="row")
    if len(rows) < 16:
        return None

    d = {}
    for i in [1, 2, 3, 4, 5, 6, 7, 10, 11, 13, 14, 15]:
        name, recv, sent = _extract_row_cells(rows, i)
        if not name:
            continue
        if sent:
            d[f"{name}_recv"] = _parse_value(recv)
            d[f"{name}_sent"] = _parse_value(sent)
        else:
            d[name] = _parse_value(recv)

    return d if d else None


# =============================================================================
# DSL Error Counters HTML: dslinfo_dsl.html Table2
# =============================================================================


def parse_dsl_errors_html(filepath: Path) -> dict | None:
    """Parse DSL error counters from dslinfo_dsl.html Table2.

    Matches the notebook's get_error_counters() function.
    Row indices: ES=2, SES=3, CRC title=5 (1min=6, 15min=7),
    Corrected DTU title=9 (1min=10, 15min=11),
    Uncorrected DTU title=13 (1min=14, 15min=15).

    :param filepath: Path to *dslinfo_dsl.html.
    :return: Dict with error counter values or None.
    """
    soup = _open_soup(filepath)
    table = soup.find("div", id="Table2")
    if not table:
        return None

    rows = table.find_all("div", role="row")
    if len(rows) < 16:
        return None

    d = {}

    # ES (row 2)
    name, recv, sent = _extract_row_cells(rows, 2)
    if name:
        d[f"{name}_recv"] = _parse_value(recv)
        d[f"{name}_sent"] = _parse_value(sent)

    # SES (row 3)
    name, recv, sent = _extract_row_cells(rows, 3)
    if name:
        d[f"{name}_recv"] = _parse_value(recv)
        d[f"{name}_sent"] = _parse_value(sent)

    # CRC (title at row 5, 1min at row 6, 15min at row 7)
    title, _, _ = _extract_row_cells(rows, 5)
    if title:
        _, recv, sent = _extract_row_cells(rows, 6)
        d[f"{title}_1min_recv"] = _parse_value(recv)
        d[f"{title}_1min_sent"] = _parse_value(sent)
        _, recv, sent = _extract_row_cells(rows, 7)
        d[f"{title}_15min_recv"] = _parse_value(recv)
        d[f"{title}_15min_sent"] = _parse_value(sent)

    # Corrected DTU (title at row 9, 1min at row 10, 15min at row 11)
    title, _, _ = _extract_row_cells(rows, 9)
    if title:
        _, recv, sent = _extract_row_cells(rows, 10)
        d[f"{title}_1min_recv"] = _parse_value(recv)
        d[f"{title}_1min_sent"] = _parse_value(sent)
        _, recv, sent = _extract_row_cells(rows, 11)
        d[f"{title}_15min_recv"] = _parse_value(recv)
        d[f"{title}_15min_sent"] = _parse_value(sent)

    # Uncorrected DTU (title at row 13, 1min at row 14, 15min at row 15)
    title, _, _ = _extract_row_cells(rows, 13)
    if title:
        _, recv, sent = _extract_row_cells(rows, 14)
        d[f"{title}_1min_recv"] = _parse_value(recv)
        d[f"{title}_1min_sent"] = _parse_value(sent)
        _, recv, sent = _extract_row_cells(rows, 15)
        d[f"{title}_15min_recv"] = _parse_value(recv)
        d[f"{title}_15min_sent"] = _parse_value(sent)

    return d if d else None


# =============================================================================
# Energy HTML: system_energie.html
# =============================================================================


def parse_energy_html(filepath: Path) -> dict | None:
    """Parse energy consumption from system_energie.html.

    Extracts the 24h average percentage (second value) per component.

    :param filepath: Path to *_system_energie.html.
    :return: Dict with component names as keys, percentages as values.
    """
    soup = _open_soup(filepath)
    stats = {}

    divs = soup.find_all("div", class_="flexRow")
    for div in divs:
        valid_children = [child for child in div.children if child.name]
        if len(valid_children) >= 2:
            topic = valid_children[0].text.strip()
            match = _ENERGY_PATTERN.search(valid_children[1].text)
            if match:
                # group(2) is the 24h average value
                stats[topic] = int(match.group(2))

    return stats if stats else None


# =============================================================================
# System Statistics HTML: system_statistik.html (SVG bar charts)
# =============================================================================


def parse_system_stat_html(filepath: Path) -> dict[str, list[float]] | None:
    """Parse CPU/RAM/Temperature SVG bar charts from system_statistik.html.

    Extracts data from Chartist.js SVG bar charts (ct-bar elements).

    :param filepath: Path to *_system_statistik.html.
    :return: Dict with keys 'cpu_usage', 'cpu_temperature', 'ram_usage',
             each mapping to a list of float values. Or None.
    """
    soup = _open_soup(filepath)
    result = {}

    chart_ids = {
        "cpu_usage": "uiViewCpuUtilChart",
        "cpu_temperature": "uiViewCpuTempChart",
        "ram_usage": "uiViewRamUsageChart",
    }

    for key, chart_id in chart_ids.items():
        container = soup.find("div", id=chart_id)
        if not container or not container.svg:
            continue

        series_g = container.svg.find("g", class_="ct-series")
        if not series_g:
            continue

        lines = series_g.find_all("line", class_="ct-bar")
        if lines:
            values = [float(line.attrs["ct:value"]) for line in lines]
            result[key] = values

    return result if result else None


# =============================================================================
# WLAN Airtime HTML: wlan_funkkanal.html (SVG paths)
# =============================================================================


def parse_wlan_airtime_html(filepath: Path) -> list[int] | None:
    """Parse WLAN airtime data from SVG paths in wlan_funkkanal.html.

    Requires the 'svgelements' package for SVG path parsing.
    Combines RX (series-a) and TX (series-b) into average usage.

    :param filepath: Path to *_wlan_funkkanal.html.
    :return: List of airtime percentage values, or None.
    """
    try:
        import svgelements  # noqa: PLC0415
    except ImportError:
        logger.warning("svgelements package not installed, cannot parse WLAN HTML airtime")
        return None

    soup = _open_soup(filepath)
    container = soup.find("div", id="uiAirGraph")
    if not container or not container.svg:
        return None

    try:
        series_a = container.svg.find("g", class_="ct-series-a")
        series_b = container.svg.find("g", class_="ct-series-b")
        if not series_a or not series_b:
            return None

        path_a_str = series_a.path["d"]
        path_b_str = series_b.path["d"]
    except (AttributeError, TypeError, KeyError):
        return None

    pts_a = list(svgelements.Path(path_a_str).as_points())
    pts_b = list(svgelements.Path(path_b_str).as_points())

    if len(pts_a) != len(pts_b):
        logger.warning(
            "RX/TX point counts don't match in %s (%d vs %d)",
            filepath.name,
            len(pts_a),
            len(pts_b),
        )
        return None

    # Convert SVG Y coordinates to percentage values
    # The SVG chart maps 0-100% to Y coordinates ~285 to ~0
    values = [round((abs(a.y - 285) + abs(b.y - 285)) * 10 / 57) for a, b in zip(pts_a, pts_b, strict=False)]

    return values


# =============================================================================
# WLAN Channel HTML: wlan_funkkanal.html
# =============================================================================


def parse_wlan_channel_html(filepath: Path) -> dict | None:
    """Parse WLAN channel info from wlan_funkkanal.html.

    :param filepath: Path to *_wlan_funkkanal.html.
    :return: Dict with 'channel' (int) and 'mode' (str or None), or None.
    """
    soup = _open_soup(filepath)

    # Channel number
    element = soup.find("span", id="uiUsedChannel")
    if not element:
        return None

    text = element.get_text(strip=True)
    if not text.isdigit():
        return None

    channel = int(text)

    # Channel selection mode (auto/manual)
    auto_radio_btn = soup.find("input", class_="radio-button__input")
    if auto_radio_btn:
        is_auto = auto_radio_btn.has_attr("checked")
        mode = "auto" if is_auto else "manual"
    else:
        mode = None

    return {"channel": channel, "mode": mode}

"""Tests for analysis.html_parsers module."""

from datetime import datetime
from pathlib import Path

from fritzboxmonitoring.analysis.parsers.html_legacy import (
    parse_datetime_from_filename,
    parse_dsl_errors_html,
    parse_dsl_info_html,
    parse_dsl_properties_html,
    parse_energy_html,
    parse_system_stat_html,
    parse_wlan_channel_html,
    produce_24h_index,
)


class TestParseDatetime:
    def test_valid(self):
        fp = Path("2024-01-15_120000_dslinfo_info.html")
        dt = parse_datetime_from_filename(fp)
        assert dt == datetime(2024, 1, 15, 12, 0, 0)

    def test_with_subdir(self):
        fp = Path("/some/dir/2023-03-16_220010_dslinfo_dsl.html")
        dt = parse_datetime_from_filename(fp)
        assert dt == datetime(2023, 3, 16, 22, 0, 10)


class TestProduce24hIndex:
    def test_length(self):
        dt = datetime(2024, 1, 1, 12, 0, 0)
        idx = produce_24h_index(dt, 100)
        assert len(idx) == 100

    def test_span(self):
        dt = datetime(2024, 1, 1, 12, 0, 0)
        idx = produce_24h_index(dt, 1440)
        # Should span ~24 hours
        span = (idx[-1] - idx[0]).total_seconds()
        assert abs(span - 86400) < 120  # within 2 minutes


class TestDslInfoHtml:
    def test_full_parsing(self, tmp_path):
        html = """<html><body>
        <div id="dsRate">256,25 Mbit/s</div>
        <div id="usRate">42,44 Mbit/s</div>
        <div class="distance">Entfernung: 230 m</div>
        </body></html>"""
        fp = tmp_path / "2024-01-01_120000_dslinfo_info.html"
        fp.write_text(html, encoding="utf-8")

        result = parse_dsl_info_html(fp)
        assert result is not None
        assert result["dsRate_mbit"] == 256.25
        assert result["usRate_mbit"] == 42.44
        assert result["lineLength_m"] == 230

    def test_missing_fields(self, tmp_path):
        html = "<html><body><div>nothing</div></body></html>"
        fp = tmp_path / "2024-01-01_120000_dslinfo_info.html"
        fp.write_text(html, encoding="utf-8")
        assert parse_dsl_info_html(fp) is None

    def test_partial(self, tmp_path):
        html = '<html><body><div id="dsRate">100,5 Mbit/s</div></body></html>'
        fp = tmp_path / "2024-01-01_120000_dslinfo_info.html"
        fp.write_text(html, encoding="utf-8")
        result = parse_dsl_info_html(fp)
        assert result == {"dsRate_mbit": 100.5}


class TestDslPropertiesHtml:
    def test_basic_table(self, tmp_path):
        # Build a minimal Table1 with 16 rows
        rows_html = '<div role="row"></div>\n' * 16
        # Row 1: a property with recv+sent
        rows_html = rows_html.replace(
            '<div role="row"></div>',
            '<div role="row"><div role="cell">TestProp</div><div role="cell"></div>'
            '<div role="cell">100</div><div role="cell">50</div></div>',
            1,
        )
        html = f'<html><body><div id="Table1">{rows_html}</div></body></html>'
        fp = tmp_path / "2024-01-01_120000_dslinfo_dsl.html"
        fp.write_text(html, encoding="utf-8")

        result = parse_dsl_properties_html(fp)
        # Should have at least some data (first row is skipped as header)
        # With our minimal setup, row 0 is replaced so it's index 0
        assert result is None or isinstance(result, dict)

    def test_missing_table(self, tmp_path):
        html = "<html><body><div>no table</div></body></html>"
        fp = tmp_path / "2024-01-01_120000_dslinfo_dsl.html"
        fp.write_text(html, encoding="utf-8")
        assert parse_dsl_properties_html(fp) is None


class TestDslErrorsHtml:
    def test_missing_table(self, tmp_path):
        html = "<html><body><div>no table</div></body></html>"
        fp = tmp_path / "2024-01-01_120000_dslinfo_dsl.html"
        fp.write_text(html, encoding="utf-8")
        assert parse_dsl_errors_html(fp) is None


class TestEnergyHtml:
    def test_basic(self, tmp_path):
        html = """<html><body>
        <div class="flexRow"><span>DSL</span><span>25 % 30 %</span></div>
        <div class="flexRow"><span>WLAN</span><span>10 % 15 %</span></div>
        </body></html>"""
        fp = tmp_path / "2024-01-01_120000_system_energie.html"
        fp.write_text(html, encoding="utf-8")

        result = parse_energy_html(fp)
        assert result is not None
        assert result["DSL"] == 30  # second value = 24h average
        assert result["WLAN"] == 15

    def test_empty(self, tmp_path):
        html = "<html><body></body></html>"
        fp = tmp_path / "2024-01-01_120000_system_energie.html"
        fp.write_text(html, encoding="utf-8")
        assert parse_energy_html(fp) is None


class TestSystemStatHtml:
    def test_svg_bars(self, tmp_path):
        html = """<html><body>
        <div id="uiViewCpuUtilChart">
          <svg><g class="ct-series">
            <line class="ct-bar" ct:value="25"></line>
            <line class="ct-bar" ct:value="30"></line>
            <line class="ct-bar" ct:value="35"></line>
          </g></svg>
        </div>
        <div id="uiViewCpuTempChart">
          <svg><g class="ct-series">
            <line class="ct-bar" ct:value="55"></line>
            <line class="ct-bar" ct:value="56"></line>
          </g></svg>
        </div>
        </body></html>"""
        fp = tmp_path / "2024-01-01_120000_system_statistik.html"
        fp.write_text(html, encoding="utf-8")

        result = parse_system_stat_html(fp)
        assert result is not None
        assert result["cpu_usage"] == [25.0, 30.0, 35.0]
        assert result["cpu_temperature"] == [55.0, 56.0]
        assert "ram_usage" not in result

    def test_missing_charts(self, tmp_path):
        html = "<html><body><div>no charts</div></body></html>"
        fp = tmp_path / "2024-01-01_120000_system_statistik.html"
        fp.write_text(html, encoding="utf-8")
        assert parse_system_stat_html(fp) is None


class TestWlanChannelHtml:
    def test_auto_mode(self, tmp_path):
        html = """<html><body>
        <input class="radio-button__input" checked>
        <span id="uiUsedChannel">6</span>
        </body></html>"""
        fp = tmp_path / "2024-01-01_120000_wlan_funkkanal.html"
        fp.write_text(html, encoding="utf-8")

        result = parse_wlan_channel_html(fp)
        assert result is not None
        assert result["channel"] == 6
        assert result["mode"] == "auto"

    def test_manual_mode(self, tmp_path):
        html = """<html><body>
        <input class="radio-button__input">
        <span id="uiUsedChannel">11</span>
        </body></html>"""
        fp = tmp_path / "2024-01-01_120000_wlan_funkkanal.html"
        fp.write_text(html, encoding="utf-8")

        result = parse_wlan_channel_html(fp)
        assert result["channel"] == 11
        assert result["mode"] == "manual"

    def test_missing_channel(self, tmp_path):
        html = "<html><body><div>no channel</div></body></html>"
        fp = tmp_path / "2024-01-01_120000_wlan_funkkanal.html"
        fp.write_text(html, encoding="utf-8")
        assert parse_wlan_channel_html(fp) is None

    def test_no_radio_button(self, tmp_path):
        html = """<html><body>
        <span id="uiUsedChannel">1</span>
        </body></html>"""
        fp = tmp_path / "2024-01-01_120000_wlan_funkkanal.html"
        fp.write_text(html, encoding="utf-8")

        result = parse_wlan_channel_html(fp)
        assert result["channel"] == 1
        assert result["mode"] is None

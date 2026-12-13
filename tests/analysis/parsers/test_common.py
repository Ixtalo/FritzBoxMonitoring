"""Tests for analysis.parsers module."""

import gzip

from fritzboxmonitoring.analysis.parsers.common import (
    parse_flag,
    parse_html_table,
    parse_json_entry,
    parse_mbit,
    parse_number,
    read_gzip_text,
)


class TestParseHtmlTable:
    """Tests for parse_html_table."""

    def test_basic_table(self):
        html = "<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>"
        df = parse_html_table(html)
        assert df is not None
        assert list(df.columns) == ["A", "B"]
        assert df.iloc[0]["A"] == 1

    def test_no_table(self):
        html = "<div>No table here</div>"
        assert parse_html_table(html) is None

    def test_table_index_out_of_range(self):
        html = "<table><tr><td>1</td></tr></table>"
        assert parse_html_table(html, table_index=5) is None

    def test_multiple_tables(self):
        html = """
        <table><tr><th>X</th></tr><tr><td>1</td></tr></table>
        <table><tr><th>Y</th></tr><tr><td>2</td></tr></table>
        """
        df = parse_html_table(html, table_index=1)
        assert df is not None
        assert "Y" in df.columns


class TestParseJsonEntry:
    """Tests for parse_json_entry."""

    def test_nested(self):
        assert parse_json_entry({"a": {"b": {"c": 42}}}, "a", "b", "c") == 42

    def test_missing_key(self):
        assert parse_json_entry({"a": {"b": 1}}, "a", "x") is None

    def test_non_dict_intermediate(self):
        assert parse_json_entry({"a": "string"}, "a", "b") is None

    def test_no_keys(self):
        data = {"a": 1}
        assert parse_json_entry(data) == data


class TestParseNumber:
    """Tests for parse_number — the critical number parsing function.

    This covers the bug where the old implementation treated ALL dots
    as thousands separators, turning "12.0" into 120.0.
    """

    # --- Basic types ---
    def test_none_returns_fallback(self):
        assert parse_number(None) == 0.0

    def test_none_custom_fallback(self):
        assert parse_number(None, fallback=-1.0) == -1.0

    def test_int_passthrough(self):
        assert parse_number(42) == 42.0

    def test_float_passthrough(self):
        assert parse_number(3.14) == 3.14

    def test_empty_string(self):
        assert parse_number("") == 0.0

    # --- English format (dot as decimal) --- THE CRITICAL CASES ---
    def test_english_decimal_12_0(self):
        """CRITICAL: '12.0' must be 12.0, NOT 120."""
        assert parse_number("12.0") == 12.0

    def test_english_decimal_8_5(self):
        """CRITICAL: '8.5' must be 8.5, NOT 85."""
        assert parse_number("8.5") == 8.5

    def test_english_decimal_20_0(self):
        """CRITICAL: '20.0' must be 20.0, NOT 200."""
        assert parse_number("20.0") == 20.0

    def test_english_decimal_0_5(self):
        assert parse_number("0.5") == 0.5

    def test_english_decimal_123_456(self):
        assert parse_number("123.456") == 123.456

    def test_english_integer_string(self):
        assert parse_number("50000") == 50000.0

    def test_english_thousands_with_dot_decimal(self):
        """English: '1,234.56' -> 1234.56 (comma=thousands, dot=decimal)."""
        assert parse_number("1,234.56") == 1234.56

    def test_english_large_with_commas(self):
        assert parse_number("1,234,567") == 1234567.0

    # --- German format (comma as decimal) ---
    def test_german_decimal_comma(self):
        """German: '15,2' -> 15.2."""
        assert parse_number("15,2") == 15.2

    def test_german_with_thousands_dots(self):
        """German: '1.234,56' -> 1234.56 (dot=thousands, comma=decimal)."""
        assert parse_number("1.234,56") == 1234.56

    def test_german_multiple_thousands_dots(self):
        """German: '1.234.567' -> 1234567 (multiple dots = thousands)."""
        assert parse_number("1.234.567") == 1234567.0

    def test_german_large_with_decimal(self):
        """German: '12.345,67' -> 12345.67."""
        assert parse_number("12.345,67") == 12345.67

    # --- With units (typical FritzBox values) ---
    def test_unit_db(self):
        """'15,2 dB' -> 15.2."""
        assert parse_number("15,2 dB") == 15.2

    def test_unit_kbits(self):
        """'50000 kbit/s' -> 50000.0."""
        assert parse_number("50000 kbit/s") == 50000.0

    def test_unit_percent(self):
        assert parse_number("98,5 %") == 98.5

    def test_unit_english_db(self):
        """'12.0 dB' -> 12.0 (English decimal with unit)."""
        assert parse_number("12.0 dB") == 12.0

    # --- Negative numbers ---
    def test_negative_english(self):
        assert parse_number("-3.5") == -3.5

    def test_negative_german(self):
        assert parse_number("-3,5") == -3.5

    # --- Edge cases ---
    def test_zero_string(self):
        assert parse_number("0") == 0.0

    def test_non_numeric_string(self):
        assert parse_number("hello") == 0.0

    def test_only_unit(self):
        assert parse_number("dB") == 0.0

    def test_whitespace_only(self):
        assert parse_number("   ") == 0.0


class TestParseMbit:
    def test_german_format(self):
        assert parse_mbit("256,25 Mbit/s") == 256.25

    def test_simple(self):
        assert parse_mbit("42,44 Mbit/s") == 42.44

    def test_case_insensitive(self):
        assert parse_mbit("10.5 mbit/s") == 10.5

    def test_none(self):
        assert parse_mbit(None) is None

    def test_empty(self):
        assert parse_mbit("") is None

    def test_no_match(self):
        assert parse_mbit("n/a") is None


class TestParseFlag:
    def test_true_values(self):
        assert all(parse_flag(v) == 1.0 for v in ("an", " AN ", "ein", "on", "1", "yes", "ja", 1))

    def test_false_values(self):
        assert all(parse_flag(v) == 0.0 for v in ("aus", "off", "0", "", None, 0))


class TestReadGzipText:
    def test_multi_member(self, tmp_path):
        path = tmp_path / "a.gz"
        path.write_bytes(gzip.compress(b"one\n") + gzip.compress(b"two\n"))
        assert read_gzip_text(path) == "one\ntwo\n"

    def test_truncated_returns_decodable_part(self, tmp_path):
        path = tmp_path / "t.gz"
        raw = gzip.compress(b"line\n" * 2000)
        path.write_bytes(raw[: len(raw) - 10])
        text = read_gzip_text(path)
        assert text.startswith("line\n")

    def test_garbage_returns_empty(self, tmp_path):
        path = tmp_path / "g.gz"
        path.write_bytes(b"not gzip at all")
        assert read_gzip_text(path) == ""

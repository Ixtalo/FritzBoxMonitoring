"""Tests for analysis.dsl module (matching real FritzBox data structures)."""

from datetime import datetime, timedelta

import pandas as pd
import pytest

from fritzboxmonitoring.analysis.domains.dsl import (
    LABELS,
    error_deltas,
    extract_connection,
    extract_errors,
    extract_graph,
    extract_negotiated,
    extract_spectrum,
    normalize_errors_html,
    normalize_negotiated_html,
    spectrum_to_long,
)


NV_ZIP = [
    {"unit": "kbit/s", "title": "DSLAM-Datenrate Max.", "val": [{"us": "42464", "ds": "250000"}]},
    {"unit": "kbit/s", "title": "DSLAM-Datenrate Min.", "val": [{"ds": "1152"}]},
    {"unit": "kbit/s", "title": "Leitungskapazität", "val": [{"us": "45845", "ds": "269451"}]},
    {"unit": "kbit/s", "title": "Aktuelle Datenrate", "val": [{"us": "42460", "ds": "249989"}]},
    {"title": "Nahtlose Ratenadaption", "val": [{"us": "aus", "ds": "aus"}]},
    {"title": "Trägertausch (Bitswap)", "val": [{"us": "an", "ds": "an"}]},
    {"title": ""},
    {"unit": "ms", "title": "Latenz", "val": [{"us": "< 1", "ds": "< 1"}]},
    {"title": "Impulsstörungsschutz (INP)", "val": [{"us": "33.0", "ds": "62.0"}]},
    {"title": "G.INP", "val": [{"us": "an", "ds": "an"}]},
    {"unit": "dB", "title": "Störabstandsmarge", "val": [{"us": "8", "ds": "9"}]},
    {"unit": "dB", "title": "Leitungsdämpfung", "val": [{"us": "12", "ds": "17"}]},
    {"unit": "m", "title": "ungefähre Leitungslänge", "val": ["267"]},
    {"title": "Profil", "val": ["35b"]},
]

HTML_NV = {
    "DSLAM-Datenrate Max._recv": 250000,
    "DSLAM-Datenrate Max._sent": 42464,
    "DSLAM-Datenrate Min.": 1152,
    "Leitungskapazität_recv": 269451,
    "Leitungskapazität_sent": 45845,
    "Aktuelle Datenrate_recv": 249989,
    "Aktuelle Datenrate_sent": 42460,
    "Nahtlose Ratenadaption_recv": 0,
    "Nahtlose Ratenadaption_sent": 0,
    "Trägertausch (Bitswap)_recv": 1,
    "Trägertausch (Bitswap)_sent": 1,
    "Impulsstörungsschutz (INP)_recv": 62.0,
    "Impulsstörungsschutz (INP)_sent": 33.0,
    "G.INP_recv": 1,
    "G.INP_sent": 1,
    "Störabstandsmarge_recv": 9,
    "Störabstandsmarge_sent": 8,
    "Leitungsdämpfung_recv": 17,
    "Leitungsdämpfung_sent": 12,
    "ungefähre Leitungslänge": 267,
}


class TestNegotiatedNormalization:
    """Bug 7: HTML and ZIP must produce identical, duplicate-free columns."""

    def test_zip_columns(self):
        df = extract_negotiated({"dslStat.json": {"data": {"negotiatedValues": NV_ZIP}}}, datetime(2024, 1, 1))
        row = df.iloc[0]
        assert row["rate_ds_kbit"] == 249989
        assert row["rate_us_kbit"] == 42460
        assert row["dslam_max_ds_kbit"] == 250000
        assert row["dslam_min_ds_kbit"] == 1152
        assert row["snr_margin_ds_db"] == 9
        assert row["attenuation_us_db"] == 12
        assert row["inp_ds"] == 62.0
        assert row["bitswap_ds"] == 1 and row["sra_ds"] == 0 and row["ginp_us"] == 1  # noqa: PT018
        assert row["line_length_m"] == 267
        assert not any("Latenz" in c or "Profil" in c for c in df.columns)

    def test_html_and_zip_same_columns(self):
        zip_df = extract_negotiated({"dslStat.json": {"data": {"negotiatedValues": NV_ZIP}}}, datetime(2024, 1, 1))
        html_row = normalize_negotiated_html(HTML_NV)
        assert set(html_row) == set(zip_df.columns)
        for col, val in html_row.items():
            assert zip_df[col].iloc[0] == val, col

    def test_no_duplicate_columns(self):
        row = normalize_negotiated_html({**HTML_NV, "DSLAM-Datenrate Max.": 1})
        assert len(row) == len(set(row))

    def test_labels_cover_all_columns(self):
        zip_df = extract_negotiated({"dslStat.json": {"data": {"negotiatedValues": NV_ZIP}}}, datetime(2024, 1, 1))
        assert set(zip_df.columns) <= set(LABELS)

    def test_missing_entry(self):
        assert extract_negotiated({}, datetime(2024, 1, 1)) is None


EC_ZIP = [
    {"title": "Sekunden mit"},
    {"title": "Fehlern (ES)", "val": [{"us": "3", "ds": "5"}]},
    {"title": "Fehlern (SES)", "val": [{"us": "0", "ds": "1"}]},
    {"title": ""},
    {"title": "Nicht behebbare Fehler (CRC)"},
    {"title": "pro Minute", "val": [{"us": "0", "ds": "2"}]},
    {"title": "letzte 15 Minuten", "val": [{"us": "1", "ds": "4"}]},
    {"title": ""},
    {"title": "korrigierte DTU"},
    {"title": "pro Minute", "val": [{"us": "1.4", "ds": "2.2"}]},
    {"title": "letzte 15 Minuten", "val": [{"us": "24", "ds": "12"}]},
    {"title": ""},
    {"title": "unkorrigierte DTU"},
    {"title": "pro Minute", "val": [{"us": "0", "ds": "0"}]},
    {"title": "letzte 15 Minuten", "val": [{"us": "0", "ds": "7"}]},
]


class TestErrorExtraction:
    def test_zip_columns(self):
        df = extract_errors({"dslStat.json": {"data": {"errorCounters": EC_ZIP}}}, datetime(2024, 1, 1))
        row = df.iloc[0]
        assert row["es_ds"] == 5 and row["es_us"] == 3  # noqa: PT018
        assert row["ses_ds"] == 1
        assert row["crc_15min_ds"] == 4
        assert row["dtu_corr_1min_us"] == 1.4
        assert row["dtu_uncorr_15min_ds"] == 7

    def test_html_same_columns_as_zip(self):
        raw = {
            "Fehlern (ES)_recv": 5.0,
            "Fehlern (ES)_sent": 3.0,
            "Fehlern (SES)_recv": 1.0,
            "Fehlern (SES)_sent": 0,
            "Nicht behebbare Fehler (CRC)_1min_recv": 2,
            "Nicht behebbare Fehler (CRC)_1min_sent": 0,
            "Nicht behebbare Fehler (CRC)_15min_recv": 4,
            "Nicht behebbare Fehler (CRC)_15min_sent": 1,
            "korrigierte DTU_1min_recv": 2.2,
            "korrigierte DTU_1min_sent": 1.4,
            "korrigierte DTU_15min_recv": 12,
            "korrigierte DTU_15min_sent": 24,
            "unkorrigierte DTU_1min_recv": 0,
            "unkorrigierte DTU_1min_sent": 0,
            "unkorrigierte DTU_15min_recv": 7,
            "unkorrigierte DTU_15min_sent": 0,
        }
        zip_df = extract_errors({"dslStat.json": {"data": {"errorCounters": EC_ZIP}}}, datetime(2024, 1, 1))
        html_row = normalize_errors_html(raw)
        assert set(html_row) == set(zip_df.columns)
        for col, val in html_row.items():
            assert zip_df[col].iloc[0] == val, col


class TestErrorDeltas:
    @staticmethod
    def _df(values, hours):
        idx = pd.DatetimeIndex([pd.Timestamp("2024-01-01") + pd.Timedelta(hours=h) for h in hours])
        return pd.DataFrame({"es_ds": values}, index=idx)

    def test_simple_increment_per_hour(self):
        df = self._df([0, 10, 30], [0, 1, 3])
        out = error_deltas(df, freq="1h")
        # 10 in the first hour, 20 over 2 hours = 10/h
        assert out["es_ds"].dropna().tolist() == [10.0, 10.0]

    def test_counter_reset_takes_new_value(self):
        df = self._df([100, 5, 8], [0, 1, 2])
        out = error_deltas(df, freq="1h")
        assert (out["es_ds"].dropna() >= 0).all()
        assert out["es_ds"].dropna().tolist() == [5.0, 3.0]

    def test_never_negative_and_normalized_per_hour(self):
        df = self._df([0, 60, 0, 120], [0, 2, 4, 6])
        out = error_deltas(df, freq="2h")
        assert (out["es_ds"].dropna() >= 0).all()
        assert out["es_ds"].dropna().tolist() == [30.0, 0.0, 60.0]

    def test_empty(self):
        assert error_deltas(pd.DataFrame()).empty

    def test_columns_filter(self):
        df = self._df([0, 1], [0, 1])
        df["other"] = [0, 5]
        out = error_deltas(df, columns=["es_ds"])
        assert list(out.columns) == ["es_ds"]


class TestGraphAndSpectrum:
    @staticmethod
    def _graph(n=168):
        days = ["mo", "tu", "we", "th", "fr", "sa", "su"]
        # last point = Thursday 2024-01-04, hour 12 (local)
        pts = []
        base = datetime(2024, 1, 4, 12)
        for i in range(n):
            t = base - timedelta(hours=n - 1 - i)
            pts.append([days[t.weekday()], t.hour, i])
        return pts

    def test_graph_time_axis(self):
        data = {
            "data": {
                "crc": {"ds": self._graph(), "us": self._graph()},
                "dtu": {"ds": self._graph(), "us": self._graph()},
                "snr": {"ds": self._graph(), "us": self._graph()},
                "resync": {"no": self._graph()},
            }
        }
        df = extract_graph({"dslGraph2.json": data}, datetime(2024, 1, 4, 12, 39))
        assert len(df) == 168
        assert df.index[-1] == pd.Timestamp("2024-01-04 12:00")
        assert df.index[0] == pd.Timestamp("2024-01-04 12:00") - pd.Timedelta(hours=167)
        assert list(df.columns) == ["crc_ds", "crc_us", "dtu_ds", "dtu_us", "snr_ds", "snr_us", "resync"]
        assert df["crc_ds"].iloc[-1] == 167
        # SNR of 0 dB means "no data"
        assert pd.isna(df["snr_ds"].iloc[0])

    def test_graph_missing(self):
        assert extract_graph({}, datetime(2024, 1, 1)) is None

    def test_spectrum_row_and_long_form(self):
        port = {
            "MODE": "VDSL2",
            "TONES_PER_SNR_VALUE": 16,
            "MAX_SNR_FREQ": 35328000,
            "MAX_SNR_TONE": 8192,
            "ACT_SNR_VALUES": [0, 100, 90],
            "ACT_BIT_VALUES": [0, 12, 10],
            "MAX_BIT_VALUES": [0, 13, 11],
        }
        entries = {"dslSpectrum.json": {"data": {"ports": [{"us": port}]}}}
        df = extract_spectrum(entries, datetime(2024, 1, 1))
        assert len(df) == 1
        long = spectrum_to_long(df.iloc[-1])
        assert list(long.columns) == ["tone_group", "frequency_khz", "snr_db", "bits", "max_bits"]
        assert long["snr_db"].tolist()[1:] == [50.0, 45.0]
        assert long["frequency_khz"].iloc[1] == pytest.approx(16 * 4.3125)
        assert extract_spectrum({}, datetime(2024, 1, 1)) is None


class TestConnection:
    def test_zip_and_normalized_names(self):
        entries = {
            "dslOv.json": {
                "data": {"connectionData": {"dsRate": "249,98 Mbit/s", "usRate": "42,46 Mbit/s", "lineLength": 267}}
            }
        }
        df = extract_connection(entries, datetime(2024, 1, 1))
        assert df["ds_mbit"].iloc[0] == 249.98
        assert df["us_mbit"].iloc[0] == 42.46
        assert df["line_length_m"].iloc[0] == 267

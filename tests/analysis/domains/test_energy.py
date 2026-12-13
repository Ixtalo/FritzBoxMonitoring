"""Tests for analysis.energy module."""

from datetime import datetime

import pandas as pd

from fritzboxmonitoring.analysis.domains.system import extract_energy, extract_energy_html


class TestEnergyExtractors:
    """Pure extractors for ZIP and legacy HTML sources."""

    def test_extract_energy_zip(self):
        entries = {"generic.json": {"power": {"result": {"rate_dspcum": "25", "rate_sumcum": "58"}}}}
        df = extract_energy(entries, datetime(2024, 1, 1, 12))
        assert df.index[0] == pd.Timestamp("2024-01-01 12:00")
        assert df["DSL"].iloc[0] == 25.0
        assert df["Gesamtsystem"].iloc[0] == 58.0

    def test_extract_energy_missing(self):
        assert extract_energy({}, datetime(2024, 1, 1)) is None
        assert extract_energy({"generic.json": {"power": {}}}, datetime(2024, 1, 1)) is None

    def test_html_aliases_applied_even_without_zip(self, tmp_path, monkeypatch):
        d = tmp_path / "2023-01-01_120000"
        d.mkdir()
        (d / "2023-01-01_120000_system_energie.html").write_text("x")
        monkeypatch.setattr(
            "fritzboxmonitoring.analysis.domains.system.parse_energy_html",
            lambda fp: {"FRITZ!Box Gesamtsystem": 27, "USB-Geräte": 0, "DSL": 100},
        )
        df = extract_energy_html(d, datetime(2023, 1, 1, 12))
        assert set(df.columns) == {"Gesamtsystem", "USB", "DSL"}

"""Tests for analysis.system module."""

from datetime import datetime

import pandas as pd

from fritzboxmonitoring.analysis.domains.system import extract_system, parse_cpu_data


class TestSystemExtraction:
    """Pure extraction function: ordering, time grid and cleaning."""

    def test_newest_first_time_axis(self):
        ts = datetime(2024, 1, 1, 12, 0, 0)
        data = {"StatCPU": "10,20,30", "StatTemperature": "50,51,52", "StatRAMCacheUsed": "1,2,3"}
        df = parse_cpu_data(data, ts, step_seconds=360)
        assert df.index.is_monotonic_increasing
        assert df.index[-1] == pd.Timestamp("2024-01-01 12:00")
        assert df.index[0] == pd.Timestamp("2024-01-01 11:48")
        assert df["cpu_usage"].tolist() == [30, 20, 10]

    def test_current_interval_shifts_grid(self):
        ts = datetime(2024, 1, 1, 12, 0, 0)
        data = {"StatCPU": "10,20", "StatCurrentInterval": "120"}
        df = parse_cpu_data(data, ts, step_seconds=360)
        assert df.index[-1] == pd.Timestamp("2024-01-01 11:58")

    def test_zero_and_negative_become_nan(self):
        ts = datetime(2024, 1, 1, 12, 0, 0)
        data = {"StatCPU": "10,0,-1,5", "StatTemperature": "50,0,0,0"}
        df = parse_cpu_data(data, ts, step_seconds=360)
        assert df["cpu_usage"].isna().sum() == 2
        assert df["cpu_temperature"].notna().sum() == 1

    def test_default_step_is_24h_over_length(self):
        ts = datetime(2024, 1, 1, 12, 0, 0)
        data = {"StatCPU": ",".join(["5"] * 240)}
        df = parse_cpu_data(data, ts)
        assert df.index[-1] - df.index[0] == pd.Timedelta(hours=24) - pd.Timedelta(minutes=6)

    def test_extract_system_missing_entries(self):
        assert extract_system({}, datetime(2024, 1, 1)) is None

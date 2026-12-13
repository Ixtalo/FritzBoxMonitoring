"""Tests of the pure plotly chart functions (synthetic data only)."""

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import pytest

from fritzboxmonitoring.analysis.domains import devices as devices_analysis
from fritzboxmonitoring.analysis.domains import dsl as dsl_analysis
from fritzboxmonitoring.analysis.domains import traffic as traffic_analysis
from fritzboxmonitoring.webapp.charts import dect, devices, dsl, outages, overview, smarthome, system, theme, wlan
from fritzboxmonitoring.webapp.charts import events as events_charts
from fritzboxmonitoring.webapp.charts import telephony as calls
from fritzboxmonitoring.webapp.charts import traffic as traffic_charts
from tests.webapp.fakes import EmptyDataset, FakeDataset


@pytest.fixture(scope="module")
def ds():
    return FakeDataset()


@pytest.fixture(scope="module")
def empty():
    return EmptyDataset()


def _err_deltas(d):
    return dsl_analysis.error_deltas(d.dsl_errors)


def _monthly(d):
    return traffic_analysis.monthly_traffic(d.traffic)


def _daily(d):
    return traffic_analysis.daily_traffic(d.traffic)


def _churn(d):
    return devices_analysis.device_churn(d.devices_history, "ME")


# name -> function building a figure from a dataset (fake or empty)
CASES = {
    "dsl.sync_rates": lambda d: dsl.sync_rates(d.dsl_connection, d.dsl_negotiated),
    "dsl.snr_attenuation": lambda d: dsl.snr_attenuation(d.dsl_negotiated),
    "dsl.error_increments": lambda d: dsl.error_increments(d.dsl_errors, freq="1D"),
    "dsl.graph_detail": lambda d: dsl.graph_detail(d.dsl_graph),
    "dsl.spectrum": lambda d: dsl.spectrum(d.dsl_spectrum_latest()),
    "dsl.sync_histogram": lambda d: dsl.sync_histogram(d.dsl_connection),
    "outages.calendar_heatmap": lambda d: outages.calendar_heatmap(d.outages),
    "outages.weekday_hour": lambda d: outages.weekday_hour(d.outages),
    "outages.duration_histogram": lambda d: outages.duration_histogram(d.outages),
    "outages.outage_minutes": lambda d: outages.outage_minutes(d.outages, freq="W"),
    "outages.availability_bars": lambda d: outages.availability_bars(d.availability("ME"), title="Monat"),
    "outages.resync_rates": lambda d: outages.resync_rates(d.resync_rates()),
    "outages.cause_breakdown": lambda d: outages.cause_breakdown(d.events, freq="ME"),
    "wlan.airtime": lambda d: wlan.airtime(d.airtime("24ghz"), threshold=30, band="2,4 GHz"),
    "wlan.airtime_heatmap": lambda d: wlan.airtime_heatmap(d.airtime("5ghz")),
    "wlan.airtime_timer_box": lambda d: wlan.airtime_timer_box(d.airtime("24ghz"), d.wlan_timer()),
    "wlan.channel_history": lambda d: wlan.channel_history(d.channels),
    "wlan.channel_usage": lambda d: wlan.channel_usage(d.channels),
    "wlan.neighbors_timeline": lambda d: wlan.neighbors_timeline(d.neighbors_count),
    "wlan.neighbors_per_channel": lambda d: wlan.neighbors_per_channel(d.neighbors_latest()),
    "system.daily_band": lambda d: system.daily_band(d.system, "cpu_usage"),
    "system.temperature_heatmap": lambda d: system.temperature_heatmap(d.system),
    "system.histogram": lambda d: system.histogram(d.system, "ram_usage"),
    "system.energy_area": lambda d: system.energy_area(d.energy),
    "devices.counts": lambda d: devices.counts(d.devices_count),
    "devices.churn": lambda d: devices.churn(_churn(d)),
    "traffic.monthly_bars": lambda d: traffic_charts.monthly_bars(_monthly(d)),
    "traffic.daily_bars": lambda d: traffic_charts.daily_bars(_daily(d)),
    "traffic.yearly_totals": lambda d: traffic_charts.yearly_totals(_monthly(d)),
    "smarthome.temperatures": lambda d: smarthome.temperatures(d.smarthome),
    "smarthome.battery": lambda d: smarthome.battery(d.smarthome, threshold=20),
    "dect.channel": lambda d: dect.channel(d.dect),
    "dect.interference": lambda d: dect.interference(d.dect),
    "dect.handsets": lambda d: dect.handsets(d.dect),
    "calls.per_day": lambda d: calls.per_day(d.calls),
    "calls.weekday_hour": lambda d: calls.weekday_hour(d.calls),
    "calls.duration_histogram": lambda d: calls.duration_histogram(d.calls),
    "events.category_per_week": lambda d: events_charts.category_per_week(d.events),
    "events.severity_over_time": lambda d: events_charts.severity_over_time(d.events),
    "overview.sparkline": lambda d: overview.sparkline(d.dsl_connection["ds_mbit"], color=theme.COLORS["downstream"]),
    "overview.snapshots_per_day": lambda d: overview.snapshots_per_day(d.metadata),
    "overview.failed_endpoints": lambda d: overview.failed_endpoints(d.metadata),
}


class TestAllCharts:
    @pytest.mark.parametrize("name", list(CASES))
    def test_filled(self, name, ds):
        fig = CASES[name](ds)
        assert isinstance(fig, go.Figure)
        assert len(fig.data) >= 1
        assert not any("Keine Daten" in (a.text or "") for a in fig.layout.annotations)

    @pytest.mark.parametrize("name", list(CASES))
    def test_empty(self, name, empty):
        fig = CASES[name](empty)
        assert isinstance(fig, go.Figure)
        assert len(fig.data) == 0
        assert any("Keine Daten" in (a.text or "") for a in fig.layout.annotations)

    @pytest.mark.parametrize("name", list(CASES))
    def test_german_hover_and_no_english_titles(self, name, ds):
        fig = CASES[name](ds)
        assert fig.layout.separators == ",."
        titles = [fig.layout.xaxis.title.text, fig.layout.yaxis.title.text]
        assert all("Time" not in (t or "") and "Count" not in (t or "") for t in titles)


CASES_EN = {
    "dsl.sync_rates": lambda d: dsl.sync_rates(d.dsl_connection, d.dsl_negotiated, lang="en"),
    "dsl.snr_attenuation": lambda d: dsl.snr_attenuation(d.dsl_negotiated, lang="en"),
    "dsl.error_increments": lambda d: dsl.error_increments(d.dsl_errors, freq="1D", lang="en"),
    "dsl.graph_detail": lambda d: dsl.graph_detail(d.dsl_graph, lang="en"),
    "dsl.spectrum": lambda d: dsl.spectrum(d.dsl_spectrum_latest(), lang="en"),
    "dsl.sync_histogram": lambda d: dsl.sync_histogram(d.dsl_connection, lang="en"),
    "outages.calendar_heatmap": lambda d: outages.calendar_heatmap(d.outages, lang="en"),
    "outages.weekday_hour": lambda d: outages.weekday_hour(d.outages, lang="en"),
    "outages.duration_histogram": lambda d: outages.duration_histogram(d.outages, lang="en"),
    "outages.outage_minutes": lambda d: outages.outage_minutes(d.outages, freq="W", lang="en"),
    "outages.availability_bars": lambda d: outages.availability_bars(d.availability("ME"), title="Month", lang="en"),
    "outages.resync_rates": lambda d: outages.resync_rates(d.resync_rates(), lang="en"),
    "outages.cause_breakdown": lambda d: outages.cause_breakdown(d.events, freq="ME", lang="en"),
    "wlan.airtime": lambda d: wlan.airtime(d.airtime("24ghz"), threshold=30, band="2.4 GHz", lang="en"),
    "wlan.airtime_heatmap": lambda d: wlan.airtime_heatmap(d.airtime("5ghz"), lang="en"),
    "wlan.airtime_timer_box": lambda d: wlan.airtime_timer_box(d.airtime("24ghz"), d.wlan_timer(), lang="en"),
    "wlan.channel_history": lambda d: wlan.channel_history(d.channels, lang="en"),
    "wlan.channel_usage": lambda d: wlan.channel_usage(d.channels, lang="en"),
    "wlan.neighbors_timeline": lambda d: wlan.neighbors_timeline(d.neighbors_count, lang="en"),
    "wlan.neighbors_per_channel": lambda d: wlan.neighbors_per_channel(d.neighbors_latest(), lang="en"),
    "system.daily_band": lambda d: system.daily_band(d.system, "cpu_usage", lang="en"),
    "system.temperature_heatmap": lambda d: system.temperature_heatmap(d.system, lang="en"),
    "system.histogram": lambda d: system.histogram(d.system, "ram_usage", lang="en"),
    "system.energy_area": lambda d: system.energy_area(d.energy, lang="en"),
    "devices.counts": lambda d: devices.counts(d.devices_count, lang="en"),
    "devices.churn": lambda d: devices.churn(_churn(d), lang="en"),
    "traffic.monthly_bars": lambda d: traffic_charts.monthly_bars(_monthly(d), lang="en"),
    "traffic.daily_bars": lambda d: traffic_charts.daily_bars(_daily(d), lang="en"),
    "traffic.yearly_totals": lambda d: traffic_charts.yearly_totals(_monthly(d), lang="en"),
    "smarthome.temperatures": lambda d: smarthome.temperatures(d.smarthome, lang="en"),
    "smarthome.battery": lambda d: smarthome.battery(d.smarthome, threshold=20, lang="en"),
    "dect.channel": lambda d: dect.channel(d.dect, lang="en"),
    "dect.interference": lambda d: dect.interference(d.dect, lang="en"),
    "dect.handsets": lambda d: dect.handsets(d.dect, lang="en"),
    "calls.per_day": lambda d: calls.per_day(d.calls, lang="en"),
    "calls.weekday_hour": lambda d: calls.weekday_hour(d.calls, lang="en"),
    "calls.duration_histogram": lambda d: calls.duration_histogram(d.calls, lang="en"),
    "events.category_per_week": lambda d: events_charts.category_per_week(d.events, lang="en"),
    "events.severity_over_time": lambda d: events_charts.severity_over_time(d.events, lang="en"),
    "overview.sparkline": lambda d: overview.sparkline(
        d.dsl_connection["ds_mbit"], color=theme.COLORS["downstream"], lang="en"
    ),
    "overview.snapshots_per_day": lambda d: overview.snapshots_per_day(d.metadata, lang="en"),
    "overview.failed_endpoints": lambda d: overview.failed_endpoints(d.metadata, lang="en"),
}


class TestAllChartsEN:
    @pytest.mark.parametrize("name", list(CASES_EN))
    def test_filled_en(self, name, ds):
        fig = CASES_EN[name](ds)
        assert isinstance(fig, go.Figure)
        assert len(fig.data) >= 1
        assert fig.layout.separators == ".,"
        assert not any("No data" in (a.text or "") for a in fig.layout.annotations)

    @pytest.mark.parametrize("name", list(CASES_EN))
    def test_empty_en(self, name, empty):
        fig = CASES_EN[name](empty)
        assert isinstance(fig, go.Figure)
        assert len(fig.data) == 0
        assert any("No data" in (a.text or "") for a in fig.layout.annotations)


class TestTheme:
    def test_semantic_colors(self):
        assert {"downstream", "upstream", "error", "ok", "warning", "neutral"} <= set(theme.COLORS)
        assert theme.COLORS["downstream"] != theme.COLORS["upstream"]
        assert len(theme.PALETTE) >= 8

    def test_empty_figure(self):
        fig = theme.empty_figure()
        assert fig.layout.annotations[0].text == "Keine Daten"
        assert len(fig.data) == 0

    def test_resample_noop_when_small(self):
        df = pd.DataFrame({"a": range(100)}, index=pd.date_range("2026-01-01", periods=100, freq="1min"))
        assert theme.resample_for_plot(df, max_points=5000).equals(df)

    def test_resample_reduces(self):
        idx = pd.date_range("2026-01-01", periods=200_000, freq="1min")
        df = pd.DataFrame({"a": np.arange(len(idx), dtype=float)}, index=idx)
        out = theme.resample_for_plot(df, max_points=5000)
        assert len(out) <= 5000
        assert out["a"].iloc[0] < out["a"].iloc[-1]

    def test_resample_rule(self):
        idx = pd.date_range("2026-01-01", periods=200_000, freq="1min")
        assert theme.pick_rule(idx, 5000) in {"1h", "3h", "6h", "12h", "1D"}
        assert theme.pick_rule(idx[:10], 5000) is None

    def test_scatter_type_switch(self):
        assert theme.scatter_cls(100) is go.Scatter
        assert theme.scatter_cls(20_000) is go.Scattergl

    def test_range_selector(self):
        fig = go.Figure(go.Scatter(x=[1], y=[1]))
        theme.add_range_selector(fig)
        labels = [b.label for b in fig.layout.xaxis.rangeselector.buttons]
        assert labels == ["7 T", "30 T", "6 M", "1 J", "Alles"]
        assert fig.layout.xaxis.rangeslider.visible is True

    def test_weekday_hour_labels(self):
        s = pd.Series(1.0, index=pd.date_range("2026-01-05", periods=24 * 7, freq="1h"))
        fig = theme.weekday_hour_heatmap(s, agg="mean", title="t", colorbar_title="x")
        assert list(fig.data[0].y) == ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
        assert len(fig.data[0].x) == 24

    def test_weekday_hour_empty(self):
        fig = theme.weekday_hour_heatmap(pd.Series(dtype=float), agg="count", title="t", colorbar_title="x")
        assert len(fig.data) == 0

    def test_directions(self):
        assert (
            ("ds", "Downstream", theme.COLORS["downstream"]),
            ("us", "Upstream", theme.COLORS["upstream"]),
        ) == theme.DIRECTIONS

    def test_stacked_bars_one_per_column(self):
        table = pd.DataFrame({"a": [1, 2], "b": [3, 4]}, index=pd.date_range("2026-01-01", periods=2))
        bars = theme.stacked_bars(table, {"a": "#111111", "b": "#222222"})
        assert [b.name for b in bars] == ["a", "b"]
        assert [b.marker.color for b in bars] == ["#111111", "#222222"]
        assert list(bars[1].y) == [3, 4]

    def test_stacked_bars_names_and_skips_missing(self):
        table = pd.DataFrame({"a": [1], "b": [2]}, index=pd.date_range("2026-01-01", periods=1))
        bars = theme.stacked_bars(table, {"b": "#222222", "z": "#333333"}, names={"b": "Bee"})
        assert [b.name for b in bars] == ["Bee"]

    @pytest.mark.parametrize("daily", [False, True])
    def test_finish_time_bars(self, daily):
        fig = go.Figure(go.Bar(x=[1], y=[1]))
        theme.finish_time_bars(fig, "T", 300, "Y", barmode="group", daily=daily)
        assert fig.layout.title.text == "T"
        assert fig.layout.height == 300
        assert fig.layout.barmode == "group"
        assert fig.layout.yaxis.title.text == "Y"
        assert fig.layout.xaxis.hoverformat == (theme.HOVER_DATE if daily else theme.HOVER_TIME)


class TestSpecifics:
    def test_sync_rates_traces_and_axes(self, ds):
        fig = dsl.sync_rates(ds.dsl_connection, ds.dsl_negotiated)
        names = [t.name for t in fig.data]
        assert "Downstream" in names
        assert "Upstream" in names
        assert any("Kapazität" in n for n in names)
        assert any("DSLAM" in n for n in names)
        assert fig.layout.yaxis.title.text == "Mbit/s"
        assert fig.layout.xaxis.matches == "x2"

    def test_sync_rates_colors(self, ds):
        fig = dsl.sync_rates(ds.dsl_connection, ds.dsl_negotiated)
        by_name = {t.name: t for t in fig.data}
        assert by_name["Downstream"].line.color == theme.COLORS["downstream"]
        assert by_name["Upstream"].line.color == theme.COLORS["upstream"]

    def test_snr_small_multiples(self, ds):
        fig = dsl.snr_attenuation(ds.dsl_negotiated)
        assert len(fig.data) == 4
        assert fig.layout.yaxis.title.text == "dB"

    def test_error_log_y(self, ds):
        fig = dsl.error_increments(ds.dsl_errors, freq="1D", log_y=True)
        assert fig.layout.yaxis.type == "log"

    def test_outage_minutes_grouping(self, ds):
        fig = outages.outage_minutes(ds.outages, freq="ME")
        assert fig.layout.yaxis.title.text == "Ausfallzeit [min]"
        assert fig.data[0].type == "bar"

    def test_availability_sla_line(self, ds):
        fig = outages.availability_bars(ds.availability("ME"), sla=97.0)
        assert any(s.y0 == 97.0 for s in fig.layout.shapes)

    def test_cause_breakdown_stacked(self, ds):
        fig = outages.cause_breakdown(ds.events, freq="ME")
        assert fig.layout.barmode == "stack"
        assert {t.name for t in fig.data} <= {"Zwangstrennung", "DSL-Sync verloren"}

    def test_calendar_heatmap_weekdays(self, ds):
        fig = outages.calendar_heatmap(ds.outages)
        assert list(fig.data[0].y) == ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]

    def test_duration_histogram_log_axis(self, ds):
        assert outages.duration_histogram(ds.outages).layout.xaxis.type == "log"

    def test_airtime_threshold_and_scale(self, ds):
        fig = wlan.airtime(ds.airtime("24ghz"), threshold=30)
        assert len(fig.data) == 2
        assert any(s.y0 == 30 for s in fig.layout.shapes)
        assert sum(len(t.x) for t in fig.data) < 10_000

    def test_airtime_timer_two_boxes(self, ds):
        fig = wlan.airtime_timer_box(ds.airtime("24ghz"), ds.wlan_timer())
        assert {t.name for t in fig.data} == {"WLAN an", "WLAN aus (Timer)"}

    def test_channel_history_one_row_per_band(self, ds):
        fig = wlan.channel_history(ds.channels)
        assert len(fig.data) == 2
        assert all(t.line.shape == "hv" for t in fig.data)

    def test_neighbors_per_channel_band_colors(self, ds):
        fig = wlan.neighbors_per_channel(ds.neighbors_latest())
        assert {t.name for t in fig.data} == {"2.4 GHz", "5 GHz"}

    def test_daily_band_traces(self, ds):
        fig = system.daily_band(ds.system, "cpu_temperature")
        assert len(fig.data) == 3  # min, max (filled), mean
        assert "°C" in fig.layout.yaxis.title.text

    def test_energy_stack(self, ds):
        fig = system.energy_area(ds.energy)
        assert all(t.stackgroup == "one" for t in fig.data)
        assert "Gesamtsystem" not in [t.name for t in fig.data]

    def test_devices_counts_names(self, ds):
        assert [t.name for t in devices.counts(ds.devices_count).data] == ["Aktiv", "Online", "WLAN", "LAN"]

    def test_churn_names(self, ds):
        assert [t.name for t in devices.churn(_churn(ds)).data] == ["Neu", "Verschwunden"]

    def test_traffic_grouped(self, ds):
        fig = traffic_charts.monthly_bars(_monthly(ds))
        assert fig.layout.barmode == "group"
        assert [t.name for t in fig.data] == ["Downstream", "Upstream"]
        assert fig.data[0].marker.color == theme.COLORS["downstream"]

    def test_battery_threshold(self, ds):
        fig = smarthome.battery(ds.smarthome, threshold=20)
        assert any(s.y0 == 20 for s in fig.layout.shapes)

    def test_calls_stacked(self, ds):
        fig = calls.per_day(ds.calls)
        assert fig.layout.barmode == "stack"
        assert {t.name for t in fig.data} <= {"Eingehend", "Verpasst", "Abgewiesen", "Ausgehend"}

    def test_event_severity_colors(self, ds):
        fig = events_charts.severity_over_time(ds.events)
        by = {t.name: t for t in fig.data}
        assert by["Fehler"].marker.color == theme.COLORS["error"]

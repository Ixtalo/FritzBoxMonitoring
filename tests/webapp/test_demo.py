"""Unit and AppTest tests for the web app demo mode (simulated data including outages)."""

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from fritzboxmonitoring.analysis.dataset import FRAME_NAMES
from fritzboxmonitoring.webapp import data
from fritzboxmonitoring.webapp.demo import DemoDataset, build_demo_dataset
from tests.webapp.fakes import FakeDataset
from tests.webapp.test_app import PAGES, page_script


FIXED_END = pd.Timestamp("2026-12-10 12:00:00")


@pytest.fixture(scope="module")
def demo_ds() -> DemoDataset:
    return build_demo_dataset(seed=42, end=FIXED_END)


class TestDemoDataset:
    def test_all_documented_frames_present_and_non_empty(self, demo_ds):
        for name in FRAME_NAMES:
            df = getattr(demo_ds, name)
            assert isinstance(df, pd.DataFrame), name
            assert not df.empty, name

    def test_outages_cover_short_medium_major_and_recent(self, demo_ds):
        out = demo_ds.outages
        assert len(out) >= 15
        assert (out["duration"] > pd.Timedelta(0)).all()
        assert (out["duration"] <= pd.Timedelta(minutes=15)).any()
        assert (out["duration"] >= pd.Timedelta(hours=2)).any()
        # At least one recent outage in the last 7 days
        assert (out["begin"] >= FIXED_END - pd.Timedelta(days=7)).any()
        # Outages are strictly disjoint and ordered
        assert (out["begin"].iloc[1:].to_numpy() > out["end"].iloc[:-1].to_numpy()).all()

    def test_events_coherent_with_outages_and_resync_rates(self, demo_ds):
        cats = set(demo_ds.events["category"].unique())
        for expected in (
            "DSL-Sync verloren",
            "DSL-Training",
            "DSL verfügbar",
            "Internet getrennt",
            "Internet verbunden",
            "PPP-Timeout/PPPoE-Fehler",
            "Zwangstrennung",
            "WLAN-Autokanal",
            "DFS/Radar",
        ):
            assert expected in cats
        rates = demo_ds.resync_rates()
        assert len(rates) == len(demo_ds.outages)
        assert (rates["ds_kbit"] > 150000).all()
        assert (rates["us_kbit"] > 30000).all()

    def test_availability_reflects_outages_across_months_and_years(self, demo_ds):
        yearly = demo_ds.availability("YE")
        monthly = demo_ds.availability("ME")
        assert len(yearly) >= 2
        assert len(monthly) >= 12
        assert (yearly["outages"] > 0).all()
        assert (yearly["availability_pct"] < 100.0).all()
        assert (yearly["availability_pct"] > 95.0).all()

    def test_dsl_graph_contains_recent_resync(self, demo_ds):
        assert (demo_ds.dsl_graph["resync"] > 0).any()

    def test_methods_and_describe(self, demo_ds):
        assert not demo_ds.dsl_spectrum_latest().empty
        assert len(demo_ds.devices_latest()) >= 10
        assert not demo_ds.neighbors_latest().empty
        assert demo_ds.wlan_timer().points
        assert not demo_ds.airtime("24ghz").empty
        assert not demo_ds.airtime("5ghz").empty
        with pytest.raises(ValueError, match="Unknown band"):
            demo_ds.airtime("6ghz")
        desc = demo_ds.describe()
        assert list(desc.index) == list(FRAME_NAMES)

    def test_reproducible_for_same_seed_and_end(self):
        a = build_demo_dataset(seed=7, end=FIXED_END)
        b = build_demo_dataset(seed=7, end=FIXED_END)
        c = build_demo_dataset(seed=8, end=FIXED_END)
        pd.testing.assert_frame_equal(a.outages, b.outages)
        pd.testing.assert_frame_equal(a.dsl_connection, b.dsl_connection)
        assert not a.outages.equals(c.outages)


class TestDemoModeActivation:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [("", False), ("0", False), ("false", False), ("1", True), ("true", True), ("YES", True), ("on", True)],
    )
    def test_is_demo_env(self, monkeypatch, value, expected):
        monkeypatch.setenv(data.DEMO_ENV_VAR, value)
        assert data.is_demo_env() is expected

    @pytest.mark.parametrize(
        ("value", "expected"),
        [(None, 42), ("", 42), ("7", 7), ("1234", 1234), ("-5", 0), ("notanint", 42)],
    )
    def test_demo_seed_env(self, monkeypatch, value, expected):
        if value is None:
            monkeypatch.delenv(data.DEMO_SEED_ENV_VAR, raising=False)
        else:
            monkeypatch.setenv(data.DEMO_SEED_ENV_VAR, value)
        assert data.demo_seed_env() == expected

    def test_get_dataset_uses_demo_when_env_set(self, monkeypatch):
        st.cache_resource.clear()
        monkeypatch.setenv(data.DEMO_ENV_VAR, "1")
        monkeypatch.setattr(data, "load_dataset", lambda: (_ for _ in ()).throw(AssertionError("real loader called")))
        ds = data.get_dataset()
        assert isinstance(ds, DemoDataset)
        st.cache_resource.clear()

    def test_env_demo_mode_cannot_be_overridden_by_session_state(self, monkeypatch):
        monkeypatch.setenv(data.DEMO_ENV_VAR, "1")
        st.session_state["demo_mode"] = False
        try:
            assert data.is_demo_mode() is True
            with pytest.raises(RuntimeError, match="FBMON_DEMO"):
                data.load_dataset()
        finally:
            st.session_state.pop("demo_mode", None)


class TestDemoModeUI:
    @pytest.fixture(autouse=True)
    def _clear_caches(self):
        st.cache_data.clear()
        st.cache_resource.clear()
        yield
        st.cache_data.clear()
        st.cache_resource.clear()

    def test_sidebar_toggle_switches_to_demo_mode(self, monkeypatch, demo_ds):
        fake = FakeDataset()
        seeds = []
        monkeypatch.delenv(data.DEMO_ENV_VAR, raising=False)
        monkeypatch.delenv(data.DEMO_SEED_ENV_VAR, raising=False)
        monkeypatch.setattr(data, "load_dataset", lambda: fake)
        monkeypatch.setattr(data, "load_demo_dataset", lambda seed=42: seeds.append(seed) or demo_ds)

        at = AppTest.from_function(page_script, args=("overview",), default_timeout=60).run()
        assert not at.exception
        assert at.sidebar.toggle(key="demo_mode").value is False
        assert not any("DEMO MODE" in w.value for w in at.sidebar.warning)
        assert not any("DEMO MODE" in w.value for w in at.warning)

        at.sidebar.toggle(key="demo_mode").set_value(True).run()
        assert not at.exception
        assert at.sidebar.toggle(key="demo_mode").value is True
        assert at.sidebar.number_input(key="demo_seed_input").value == 42
        assert any("DEMO MODE" in w.value for w in at.sidebar.warning)
        assert any("DEMO MODE" in w.value for w in at.warning)
        assert any("simulierte Snapshots" in c.value for c in at.sidebar.caption)
        assert 42 in seeds

        at.sidebar.number_input(key="demo_seed_input").set_value(99).run()
        assert not at.exception
        assert at.sidebar.number_input(key="demo_seed_input").value == 99
        assert at.session_state["demo_seed"] == 99
        assert 99 in seeds

        # Clicking other sidebar controls must not reset demo_seed to 0
        at.sidebar.selectbox(key="preset").select("7 Tage").run()
        assert not at.exception
        assert at.sidebar.number_input(key="demo_seed_input").value == 99
        assert at.session_state["demo_seed"] == 99

    @pytest.mark.parametrize("module", list(PAGES))
    def test_all_pages_render_in_demo_mode(self, monkeypatch, demo_ds, module):
        monkeypatch.setenv(data.DEMO_ENV_VAR, "1")
        monkeypatch.delenv(data.DEMO_SEED_ENV_VAR, raising=False)
        monkeypatch.setattr(data, "load_demo_dataset", lambda seed=42: demo_ds)
        monkeypatch.setattr(data, "load_dataset", lambda: (_ for _ in ()).throw(AssertionError("real loader called")))

        at = AppTest.from_function(page_script, args=(module,), default_timeout=60).run()
        assert not at.exception, [e.value for e in at.exception]
        assert [t.value for t in at.title] == [PAGES[module]]
        assert not at.sidebar.toggle
        assert at.sidebar.number_input(key="demo_seed_input").value == 42
        assert any("DEMO MODE" in w.value for w in at.sidebar.warning)
        assert any("DEMO MODE" in w.value for w in at.warning)

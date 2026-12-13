"""AppTest based tests of all web app pages with a synthetic dataset."""

from pathlib import Path

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from fritzboxmonitoring.webapp import data
from tests.webapp.fakes import END, EmptyDataset, FakeDataset


APP = Path(__file__).parent.parent.parent / "fritzboxmonitoring" / "webapp" / "app.py"

# module name -> page title (h1)
PAGES = {
    "overview": "Übersicht",
    "dsl": "DSL",
    "outages": "Ausfälle & SLA",
    "wlan": "WLAN",
    "system": "System & Energie",
    "devices": "Geräte",
    "traffic": "Traffic",
    "smarthome": "Smarthome & DECT",
    "telephony": "Telefonie",
    "eventlog": "Ereignislog",
    "quality": "Datenqualität",
}

PAGES_EN = {
    "overview": "Overview",
    "dsl": "DSL",
    "outages": "Outages & SLA",
    "wlan": "Wi-Fi",
    "system": "System & Energy",
    "devices": "Devices",
    "traffic": "Traffic",
    "smarthome": "Smart Home & DECT",
    "telephony": "Telephony",
    "eventlog": "Event Log",
    "quality": "Data Quality",
}


def page_script(module: str, lang: str | None = None) -> None:
    """Script run by AppTest: sidebar followed by one page."""
    import importlib  # noqa: PLC0415

    import streamlit as st  # noqa: PLC0415

    from fritzboxmonitoring.webapp import data as d  # noqa: PLC0415
    from fritzboxmonitoring.webapp import state  # noqa: PLC0415

    if lang is not None and "lang" not in st.session_state:
        st.session_state["lang"] = lang
    state.init_lang()
    state.render_sidebar(d.get_dataset())
    importlib.import_module(f"fritzboxmonitoring.webapp.views.{module}").render()


@pytest.fixture(scope="module")
def fake_ds():
    return FakeDataset()


@pytest.fixture(autouse=True)
def _loader(monkeypatch, fake_ds):
    st.cache_data.clear()
    st.cache_resource.clear()
    monkeypatch.setattr(data, "load_dataset", lambda: fake_ds)
    yield
    st.cache_data.clear()


def run_page(module: str, lang: str | None = None) -> AppTest:
    at = AppTest.from_function(page_script, args=(module, lang), default_timeout=60)
    return at.run()


class TestPages:
    @pytest.mark.parametrize("module", list(PAGES))
    def test_page_runs(self, module):
        at = run_page(module)
        assert not at.exception, [e.value for e in at.exception]
        assert [t.value for t in at.title] == [PAGES[module]]
        assert len(at.get("plotly_chart")) >= 1 or module == "devices"
        assert at.caption  # short German explanation

    @pytest.mark.parametrize("module", list(PAGES))
    def test_page_with_empty_dataset(self, module, monkeypatch):
        monkeypatch.setattr(data, "load_dataset", EmptyDataset)
        at = run_page(module)
        assert not at.exception, [e.value for e in at.exception]

    @pytest.mark.parametrize("preset", ["7 Tage", "Alles", "Benutzerdefiniert"])
    @pytest.mark.parametrize("module", ["overview", "dsl", "outages", "wlan"])
    def test_presets_do_not_break_pages(self, module, preset):
        at = AppTest.from_function(page_script, args=(module,), default_timeout=60).run()
        at.sidebar.selectbox(key="preset").select(preset).run()
        assert not at.exception, [e.value for e in at.exception]


class TestSidebar:
    def test_default_preset_and_range(self):
        at = run_page("overview")
        assert at.sidebar.selectbox(key="preset").value == "90 Tage"
        start, end = at.session_state["date_range"]
        assert end.normalize() == END.normalize()
        assert start == END.normalize() - pd.Timedelta(days=89)

    def test_preset_change_updates_range(self):
        at = run_page("overview")
        at.sidebar.selectbox(key="preset").select("7 Tage").run()
        start, _ = at.session_state["date_range"]
        assert start == END.normalize() - pd.Timedelta(days=6)

    def test_aggregation_options(self):
        at = run_page("overview")
        assert at.sidebar.selectbox(key="agg").options == ["Automatisch", "Roh", "1 h", "6 h", "1 Tag"]

    def test_freshness_warning_for_old_data(self):
        at = run_page("overview")
        assert any("älter als 24 Stunden" in w.value for w in at.sidebar.warning)

    def test_reload_button_clears_cache(self, monkeypatch):
        calls = []
        monkeypatch.setattr(data, "reload", lambda: calls.append(1))
        at = run_page("overview")
        at.sidebar.button[0].click().run()
        assert calls == [1]
        assert at.sidebar.button[0].label == "Daten neu laden"


class TestPageDetails:
    def test_overview_kpis(self):
        at = run_page("overview")
        labels = [m.label for m in at.metric]
        for expected in ("Sync-Rate ↓", "Sync-Rate ↑", "SNR-Marge ↓", "Aktive Geräte", "CPU-Temperatur", "Firmware"):
            assert expected in labels
        assert any(label.startswith("Verfügbarkeit") for label in labels)
        assert len(at.metric) >= 10

    def test_dsl_tabs(self):
        at = run_page("dsl")
        assert [t.label for t in at.tabs] == ["Synchronisationsrate", "Signalqualität", "Fehler", "Details & Spektrum"]

    def test_outages_sla_slider_and_table(self):
        at = run_page("outages")
        assert at.slider(key="sla").value == 97.0
        assert any("SLA erfüllt" in str(df.value.columns.tolist()) for df in at.dataframe)

    def test_outages_stale_log_warning(self):
        at = run_page("outages")
        assert any("Gerätelog endet" in w.value for w in at.warning)

    def test_wlan_controls(self):
        at = run_page("wlan")
        assert at.radio(key="wlan_band").options == ["2,4 GHz", "5 GHz"]
        at.radio(key="wlan_band").set_value("5ghz").run()
        assert not at.exception
        assert at.slider(key="wlan_threshold").value > 0

    def test_devices_filter(self):
        at = run_page("devices")
        assert len(at.dataframe) == 1
        assert len(at.dataframe[0].value) == 2
        at.toggle(key="devices_only_active").set_value(True).run()
        assert len(at.dataframe[0].value) == 1
        at.text_input(key="devices_search").set_value("laptop").run()
        assert len(at.dataframe[0].value) == 0

    def test_eventlog_filters(self):
        at = run_page("eventlog")
        assert at.multiselect(key="events_categories")
        assert at.text_input(key="events_search")
        at.text_input(key="events_search").set_value("gibtesnicht").run()
        assert not at.exception
        assert len(at.dataframe[0].value) == 0

    def test_eventlog_has_download_and_ip_table(self):
        at = run_page("eventlog")
        assert len(at.get("download_button")) == 1
        assert len(at.dataframe) == 2

    def test_smarthome_table_has_battery(self):
        at = run_page("smarthome")
        assert any("Batterie" in df.value.columns for df in at.dataframe)

    def test_quality_log_warning(self):
        at = run_page("quality")
        assert any("Gerätelog endet" in w.value for w in at.warning)


class TestApp:
    def test_entrypoint_runs_default_page(self, monkeypatch, fake_ds):
        at = AppTest.from_file(str(APP), default_timeout=90).run()
        assert not at.exception, [e.value for e in at.exception]

    def test_navigation_order(self):
        from fritzboxmonitoring.webapp import app, i18n  # noqa: PLC0415

        assert [title for _, title, _, _ in app.PAGE_SPEC] == list(PAGES.values())
        assert [i18n.tr(app._PAGE_TITLE_KEYS[path], "en") for _, _, _, path in app.PAGE_SPEC] == list(PAGES_EN.values())


class TestI18nWebapp:
    @pytest.mark.parametrize("module", list(PAGES_EN))
    def test_page_runs_en(self, module):
        at = run_page(module, lang="en")
        assert not at.exception, [e.value for e in at.exception]
        assert [t.value for t in at.title] == [PAGES_EN[module]]
        assert len(at.get("plotly_chart")) >= 1 or module == "devices"
        assert at.caption

    def test_language_switch_preserves_state(self):
        at = run_page("overview", lang="de")
        at.sidebar.selectbox(key="preset").select("7 Tage").run()
        rng_de = at.session_state["date_range"]
        at.sidebar.radio(key="lang").set_value("en").run()
        assert not at.exception, [e.value for e in at.exception]
        assert [t.value for t in at.title] == ["Overview"]
        assert at.session_state["date_range"] == rng_de
        assert at.sidebar.button[0].label == "Reload data"

    def test_auto_detect_en_locale(self, monkeypatch):
        from fritzboxmonitoring.webapp import state  # noqa: PLC0415

        monkeypatch.setattr(state, "_context_locale", lambda: ("en-US", None))
        at = run_page("overview")
        assert at.session_state["lang"] == "en"
        assert [t.value for t in at.title] == ["Overview"]

"""Streamlit entry point of the FritzBox monitoring web app (started by ``fbmon web``)."""

import streamlit as st

from fritzboxmonitoring.core.logging import setup_logging
from fritzboxmonitoring.webapp import data, i18n, state

# Not named 'pages/': Streamlit would auto-discover it as a legacy multipage app.
from fritzboxmonitoring.webapp.views import (
    devices,
    dsl,
    eventlog,
    outages,
    overview,
    quality,
    smarthome,
    system,
    telephony,
    traffic,
    wlan,
)


PAGE_SPEC = [
    (overview.render, "Übersicht", "🏠", "uebersicht"),
    (dsl.render, "DSL", "📶", "dsl"),
    (outages.render, "Ausfälle & SLA", "🚨", "ausfaelle"),
    (wlan.render, "WLAN", "📡", "wlan"),
    (system.render, "System & Energie", "🌡️", "system"),
    (devices.render, "Geräte", "💻", "geraete"),
    (traffic.render, "Traffic", "📊", "traffic"),
    (smarthome.render, "Smarthome & DECT", "🏡", "smarthome"),
    (telephony.render, "Telefonie", "📞", "telefonie"),
    (eventlog.render, "Ereignislog", "📜", "ereignisse"),
    (quality.render, "Datenqualität", "✅", "datenqualitaet"),
]

_PAGE_TITLE_KEYS = {
    "uebersicht": "nav.overview",
    "dsl": "nav.dsl",
    "ausfaelle": "nav.outages",
    "wlan": "nav.wlan",
    "system": "nav.system",
    "geraete": "nav.devices",
    "traffic": "nav.traffic",
    "smarthome": "nav.smarthome",
    "telefonie": "nav.telephony",
    "ereignisse": "nav.eventlog",
    "datenqualitaet": "nav.quality",
}


def build_pages(lang: str = i18n.DEFAULT_LANG) -> list:
    """Create the navigation entries in display order.

    :param lang: UI language (``'de'`` or ``'en'``).
    :return: List of ``st.Page``.
    """
    return [
        st.Page(
            func,
            title=i18n.tr(_PAGE_TITLE_KEYS[path], lang) if path in _PAGE_TITLE_KEYS else title,
            icon=icon,
            url_path=path,
            default=(i == 0),
        )
        for i, (func, title, icon, path) in enumerate(PAGE_SPEC)
    ]


@st.cache_resource
def _init_logging() -> bool:
    """Configure logging once per server process (Streamlit re-runs this script on every interaction)."""
    setup_logging()
    return True


def main() -> None:
    """Configure the page, render the global sidebar and run the selected page."""
    _init_logging()
    state.init_lang()
    title = "FritzBox Monitoring [DEMO MODE]" if data.is_demo_mode() else "FritzBox Monitoring"
    st.set_page_config(page_title=title, layout="wide", page_icon="📡")
    ds = data.get_dataset()
    state.render_sidebar(ds)
    st.navigation(build_pages(state.get_lang())).run()


if __name__ == "__main__":
    main()

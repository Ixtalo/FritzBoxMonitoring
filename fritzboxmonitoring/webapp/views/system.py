"""Page "System & Energie" / "System & Energy": CPU, temperature, RAM and energy."""

import streamlit as st

from fritzboxmonitoring.webapp import data, figure_cache, i18n, state, ui
from fritzboxmonitoring.webapp.charts import system as system_charts


def render() -> None:
    """Render the system and energy page."""
    lang = state.get_lang()
    ds = data.get_dataset()
    start, end = state.get_range()
    st.title(i18n.tr("system.title", lang))
    st.caption(i18n.tr("system.caption", lang))
    figs = figure_cache.system_figures(ds, data.dataset_key(ds), start, end, lang=lang)
    t_cpu, t_temp, t_ram, t_energy = st.tabs(
        [
            i18n.tr("system.tab_cpu", lang),
            i18n.tr("system.tab_temp", lang),
            i18n.tr("system.tab_ram", lang),
            i18n.tr("system.tab_energy", lang),
        ]
    )
    with t_cpu:
        ui.show(figs["band_cpu_usage"], "system_cpu")
        ui.show(figs["hist_cpu_usage"], "system_cpu_hist")
    with t_temp:
        ui.show(figs["band_cpu_temperature"], "system_temp")
        st.caption(i18n.tr("system.temp_heatmap_caption", lang))
        ui.show(figs["heatmap"], "system_temp_heat")
        ui.show(figs["hist_cpu_temperature"], "system_temp_hist")
    with t_ram:
        ui.show(figs["band_ram_usage"], "system_ram")
        ui.show(figs["hist_ram_usage"], "system_ram_hist")
    with t_energy:
        st.caption(i18n.tr("system.energy_caption", lang))
        ui.show(system_charts.energy_area(state.filter_df(ds.energy), lang=lang), "system_energy")

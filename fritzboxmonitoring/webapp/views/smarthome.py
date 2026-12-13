"""Page "Smarthome & DECT" / "Smart Home & DECT": smart-home devices and the DECT base."""

import pandas as pd
import streamlit as st

from fritzboxmonitoring.webapp import data, i18n, state, ui
from fritzboxmonitoring.webapp.charts import dect as dect_charts
from fritzboxmonitoring.webapp.charts import smarthome as smarthome_charts


def render() -> None:
    """Render the smart-home and DECT page."""
    lang = state.get_lang()
    ds = data.get_dataset()
    st.title(i18n.tr("smarthome.title", lang))
    st.caption(i18n.tr("smarthome.caption", lang))
    t_sh, t_dect = st.tabs([i18n.tr("smarthome.tab_sh", lang), i18n.tr("smarthome.tab_dect", lang)])
    with t_sh:
        sh = ds.smarthome
        threshold = st.slider(i18n.tr("smarthome.battery_slider", lang), 0, 50, 20, key="battery_threshold")
        latest = sh[sh.index == sh.index.max()] if len(sh) else sh
        col_name = i18n.tr("smarthome.col_name", lang)
        col_temp = i18n.tr("smarthome.col_temp", lang)
        col_target = i18n.tr("smarthome.col_target", lang)
        col_battery = i18n.tr("smarthome.col_battery", lang)
        table = pd.DataFrame(
            {
                col_name: latest["name"].to_numpy(),
                i18n.tr("smarthome.col_type", lang): latest["category"].to_numpy(),
                col_temp: latest["temperature"].to_numpy(),
                col_target: latest["target_temperature"].to_numpy(),
                col_battery: latest["battery_pct"].to_numpy(),
                i18n.tr("smarthome.col_connected", lang): latest["connected"].to_numpy(),
            }
        )
        low = table[table[col_battery] < threshold]
        if len(low):
            st.warning(i18n.tr("smarthome.low_battery", lang, names=", ".join(low[col_name].astype(str))))
        ui.table(
            table,
            column_config={
                col_battery: st.column_config.ProgressColumn(col_battery, min_value=0, max_value=100, format="%d %%"),
                col_temp: st.column_config.NumberColumn(format="%.1f"),
                col_target: st.column_config.NumberColumn(format="%.1f"),
            },
        )
        filtered = state.filter_df(sh)
        ui.show(smarthome_charts.temperatures(filtered, lang=lang), "smarthome_temp")
        ui.show(smarthome_charts.battery(filtered, float(threshold), lang=lang), "smarthome_battery")
    with t_dect:
        dect = state.filter_df(ds.dect)
        ui.show(dect_charts.channel(dect, lang=lang), "dect_channel")
        ui.show(dect_charts.interference(dect, lang=lang), "dect_interference")
        ui.show(dect_charts.handsets(dect, lang=lang), "dect_handsets")

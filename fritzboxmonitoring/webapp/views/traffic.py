"""Page "Traffic": monthly, daily and yearly data volume."""

import pandas as pd
import streamlit as st

from fritzboxmonitoring.analysis.domains import traffic as traffic_analysis
from fritzboxmonitoring.webapp import data, i18n, state, ui
from fritzboxmonitoring.webapp.charts import traffic as traffic_charts


def _table(df: pd.DataFrame, period_label: str, fmt: str, lang: str) -> pd.DataFrame:
    out = pd.DataFrame(
        {
            period_label: df.index.strftime(fmt) if isinstance(df.index, pd.DatetimeIndex) else df.index.astype(str),
            "Downstream [GiB]": df["rx_gib"].round(1).to_numpy(),
            "Upstream [GiB]": df["tx_gib"].round(1).to_numpy(),
        }
    )
    out[i18n.tr("traffic.col_sum", lang)] = (out["Downstream [GiB]"] + out["Upstream [GiB]"]).round(1)
    return out.iloc[::-1]


def render() -> None:
    """Render the traffic page."""
    lang = state.get_lang()
    ds = data.get_dataset()
    st.title(i18n.tr("traffic.title", lang))
    st.caption(i18n.tr("traffic.caption", lang))
    monthly = traffic_analysis.monthly_traffic(ds.traffic)
    daily = traffic_analysis.daily_traffic(ds.traffic)
    t_month, t_day, t_year = st.tabs(
        [
            i18n.tr("traffic.tab_month", lang),
            i18n.tr("traffic.tab_day", lang),
            i18n.tr("traffic.tab_year", lang),
        ]
    )
    with t_month:
        ui.show(traffic_charts.monthly_bars(monthly, lang=lang), "traffic_month")
        if len(monthly):
            ui.table(_table(monthly, i18n.tr("common.month", lang), "%m/%Y" if lang == "de" else "%Y-%m", lang))
    with t_day:
        ui.show(traffic_charts.daily_bars(state.filter_df(daily), lang=lang), "traffic_day")
    with t_year:
        ui.show(traffic_charts.yearly_totals(monthly, lang=lang), "traffic_year")
        if len(monthly):
            yearly = monthly[["rx_gib", "tx_gib"]].groupby(monthly.index.year).sum()
            ui.table(_table(yearly, i18n.tr("common.year", lang), "", lang))

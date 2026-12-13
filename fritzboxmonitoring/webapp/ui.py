"""Small Streamlit UI helpers shared by all pages."""

import math

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from fritzboxmonitoring.webapp import i18n, state


def t(key: str, **kwargs) -> str:
    """Translate ``key`` into the active UI language."""
    return i18n.tr(key, state.get_lang(), **kwargs)


def de(value, digits: int = 1, unit: str = "") -> str:
    """Format a number the German way (thousands dot, decimal comma).

    :param value: Number (None/NaN gives an en dash).
    :param digits: Decimal places.
    :param unit: Optional unit appended after a space.
    :return: Formatted text.
    """
    if value is None or (isinstance(value, float) and math.isnan(value)) or pd.isna(value):
        return "\u2013"
    text = f"{value:,.{digits}f}".replace(",", "\0").replace(".", ",").replace("\0", ".")
    return f"{text} {unit}" if unit else text


def fmt_num(value, digits: int = 1, unit: str = "", lang: str | None = None) -> str:
    """Format a number according to ``lang`` (German or English separators).

    :param value: Number (None/NaN gives an en dash).
    :param digits: Decimal places.
    :param unit: Optional unit appended after a space.
    :param lang: Language code (default: active UI language).
    :return: Formatted text.
    """
    active = lang or state.get_lang()
    if active == "de":
        return de(value, digits, unit)
    if value is None or (isinstance(value, float) and math.isnan(value)) or pd.isna(value):
        return "\u2013"
    text = f"{value:,.{digits}f}"
    return f"{text} {unit}" if unit else text


def fmt_duration(td: pd.Timedelta | None) -> str:
    """Format a duration compactly.

    :param td: Duration.
    :return: Text such as ``1 d 2 h 5 min``.
    """
    if td is None or pd.isna(td):
        return "\u2013"
    total = int(td.total_seconds())
    days, rest = divmod(total, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, seconds = divmod(rest, 60)
    if days:
        return f"{days} d {hours} h {minutes} min"
    if hours:
        return f"{hours} h {minutes} min"
    if minutes:
        return f"{minutes} min {seconds} s"
    return f"{seconds} s"


def show(fig: go.Figure, key: str) -> None:
    """Render a plotly figure over the full width.

    :param fig: Figure.
    :param key: Unique element key.
    """
    st.plotly_chart(fig, key=key, width="stretch", config={"displaylogo": False})


def table(df: pd.DataFrame, **kwargs) -> None:
    """Render a DataFrame over the full width without index.

    :param df: Frame.
    :param kwargs: Further ``st.dataframe`` arguments.
    """
    st.dataframe(df, hide_index=kwargs.pop("hide_index", True), width="stretch", **kwargs)


def stale_log_hint(ds, end: pd.Timestamp) -> None:
    """Warn if the device log ends long before the selected period.

    :param ds: Dataset.
    :param end: Reference end of the data.
    """
    lang = state.get_lang()
    span = ds.log_span
    if span is None:
        st.warning(i18n.tr("common.stale_log_missing", lang))
    elif span[1] < end - pd.Timedelta(days=7):
        date_str = f"{span[1]:{i18n.DATE_FMT[lang]}}"
        st.warning(i18n.tr("common.stale_log_old", lang, date=date_str))


SEVERITY_DE = {"error": "Fehler", "warning": "Warnung", "info": "Info"}


def severity_labels(lang: str | None = None) -> dict[str, str]:
    """Return mapping ``severity -> localized label``."""
    active = lang or state.get_lang()
    return i18n.SEVERITY_LABELS.get(active, SEVERITY_DE)


def signed(value: float | None, digits: int = 1, unit: str = "", lang: str | None = None) -> str | None:
    """Format a delta with sign for ``st.metric``.

    :param value: Difference (None gives None).
    :param digits: Decimal places.
    :param unit: Unit.
    :param lang: Language code (default: active UI language).
    :return: Text such as ``+1,5 Mbit/s`` (DE) or ``+1.5 Mbit/s`` (EN), or None.
    """
    if value is None or pd.isna(value):
        return None
    text = fmt_num(abs(value), digits, unit, lang=lang)
    return ("-" if value < 0 else "+") + text

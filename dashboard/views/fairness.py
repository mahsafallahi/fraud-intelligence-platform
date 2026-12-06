"""Fairness: recall and false alarms by group, card-bootstrap 95% intervals, "too few to judge" flags.

Age bands are shown only as group totals (never for one customer); gender is not a model
input and is used only for this audit.
"""

import altair as alt
import pandas as pd
import streamlit as st

from dashboard import data, ui

DIMS = ("gender", "age_band", "day_night", "category")


def group_label(dim: str, g: str) -> str:
    if dim == "gender":
        return ui.t(f"fairness.group.{g}")
    if dim == "day_night":
        return ui.t(f"fairness.group.{g}")
    if dim == "age_band":
        low = int(g)
        return ui.t("fairness.group.age", low=low, high=low + 9)
    return ui.t(f"cat.{g}")


def interval(low, high, scale=1.0, digits=1, as_pct=True) -> str:
    if pd.isna(low) or pd.isna(high):
        return "–"
    if as_pct:
        return f"{100 * low:.{digits}f}–{100 * high:.{digits}f}%"
    return f"{scale * low:.{digits}f}–{scale * high:.{digits}f}"


def render() -> None:
    st.title(ui.t("nav.fairness"))
    ui.question("fairness")
    f = data.fairness()
    if f is None:
        ui.no_data("scripts/dashboard_precompute.py")
        return
    c1, c2 = st.columns(2)
    dim = c1.selectbox(ui.t("fairness.dimension"), DIMS, format_func=lambda d: ui.t(f"fairness.dim.{d}"),
                       key="fair_dim")
    period = c2.selectbox(ui.t("fairness.period"), ("test", "validation"),
                          format_func=lambda p: ui.t(f"fairness.period.{p}"), key="fair_period")
    d = f[(f["dimension"] == dim) & (f["period"] == period)].copy()
    for col in ("recall_low", "recall_high", "far_low", "far_high"):   # absent when every group is too small
        if col not in d.columns:
            d[col] = float("nan")
    d["label"] = [group_label(dim, g) for g in d["group"]]

    table = pd.DataFrame({
        ui.t("fairness.col.group"): d["label"],
        ui.t("fairness.col.fraud_cards"): d["fraud_cards"].astype(int),
        ui.t("fairness.col.recall"): [ui.pct(x) for x in d["recall"]],
        ui.t("common.interval") + " ": [interval(a, b) for a, b in zip(d["recall_low"], d["recall_high"])],
        ui.t("fairness.col.far"): [f"{1000 * x:.2f}" for x in d["false_alarm_rate"]],
        ui.t("common.interval"): [interval(a, b, 1000, 2, False) for a, b in zip(d["far_low"], d["far_high"])],
        ui.t("fairness.col.flag"): [ui.t("common.too_few") if x else ui.t("fairness.flag.ok") for x in d["too_few"]],
    })
    st.dataframe(table, hide_index=True, width="stretch", column_config={
        ui.t("fairness.col.recall"): st.column_config.TextColumn(help=ui.t("fairness.col.recall_help")),
        ui.t("fairness.col.far"): st.column_config.TextColumn(help=ui.t("fairness.col.far_help")),
    })

    ok = d[~d["too_few"]]
    if len(ok):
        pal = ui.palette()
        scale = alt.Scale(domain=[0.4, 1.0], clamp=True)
        base = alt.Chart(ok).encode(y=alt.Y("label:N", title=None, sort=None))
        bars = base.mark_point(filled=True, size=80, color=pal["primary"]).encode(
            x=alt.X("recall:Q", title=ui.t("fairness.col.recall"), scale=scale, axis=alt.Axis(format="%")))
        err = base.mark_rule(color=pal["primary"]).encode(x=alt.X("recall_low:Q", scale=scale), x2="recall_high:Q")
        st.subheader(ui.t("fairness.chart.title"))
        st.altair_chart(err + bars, width="stretch")
    st.caption(ui.t("fairness.note"))
    st.caption(ui.t("common.simulated"))

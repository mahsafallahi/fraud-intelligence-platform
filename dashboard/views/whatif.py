"""What if: review capacity 5-50 alerts per day and the cost of reviewing an alert."""

import altair as alt
import pandas as pd
import streamlit as st

from dashboard import data, ui


def render() -> None:
    st.title(ui.t("nav.whatif"))
    ui.question("whatif")
    w = data.whatif()
    if w is None:
        ui.no_data("scripts/dashboard_precompute.py")
        return
    capacity = st.slider(ui.t("whatif.capacity"), 5, 50, 12, key="whatif_capacity")
    cost = st.slider(ui.t("whatif.cost"), 0, 100, 10, step=5, key="whatif_cost")
    recovery = st.slider(ui.t("whatif.recovery"), 0, 100, 50, step=5, format="%d%%", key="whatif_recovery")
    st.caption(ui.t("whatif.assumption"))
    test = w[w["period"] == "test"].set_index("capacity")
    r = test.loc[capacity]
    net = r["fraud_dollars_caught"] * recovery / 100 - r["alerts"] * cost

    c = st.columns(3)
    with c[0]:
        ui.card("alerts_per_day", ui.num(r["alerts_per_day"], 1))
    with c[1]:
        ui.card("recall", ui.pct(r["recall"]))
    with c[2]:
        ui.card("dollar_recall", ui.pct(r["dollar_recall"]))
    c = st.columns(3)
    with c[0]:
        ui.card("precision", ui.pct(r["precision"]))
    with c[1]:
        ui.card("max_backlog", ui.num(r["max_backlog"]))
    with c[2]:
        ui.card("net_benefit", f"${ui.num(net)}")

    long = pd.concat([
        pd.DataFrame({"capacity": test.index, "value": test["recall"], "series": ui.t("whatif.series.recall")}),
        pd.DataFrame({"capacity": test.index, "value": test["dollar_recall"],
                      "series": ui.t("whatif.series.dollar_recall")}),
    ])
    pal = ui.palette()
    line = alt.Chart(long).mark_line(point=True).encode(
        x=alt.X("capacity:Q", title=ui.t("whatif.chart.x")),
        y=alt.Y("value:Q", title=ui.t("whatif.chart.y"), scale=alt.Scale(domain=[0.6, 1.0]),
                axis=alt.Axis(format="%")),
        color=alt.Color("series:N", title=None, scale=alt.Scale(range=[pal["primary"], pal["muted"]])),
        tooltip=[alt.Tooltip("capacity:Q"), alt.Tooltip("value:Q", format=".1%"), "series:N"])
    rule = alt.Chart(pd.DataFrame({"capacity": [capacity]})).mark_rule(strokeDash=[4, 4]).encode(x="capacity:Q")
    st.subheader(ui.t("whatif.chart.title"))
    st.altair_chart(line + rule, width="stretch")
    st.caption(ui.t("common.simulated"))

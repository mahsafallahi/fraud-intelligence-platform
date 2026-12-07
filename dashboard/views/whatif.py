"""What if: review capacity 5-50 fraud alerts per day and the cost of reviewing one."""

import math

import altair as alt
import pandas as pd
import streamlit as st

from dashboard import data, ui

CAPACITY = 12            # today's analyst capacity (Phase 4)
RECALL_FLOOR = 0.70      # A5's level, used as the reference floor
BACKLOG_LIMIT = 100      # A3
RULE_PRECISION = 0.082   # the night-and-amount rule on the test quarter (model_results.md §12)
TEST_END = "2020-12-31"


def y_domain(values) -> list:
    """A share axis that holds every point: from just below the lowest value (5-point steps) to 1."""
    low = max(0.0, math.floor((min(values) - 0.02) * 20) / 20)
    return [low, 1.0]


def render() -> None:
    ui.title("whatif")
    w = data.whatif()
    if w is None:
        ui.no_data("scripts/dashboard_precompute.py")
        return
    capacity = st.slider(ui.t("whatif.capacity"), 5, 50, CAPACITY, key="whatif_capacity")
    cost = st.slider(ui.t("whatif.cost"), 0, 100, 10, step=5, key="whatif_cost")
    recovery = st.slider(ui.t("whatif.recovery"), 0, 100, 50, step=5, format="%d%%", key="whatif_recovery")
    st.caption(ui.t("whatif.assumption"))
    test = w[w["period"] == "test"].set_index("capacity")
    r = test.loc[capacity]
    net = r["fraud_dollars_caught"] * recovery / 100 - r["alerts"] * cost

    def floor_card(metric, value):
        ok = value >= RECALL_FLOOR
        ui.card(metric, ui.pct(value), "ok" if ok else "alarm",
                ui.t("chip.above_min" if ok else "chip.below_min", v=f"{RECALL_FLOOR:.2f}"), TEST_END)

    c = st.columns(3)
    with c[0]:
        ok = r["alerts_per_day"] <= CAPACITY
        ui.card("alerts_per_day", ui.num(r["alerts_per_day"], 1), "ok" if ok else "warning",
                ui.t("chip.within_capacity" if ok else "chip.over_capacity", v=CAPACITY), TEST_END)
    with c[1]:
        floor_card("recall", r["recall"])
    with c[2]:
        floor_card("dollar_recall", r["dollar_recall"])
    c = st.columns(3)
    with c[0]:
        ok = r["precision"] >= RULE_PRECISION
        ui.card("precision", ui.pct(r["precision"]), "ok" if ok else "warning",
                ui.t("chip.above_rule" if ok else "chip.below_rule", v=ui.pct(RULE_PRECISION)), TEST_END)
    with c[1]:
        ok = r["max_backlog"] <= BACKLOG_LIMIT
        ui.card("max_backlog", ui.num(r["max_backlog"]), "ok" if ok else "alarm",
                ui.t("chip.below_limit" if ok else "chip.over_limit", v=BACKLOG_LIMIT), TEST_END)
    with c[2]:
        ok = net >= 0
        ui.card("net_benefit", f"${ui.num(net)}", "ok" if ok else "warning",
                ui.t("chip.positive" if ok else "chip.negative"), TEST_END)

    long = pd.concat([
        pd.DataFrame({"capacity": test.index, "value": test["recall"], "series": ui.t("whatif.series.recall")}),
        pd.DataFrame({"capacity": test.index, "value": test["dollar_recall"],
                      "series": ui.t("whatif.series.dollar_recall")}),
    ])
    pal = ui.palette()
    x = alt.X("capacity:Q", title=ui.t("whatif.chart.x"),
              scale=alt.Scale(domain=[int(test.index.min()), int(test.index.max())], nice=False),
              axis=alt.Axis(format="d", tickMinStep=1))
    line = alt.Chart(long).mark_line(point=True).encode(
        x=x,
        y=alt.Y("value:Q", title=ui.t("whatif.chart.y"), scale=alt.Scale(domain=y_domain(long["value"]), nice=False),
                axis=alt.Axis(format="%")),
        color=alt.Color("series:N", title=None, scale=alt.Scale(range=[pal["primary"], pal["muted"]]),
                        legend=alt.Legend(orient="bottom")),
        tooltip=[alt.Tooltip("capacity:Q", format="d"), alt.Tooltip("value:Q", format=".1%"), "series:N"])
    rule = alt.Chart(pd.DataFrame({"capacity": [capacity]})).mark_rule(strokeDash=[4, 4], color=pal["muted"]).encode(
        x="capacity:Q")
    st.subheader(ui.t("whatif.chart.title"))
    ui.tech_line(ui.tech("whatif.chart"))
    st.altair_chart(line + rule, width="stretch")
    st.caption(ui.t("common.simulated"))

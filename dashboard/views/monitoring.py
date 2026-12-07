"""Replay monitoring: drift and workload over time, alarms and warnings (one row per signal),
promotion decisions of both runs, and bug 3 (midnight off-by-one) before and after the fix,
clearly labelled."""

import altair as alt
import pandas as pd
import streamlit as st

from dashboard import data, ui

PSI_WARNING, PSI_ALARM = 0.01, 0.02     # A1w, A1
WORKLOAD_LIMIT = 21                     # A3
OE_BAND = (0.67, 1.5)                   # A4
RECALL_FLOOR = 0.70                     # A5
DATE_AXIS = dict(format="%Y-%m-%d", labelAngle=-40)
METRIC_VARIABLES = {"alerts_7d_mean": "score", "backlog": "score", "oe": "score", "recall": "score"}


def ci(x, low, high) -> str:
    if x is None or pd.isna(x):
        return "–"
    return f"{x:+.4f} ({low:+.4f} … {high:+.4f})"


def decisions_table(d: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        ui.t("monitoring.col.challenger"): d["challenger"],
        ui.t("monitoring.col.decided"): pd.to_datetime(d["decided_at"]).dt.strftime("%Y-%m-%d"),
        ui.t("monitoring.col.cards"): d["fraud_cards"],
        ui.t("monitoring.col.recall_diff"): [ci(*x) for x in zip(d["recall_diff"], d["recall_low"], d["recall_high"])],
        ui.t("monitoring.col.dollar_diff"): [ci(*x) for x in zip(d["dollar_diff"], d["dollar_low"], d["dollar_high"])],
        ui.t("monitoring.col.alerts_day"): [f"{x:.2f}" if pd.notna(x) else "–" for x in d["alerts_per_day"]],
        ui.t("monitoring.col.gender"): [f"{x:+.4f}" if pd.notna(x) else "–" for x in d["gender_growth"]],
        ui.t("monitoring.col.result"): [ui.t("monitoring.promoted") if p else ui.t("monitoring.not_promoted")
                                        for p in d["promoted"]],
        ui.t("monitoring.col.failed"): [", ".join(ui.t(f"check.{c}") for c in f) if len(f) else ui.t("common.none")
                                        for f in d["failed"]],
    })


def alarms_table(a: pd.DataFrame) -> pd.DataFrame:
    r = data.alarm_runs(a)
    return pd.DataFrame({
        ui.t("monitoring.col.signal"): [ui.t(f"alarm.{x}") for x in r["alarm"]],
        ui.t("monitoring.col.level"): [ui.t(f"monitoring.level.{x}") for x in r["level"]],
        ui.t("monitoring.col.variable"): [ui.t(f"feat.{METRIC_VARIABLES.get(v, v)}") for v in r["variable"]],
        ui.t("monitoring.col.start"): r["start"].dt.strftime("%Y-%m-%d"),
        ui.t("monitoring.col.end"): r["end"].dt.strftime("%Y-%m-%d"),
        ui.t("monitoring.col.days"): r["days"].astype(int),
        ui.t("monitoring.col.max_value"): [f"{v:.4f}" for v in r["max_value"]],
        ui.t("monitoring.col.threshold"): [f"{v:g}" for v in r["threshold"]],
    })


def cards(m: pd.DataFrame) -> None:
    last = m.dropna(subset=["score_psi_7d"]).tail(1)
    work = m.dropna(subset=["alerts_7d_mean"]).tail(1)
    lab = m.dropna(subset=["oe"]).tail(1)
    end = m["day"].max().strftime("%Y-%m-%d") if len(m) else "–"
    c = st.columns(4)
    with c[0]:
        v = float(last["score_psi_7d"].iloc[0]) if len(last) else None
        s = ui.status_upper(v, PSI_ALARM, PSI_WARNING) if v is not None else "primary"
        chip = {"ok": ui.t("chip.below_warning", v=PSI_WARNING), "warning": ui.t("chip.at_warning", v=PSI_WARNING),
                "alarm": ui.t("chip.at_alarm", v=PSI_ALARM), "primary": ui.t("chip.no_value")}[s]
        ui.card("psi7", f"{v:.4f}" if v is not None else "–", s, chip,
                last["day"].iloc[0].strftime("%Y-%m-%d") if len(last) else end)
    with c[1]:
        v = float(work["alerts_7d_mean"].iloc[0]) if len(work) else None
        over = v is not None and v > WORKLOAD_LIMIT
        ui.card("workload7", ui.num(v, 1) if v is not None else "–",
                ("alarm" if over else "ok") if v is not None else "primary",
                ui.t("chip.over_limit" if over else "chip.below_limit", v=WORKLOAD_LIMIT) if v is not None
                else ui.t("chip.no_value"),
                work["day"].iloc[0].strftime("%Y-%m-%d") if len(work) else end)
    lo, hi = OE_BAND
    if len(lab):
        x = lab.iloc[0]
        day = x["day"].strftime("%Y-%m-%d")
        outside = x["oe_high"] < lo or x["oe_low"] > hi
        with c[2]:
            ui.card("oe", f"{x['oe']:.2f}", "alarm" if outside else "ok",
                    ui.t("chip.outside" if outside else "chip.inside", lo=lo, hi=hi), day)
        low_recall = pd.notna(x["recall_high"]) and x["recall_high"] < RECALL_FLOOR
        with c[3]:
            ui.card("delayed_recall", ui.pct(x["recall"]) if pd.notna(x["recall"]) else "–",
                    "alarm" if low_recall else "ok",
                    ui.t("chip.below_min" if low_recall else "chip.above_min", v=f"{RECALL_FLOOR:.2f}"), day)
    else:
        with c[2]:
            ui.card("oe", "–", "primary", ui.t("chip.no_labels"), end)
        with c[3]:
            ui.card("delayed_recall", "–", "primary", ui.t("chip.no_labels"), end)


def render() -> None:
    ui.title("monitoring")
    runs = [r for r in data.RUNS if data.available(r)]
    if not runs:
        ui.no_data("scripts/replay.py --run primary --speed batch")
        return
    run = st.selectbox(ui.t("monitoring.run"), runs, format_func=lambda r: ui.t(f"monitoring.run.{r}"),
                       key="mon_run")
    m = data.monitoring(run)
    cards(m)

    pal = ui.palette()
    day_x = alt.X("day:T", title=ui.t("monitoring.axis.day"), axis=alt.Axis(**DATE_AXIS))
    day_tip = alt.Tooltip("day:T", format="%Y-%m-%d", title=ui.t("monitoring.axis.day"))
    st.subheader(ui.t("monitoring.psi_chart"))
    ui.tech_line(ui.tech("monitoring.psi_chart"))
    psi = m.dropna(subset=["score_psi_7d"])
    lines = pd.DataFrame({"y": [PSI_WARNING, PSI_ALARM], "name": [ui.t("monitoring.series.warning"),
                                                                ui.t("monitoring.series.alarm")]})
    chart = alt.Chart(psi).mark_line(color=pal["primary"]).encode(
        x=day_x, y=alt.Y("score_psi_7d:Q", title=ui.t("monitoring.series.psi")),
        tooltip=[day_tip, alt.Tooltip("score_psi_7d:Q", format=".4f", title=ui.t("monitoring.series.psi"))])
    rules = alt.Chart(lines).mark_rule(strokeDash=[5, 4]).encode(
        y="y:Q", color=alt.Color("name:N", title=None, scale=alt.Scale(range=[pal["warning"], pal["alarm"]]),
                                 legend=alt.Legend(orient="bottom")))
    st.altair_chart(chart + rules, width="stretch")

    st.subheader(ui.t("monitoring.workload_chart"))
    ui.tech_line(ui.tech("monitoring.workload_chart"))
    work = alt.Chart(m).mark_bar(color=pal["primary"]).encode(
        x=day_x, y=alt.Y("alerts:Q", title=ui.t("monitoring.series.alerts")),
        tooltip=[day_tip, alt.Tooltip("alerts:Q", title=ui.t("monitoring.series.alerts"))])
    cap = alt.Chart(pd.DataFrame({"y": [12]})).mark_rule(strokeDash=[5, 4], color=pal["muted"]).encode(y="y:Q")
    st.altair_chart(work + cap, width="stretch")

    st.subheader(ui.t("monitoring.alarms"))
    ui.tech_line(ui.tech("monitoring.alarms"))
    a = data.alarms(run)
    if a.empty:
        st.info(ui.t("monitoring.no_alarms"))
    else:
        st.dataframe(alarms_table(a), hide_index=True, width="stretch")

    st.subheader(ui.t("monitoring.decisions"))
    st.caption(ui.t("monitoring.rule"))
    ui.tech_line(ui.tech("monitoring.rule"))
    d = data.decisions(run)
    if len(d):
        st.table(decisions_table(d), hide_index=True)

    before = data.decisions_before_fix()
    st.subheader(ui.t("monitoring.bug3.title"))
    st.markdown(ui.t("monitoring.bug3.explain"))
    if before is not None:
        b = before[before["run"] == run]
        # stacked, full width, wrapped text: nothing is cut off
        st.markdown(f"**{ui.t('monitoring.bug3.before')}**")
        st.table(decisions_table(b), hide_index=True)
        st.markdown(f"**{ui.t('monitoring.bug3.after')}**")
        st.table(decisions_table(d), hide_index=True)
    st.caption(ui.t("common.simulated"))

"""Replay monitoring: drift and workload over time, alarms and warnings, promotion decisions
of both runs, and bug 3 (midnight off-by-one) before and after the fix, clearly labelled."""

import altair as alt
import pandas as pd
import streamlit as st

from dashboard import data, ui

LEVEL_CLASS = {"alarm": "fi-status-alarm", "warning": "fi-status-warning", "info": "fi-status-ok"}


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


def render() -> None:
    st.title(ui.t("nav.monitoring"))
    ui.question("monitoring")
    runs = [r for r in data.RUNS if data.available(r)]
    if not runs:
        ui.no_data("scripts/replay.py --run primary --speed batch")
        return
    run = st.selectbox(ui.t("monitoring.run"), runs, format_func=lambda r: ui.t(f"monitoring.run.{r}"),
                       key="mon_run")
    m = data.monitoring(run)
    last = m.dropna(subset=["score_psi_7d"]).tail(1)
    lab = m.dropna(subset=["oe"]).tail(1)
    c = st.columns(4)
    with c[0]:
        ui.card("psi7", f"{last['score_psi_7d'].iloc[0]:.4f}" if len(last) else "–", threshold="0.02")
    with c[1]:
        ui.card("workload7", f"{m['alerts_7d_mean'].dropna().iloc[-1]:.1f}" if m["alerts_7d_mean"].notna().any()
                else "–", threshold="21")
    with c[2]:
        ui.card("oe", f"{lab['oe'].iloc[0]:.2f}" if len(lab) else "–", threshold="0.67 – 1.5")
    with c[3]:
        ui.card("delayed_recall", ui.pct(lab["recall"].iloc[0]) if len(lab) else "–", threshold="0.70")

    pal = ui.palette()
    st.subheader(ui.t("monitoring.psi_chart"))
    psi = m.dropna(subset=["score_psi_7d"])
    lines = pd.DataFrame({"y": [0.01, 0.02], "name": [ui.t("monitoring.series.warning"),
                                                      ui.t("monitoring.series.alarm")]})
    chart = alt.Chart(psi).mark_line(color=pal["primary"]).encode(
        x=alt.X("day:T", title=ui.t("monitoring.axis.day")),
        y=alt.Y("score_psi_7d:Q", title=ui.t("monitoring.series.psi")),
        tooltip=[alt.Tooltip("day:T"), alt.Tooltip("score_psi_7d:Q", format=".4f")])
    rules = alt.Chart(lines).mark_rule(strokeDash=[5, 4]).encode(
        y="y:Q", color=alt.Color("name:N", title=None, scale=alt.Scale(range=[pal["warning"], pal["alarm"]])))
    st.altair_chart(chart + rules, width="stretch")

    st.subheader(ui.t("monitoring.workload_chart"))
    work = alt.Chart(m).mark_bar(color=pal["primary"]).encode(
        x=alt.X("day:T", title=ui.t("monitoring.axis.day")), y=alt.Y("alerts:Q", title=ui.t("monitoring.series.alerts")),
        tooltip=[alt.Tooltip("day:T"), "alerts:Q"])
    cap = alt.Chart(pd.DataFrame({"y": [12]})).mark_rule(strokeDash=[5, 4], color=pal["muted"]).encode(y="y:Q")
    st.altair_chart(work + cap, width="stretch")

    st.subheader(ui.t("monitoring.alarms"))
    a = data.alarms(run)
    if a.empty:
        st.info(ui.t("monitoring.no_alarms"))
    else:
        st.dataframe(pd.DataFrame({
            ui.t("monitoring.col.day"): pd.to_datetime(a["day"]).dt.strftime("%Y-%m-%d"),
            ui.t("monitoring.col.signal"): [ui.t(f"alarm.{x}") for x in a["alarm"]],
            ui.t("monitoring.col.level"): [ui.t(f"monitoring.level.{x}") for x in a["level"]],
            ui.t("monitoring.col.variable"): [ui.t(f"feat.{v}") for v in a["variable"].replace(
                {"alerts_7d_mean": "score", "backlog": "score", "oe": "score", "recall": "score"})],
            ui.t("monitoring.col.value"): [f"{v:.4f}" for v in a["value"]],
            ui.t("monitoring.col.threshold"): [f"{v:g}" for v in a["threshold"]],
        }), hide_index=True, width="stretch")

    st.subheader(ui.t("monitoring.decisions"))
    st.caption(ui.t("monitoring.rule"))
    d = data.decisions(run)
    if len(d):
        st.dataframe(decisions_table(d), hide_index=True, width="stretch")

    before = data.decisions_before_fix()
    st.subheader(ui.t("monitoring.bug3.title"))
    st.markdown(ui.t("monitoring.bug3.explain"))
    if before is not None:
        b = before[before["run"] == run]
        x1, x2 = st.columns(2)
        with x1:
            st.markdown(f"**{ui.t('monitoring.bug3.before')}**")
            st.dataframe(decisions_table(b), hide_index=True, width="stretch")
        with x2:
            st.markdown(f"**{ui.t('monitoring.bug3.after')}**")
            st.dataframe(decisions_table(d), hide_index=True, width="stretch")
    st.caption(ui.t("common.simulated"))

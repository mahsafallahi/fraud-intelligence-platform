"""Analyst alert queue: one day's alerts ranked by probability, why each alert fired,
fraud / not-fraud feedback (logged locally), and the Phase 7 note when Ollama runs."""

import json

import pandas as pd
import streamlit as st

from dashboard import data, note, ui


def render() -> None:
    st.title(ui.t("nav.queue"))
    ui.question("queue")
    if not data.available():
        ui.no_data("scripts/replay.py --run primary --speed batch")
        return
    days = data.days()
    day = st.selectbox(ui.t("queue.day"), days, index=0, format_func=lambda d: d.isoformat(), key="queue_day")
    alerts = data.alerts_of_day(day)
    mon = data.monitoring(data.QUEUE_RUN)
    row = mon[mon["day"] == pd.Timestamp(day)]
    backlog = float(row["backlog"].iloc[0]) if len(row) and pd.notna(row["backlog"].iloc[0]) else None

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        ui.card("alerts_day", ui.num(len(alerts)))
    with c2:
        ui.card("capacity", "12")
    with c3:
        ui.card("backlog", ui.num(backlog) if backlog is not None else "–", threshold="100")
    with c4:
        ui.card("model", alerts["bundle_id"].iloc[0][:12] if len(alerts) else "–", small=True)

    if alerts.empty:
        st.info(ui.t("queue.empty_day"))
        return

    table = pd.DataFrame({
        ui.t("queue.col.rank"): range(1, len(alerts) + 1),
        ui.t("queue.col.alert_id"): alerts["trans_num"].str[:8],
        ui.t("queue.col.time"): pd.to_datetime(alerts["trans_ts"]).dt.strftime("%H:%M"),
        ui.t("queue.col.amount"): alerts["amt"].round(2),
        ui.t("queue.col.category"): [ui.t(f"cat.{c}") for c in alerts["category"]],
        ui.t("queue.col.probability"): alerts["probability_raw"],
    })
    st.dataframe(table, hide_index=True, width="stretch", column_config={
        ui.t("queue.col.probability"): st.column_config.ProgressColumn(
            ui.t("queue.col.probability"), help=ui.t("queue.col.probability_help"),
            min_value=0.0, max_value=1.0, format="%.3f"),
        ui.t("queue.col.amount"): st.column_config.NumberColumn(format="%.2f"),
    })

    choice = st.selectbox(ui.t("queue.select"), range(len(alerts)), key="queue_alert",
                          format_func=lambda i: f"{i + 1}. {alerts['trans_num'].iloc[i][:8]} · "
                                                f"{alerts['probability_raw'].iloc[i]:.3f}")
    a = alerts.iloc[choice]
    st.subheader(ui.t("queue.why"))
    st.markdown(ui.t("queue.why_intro"))
    for r in json.loads(a["reasons"]):
        st.markdown(f"**{ui.reason_text(r['feature'], r['value'])}**")
        st.caption(ui.t("queue.reason_tech", value=f"{r['contribution']:+.3f}", feature=r["feature"]))

    st.subheader(ui.t("queue.feedback.title"))
    b1, b2 = st.columns(2)
    decision = None
    if b1.button(ui.t("queue.feedback.fraud"), key=f"fb_fraud_{a['trans_num']}", type="primary"):
        decision = "fraud"
    if b2.button(ui.t("queue.feedback.not_fraud"), key=f"fb_ok_{a['trans_num']}"):
        decision = "not_fraud"
    if decision:
        data.record_feedback(a["trans_num"], decision, day, a["bundle_id"][:12])
        st.success(ui.t("queue.feedback.saved", decision=ui.t(f"queue.feedback.{decision}")))
    st.caption(ui.t("queue.feedback.count", n=len(data.feedback())))

    st.subheader(ui.t("queue.note.title"))
    if st.button(ui.t("queue.note.button"), key=f"note_{a['trans_num']}"):
        if not note.ollama_up():
            st.info(ui.t("queue.note.unavailable"))
        else:
            try:
                with st.spinner(ui.t("queue.note.button")):
                    st.markdown(note.write_note(a["trans_num"], a["bundle_id"]))
            except Exception as exc:          # shown to the analyst; nothing else depends on it
                st.warning(ui.t("queue.note.error", error=type(exc).__name__))
    st.caption(ui.t("common.simulated"))

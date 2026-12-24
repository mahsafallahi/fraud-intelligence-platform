"""Fraud alert queue: one day's fraud alerts ranked by probability, why each one was raised
(click a row), fraud / not-fraud feedback (logged locally), and the Phase 7 note when Ollama
runs."""

import json

import pandas as pd
import streamlit as st

from dashboard import data, note, ui

CAPACITY = 12           # Phase 4 analyst capacity (FIFO review rate)
BACKLOG_LIMIT = 100     # A3
WORKLOAD_LIMIT = 21     # A3


def selected_index(event, n: int) -> int:
    """The row the analyst clicked (a cell anywhere in it, or its checkbox), else the first fraud alert."""
    try:
        cells = [c[0] for c in event.selection.cells]
    except (AttributeError, TypeError, IndexError):
        cells = []
    try:
        rows = list(event.selection.rows)
    except (AttributeError, TypeError):
        rows = []
    for i in cells + rows:
        if 0 <= i < n:
            return i
    return 0


def limit_card(metric: str, value, limit, digits: int, as_of: str) -> None:
    """A card with an upper alarm limit; a value not yet available gets a neutral chip."""
    if value is None:
        ui.card(metric, "–", "primary", ui.t("chip.no_value"), as_of)
        return
    over = value > limit
    ui.card(metric, ui.num(value, digits), "alarm" if over else "ok",
            ui.t("chip.over_limit" if over else "chip.below_limit", v=limit), as_of)


def queue_table(alerts: pd.DataFrame) -> pd.DataFrame:
    pal = ui.palette()
    levels = [ui.risk_level(p) for p in alerts["probability_raw"]]
    return pd.DataFrame({
        ui.t("queue.col.rank"): range(1, len(alerts) + 1),
        ui.t("queue.col.alert_id"): alerts["trans_num"].str[:8],
        ui.t("queue.col.time"): pd.to_datetime(alerts["trans_ts"]).dt.strftime("%H:%M"),
        ui.t("queue.col.amount"): [ui.num(a, 2) for a in alerts["amt"]],
        ui.t("queue.col.category"): [ui.t(f"cat.{c}") for c in alerts["category"]],
        ui.t("queue.col.risk"): [ui.t(f"queue.risk.{x}") for x in levels],
        ui.t("queue.col.likelihood"): [ui.prob(p) for p in alerts["probability_raw"]],
        ui.t("queue.col.bar"): [ui.bar_svg(p, pal[ui.RISK_STATUS[x]], pal["track"])
                                for p, x in zip(alerts["probability_raw"], levels)],
    })


def show_note(markdown: str) -> None:
    """An English note, in its own left-to-right block, headings one level smaller than the page's."""
    with st.container(key="fi_note", border=True):
        st.markdown(markdown.replace("\n## ", "\n#### ").replace("# Analyst note", "### Analyst note", 1))


def render() -> None:
    ui.title("queue")
    if not data.available():
        ui.no_data("scripts/replay.py --run primary --speed batch")
        return
    days = data.days()
    day = st.selectbox(ui.t("queue.day"), days, index=0, format_func=lambda d: d.isoformat(), key="queue_day")
    alerts = data.alerts_of_day(day)
    mon = data.monitoring(data.QUEUE_RUN)
    row = mon[mon["day"] == pd.Timestamp(day)]
    backlog = float(row["backlog"].iloc[0]) if len(row) and pd.notna(row["backlog"].iloc[0]) else None
    mean7 = float(row["alerts_7d_mean"].iloc[0]) if len(row) and pd.notna(row["alerts_7d_mean"].iloc[0]) else None
    as_of = day.isoformat()

    c1, c2, c3 = st.columns(3)
    with c1:
        n = len(alerts)
        ui.card("alerts_day", ui.num(n), "ok" if n <= CAPACITY else "warning",
                ui.t("chip.within_capacity" if n <= CAPACITY else "chip.over_capacity", v=CAPACITY), as_of)
    with c2:
        limit_card("backlog", backlog, BACKLOG_LIMIT, 0, as_of)
    with c3:
        limit_card("workload7", mean7, WORKLOAD_LIMIT, 1, as_of)

    if alerts.empty:
        st.info(ui.t("queue.empty_day"))
        return
    st.markdown(f"**{ui.t('queue.model')}**")
    ui.tech_line(ui.tech("model", bundle=alerts["bundle_id"].iloc[0][:12]))

    st.caption(ui.t("queue.select_hint"))
    table = queue_table(alerts)
    event = st.dataframe(
        table, hide_index=True, width="stretch", key=f"queue_table_{as_of}", on_select="rerun",
        selection_mode=["single-row", "single-cell"],
        column_config={
            ui.t("queue.col.likelihood"): st.column_config.TextColumn(
                help=ui.help_text("queue.col.probability_help", "probability")),
            ui.t("queue.col.bar"): st.column_config.ImageColumn(width="small"),
        })
    a = alerts.iloc[selected_index(event, len(alerts))]

    st.subheader(ui.t("queue.why"))
    st.markdown(ui.t("queue.why_intro"))
    for r in json.loads(a["reasons"]):
        st.markdown(f"**{ui.reason_text(r['feature'], r['value'])}**")
        ui.tech_line(ui.tech("reason", value=f"{r['contribution']:+.2f}", feature=r["feature"]))

    st.subheader(ui.t("queue.feedback.title"))
    decision = None
    with st.container(horizontal=True):
        if st.button(ui.t("queue.feedback.fraud"), key=f"fb_fraud_{a['trans_num']}", type="primary"):
            decision = "fraud"
        if st.button(ui.t("queue.feedback.not_fraud"), key=f"fb_ok_{a['trans_num']}"):
            decision = "not_fraud"
    if decision:
        data.record_feedback(a["trans_num"], decision, day, a["bundle_id"][:12])
        st.success(ui.t("queue.feedback.saved", decision=ui.t(f"queue.feedback.{decision}")))
    st.caption(ui.t("queue.feedback.count", n=len(data.feedback())))

    st.subheader(ui.t("queue.note.title"))
    if note.ollama_up():
        if st.button(ui.t("queue.note.button"), key=f"note_{a['trans_num']}"):
            try:
                with st.spinner(ui.t("queue.note.button")):
                    show_note(note.write_note(a["trans_num"], a["bundle_id"]))
            except Exception as exc:          # shown to the analyst; nothing else depends on it
                st.warning(ui.t("queue.note.error"))
                st.code(type(exc).__name__, language=None)
    else:
        st.info(ui.t("queue.note.unavailable"))
        pre = note.pregenerated_for(a["trans_num"])
        if pre is None:
            st.caption(ui.t("queue.note.none_for_alert"))
        else:
            n, fp = pre
            generated = note.pregenerated()["generated_at"][:10]
            st.markdown(f"**{ui.t('queue.note.pregenerated', date=generated)}**")
            ui.tech_line(ui.tech("note.pregenerated", model=fp["llm_model"], index=fp["index_manifest_sha256"][:12],
                                 date=generated, week=n["week"]))
            show_note(n["markdown"])
    st.caption(ui.t("common.simulated"))

"""Overview page (Phase 9 D3): the test quarter at a glance, laid out like the design reference.

KPI row, the fraud model vs the hand-made rule, the confusion matrix, global SHAP importance,
the red-team recall drops, the four explained cases and a small preview of the customer step-up
message (docs/customer_message.md). Every number comes from
src/showcase/charts.py (each checked against its source document by tests/test_charts.py);
this page reads no replay data, so it works before any local run. Charts are the same
hand-written SVG as the static site (src/showcase/svg.py), coloured by the dashboard's CSS
variables; the fraud colour is used only for missed fraud and the attacks.
"""

import html

import streamlit as st

from dashboard import ui
from src.showcase import charts as CH
from src.showcase import svg

def _glass(inner: str, cls: str = "fi-glass") -> str:
    return f"<div class='{cls}'>{inner}</div>"


def _head(key: str, **kw) -> str:
    return (f"<div class='fi-h2'>{html.escape(ui.t(f'overview.{key}.title'))}</div>"
            f"<div class='fi-cap'>{html.escape(ui.t(f'overview.{key}.caption', **kw))}</div>")


def kpis() -> str:
    c = CH.confusion()
    k = {name: v[0] for name, v in CH.KPIS.items()}
    items = [("transactions", k["transactions"], {"days": CH.TEST_DAYS[0]}),
             ("fraud", k["fraud"], {"rate": k["fraud_rate"]}),
             ("alerts_per_day", k["alerts_per_day"], {"n": f"{c['alerts']:,}"}),
             ("recall", k["recall"], {"a": f"{c['tp']:,}", "b": f"{c['fraud']:,}"}),
             ("dollar_recall", k["dollar_recall"], {}),
             ("precision", k["precision"], {"a": f"{c['tp']:,}", "b": f"{c['alerts']:,}"})]
    cells = "".join(
        _glass(f"<div class='fi-kpi-l'>{html.escape(ui.t(f'overview.kpi.{name}'))}</div>"
               f"<div class='fi-kpi-v'>{html.escape(value)}</div>"
               f"<div class='fi-kpi-n'>{html.escape(ui.t(f'overview.kpi.{name}.note', **kw))}</div>",
               "fi-glass fi-kpi" + (" fi-accent" if name in ("alerts_per_day", "recall", "dollar_recall", "precision") else ""))
        for name, value, kw in items)
    return f"<div class='fi-kpis'>{cells}</div>"


def raw(key: str, **kw) -> str:
    """ui.t without HTML escaping, for SVG text (svg.py escapes it)."""
    return ui.t(key, **kw)


def f_vs_rule() -> str:
    f, r = CH.F_VS_RULE["f"], CH.F_VS_RULE["rule"]
    rows = [(raw(f"overview.m.{m}"), [f[i], r[i]]) for i, m in enumerate(("recall", "dollar", "precision"))]
    series = [(raw("overview.vs.model", n=CH.F_VS_RULE_ALERTS_PER_DAY["f"]), "c-primary"),
              (raw("overview.vs.rule", n=CH.F_VS_RULE_ALERTS_PER_DAY["rule"]), "c-second")]
    chart = svg.hbars(ui.t("overview.vs.title"), rows, series, lambda v: f"{100 * v:.1f}%")
    return _glass(_head("vs", amount=CH.RULE_AMOUNT_TEXT[0]) + chart)


def confusion() -> str:
    c = CH.confusion()
    chart = svg.matrix(ui.t("overview.cm.title"), (raw("overview.cm.pred_alert"), raw("overview.cm.pred_none")),
                       (raw("overview.cm.act_fraud"), raw("overview.cm.act_legit")),
                       [(f"{c['tp']:,}", raw("overview.cm.tp"), "ok"), (f"{c['fn']:,}", raw("overview.cm.fn"), "fraud"),
                        (f"{c['fp']:,}", raw("overview.cm.fp"), "hl"), (f"{c['tn']:,}", raw("overview.cm.tn"), "plain")],
                       [(raw("overview.cm.precision"), f"{c['precision']:.3f}"),
                        (raw("overview.cm.recall"), f"{c['recall']:.3f}"),
                        (ui.tech("overview.cm.f1"), f"{c['f1']:.3f}")])
    return _glass(_head("cm") + chart)


def shap() -> str:
    rows = [(raw(f"feat.{f}"), [v / 100]) for f, v in CH.SHAP]
    chart = svg.hbars(ui.t("overview.shap.title"), rows, [(raw("overview.shap.title"), "c-primary")],
                      lambda v: f"{100 * v:.1f}%", x_max=0.3, ticks=(0, 0.1, 0.2, 0.3),
                      row_classes=[["c-primary"] if i < 2 else ["c-hl"] for i in range(len(rows))])
    return _glass(_head("shap") + chart)


def redteam() -> str:
    kw = {"amount": CH.RULE_AMOUNT_TEXT[0], "small": CH.SMALL_SPLIT_TEXT[0]}
    rows = [(raw(f"overview.attack.{a}", **kw), [drop]) for a, drop, _ in CH.REDTEAM_DROPS]
    chart = svg.hbars(ui.t("overview.rt.title"), rows, [(raw("overview.rt.title"), "c-fraud")],
                      lambda v: f"\u2212{v:.3f}")
    note = f"<div class='fi-note'>{html.escape(ui.t('overview.rt.note'))}</div>"
    return _glass(_head("rt", base=f"{CH.REDTEAM_BASE[0]:.3f}") + chart + note)


OUTCOME_CHIP = {"caught": "ok", "missed": "fraud", "false_alarm": "warning"}


def cases() -> str:
    head = "".join(f"<th>{html.escape(ui.t(f'overview.cases.{c}'))}</th>" for c in ("amount", "time", "rank", "why", "outcome"))
    rows = []
    for key, amount, time, rank, outcome, _ in CH.CASES:
        kw = {}
        if key == "a":
            kw = {"x": CH.CASE_A_RATIO[0]}
        elif key in CH.CASE_CATEGORIES:
            kw = {"cat": ui.t(f"cat.{CH.CASE_CATEGORIES[key]}")}
        rows.append(f"<tr><td class='fi-ltr-cell'>{html.escape(amount)}</td><td class='fi-ltr-cell'>{time}</td>"
                    f"<td class='fi-ltr-cell'>{rank}</td><td>{html.escape(ui.t(f'overview.case.{key}', **kw))}</td>"
                    f"<td><span class='fi-chip fi-case fi-chip-{OUTCOME_CHIP[outcome]}'>"
                    f"{html.escape(ui.t(f'overview.outcome.{outcome}'))}</span></td></tr>")
    table = f"<table class='fi-cases'><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>"
    return _glass(_head("cases", n=CH.CASE_RANK_OF[0]) + table)


def customer_preview() -> str:
    """The step-up message a held customer sees (docs/customer_message.md), shown small and marked."""
    return _glass(f"<div class='fi-cap'>{html.escape(ui.t('customer.preview'))}</div>"
                  f"<div class='fi-customer'><div class='fi-h2'>{html.escape(ui.t('customer.title'))}</div>"
                  f"<div>{html.escape(ui.t('customer.body'))}</div></div>", "fi-glass fi-customer-card")


def render() -> None:
    """KPI row, then one glass block per chart (full width, so chart text stays readable)."""
    ui.title("overview")
    st.markdown(kpis(), unsafe_allow_html=True)
    ui.tech_line(ui.tech("overview.kpi"))
    for block, tech in ((f_vs_rule, "overview.vs"), (confusion, "overview.cm"), (shap, "overview.shap"),
                        (redteam, "overview.rt"), (cases, "overview.cases")):
        st.markdown(block(), unsafe_allow_html=True)
        ui.tech_line(ui.tech(tech))
    st.markdown(customer_preview(), unsafe_allow_html=True)

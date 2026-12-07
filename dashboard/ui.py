"""Shared UI of the Phase 8 dashboard: languages, theme, right-to-left layout, cards, privacy.

Languages: Persian (default), English, Arabic. Every visible string comes from
dashboard/i18n/<lang>.json (a test fails if a key is missing in any language). Technical
terms (SHAP, PSI, recall, ...) live only in dashboard/i18n/tech.json, in English, and are
always shown on their own line: a Persian or Arabic sentence never contains English
(tested on the strings and on every rendered page). All numbers use Latin digits.

Glossary (fixed, tested): a fraud alert (fa هشدار تقلب, ar تنبيه احتيال) is a payment the
model flags; a warning (fa اخطار, ar تحذير) is the lower monitoring level; an alarm (fa زنگ
خطر, ar إنذار) is the higher monitoring level. No word is used for two of these.

Palette (Infroad brand, with permission): primary #4361FF; the brand gradient is used only
as the 4 px line under the page title, never for data or status. Red/amber/green are status
colours only. In the light theme the primary colour is used as a fill (with white text) and
never as text, because it is below 4.5:1 on the page background.

Theme: Streamlit's own light and dark palettes (.streamlit/config.toml); the default
follows the viewer's system setting. Streamlit 1.67 has no API to set the theme from
code, so the switch writes the value Streamlit itself stores for its theme menu
(localStorage key `stActiveTheme-<path>-v2`, value "System" / "Light" / "Dark") and
reloads. This key is internal to Streamlit 1.67.0: tests/test_dashboard.py checks that the
installed frontend still uses it. The choice is also kept in the URL (?theme=).

Privacy (D4, D5): no card_key, no home coordinates, and no individual age_band or urban
value is ever displayed.
"""

import base64
import html
import json
import re
from functools import lru_cache
from pathlib import Path

import streamlit as st
from streamlit.runtime.scriptrunner_utils.script_run_context import get_script_run_ctx

LANGS = ("fa", "en", "ar")
LANG_LABELS = {"fa": "فارسی", "en": "English", "ar": "العربية"}
RTL = {"fa", "ar"}
THEMES = ("system", "light", "dark")
THEME_STORAGE_VALUE = {"system": "System", "light": "Light", "dark": "Dark"}
THEME_STORAGE_KEY_PREFIX = "stActiveTheme-"
THEME_STORAGE_VERSION = 2
PAGES = ("queue", "whatif", "fairness", "monitoring")
I18N_DIR = Path(__file__).resolve().parent / "i18n"
MASKED_FEATURES = ("age_band", "urban")          # D5: values never shown
STATUSES = ("ok", "warning", "alarm")

GLOSSARY = {
    "fa": {"alert": "هشدار", "warning": "اخطار", "alarm": "زنگ خطر"},
    "ar": {"alert": "تنبيه", "warning": "تحذير", "alarm": "إنذار"},
    "en": {"alert": "alert", "warning": "warning", "alarm": "alarm"},
}

BRAND_GRADIENT = ("#FF5B7A", "#7B3FE4", "#4361FF")      # right -> left

PALETTE = {
    "light": {"page": "#E7E9F6", "card": "#F0F2FA", "raised": "#F0F2FA", "line": "#D3D6EA",
              "text": "#0B0F2B", "muted": "#5A6083", "primary": "#4361FF", "on_primary": "#FFFFFF",
              "ok": "#0B7A4B", "warning": "#A15C00", "alarm": "#C0262D", "on_status": "#FFFFFF"},
    "dark": {"page": "#0B0F2B", "card": "#1B2150", "raised": "#232A62", "line": "#2F3778",
             "text": "#F0F2FA", "muted": "#AEB3D9", "primary": "#7B8FFF", "on_primary": "#0B0F2B",
             "ok": "#5FD3A0", "warning": "#F5B85C", "alarm": "#FF8C8C", "on_status": "#0B0F2B"},
}

# Colour pairs that appear as text on a background, checked at >= 4.5:1 by the tests.
TEXT_PAIRS = (
    [(fg, bg) for fg in ("text", "muted") for bg in ("page", "card", "raised")]
    + [("on_primary", "primary")] + [("on_status", s) for s in STATUSES]
)

LRI, PDI = chr(0x2066), chr(0x2069)      # Unicode left-to-right isolate and its end
ARABIC_LETTER = re.compile(f"[{chr(0x0600)}-{chr(0x06FF)}]")    # Persian and Arabic letters

RISK_BANDS = (("high", 0.90), ("medium", 0.60), ("low", 0.0))     # display bands, not a rule
RISK_STATUS = {"high": "alarm", "medium": "warning", "low": "primary"}


@lru_cache(maxsize=None)
def strings(lang: str) -> dict:
    return json.loads((I18N_DIR / f"{lang}.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def tech_strings() -> dict:
    return json.loads((I18N_DIR / "tech.json").read_text(encoding="utf-8"))


def _param(name: str, allowed: tuple, default: str) -> str:
    """A URL parameter; outside a running app (unit tests) the default, without touching Streamlit."""
    if get_script_run_ctx(suppress_warning=True) is None:
        return default
    v = st.query_params.get(name, default)
    return v if v in allowed else default


def lang() -> str:
    return _param("lang", LANGS, "fa")


def theme_choice() -> str:
    return _param("theme", THEMES, "system")


def page() -> str:
    return _param("page", PAGES, "queue")


def t(key: str, **kw) -> str:
    """The string for key in the current language; {name} placeholders are filled from kw.

    In Persian and Arabic, an inserted value without Persian/Arabic letters (a number, a
    percentage, a date) is isolated left to right, so 8.2% never reads %8.2.
    """
    s = strings(lang())[key]
    if not kw:
        return s
    if lang() in RTL:
        kw = {k: v if ARABIC_LETTER.search(str(v)) else ltr(str(v)) for k, v in kw.items()}
    return s.format(**kw)


def tech(key: str, **kw) -> str:
    """A technical line, always English (shown on its own line)."""
    s = tech_strings()[key]
    return s.format(**kw) if kw else s


def num(x, digits: int = 0) -> str:
    """A number with Latin digits and thousands separators."""
    return f"{x:,.{digits}f}"


def pct(x, digits: int = 1) -> str:
    return f"{100 * x:.{digits}f}%"


def prob(p: float) -> str:
    """A probability for display: values that round to 1.000 are shown as >0.99."""
    return ">0.99" if p >= 0.995 else f"{p:.3f}"


def risk_level(p: float) -> str:
    return next(name for name, low in RISK_BANDS if p >= low)


def palette() -> dict:
    """The palette in use: the viewer's choice, else Streamlit's detected theme type."""
    return PALETTE[theme_kind()]


def theme_kind() -> str:
    choice = theme_choice()
    if choice in ("light", "dark"):
        return choice
    if get_script_run_ctx(suppress_warning=True) is None:
        return "light"
    try:
        kind = st.context.theme.type or "light"
    except Exception:          # not available outside a browser session (tests)
        kind = "light"
    return "dark" if kind == "dark" else "light"


def bar_svg(p: float, colour: str, track: str) -> str:
    """A probability bar as a data URI (an image column: one colour per row)."""
    w = max(0.0, min(1.0, p)) * 116
    svg = (f"<svg xmlns='http://www.w3.org/2000/svg' width='120' height='14' viewBox='0 0 120 14'>"
           f"<rect x='2' y='3' width='116' height='8' rx='4' fill='{track}'/>"
           f"<rect x='2' y='3' width='{w:.1f}' height='8' rx='4' fill='{colour}'/></svg>")
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def css() -> str:
    """Fonts, direction, header, cards, chips and spacing for the current language and theme."""
    rtl = lang() in RTL
    font = "Vazirmatn, Lato, sans-serif" if rtl else "Lato, Vazirmatn, sans-serif"
    direction = "rtl" if rtl else "ltr"
    align = "right" if rtl else "left"
    p = palette()
    right, middle, left = BRAND_GRADIENT
    return f"""
<style>
:root {{ --fi-ok: {p['ok']}; --fi-warning: {p['warning']}; --fi-alarm: {p['alarm']};
         --fi-on-status: {p['on_status']}; --fi-primary: {p['primary']}; --fi-on-primary: {p['on_primary']};
         --fi-line: {p['line']}; --fi-card: {p['card']}; --fi-muted: {p['muted']}; }}
html, body, [data-testid="stAppViewContainer"], [data-testid="stSidebar"], button, input, textarea, select,
[data-testid="stMarkdownContainer"], [data-testid="stCaptionContainer"], [data-testid="stWidgetLabel"] {{
  font-family: {font} !important;
}}
[data-testid="stMainBlockContainer"], [data-testid="stSidebarContent"], [data-testid="stMarkdownContainer"],
[data-testid="stCaptionContainer"], [data-testid="stWidgetLabel"], [data-testid="stTable"],
[data-testid="stExpander"], .fi-card {{
  direction: {direction}; text-align: {align};
}}
/* no empty band at the top: Streamlit's header is hidden, the page starts right away */
header[data-testid="stHeader"] {{ display: none; }}
[data-testid="stMainBlockContainer"] {{ padding-top: 1rem !important; }}
/* charts, technical lines and number cells stay left to right */
[data-testid="stVegaLiteChart"], [data-testid="stArrowVegaLiteChart"], .fi-ltr {{ direction: ltr; text-align: left; }}
.fi-tech {{ direction: ltr; text-align: {align}; unicode-bidi: isolate; font-size: .78rem; color: var(--fi-muted); }}
/* the brand gradient: only this line under the page title */
.fi-brandline {{ height: 4px; border-radius: 2px; margin: -.4rem 0 .9rem 0;
                 background: linear-gradient(to left, {right}, {middle}, {left}); }}
.fi-card {{ border: 1px solid var(--fi-line); border-radius: .6rem; padding: .8rem 1rem; margin-bottom: 1rem;
           background: var(--fi-card); height: 100%; }}
.fi-card .fi-label {{ font-size: 1.05rem; font-weight: 600; line-height: 1.35; }}
.fi-card .fi-value {{ font-size: 1.9rem; font-weight: 700; margin-top: .3rem; direction: ltr;
                      text-align: {align}; unicode-bidi: plaintext; }}
.fi-card .fi-help {{ cursor: help; font-size: .85rem; color: var(--fi-muted); margin-inline-start: .35rem; }}
.fi-card .fi-asof {{ font-size: .8rem; color: var(--fi-muted); margin-top: .35rem; }}
.fi-chip {{ display: inline-block; border-radius: 999px; padding: .1rem .6rem; font-size: .8rem; font-weight: 600;
            margin-top: .35rem; color: var(--fi-on-status); }}
.fi-chip-ok {{ background: var(--fi-ok); }}
.fi-chip-warning {{ background: var(--fi-warning); }}
.fi-chip-alarm {{ background: var(--fi-alarm); }}
.fi-chip-primary {{ background: var(--fi-primary); color: var(--fi-on-primary); }}
.fi-question {{ font-size: 1.15rem; margin: .2rem 0 1rem 0; }}
/* tables: room above for the toolbar, so it never covers the cards */
div[data-testid="stElementContainer"]:has([data-testid="stDataFrame"]) {{ margin-top: 2rem; }}
[data-testid="stTable"] td, [data-testid="stTable"] th {{ white-space: normal !important; }}
/* selected page and slider values: filled primary with readable text */
[data-testid="stBaseButton-segmented_controlActive"] {{ background: var(--fi-primary) !important;
  color: var(--fi-on-primary) !important; border-color: var(--fi-primary) !important; }}
[data-testid="stSliderThumbValue"] {{ color: inherit !important; }}
/* the English analyst note: its own left-to-right block */
.st-key-fi_note, .st-key-fi_note [data-testid="stMarkdownContainer"] {{ direction: ltr; text-align: left; }}
</style>
"""


def theme_script(choice: str) -> str:
    """JavaScript that stores the choice where Streamlit 1.67 keeps it, then reloads once."""
    value = json.dumps(THEME_STORAGE_VALUE[choice])
    return f"""<script>
(function () {{
  var key = "{THEME_STORAGE_KEY_PREFIX}" + window.location.pathname + "-v{THEME_STORAGE_VERSION}";
  var want = {json.dumps(value)};
  if (window.localStorage.getItem(key) !== want) {{
    window.localStorage.setItem(key, want);
    window.location.reload();
  }}
}})();
</script>"""


def setup(page_title: str) -> None:
    """Page config, the header row (pages as tabs; language and theme small in the corner), CSS."""
    st.set_page_config(page_title=page_title, layout="wide")
    st.html(css())
    nav, lang_col, theme_col = st.columns([8, 1.3, 1.3], vertical_alignment="center")
    with nav:
        new_page = st.segmented_control(t("nav.label"), list(PAGES), default=page(), key="page_switch",
                                        format_func=lambda x: t(f"nav.{x}"), label_visibility="collapsed")
    # options are the display labels themselves (mapped back to codes), so a rerun never needs a format_func
    lang_labels = [LANG_LABELS[x] for x in LANGS]
    theme_labels = [t(f"theme.{x}") for x in THEMES]
    with lang_col:
        chosen = st.selectbox(t("switch.language"), lang_labels, index=LANGS.index(lang()), key="lang_switch",
                              label_visibility="collapsed")
        new_lang = LANGS[lang_labels.index(chosen)]
    with theme_col:
        chosen = st.selectbox(t("switch.theme"), theme_labels, index=THEMES.index(theme_choice()),
                              key=f"theme_switch_{lang()}", label_visibility="collapsed")
        new_theme = THEMES[theme_labels.index(chosen)]
    changed = False
    for name, value, current in (("lang", new_lang, lang()), ("theme", new_theme, theme_choice()),
                                 ("page", new_page, page())):
        if value and value != current:
            st.query_params[name] = value
            changed = True
    if changed:
        st.rerun()
    if "theme" in st.query_params:
        st.html(theme_script(theme_choice()), unsafe_allow_javascript=True)


def title(page_key: str) -> None:
    """The page title, the brand line under it, the page's question, and the Arabic notice."""
    st.title(t(f"nav.{page_key}"))
    st.html("<div class='fi-brandline'></div>")
    if lang() == "ar":
        st.caption(t("note.machine_translation"))
    st.markdown(f"<div class='fi-question'>{html.escape(t(f'{page_key}.question'))}</div>", unsafe_allow_html=True)


def tech_line(text: str) -> None:
    """A technical line in English, on its own line, left to right."""
    st.markdown(f"<div class='fi-tech'>{html.escape(text)}</div>", unsafe_allow_html=True)




def ltr(text: str) -> str:
    """Isolate a date or number left to right (Unicode LRI ... PDI), so 2020-12-31 never reads 31-12-2020 in RTL."""
    return LRI + text + PDI


def chip(status: str, text: str) -> str:
    return f"<span class='fi-chip fi-chip-{status}'>{html.escape(text)}</span>"


def card(metric: str, value: str, status: str, chip_text: str, as_of: str) -> None:
    """A key-number card: plain label, value, coloured status chip with its threshold, as-of date,
    and the technical definition in English on its own line. The tooltip holds the plain help."""
    st.markdown(
        f"<div class='fi-card'><div class='fi-label'>{html.escape(t(f'metric.{metric}.label'))}"
        f"<span class='fi-help' title='{html.escape(t(f'metric.{metric}.help'), quote=True)}'>ⓘ</span></div>"
        f"<div class='fi-value'>{html.escape(value)}</div>"
        f"<div>{chip(status, chip_text)}</div>"
        f"<div class='fi-asof'>{html.escape(t('common.as_of', date=ltr(as_of)))}</div>"
        f"<div class='fi-tech'>{html.escape(tech(f'metric.{metric}.tech'))}</div></div>",
        unsafe_allow_html=True)


def help_text(plain_key: str, tech_key: str) -> str:
    """Tooltip text: the plain sentence, then the English definition on its own line."""
    return f"{t(plain_key)}\n\n{tech(tech_key)}"


# ---------------------------------------------------------------- status rules (thresholds pre-registered)
def status_upper(value, limit, warning=None):
    """ok below the warning level, warning at/above it, alarm at/above the limit (PSI style)."""
    if value is None:
        return "ok"
    if value >= limit:
        return "alarm"
    if warning is not None and value >= warning:
        return "warning"
    return "ok"


def reason_text(feature: str, value) -> str:
    """A SHAP reason in plain words; age_band and urban values are never shown (D5)."""
    if feature in MASKED_FEATURES:
        shown = t("common.hidden")
    elif value is None or (isinstance(value, float) and value != value):    # missing (e.g. < 5 earlier payments)
        shown = "–"
    elif feature == "category" and isinstance(value, str):
        shown = t(f"cat.{value}")
    elif feature == "channel" and isinstance(value, str):
        shown = t(f"chan.{value}")
    elif feature in ("is_night", "is_public_holiday_in_state", "is_nationwide_public_holiday", "is_bank_holiday"):
        shown = t("common.yes") if value in (1, True, "1") else t("common.no")
    elif isinstance(value, float):
        shown = num(value, 2)
    else:
        shown = value
    return f"{t(f'feat.{feature}')}: {shown}"


def no_data(command: str) -> None:
    st.info(t("common.no_data"))
    st.code(command, language=None)

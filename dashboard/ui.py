"""Shared UI of the Phase 8 dashboard: languages, theme, right-to-left layout, cards, privacy.

Languages: Persian (default), English, Arabic. Every visible string comes from
dashboard/i18n/<lang>.json (a test fails if a key is missing in any language). Technical
terms (SHAP, PSI, recall, ...) live only in dashboard/i18n/tech.json, in English, and are
always shown on their own line: a Persian or Arabic sentence never contains English
(tested on the strings and on every rendered page). All numbers use Latin digits.

Glossary (fixed, tested): a fraud alert (fa هشدار تقلب, ar تنبيه احتيال) is a payment the
model flags; a warning (fa اخطار, ar تحذير) is the lower monitoring level; an alarm (fa زنگ
خطر, ar إنذار) is the higher monitoring level. No word is used for two of these.

Palette: Velvet Rouge from src/showcase/theme.json (via dashboard/brand.py), light and dark.
Glass cards (semi-transparent, thin border, backdrop blur where the browser supports it) on a
page background of soft blobs. The fraud colour is used only for fraud, missed fraud and
attacks; monitoring statuses are three neutrals with a symbol each, never red.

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

from dashboard.brand import GLOSSARY, PALETTE, STATUSES, TEXT_PAIRS, chart_css, css_vars, isolate_numbers  # noqa: F401  (re-exported)

LANGS = ("fa", "en", "ar")
LANG_LABELS = {"fa": "فارسی", "en": "English", "ar": "العربية"}
RTL = {"fa", "ar"}
THEMES = ("system", "light", "dark")
THEME_STORAGE_VALUE = {"system": "System", "light": "Light", "dark": "Dark"}
THEME_STORAGE_KEY_PREFIX = "stActiveTheme-"
THEME_STORAGE_VERSION = 2
PAGES = ("overview", "queue", "whatif", "fairness", "monitoring")
I18N_DIR = Path(__file__).resolve().parent / "i18n"
MASKED_FEATURES = ("age_band", "urban")          # D5: values never shown

LRI, PDI = chr(0x2066), chr(0x2069)      # Unicode left-to-right isolate and its end
ARABIC_LETTER = re.compile(f"[{chr(0x0600)}-{chr(0x06FF)}]")    # Persian and Arabic letters

RISK_BANDS = (("high", 0.90), ("medium", 0.60), ("low", 0.0))     # display bands, not a rule
RISK_STATUS = {"high": "alarm", "medium": "warning", "low": "rule"}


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
    return _param("page", PAGES, "overview")


def t(key: str, **kw) -> str:
    """The string for key in the current language; {name} placeholders are filled from kw.

    In Persian and Arabic, an inserted value without Persian/Arabic letters (a number, a
    percentage, a date) and every literal number in the sentence are isolated left to right,
    so 8.2% never reads %8.2.
    """
    s = strings(lang())[key]
    if lang() in RTL:
        s = isolate_numbers(s)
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
    persian = lang() == "fa"
    # Lato first everywhere, so English text and every digit are Lato; Persian letters fall through
    # to the owner's local Persian font (Persian only), Arabic letters to the bundled Vazirmatn.
    font = f'Lato, "{LOCAL_PERSIAN}", Vazirmatn, sans-serif' if persian else "Lato, Vazirmatn, sans-serif"
    small = "15px" if persian else ".8rem"          # Persian text in the local font: never below 15 px
    direction = "rtl" if rtl else "ltr"
    align = "right" if rtl else "left"
    v = css_vars(theme_kind())
    root = " ".join(f"--fi-{k}: {x};" for k, x in v.items() if k != "blobs")
    faces = local_persian_faces() if persian else ""
    return f"""
<style>
{faces}
:root {{ {root} }}
/* the page: soft blobs over the page colour */
[data-testid="stApp"] {{ background-color: var(--fi-page); background-image: {v['blobs']};
                        background-attachment: fixed; }}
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
.fi-tech {{ direction: ltr; text-align: {align}; unicode-bidi: isolate; font-size: .78rem; color: var(--fi-muted);
            font-family: Lato, Vazirmatn, sans-serif !important; }}
/* a thin line in the model colour under the page title */
.fi-brandline {{ height: 3px; width: 4rem; border-radius: 2px; margin: -.4rem 0 .9rem 0; background: var(--fi-model); }}
/* glass cards */
.fi-card, .fi-glass {{ border: 1px solid var(--fi-glass-line); border-radius: 24px; padding: 1rem 1.2rem; margin-bottom: 1rem;
           background: var(--fi-glass); box-shadow: var(--fi-shadow); height: 100%;
           -webkit-backdrop-filter: var(--fi-glass-filter); backdrop-filter: var(--fi-glass-filter); }}
.fi-card .fi-label {{ font-size: 1.05rem; font-weight: 600; line-height: 1.35; }}
.fi-card .fi-value {{ font-size: 1.9rem; font-weight: 700; margin-top: .3rem; direction: ltr;
                      text-align: {align}; unicode-bidi: plaintext; }}
.fi-card .fi-help {{ cursor: help; font-size: {small}; color: var(--fi-muted); margin-inline-start: .35rem; }}
.fi-card .fi-asof {{ font-size: {small}; color: var(--fi-muted); margin-top: .35rem; }}
.fi-chip {{ display: inline-block; border-radius: 999px; padding: .1rem .6rem; font-size: {small}; font-weight: 600;
            margin-top: .35rem; color: var(--fi-on-status); white-space: nowrap; }}
.fi-chip::before {{ margin-inline-end: .35em; font-family: Lato, "Segoe UI Symbol", sans-serif; }}
.fi-chip-ok::before {{ content: "\\2713"; }} .fi-chip-warning::before {{ content: "!"; }} .fi-chip-alarm::before {{ content: "\\25B2"; }}
.fi-chip-ok {{ background: var(--fi-ok); }}
.fi-chip-warning {{ background: var(--fi-warning); }}
.fi-chip-alarm {{ background: var(--fi-alarm); }}
.fi-chip-primary {{ background: var(--fi-primary); color: var(--fi-on-primary); }}
.fi-chip-fraud {{ background: var(--fi-fraud); color: var(--fi-on-fraud); }}
.fi-question {{ font-size: 1.15rem; margin: .2rem 0 1rem 0; }}
/* Streamlit's own message boxes: neutral glass instead of its blue or yellow */
[data-testid="stAlertContainer"] {{ background: var(--fi-glass-strong) !important; color: var(--fi-text) !important;
  border: 1px solid var(--fi-line); border-radius: 12px; }}
[data-testid="stAlertContainer"] * {{ color: var(--fi-text) !important; }}
/* tables: room above for the toolbar, so it never covers the cards */
div[data-testid="stElementContainer"]:has([data-testid="stDataFrame"]) {{ margin-top: 2rem; }}
[data-testid="stTable"] td, [data-testid="stTable"] th {{ white-space: normal !important; }}
/* selected page and slider values: filled primary with readable text */
[data-testid="stBaseButton-segmented_controlActive"] {{ background: var(--fi-primary) !important;
  color: var(--fi-on-primary) !important; border-color: var(--fi-primary) !important; }}
[data-testid="stSliderThumbValue"] {{ color: inherit !important; }}
/* Overview: KPI row, two-column grids, glass blocks, charts (src/showcase/svg.py) */
.fi-kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 12px; margin-bottom: .4rem; }}
.fi-glass.fi-kpi {{ padding: 14px 16px; margin-bottom: 0; }}
.fi-kpi.fi-accent {{ border-top: 3px solid var(--fi-model); }}
.fi-kpi-l {{ font-size: {small}; color: var(--fi-muted); }}
.fi-kpi-v {{ font-size: 1.6rem; font-weight: 700; white-space: nowrap; margin: .3rem 0 .1rem; direction: ltr; text-align: {align};
             unicode-bidi: plaintext; font-variant-numeric: tabular-nums; }}
.fi-kpi-n {{ font-size: {small}; color: var(--fi-muted); }}
.fi-h2 {{ font-size: 1.1rem; font-weight: 700; }}
.fi-cap {{ font-size: {small}; color: var(--fi-muted); margin: .2rem 0 .8rem; }}
.fi-note {{ margin-top: .6rem; padding: .6rem .8rem; border-radius: 12px; background: var(--fi-glass-strong);
            font-size: {small}; color: var(--fi-muted); }}
.fi-glass svg.chart {{ display: block; width: 100%; max-width: 980px; height: auto; overflow: visible; margin-inline: auto;
                     font-family: {font}; }}
table.fi-cases {{ width: 100%; border-collapse: separate; border-spacing: 0 6px; }}
table.fi-cases th {{ font-weight: 500; color: var(--fi-muted); text-align: {align}; padding: 4px 10px; font-size: {small}; border: 0; }}
table.fi-cases td {{ padding: 10px; background: var(--fi-glass-strong); border: 0; }}
.fi-ltr-cell {{ direction: ltr; unicode-bidi: isolate; font-variant-numeric: tabular-nums; }}
.fi-customer-card {{ max-width: 440px; }}
.fi-customer {{ border: 1px solid var(--fi-line); border-radius: 14px; padding: .8rem 1rem; background: var(--fi-glass-strong); }}
{chart_css("--fi-")}
/* Persian: captions and widget labels at least 15 px */
{"[data-testid='stCaptionContainer'], [data-testid='stWidgetLabel'] p {{ font-size: 15px !important; }}" if persian else ""}
/* the English analyst note: its own left-to-right block */
.st-key-fi_note, .st-key-fi_note [data-testid="stMarkdownContainer"] {{ direction: ltr; text-align: left; }}
</style>
"""


# The owner's licensed Persian font: installed on the owner's laptop only, never in the repository
# and never on the public site. Loaded by name with local(); when it is missing the browser falls
# back to the bundled Vazirmatn. The family is "Shazde" on the owner's machine (Windows font names,
# checked 2026-12-24); "Shazde-NoEn" is the product name and is tried first.
LOCAL_PERSIAN = "FiPersianLocal"
LOCAL_PERSIAN_NAMES = {400: ("Shazde-NoEn", "Shazde Regular", "Shazde-Regular", "Shazde"),
                       500: ("Shazde-NoEn Medium", "Shazde Medium", "Shazde-Medium"),
                       700: ("Shazde-NoEn Bold", "Shazde Bold", "Shazde-Bold")}


def local_persian_faces() -> str:
    """@font-face rules for the local Persian font: local() sources only, no file, no URL."""
    return "\n".join(
        f"@font-face {{ font-family: \"{LOCAL_PERSIAN}\"; font-weight: {w}; font-display: swap; "
        f"src: {', '.join(f'local(\"{n}\")' for n in names)}; }}"
        for w, names in LOCAL_PERSIAN_NAMES.items())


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

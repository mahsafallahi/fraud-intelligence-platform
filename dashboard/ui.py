"""Shared UI of the Phase 8 dashboard: languages, theme, right-to-left layout, cards, privacy.

Languages: Persian (default), English, Arabic. Every visible string comes from
dashboard/i18n/<lang>.json (a test fails if a key is missing in any language). The
language is chosen at the top of every page and kept in the URL (?lang=fa|en|ar).
Persian and Arabic are laid out right to left; charts stay left to right so axes and
numbers read normally; all numbers use Latin digits. Arabic is machine-translated, and
the page says so.

Theme: Streamlit's own light and dark palettes (.streamlit/config.toml); the default
follows the viewer's system setting. Streamlit 1.67 has no API to set the theme from
code, so the switch next to the language writes the value Streamlit itself stores for
its theme menu (localStorage key `stActiveTheme-<path>-v2`, value "System" / "Light" /
"Dark") and reloads; the whole app, widgets included, then uses that palette. This
key is internal to Streamlit 1.67.0: tests/test_dashboard.py checks that the installed
frontend still uses it, so an upgrade fails a test instead of silently breaking the
switch. The choice is also kept in the URL (?theme=system|light|dark).

Privacy (D4, D5): no card_key, no home coordinates, and no individual age_band or urban
value is ever displayed.
"""

import html
import json
from functools import lru_cache
from pathlib import Path

import streamlit as st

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

PALETTE = {
    "light": {"background": "#F3F5F8", "surface": "#FFFFFF", "text": "#17212E", "muted": "#56606E",
              "primary": "#2B5C8A", "alarm": "#B42318", "warning": "#9A4A00", "ok": "#0B6B45"},
    "dark": {"background": "#0E141C", "surface": "#16202C", "text": "#E7EDF3", "muted": "#A3AFBD",
             "primary": "#86B6E0", "alarm": "#FF8A7A", "warning": "#F2B35A", "ok": "#5FD3A0"},
}


@lru_cache(maxsize=None)
def strings(lang: str) -> dict:
    return json.loads((I18N_DIR / f"{lang}.json").read_text(encoding="utf-8"))


def lang() -> str:
    v = st.query_params.get("lang", "fa")
    return v if v in LANGS else "fa"


def theme_choice() -> str:
    v = st.query_params.get("theme", "system")
    return v if v in THEMES else "system"


def page() -> str:
    v = st.query_params.get("page", "queue")
    return v if v in PAGES else "queue"


def t(key: str, **kw) -> str:
    """The string for key in the current language; {name} placeholders are filled from kw."""
    s = strings(lang())[key]
    return s.format(**kw) if kw else s


def num(x, digits: int = 0) -> str:
    """A number with Latin digits and thousands separators."""
    return f"{x:,.{digits}f}"


def pct(x, digits: int = 1) -> str:
    return f"{100 * x:.{digits}f}%"


def palette() -> dict:
    """The palette in use: the viewer's choice, else Streamlit's detected theme type."""
    choice = theme_choice()
    if choice in ("light", "dark"):
        return PALETTE[choice]
    try:
        kind = st.context.theme.type or "light"
    except Exception:          # not available outside a browser session (tests)
        kind = "light"
    return PALETTE["dark" if kind == "dark" else "light"]


def css() -> str:
    """Fonts, direction and the card styles for the current language."""
    rtl = lang() in RTL
    font = "Vazirmatn, Lato, sans-serif" if rtl else "Lato, Vazirmatn, sans-serif"
    direction = "rtl" if rtl else "ltr"
    align = "right" if rtl else "left"
    return f"""
<style>
html, body, [data-testid="stAppViewContainer"], [data-testid="stSidebar"], button, input, textarea, select,
[data-testid="stMarkdownContainer"], [data-testid="stCaptionContainer"], [data-testid="stWidgetLabel"] {{
  font-family: {font} !important;
}}
[data-testid="stMainBlockContainer"], [data-testid="stSidebarContent"], [data-testid="stMarkdownContainer"],
[data-testid="stCaptionContainer"], [data-testid="stWidgetLabel"], [data-testid="stTable"],
[data-testid="stExpander"], .fi-card, .fi-table {{
  direction: {direction}; text-align: {align};
}}
/* charts and number cells stay left to right */
[data-testid="stVegaLiteChart"], [data-testid="stArrowVegaLiteChart"], .fi-ltr {{ direction: ltr; text-align: left; }}
.fi-card {{ border: 1px solid var(--fi-border, rgba(127,127,127,.25)); border-radius: .6rem; padding: .8rem 1rem;
           background: var(--st-secondary-background-color, transparent); height: 100%; }}
.fi-card .fi-label {{ font-size: 1.05rem; font-weight: 600; line-height: 1.35; }}
.fi-card .fi-tech {{ font-size: .78rem; opacity: .78; margin-top: .1rem; }}
.fi-card .fi-value {{ font-size: 1.9rem; font-weight: 700; margin-top: .35rem; direction: ltr;
                      text-align: {align}; unicode-bidi: plaintext; }}
.fi-card .fi-value-small {{ font-size: 1.15rem; word-break: break-all; }}
.fi-card .fi-help {{ cursor: help; font-size: .85rem; opacity: .75; margin-inline-start: .35rem; }}
.fi-question {{ font-size: 1.15rem; margin: .2rem 0 1rem 0; }}
.fi-small {{ font-size: .8rem; opacity: .8; }}
.fi-status-alarm {{ color: var(--fi-alarm); font-weight: 600; }}
.fi-status-warning {{ color: var(--fi-warning); font-weight: 600; }}
.fi-status-ok {{ color: var(--fi-ok); font-weight: 600; }}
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
    """Page config, switches (language, theme, page) and the shared CSS. Call first on every run."""
    st.set_page_config(page_title=page_title, layout="wide")
    pal = palette()
    st.html(css() + f"<style>:root {{ --fi-alarm: {pal['alarm']}; --fi-warning: {pal['warning']}; "
            f"--fi-ok: {pal['ok']}; }}</style>")
    lang_col, theme_col = st.columns(2)       # language and theme side by side, pages below
    with lang_col:
        new_lang = st.segmented_control(t("switch.language"), list(LANGS), default=lang(),
                                        format_func=lambda x: LANG_LABELS[x], key="lang_switch")
    with theme_col:
        new_theme = st.segmented_control(t("switch.theme"), list(THEMES), default=theme_choice(),
                                         format_func=lambda x: t(f"theme.{x}"), key="theme_switch")
    new_page = st.segmented_control(t("nav.label"), list(PAGES), default=page(),
                                    format_func=lambda x: t(f"nav.{x}"), key="page_switch")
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
    if lang() == "ar":
        st.caption(t("note.machine_translation"))


def question(page_key: str) -> None:
    st.markdown(f"<div class='fi-question'>{html.escape(t(f'{page_key}.question'))}</div>", unsafe_allow_html=True)


def card(metric: str, value: str, threshold: str | None = None, small: bool = False) -> None:
    """A key-number card: plain label (large), technical term (small grey line), value, help tooltip.

    The tooltip gives the plain explanation first, then the technical definition and, when
    one exists, the pre-registered threshold.
    """
    tip = t(f"metric.{metric}.help")
    if threshold:
        tip += "\n" + t("common.threshold", value=threshold)
    st.markdown(
        f"<div class='fi-card'><div class='fi-label'>{html.escape(t(f'metric.{metric}.label'))}"
        f"<span class='fi-help' title='{html.escape(tip, quote=True)}'>ⓘ</span></div>"
        f"<div class='fi-tech'>{html.escape(t(f'metric.{metric}.tech'))}</div>"
        f"<div class='fi-value{' fi-value-small' if small else ''}'>{html.escape(value)}</div></div>",
        unsafe_allow_html=True)


def reason_text(feature: str, value) -> str:
    """A SHAP reason in plain words; age_band and urban values are never shown (D5)."""
    shown = t("common.hidden") if feature in MASKED_FEATURES else value
    if isinstance(shown, float):
        shown = num(shown, 2)
    elif feature == "category" and isinstance(shown, str):
        shown = t(f"cat.{shown}")
    return f"{t(f'feat.{feature}')}: {shown}"


def no_data(command: str) -> None:
    st.info(t("common.no_data", command=command))

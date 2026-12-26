"""The static showcase site (Phase 8, step D): HTML pages in Persian (default), English and Arabic.

    .venv/Scripts/python.exe scripts/build_site.py         # writes site/
    .venv/Scripts/python.exe -m http.server 8000 --bind 127.0.0.1 --directory site

Colours come from src/showcase/theme.json (via dashboard/brand.py): pearl glass in light mode,
glass on burgundy in dark mode, the fraud colour only for fraud, missed fraud and attacks.
Bundled Vazirmatn/Lato, light/dark following the system until the reader presses the switch,
right to left for Persian and Arabic, Latin digits, the fixed glossary, and a separate English
technical line with the source of every number (folded under the section it belongs to).
Content comes only from committed results (src/showcase/content.py names the source of every
number) and the 14 pre-generated notes. No live scoring, no data download, no card or
transaction identifiers; the only external links go to this project's GitHub repository.
?lang=fa|en|ar works on every page. Two short inline scripts (language and theme; the
model / rule switch of the dot grid), no external request at runtime; without JavaScript every
number is still on the page.
"""

import html
import json
import re
import shutil
from pathlib import Path

from dashboard.brand import chart_css, css_vars, isolate_numbers
from src.showcase import charts as CH
from src.showcase import content as C
from src.showcase import svg

LANGS = ("fa", "en", "ar")
RTL = {"fa", "ar"}
LANG_LABELS = {"fa": "فارسی", "en": "English", "ar": "العربية"}
PAGES = ("index", "results", "notes", "limits")
PROJECT_ROOT = Path(__file__).resolve().parents[2]
I18N = Path(__file__).resolve().parent / "i18n"
FONTS = PROJECT_ROOT / "dashboard" / "static" / "fonts"
NOTES = PROJECT_ROOT / "dashboard" / "notes" / "pregenerated.json"
NUMERIC = re.compile(r"[$]?[\d.,]+%?(?: / \d+)?")      # a card value that is only a number
LRI, PDI = chr(0x2066), chr(0x2069)
LOCAL_ONLY_MARKER = "<!-- local-only fonts: not copied to the site -->"
ARABIC_LETTER = re.compile(f"[{chr(0x0600)}-{chr(0x06FF)}]")


def strings(lang: str) -> dict:
    return json.loads((I18N / f"{lang}.json").read_text(encoding="utf-8"))


def tech_strings() -> dict:
    return json.loads((I18N / "tech.json").read_text(encoding="utf-8"))


class Page:
    def __init__(self, lang: str):
        self.lang, self.s, self.tech = lang, strings(lang), tech_strings()

    def t(self, key: str, **kw) -> str:
        """Escaped string; in RTL, inserted values without Persian/Arabic letters are isolated LTR."""
        s = self.s[key]
        if self.lang in RTL:
            s = isolate_numbers(s)
        if kw and self.lang in RTL:
            kw = {k: v if ARABIC_LETTER.search(str(v)) else f"{LRI}{v}{PDI}" for k, v in kw.items()}
        return html.escape(s.format(**kw) if kw else s)

    def raw(self, key: str, **kw) -> str:
        """Like t() but not HTML-escaped (for SVG text, which svg.py escapes itself)."""
        s = isolate_numbers(self.s[key]) if self.lang in RTL else self.s[key]
        if kw and self.lang in RTL:
            kw = {k: v if ARABIC_LETTER.search(str(v)) else f"{LRI}{v}{PDI}" for k, v in kw.items()}
        return s.format(**kw) if kw else s

    def tech_line(self, key: str, **kw) -> str:
        s = self.tech[key]
        return f'<p class="tech" lang="en" dir="ltr">{html.escape(s.format(**kw) if kw else s)}</p>'


# ---------------------------------------------------------------- shared parts
def css() -> str:
    light, dark = css_vars("light"), css_vars("dark")

    def vars_(v):
        return "".join(f"--{k}: {x}; " for k, x in v.items())
    return f"""@font-face {{ font-family: Vazirmatn; src: url(fonts/vazirmatn/Vazirmatn-Regular.woff2) format("woff2"); font-weight: 400; }}
@font-face {{ font-family: Vazirmatn; src: url(fonts/vazirmatn/Vazirmatn-Bold.woff2) format("woff2"); font-weight: 700; }}
@font-face {{ font-family: Lato; src: url(fonts/lato/Lato-Regular.ttf) format("truetype"); font-weight: 400; }}
@font-face {{ font-family: Lato; src: url(fonts/lato/Lato-Bold.ttf) format("truetype"); font-weight: 700; }}
:root {{ {vars_(light)} color-scheme: light; }}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{ {vars_(dark)} color-scheme: dark; }} }}
:root[data-theme="dark"] {{ {vars_(dark)} color-scheme: dark; }}
* {{ box-sizing: border-box; }}
html {{ background: var(--page); scroll-padding-top: 96px; }}
body {{ margin: 0; color: var(--text); font: 17px/1.8 Lato, Vazirmatn, sans-serif; overflow-x: hidden; }}
body::before {{ content: ""; position: fixed; inset: 0; z-index: -1; background-color: var(--page); background-image: var(--blobs); }}
.wrap {{ max-width: 1160px; margin: 0 auto; padding: 20px 28px 56px; }}
.glass {{ background: var(--glass); border: 1.5px solid var(--glass-line); border-radius: 28px; box-shadow: var(--shadow);
  -webkit-backdrop-filter: var(--glass-filter); backdrop-filter: var(--glass-filter); }}
a {{ color: inherit; }}
:focus-visible {{ outline: 3px solid var(--text); outline-offset: 3px; }}
p {{ margin: 0; }}
h1 {{ font-size: clamp(33px, 4.1vw, 50px); line-height: 1.42; margin: 0 0 18px; text-wrap: balance; }}
h2 {{ font-size: 29px; line-height: 1.5; margin: 0 0 6px; text-wrap: balance; }}
h3 {{ font-size: 19px; line-height: 1.6; margin: 0 0 2px; }}
.num {{ direction: ltr; unicode-bidi: isolate; font-variant-numeric: tabular-nums; }}
.sub {{ color: var(--muted); max-width: 46em; }}
.asof {{ color: var(--muted); font-size: 15px; }}
header.top {{ position: sticky; top: 14px; z-index: 9; display: flex; align-items: center; gap: 14px; padding: 8px 12px; border-radius: 20px; }}
nav.pages {{ display: flex; gap: 4px; margin-inline-end: auto; }}
nav.pages a, .langs a {{ display: grid; place-items: center; min-height: 44px; padding: 0 16px; border-radius: 13px;
  text-decoration: none; font-size: 16px; text-align: center; line-height: 1.4; }}
.langs {{ display: flex; }} .langs a {{ padding: 0 11px; font-size: 15px; }}
nav.pages a:hover, .langs a:hover {{ background: var(--grid); }}
nav.pages a[aria-current], .langs a[aria-current] {{ background: var(--primary); color: var(--on-primary); font-weight: 700; }}
#theme {{ width: 44px; height: 44px; flex: none; border: 0; border-radius: 13px; padding: 11px; cursor: pointer;
  background: var(--glass-strong); color: var(--text); }}
svg.icon {{ display: block; width: 100%; height: 100%; }}
svg.sun {{ display: none; }}
html[data-theme="dark"] svg.sun {{ display: block; }} html[data-theme="dark"] svg.moon {{ display: none; }}
@media (prefers-color-scheme: dark) {{ html:not([data-theme="light"]) svg.sun {{ display: block; }} html:not([data-theme="light"]) svg.moon {{ display: none; }} }}
.pagehead {{ padding-top: 56px; }}
section {{ padding-top: 64px; }} .pagehead + section, .pagehead + div {{ padding-top: 0; }}
.head {{ margin-bottom: 24px; }}
.hero {{ display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.12fr); gap: 52px; align-items: center; padding: 64px 0 0; }}
.lead {{ font-size: 19px; max-width: 34em; }}
.buttons {{ display: flex; gap: 12px; flex-wrap: wrap; margin-top: 28px; }}
.button {{ min-height: 50px; padding: 0 24px; display: grid; place-items: center; border-radius: 15px; text-decoration: none;
  font-weight: 700; background: var(--primary); color: var(--on-primary); }}
.button.plain {{ background: none; color: var(--text); box-shadow: inset 0 0 0 1.5px currentColor; }}
.dots {{ padding: 26px 28px 22px; }}
.switch {{ display: flex; padding: 5px; border-radius: 16px; background: var(--grid); margin-bottom: 22px; }}
.switch button {{ flex: 1; min-height: 44px; border: 0; border-radius: 12px; background: none; color: var(--text); font: inherit;
  font-size: 16px; cursor: pointer; }}
.switch button[aria-pressed="true"] {{ background: var(--primary); color: var(--on-primary); font-weight: 700; }}
.grid {{ display: grid; grid-template-columns: repeat(36, 1fr); gap: clamp(2px, .36vw, 4.5px); }}
.grid i {{ aspect-ratio: 1; border-radius: 50%; background: var(--model); transition: background-color .35s; }}
.grid i.fraud-missed {{ background: var(--fraud); }}
.key {{ display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px 32px; margin-top: 20px; }}
.key.start {{ justify-content: start; }}
.key > span {{ display: flex; align-items: center; gap: 10px; }}
.dots .key {{ font-weight: 700; }}
.key i {{ width: 20px; height: 15px; border-radius: 4px; background: var(--model); }} .key i.fraud-missed {{ background: var(--fraud); }}
.versus {{ display: grid; grid-template-columns: 1fr 1fr; padding: 32px 0; }}
.versus > div {{ padding: 0 34px; }}
.versus > .side + .side {{ border-inline-start: 1.5px solid var(--grid); }}
.bar {{ margin-top: 14px; }} .bar > span {{ display: block; font-size: 16px; }}
.bar > div {{ display: flex; align-items: center; gap: 14px; direction: ltr; }}
.bar i {{ height: 30px; border-radius: 0 8px 8px 0; background: var(--rule); }} .bar.model i {{ background: var(--model); }}
.bar b {{ font-size: 24px; }}
.versus .facts {{ grid-column: 1 / -1; display: flex; flex-wrap: wrap; gap: 8px 36px; padding: 20px 34px 0; margin-top: 28px;
  border-top: 1.5px solid var(--grid); }}
.facts b {{ font-size: 19px; }}
.rows {{ padding: 10px 18px; }}
.row {{ display: grid; grid-template-columns: 44px minmax(0, 1.4fr) 205px minmax(0, 1fr); gap: 18px; align-items: center;
  padding: 15px 14px; border-radius: 18px; }}
.row em {{ width: 44px; height: 44px; border-radius: 13px; padding: 10px; background: var(--glass-strong); color: var(--text); }}
.row b {{ font-size: 23px; line-height: 1.5; }} html[dir="rtl"] .row b {{ text-align: right; }}
.row .chip {{ color: var(--muted); font-size: 16px; }}
.row.fraud {{ background: var(--fraud); color: var(--on-fraud); }} .row.fraud .chip {{ color: inherit; }}
.row.fraud em {{ background: var(--on-fraud); color: var(--fraud); }}
.timeline {{ padding: 24px 34px 30px; }}
.timeline .row {{ padding-inline: 0; }}
.lane {{ margin-top: 22px; }}
.lane .words {{ display: flex; justify-content: space-between; gap: 2px 16px; flex-wrap: wrap; }}
.track {{ position: relative; height: 30px; border-radius: 9px; background: var(--grid); margin-top: 8px; overflow: hidden; }}
.track i {{ position: absolute; inset-block: 0; background: var(--model); }}
.track i.fraud-silent {{ inset-inline-start: 0; background: var(--fraud); }}
.axis {{ display: flex; justify-content: space-between; color: var(--muted); font-size: 15px; margin-top: 8px; }}
.questions {{ display: grid; grid-template-columns: 1fr 1fr; gap: 0 48px; padding: 14px 34px; }}
.questions > div {{ padding: 24px 0; }} .questions > div:nth-child(n+3) {{ border-top: 1.5px solid var(--grid); }}
.questions p {{ color: var(--muted); font-size: 16.5px; }}
details.sources {{ margin-top: 14px; color: var(--muted); font-size: 15px; }}
summary {{ cursor: pointer; }}
.sources summary {{ min-height: 44px; display: inline-flex; align-items: center; text-decoration: underline; text-underline-offset: 5px; }}
.tech {{ direction: ltr; unicode-bidi: isolate; text-align: left; font-size: 15px; line-height: 1.6; color: var(--muted); margin: 4px 0; overflow-wrap: anywhere; }}
section.figure {{ padding: 30px 34px 18px; margin-top: 28px; }}
.figure > p {{ color: var(--muted); max-width: 52em; }}
.scroller {{ overflow-x: auto; direction: ltr; margin-top: 22px; }}
.chart {{ display: block; width: 100%; max-width: 900px; min-width: 640px; height: auto; margin: 0 auto; overflow: visible; font-family: Lato, Vazirmatn, sans-serif; }}
{chart_css()}
.matrix {{ display: grid; grid-template-columns: auto 1fr 1fr; gap: 10px; margin-top: 24px; max-width: 760px; }}
.matrix > span {{ align-self: center; color: var(--muted); font-size: 16px; }} .matrix .colname {{ text-align: center; }} .matrix .rowname {{ padding-inline-end: 10px; }}
.matrix .c-cell {{ border: 1.5px solid var(--line); border-radius: 18px; padding: 18px 10px; text-align: center; background: var(--glass-strong); }}
.matrix b {{ display: block; font-size: 32px; line-height: 1.4; direction: ltr; }} .c-cell span {{ font-size: 16px; }}
.matrix .c-cell-ok, .matrix .c-cell-hl {{ border-color: var(--text); }}
.matrix .c-cell-fraud {{ background: var(--fraud); border-color: var(--fraud); color: var(--on-fraud); }}
.hbars {{ margin-top: 20px; }}
.hbar {{ display: grid; grid-template-columns: minmax(0, 250px) minmax(0, 1fr); gap: 0 20px; align-items: center; padding: 7px 0; font-size: 16px; }}
.hbar .fills > div {{ display: flex; align-items: center; gap: 10px; direction: ltr; line-height: 1.6; }}
.hbar i {{ height: 20px; border-radius: 0 6px 6px 0; }}
i.c-primary {{ background: var(--model); }} i.c-second {{ background: var(--rule); }} i.c-hl {{ background: var(--highlight); }} i.c-fraud {{ background: var(--fraud); }}
.facts-line {{ display: flex; flex-wrap: wrap; gap: 6px 32px; margin-top: 18px; }}
.week {{ margin-top: 16px; border-radius: 22px; }}
.week > summary {{ padding: 16px 26px; font-weight: 700; font-size: 18px; min-height: 60px; }}
.note {{ padding: 0 26px 22px; direction: ltr; text-align: left; max-width: 80ch; line-height: 1.7; }}
.note p, .note ol {{ margin: 8px 0; }} .note h4 {{ font-size: 17px; margin: 18px 0 4px; }}
.note code {{ overflow-wrap: anywhere; }} .note hr {{ border: 0; border-top: 1.5px solid var(--grid); }}
.limits {{ list-style: none; margin: 0; padding: 12px 34px; }}
.limits li {{ padding: 18px 0; }} .limits li + li {{ border-top: 1.5px solid var(--grid); }}
footer {{ margin-top: 64px; padding-top: 24px; border-top: 1.5px solid var(--grid); display: flex; justify-content: space-between;
  gap: 12px 32px; flex-wrap: wrap; color: var(--muted); font-size: 16px; }}
@media (max-width: 860px) {{
  .wrap {{ padding: 12px 16px 40px; }} section {{ padding-top: 48px; }} h2 {{ font-size: 25px; }} .pagehead {{ padding-top: 36px; }}
  header.top {{ position: static; flex-wrap: wrap; gap: 4px; }} .langs {{ margin-inline-end: auto; }}
  nav.pages {{ order: 3; width: 100%; justify-content: space-between; }} nav.pages a {{ padding: 0 8px; font-size: 15px; }}
  .hero {{ grid-template-columns: 1fr; gap: 32px; padding-top: 36px; }} .dots {{ padding: 18px; }}
  .versus, .questions {{ grid-template-columns: 1fr; }} .versus > div {{ padding-inline: 22px; }}
  .versus > .side + .side {{ border-inline-start: 0; margin-top: 30px; }} .versus .facts {{ padding-inline: 22px; }}
  .questions > div:nth-child(n+2) {{ border-top: 1.5px solid var(--grid); }}
  .questions, .timeline, .figure, .limits {{ padding-inline: 22px; }}
  .rows {{ padding: 8px 6px; }}
  .row {{ grid-template-columns: 44px minmax(0, 1fr) auto; gap: 4px 14px; }} .row .chip {{ grid-column: 2 / -1; }}
  .row b {{ font-size: 20px; }} .row b:not(.num) {{ grid-column: 2 / -1; }}
  nav.pages a:not(:nth-child(3)) {{ white-space: nowrap; }}
  .hbar {{ grid-template-columns: 1fr; gap: 2px; }} .matrix {{ grid-template-columns: 1fr 1fr; }} .matrix .corner, .matrix .rowname {{ display: none; }}
  .matrix b {{ font-size: 24px; }}
}}
@media (prefers-reduced-motion: reduce) {{ * {{ transition: none !important; }} }}
@media (prefers-reduced-transparency: reduce) {{ .glass {{ background: var(--card); -webkit-backdrop-filter: none; backdrop-filter: none; }} }}
"""


SCRIPT = """<script>
(function () {
  var langs = ["fa", "en", "ar"], here = document.documentElement.lang;
  var want = new URLSearchParams(window.location.search).get("lang");
  if (want && langs.indexOf(want) >= 0 && want !== here) {
    window.location.replace("../" + want + "/" + (window.location.pathname.split("/").pop() || "index.html"));
    return;
  }
  var root = document.documentElement, saved = window.localStorage.getItem("fi-theme");
  if (saved === "light" || saved === "dark") { root.setAttribute("data-theme", saved); }
  window.addEventListener("DOMContentLoaded", function () {
    document.getElementById("theme").addEventListener("click", function () {
      var system = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
      var next = (root.getAttribute("data-theme") || system) === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next); window.localStorage.setItem("fi-theme", next);
    });
  });
})();
</script>"""

# the model / rule switch of the dot grid; the counts are on the two buttons
DOTS_SCRIPT = """<script>
(function () {
  var dots = document.querySelectorAll(".grid i"), buttons = document.querySelectorAll(".switch button");
  buttons.forEach(function (b) {
    b.addEventListener("click", function () {
      var caught = Number(b.dataset.caught);
      dots.forEach(function (d, i) { d.classList.toggle("fraud-missed", i >= caught); });
      document.getElementById("caught").textContent = caught;
      document.getElementById("missed").textContent = dots.length - caught;
      buttons.forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
    });
  });
})();
</script>"""

ICONS = {
    "check": '<path d="M4 12.5l5 5L20 6.5"/>',
    "money": '<rect x="3" y="6" width="18" height="12" rx="2"/><circle cx="12" cy="12" r="2.6"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.5 2"/>',
    "bell": '<path d="M6 16V11a6 6 0 0112 0v5l1.5 2h-15zM10 20.5h4"/>',
    "swap": '<path d="M4 8h14l-3.5-3.5M20 16H6l3.5 3.5"/>',
    "shield": '<path d="M12 3l7.5 3v6c0 4.5-3.2 7.5-7.5 9-4.3-1.5-7.5-4.5-7.5-9V6z"/><path d="M12 8.5v4M12 15.8v.1"/>',
    "moon": '<path d="M20 14.5A8.5 8.5 0 019.5 4 8.5 8.5 0 1020 14.5z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6L7 7M17 17l1.4 1.4M18.4 5.6L17 7M7 17l-1.4 1.4"/>',
}


def icon(name: str, cls: str = "") -> str:
    return (f'<svg class="{f"icon {cls}".strip()}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS[name]}</svg>')


def layout(p: Page, page: str, body: str) -> str:
    rtl = p.lang in RTL
    nav = "".join(f'<a href="{x}.html"{" aria-current=\"page\"" if x == page else ""}>{p.t(f"nav.{x}")}</a>'
                  for x in PAGES)
    langs = "".join(f'<a href="../{lg}/{page}.html" hreflang="{lg}" lang="{lg}"'
                    f'{" aria-current=\"true\"" if lg == p.lang else ""}>{LANG_LABELS[lg]}</a>' for lg in LANGS)
    theme = (f'<button id="theme" type="button" aria-label="{p.t("switch.theme")}" title="{p.t("switch.theme")}">'
             f'{icon("moon", "moon")}{icon("sun", "sun")}</button>')
    arabic = f'<p>{p.t("note.machine_translation")}</p>' if p.lang == "ar" else ""
    return f"""<!DOCTYPE html>
<html lang="{p.lang}" dir="{'rtl' if rtl else 'ltr'}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>{p.t(f"nav.{page}")} · {p.t("site.title")}</title>
<link rel="stylesheet" href="../style.css">
{SCRIPT}
</head>
<body><div class="wrap">
<header class="top glass"><nav class="pages" aria-label="{p.t("nav.label")}">{nav}</nav><div class="langs">{langs}</div>{theme}</header>
<main>
{body}
</main>
<footer><p>{p.t("common.static")}</p>{arabic}<p><a href="{C.REPO}">{p.t("common.repo")}</a></p></footer>
</div></body>
</html>
"""


def page_head(p: Page, title: str, sub: str) -> str:
    return f'<div class="pagehead head"><h1>{p.t(title)}</h1><p class="sub">{p.t(sub)}</p></div>'


def section_head(p: Page, title: str, sub: str, as_of: str = "") -> str:
    date = f'<p class="asof">{p.t("common.as_of", date=as_of)}</p>' if as_of else ""
    return f'<div class="head"><h2>{p.t(title)}</h2><p class="sub">{p.t(sub)}</p>{date}</div>'


def sources(p: Page, *tech_lines: str) -> str:
    """The English technical lines (what each number is and which document it comes from), folded."""
    return f'<details class="sources"><summary>{p.t("common.sources")}</summary>{"".join(tech_lines)}</details>'


def value(key: str, shown: str, tag: str = "b", **attrs) -> str:
    """One published number, marked with its key so the tests can compare it with its source."""
    more = "".join(f' {k}="{v}"' for k, v in attrs.items())
    cls = ' class="num"' if NUMERIC.fullmatch(shown) else ""
    return f'<{tag}{cls}{more} data-card="{key}">{html.escape(shown)}</{tag}>'


def card_sources(p: Page, *keys: str) -> str:
    return sources(p, *(p.tech_line(f"card.{k}") for k in keys))


def row(p: Page, key: str, name: str, shown: str, chip: str, fraud: bool = False) -> str:
    return (f'<div class="row{" fraud" if fraud else ""}"><em>{icon(name)}</em><span>{p.t(f"card.{key}.label")}</span>'
            f'{value(key, shown)}<span class="chip">{chip}</span></div>')


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


# ---------------------------------------------------------------- pages
DOT_COUNT = CH.PUBLISHED["fraud"][0]
TIMELINE_DAYS = 45


def hero(p: Page) -> str:
    """The headline result as a grid with one dot per fraud of the test quarter; the switch shows
    the same grid for the hand-made rule."""
    caught = CH.confusion()["tp"]
    buttons = "".join(f'<button type="button" aria-pressed="{"true" if i == 0 else "false"}" data-caught="{n}">{p.t(k)}</button>'
                      for i, (k, n) in enumerate((("name.model", caught), ("name.rule", C.RULE["caught"]))))
    dots = "<i></i>" * caught + '<i class="fraud-missed"></i>' * (DOT_COUNT - caught)
    return (f'<div class="hero"><div><h1>{p.t("hero.title", n=DOT_COUNT, c=caught)}</h1>'
            f'<p class="lead">{p.t("hero.lead", a=C.P4["alerts_per_day"])}</p><div class="buttons">'
            f'<a class="button" href="results.html">{p.t("hero.results")}</a>'
            f'<a class="button plain" href="{C.REPO}">{p.t("common.repo")}</a></div></div>'
            f'<div class="glass dots"><div class="switch" role="group" aria-label="{p.t("hero.compare")}">{buttons}</div>'
            f'<div class="grid" role="img" aria-label="{p.t("hero.grid")}">{dots}</div>'
            f'<div class="key" aria-live="polite"><span><i></i><b class="num" id="caught">{caught}</b>{p.t("hero.caught")}</span>'
            f'<span><i class="fraud-missed"></i><b class="num" id="missed">{DOT_COUNT - caught}</b>{p.t("hero.missed")}</span></div>'
            f'</div></div>{DOTS_SCRIPT}')


def versus(p: Page) -> str:
    p4, rule = C.P4, C.RULE

    def bar(name, width, number, cls=""):
        return f'<div class="bar{cls}"><span>{p.t(name)}</span><div><i style="width:{width:.1f}%"></i>{number}</div></div>'

    def side(key, model, by_rule, top, fmt):
        return (f'<div class="side"><h3>{p.t(f"card.{key}.label")}</h3>'
                + bar("name.rule", 75 * by_rule / top, f'<b class="num">{fmt(by_rule)}</b>')
                + bar("name.model", 75 * model / top, value(key, fmt(model)), " model") + "</div>")
    fact = lambda key: f'<span>{p.t(f"card.{key}.label")} {value(key, pct(p4[key]))}</span>'  # noqa: E731
    return (f'<section>{section_head(p, "vs.title", "vs.sub", C.TEST_END)}<div class="glass versus">'
            + side("alerts_per_day", p4["alerts_per_day"], rule["alerts_per_day"], rule["alerts_per_day"], lambda v: f"{v:.1f}")
            + side("recall", p4["recall"], rule["recall"], 1, pct)
            + f'<div class="facts">{fact("dollar_recall")}{fact("precision")}'
              f'<span>{p.t("vs.capacity")} <b class="num">{p4["capacity"]}</b></span></div></div>'
            + card_sources(p, "alerts_per_day", "recall", "dollar_recall", "precision") + "</section>")


def quarter(p: Page) -> str:
    ttd = C.TTD
    primary, sensitivity = ([ok for name, *_, ok in C.PROMOTIONS if name.startswith(k)] for k in ("p_", "s_"))
    promoted = p.raw("card.promotion.value", a=sum(primary), b=len(primary), c=sum(sensitivity), d=len(sensitivity))
    rows = "".join([
        row(p, "detected", "check", f"{ttd['detected']} / {ttd['episodes']}", p.t("chip.all_detected")),
        row(p, "lost", "money", f"${ttd['lost']:,.2f}", p.t("chip.small_share", v=ttd["lost_share"])),
        row(p, "p90", "clock", f"{ttd['p90_test']:.2f}", p.t("chip.slower", v=f"{ttd['p90_val']:.2f}")),
        row(p, "alarms", "bell", "0", p.t("chip.no_alarm")),
        row(p, "redteam", "shield", "5 / 5", p.t("chip.all_material"), fraud=True),
        row(p, "promotion", "swap", promoted, p.t("chip.depends")),      # labels after 14, then 30 days
    ])
    return (f'<section>{section_head(p, "index.p8.title", "index.p8.sub", C.TEST_END)}<div class="glass rows">{rows}</div>'
            + card_sources(p, "detected", "lost", "p90", "alarms", "redteam", "promotion") + "</section>")


def timeline(p: Page) -> str:
    """When the label-based alarm first fires under attack, on a line of 45 days from the attack's start."""
    a5 = C.A5
    lanes = ""
    for d in (14, 30):
        first, last = a5[d]["days"]
        low, high = (f"${v:,.0f}" for v in a5[d]["missed"])
        lanes += (f'<div class="lane"><h3>{p.t(f"card.a5_{d}.label")}</h3><div class="words">'
                  f'{value(f"a5_{d}", p.raw("card.a5.days", a=first, b=last))}<span>{p.t("card.a5.missed", a=low, b=high)}</span></div>'
                  f'<div class="track"><i class="fraud-silent" style="width:{100 * first / TIMELINE_DAYS:.1f}%"></i>'
                  f'<i style="inset-inline-start:{100 * first / TIMELINE_DAYS:.1f}%;width:{100 * (last - first + 1) / TIMELINE_DAYS:.1f}%"></i></div></div>')
    axis = f'<span>{p.t("tl.start")}</span>' + "".join(f'<span>{p.t("tl.day", n=n)}</span>' for n in (15, 30, TIMELINE_DAYS))
    fired = row(p, "a5_fired", "bell", f"{a5['fired']} / {a5['attacks']}", p.t("chip.a5_control"))
    return (f'<section>{section_head(p, "index.a5.title", "index.a5.text", C.TEST_END)}<div class="glass timeline">{fired}{lanes}'
            f'<div class="axis">{axis}</div><div class="key start"><span><i class="fraud-missed"></i>{p.t("tl.silent")}</span>'
            f'<span><i></i>{p.t("tl.first")}</span></div></div>' + card_sources(p, "a5_fired", "a5_14", "a5_30") + "</section>")


def page_index(p: Page) -> str:
    questions = "".join(f'<div><h3>{p.t(f"di.{k}.title")}</h3><p>{p.t(f"di.{k}.text")}</p></div>'
                        for k in ("rule", "experiment", "monitoring", "human"))
    return (hero(p) + versus(p) + quarter(p) + timeline(p)
            + f'<section>{section_head(p, "di.title", "di.intro")}<div class="glass questions">{questions}</div></section>')


def figure(p: Page, key: str, chart: str) -> str:
    return (f'<section class="figure glass"><h2>{p.t(f"chart.{key}.title")}</h2><p>{p.t(f"chart.{key}.text")}</p>'
            f'{chart}{sources(p, p.tech_line(f"chart.{key}"))}</section>')


def confusion_chart(p: Page) -> str:
    """The 2x2 matrix as a grid of HTML cells, readable on a phone."""
    c = CH.confusion()

    def cell(k, role):
        return (f'<div class="c-cell c-cell-{role}"><b class="c-num-{role}">{c[k]:,}</b><span>{p.t(f"cm.{k}")}</span></div>')
    rates = "".join(f'<span{' dir="ltr"' if k == "f1" else ""}>{name} <b class="num">{c[k]:.3f}</b></span>' for name, k in (
        (p.t("cm.precision"), "precision"), (p.t("cm.recall"), "recall"), (p.tech["cm.f1"], "f1")))
    return (f'<div class="matrix"><span class="corner"></span><span class="colname">{p.t("cm.pred_alert")}</span>'
            f'<span class="colname">{p.t("cm.pred_none")}</span>'
            f'<span class="rowname">{p.t("cm.act_fraud")}</span>{cell("tp", "ok")}{cell("fn", "fraud")}'
            f'<span class="rowname">{p.t("cm.act_legit")}</span>{cell("fp", "hl")}{cell("tn", "plain")}</div>'
            f'<div class="facts-line">{rates}</div>')


def hbars(p: Page, rows, series, fmt, x_max=1.0, row_classes=None) -> str:
    """Horizontal bars in HTML, each with its number: rows of (label key, one value per series),
    series = [(label key, css class)]; row_classes gives a row its own class (attacks in the fraud colour)."""
    out = ""
    for i, (label, values) in enumerate(rows):
        classes = row_classes[i] if row_classes else [cls for _, cls in series]
        fills = "".join(f'<div><i class="{cls}" style="width:{85 * v / x_max:.1f}%"></i><b class="num">{fmt(v)}</b></div>'
                        for v, cls in zip(values, classes))
        out += f'<div class="hbar"><span>{p.t(label)}</span><div class="fills">{fills}</div></div>'
    legend = "".join(f'<span><i class="{cls}"></i>{p.t(name)}</span>' for name, cls in series)
    return f'<div class="hbars">{out}</div>' + (f'<div class="key start">{legend}</div>' if len(series) > 1 else "")


def scroller(p: Page, key: str, chart: str) -> str:
    """A wide SVG chart that scrolls sideways on a phone instead of shrinking its text."""
    return f'<div class="scroller" tabindex="0" role="group" aria-label="{p.t(f"chart.{key}.title")}">{chart}</div>'


def curve_chart(p: Page) -> str:
    s, c = p.s, CH.threshold_curve()
    t = lambda k: s[k] if p.lang not in RTL else isolate_numbers(s[k])  # noqa: E731
    f = c["frozen"]
    return svg.lines(s["chart.curve.title"], c["points"],
                     [("recall", t("curve.recall"), "c-line-model"), ("dollar_recall", t("curve.dollar"), "c-line-rule")],
                     f["alerts_per_day"], p.raw("curve.frozen", n=f"{f['alerts']:,}", r=f"{100 * f['recall']:.1f}%"),
                     t("curve.x"), marker_y=f["recall"])


def page_results(p: Page) -> str:
    s, t = p.s, C.TTD
    recall, dollars = ("chart.series.recall", "c-primary"), ("chart.series.dollar", "c-second")
    shap = hbars(p, [(f"feat.{f}", [v / 100]) for f, v in CH.SHAP], [("shap.series", "c-primary")], pct, x_max=0.3,
                 row_classes=[["c-primary"] if i < 2 else ["c-hl"] for i in range(len(CH.SHAP))])
    models = hbars(p, [(f"model.{m}", [r, d]) for m, r, d in C.MODELS], [recall, dollars], pct)
    ttd = hbars(p, [("ttd.validation", [t["median_val"], t["p90_val"]]), ("ttd.test", [t["median_test"], t["p90_test"]])],
                [("ttd.median", "c-second"), ("ttd.p90", "c-primary")], lambda v: f"{v:.2f}", x_max=12)
    red = hbars(p, [(f"attack.{a}", [r]) for a, r in C.REDTEAM], [recall], pct,
                row_classes=[["c-primary"] if a == "none" else ["c-fraud"] for a, _ in C.REDTEAM])
    promo = svg.forest(s["chart.promo.title"], [(s[f"promo.{k}"], d, lo, hi, ok) for k, d, lo, hi, ok in C.PROMOTIONS],
                       C.PROMOTION_LIMIT, s["promo.limit"], (s["promo.promoted"], s["promo.not_promoted"]))
    charts = (("confusion", confusion_chart(p)), ("curve", scroller(p, "curve", curve_chart(p))), ("shap", shap), ("models", models),
              ("ttd", ttd), ("redteam", red), ("promo", scroller(p, "promo", promo)))
    return page_head(p, "results.title", "results.sub") + "".join(figure(p, key, chart) for key, chart in charts)


NOTE_HEADER = re.compile(r"\A# Analyst note: [^\n]*\n")
NUMBERED = re.compile(r"\A\d+\. (.*)\Z")


def note_html(markdown: str, week: int) -> str:
    """The note's Markdown as HTML; the first line (it names the alert id) is replaced by the week."""
    md = NOTE_HEADER.sub(f"# Analyst note, replay week {week}\n", markdown)
    out, para = [], []

    def inline(s):
        s = html.escape(s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
        return re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<em>\1</em>", s)

    items = []

    def flush():
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para.clear()
        if items:
            out.append("<ol>" + "".join(f"<li>{inline(x)}</li>" for x in items) + "</ol>")
            items.clear()
    for line in md.split("\n"):
        numbered = NUMBERED.match(line)
        if numbered:
            if para:
                flush()
            items.append(numbered.group(1))
        elif line.startswith("# "):
            flush()
            out.append(f"<h3>{inline(line[2:])}</h3>")
        elif line.startswith("## "):
            flush()
            out.append(f"<h4>{inline(line[3:])}</h4>")
        elif line.strip() == "---":
            flush()
            out.append("<hr>")
        elif not line.strip():
            flush()
        else:
            if items:
                flush()
            para.append(line.strip())
    flush()
    return "\n".join(out)


def page_notes(p: Page) -> str:
    notes = json.loads(NOTES.read_text(encoding="utf-8"))
    fp = notes["fingerprint"]
    parts = [page_head(p, "notes.title", "notes.intro"),
             sources(p, p.tech_line("notes", model=fp["llm_model"], index=fp["index_manifest_sha256"][:12],
                                    date=notes["generated_at"][:10]))]
    for i, n in enumerate(notes["notes"]):
        week = p.t("notes.week", n=n["week"], start=n["week_start"], end=n["week_end"])
        parts.append(f'<details class="week glass"{" open" if i == 0 else ""}><summary>{week}</summary>'
                     f'<article class="note" lang="en" dir="ltr">{note_html(n["markdown"], n["week"])}</article></details>')
    return "\n".join(parts)


def page_limits(p: Page) -> str:
    keys = ("simulated", "test_once", "ttd", "redteam", "promotion", "groups", "notes", "cost", "arabic")
    return (page_head(p, "limits.title", "limits.sub")
            + '<ul class="limits glass">' + "".join(f"<li>{p.t(f'limits.{k}')}</li>" for k in keys) + "</ul>")


RENDER = {"index": page_index, "results": page_results, "notes": page_notes, "limits": page_limits}


def root_index() -> str:
    """site/index.html: ?lang= picks the language (Persian by default)."""
    return """<!DOCTYPE html>
<html lang="fa" dir="rtl"><head><meta charset="utf-8"><meta name="referrer" content="no-referrer">
<meta http-equiv="refresh" content="1; url=fa/index.html"><title>Fraud intelligence platform</title>
<script>
(function () {
  var lang = new URLSearchParams(window.location.search).get("lang");
  if (["fa", "en", "ar"].indexOf(lang) < 0) { lang = "fa"; }
  window.location.replace(lang + "/index.html");
})();
</script></head>
<body><p><a href="fa/index.html">فارسی</a> · <a href="en/index.html">English</a> · <a href="ar/index.html">العربية</a></p></body></html>
"""


def build(out: Path) -> list[Path]:
    """Write the whole site into `out` (replacing it); returns the files written."""
    if out.exists():
        shutil.rmtree(out)
    (out / "fonts").mkdir(parents=True)
    for sub in ("vazirmatn", "lato"):
        shutil.copytree(FONTS / sub, out / "fonts" / sub)
    sources = (FONTS / "SOURCES.md").read_text(encoding="utf-8")
    public = sources.split(LOCAL_ONLY_MARKER)[0].rstrip() + "\n"       # the local-only font notes stay out of the site
    (out / "fonts" / "SOURCES.md").write_text(public, encoding="utf-8", newline="\n")
    (out / "style.css").write_text(css(), encoding="utf-8", newline="\n")
    (out / "index.html").write_text(root_index(), encoding="utf-8", newline="\n")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    for lang in LANGS:
        (out / lang).mkdir()
        p = Page(lang)
        for page in PAGES:
            (out / lang / f"{page}.html").write_text(layout(p, page, RENDER[page](p)), encoding="utf-8", newline="\n")
    return sorted(x for x in out.rglob("*") if x.is_file())

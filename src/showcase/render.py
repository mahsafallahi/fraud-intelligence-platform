"""The static showcase site (Phase 8, step D): HTML pages in Persian (default), English and Arabic.

    .venv/Scripts/python.exe scripts/build_site.py         # writes site/
    .venv/Scripts/python.exe -m http.server 8000 --bind 127.0.0.1 --directory site

Same design as the dashboard: the Velvet Rouge palette from src/showcase/theme.json (via
dashboard/brand.py), glass cards on a page of soft blobs, the fraud colour only for fraud,
missed fraud and attacks, bundled Vazirmatn/Lato, light/dark following the system with a
toggle, right to left for Persian and Arabic, Latin digits, the fixed glossary, and each plain
label followed by a separate English technical line. Content comes only from committed
results (src/showcase/content.py names the source of every number) and the 14 pre-generated
notes. No live scoring, no data download, no card or transaction identifiers; the only
external links go to this project's GitHub repository. ?lang=fa|en|ar works on every page
(a few lines of inline script); no other script, no external request at runtime.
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
body {{ margin: 0; background-color: var(--page); background-image: var(--blobs); background-attachment: fixed;
       color: var(--text); font: 16px/1.6 Lato, Vazirmatn, sans-serif; }}
.wrap {{ max-width: 1040px; margin: 0 auto; padding: 1rem 1.25rem 3rem; }}
header.top {{ display: flex; flex-wrap: wrap; gap: .6rem; align-items: center; justify-content: space-between; }}
nav.pages a {{ display: inline-block; padding: .3rem .8rem; margin: .1rem; border-radius: 999px; color: var(--text);
              text-decoration: none; border: 1px solid var(--glass-line); background: var(--glass-strong); }}
nav.pages a[aria-current="page"] {{ background: var(--primary); color: var(--on-primary); border-color: var(--primary); }}
.controls {{ display: flex; gap: .4rem; align-items: center; font-size: .85rem; }}
.controls a, .controls button {{ color: var(--text); background: var(--glass-strong); border: 1px solid var(--line);
  border-radius: .4rem; padding: .15rem .5rem; font: inherit; cursor: pointer; text-decoration: none; }}
.controls a[aria-current="true"] {{ background: var(--primary); color: var(--on-primary); border-color: var(--primary); }}
h1 {{ font-size: 2rem; margin: 1.2rem 0 .3rem; }}
.brandline {{ height: 3px; width: 4rem; border-radius: 2px; margin: 0 0 1rem; background: var(--model); }}
.glass, .card, .figure, .note {{ background: var(--glass); border: 1px solid var(--glass-line); border-radius: 20px;
  box-shadow: var(--shadow); -webkit-backdrop-filter: var(--glass-filter); backdrop-filter: var(--glass-filter); }}
h2 {{ font-size: 1.35rem; margin: 2rem 0 .6rem; }}
.subtitle {{ color: var(--muted); margin-top: 0; }}
.tech {{ font-size: .8rem; color: var(--muted); margin: .2rem 0 .8rem; direction: ltr; unicode-bidi: isolate; }}
html[dir="rtl"] .tech {{ text-align: right; }}
.cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 1rem; }}
.card {{ padding: .9rem 1.1rem; }}
.card .label {{ font-weight: 700; line-height: 1.35; }}
.card .value {{ font-size: 1.9rem; font-weight: 700; direction: ltr; unicode-bidi: plaintext; }}
html[dir="rtl"] .card .value {{ text-align: right; }}
.card .value.words {{ font-size: 1.35rem; line-height: 1.5; margin: .2rem 0; }}
.card .detail {{ font-size: .9rem; line-height: 1.45; margin: .15rem 0; }}
.card .asof {{ font-size: .8rem; color: var(--muted); }}
.chip {{ display: inline-block; border-radius: 999px; padding: .05rem .6rem; font-size: .8rem; font-weight: 700;
         color: var(--on-status); margin: .2rem 0; }}
.chip-ok {{ background: var(--ok); }} .chip-warning {{ background: var(--warning); }} .chip-alarm {{ background: var(--alarm); }}
.chip-fraud {{ background: var(--fraud); color: var(--on-fraud); }}
.figure {{ padding: .9rem 1.1rem; margin: 1rem 0; }}
.chart {{ display: block; max-width: 100%; height: auto; overflow: visible; font-family: Lato, Vazirmatn, sans-serif; }}
{chart_css()}
.note {{ padding: .4rem 1rem 1rem; margin: 1rem 0;
         direction: ltr; text-align: left; font-family: Lato, Vazirmatn, sans-serif; }}
.note h3 {{ font-size: 1.05rem; }} .note h4 {{ font-size: .95rem; margin: .8rem 0 .2rem; }}
ul.plain li {{ margin: .3rem 0; }}
footer {{ margin-top: 3rem; color: var(--muted); font-size: .9rem; }}
a {{ color: var(--text); }}
"""


SCRIPT = """<script>
(function () {
  var langs = ["fa", "en", "ar"], here = document.documentElement.lang;
  var want = new URLSearchParams(window.location.search).get("lang");
  if (want && langs.indexOf(want) >= 0 && want !== here) {
    window.location.replace("../" + want + "/" + (window.location.pathname.split("/").pop() || "index.html"));
    return;
  }
  var root = document.documentElement, order = ["system", "light", "dark"];
  function apply(v) { if (v === "system") { root.removeAttribute("data-theme"); } else { root.setAttribute("data-theme", v); } }
  var saved = window.localStorage.getItem("fi-theme") || "system";
  apply(saved);
  window.addEventListener("DOMContentLoaded", function () {
    var b = document.getElementById("theme");
    function label(v) { b.textContent = b.dataset.label + ": " + b.dataset[v]; }
    label(saved);
    b.addEventListener("click", function () {
      saved = order[(order.indexOf(saved) + 1) % 3];
      window.localStorage.setItem("fi-theme", saved); apply(saved); label(saved);
    });
  });
})();
</script>"""


def layout(p: Page, page: str, body: str) -> str:
    rtl = p.lang in RTL
    nav = "".join(f'<a href="{x}.html"{" aria-current=\"page\"" if x == page else ""}>{p.t(f"nav.{x}")}</a>'
                  for x in PAGES)
    langs = "".join(f'<a href="../{lg}/{page}.html" hreflang="{lg}" lang="{lg}"'
                    f'{" aria-current=\"true\"" if lg == p.lang else ""}>{LANG_LABELS[lg]}</a>' for lg in LANGS)
    theme = (f'<button id="theme" type="button" data-label="{p.t("switch.theme")}" data-system="{p.t("theme.system")}" '
             f'data-light="{p.t("theme.light")}" data-dark="{p.t("theme.dark")}">{p.t("switch.theme")}</button>')
    arabic = f'<p class="subtitle">{p.t("note.machine_translation")}</p>' if p.lang == "ar" else ""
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
<header class="top"><nav class="pages">{nav}</nav><div class="controls">{langs}{theme}</div></header>
<h1>{p.t(f"nav.{page}") if page != "index" else p.t("site.title")}</h1>
<div class="brandline"></div>
<p class="subtitle">{p.t("site.subtitle")}</p>
{arabic}
{body}
<footer><p>{p.t("common.static")}</p>
<p><a href="{C.REPO}">{p.t("common.repo")}</a></p></footer>
</div></body>
</html>
"""


def card(p: Page, key: str, value: str, status: str, chip: str, as_of: str = C.TEST_END, detail: str = "") -> str:
    """One card; `detail` (already escaped) is an optional line of plain text under the chip."""
    return (f'<div class="card"><div class="label">{p.t(f"card.{key}.label")}</div>'
            f'<div class="value{"" if NUMERIC.fullmatch(value) else " words"}">{html.escape(value)}</div>'
            f'<span class="chip chip-{status}">{chip}</span>'
            + (f'<div class="detail">{detail}</div>' if detail else "") +
            f'<div class="asof">{p.t("common.as_of", date=as_of)}</div>'
            f'{p.tech_line(f"card.{key}")}</div>')


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


# ---------------------------------------------------------------- pages
def page_index(p: Page) -> str:
    items = "".join(f"<li><strong>{p.t(f'di.{k}.title')}:</strong> {p.t(f'di.{k}.text')}</li>"
                    for k in ("rule", "experiment", "monitoring", "human"))
    p4 = C.P4
    cards4 = "".join([
        card(p, "alerts_per_day", f"{p4['alerts_per_day']:.1f}", "ok", p.t("chip.within_capacity", v=p4["capacity"])),
        card(p, "recall", pct(p4["recall"]), "ok", p.t("chip.above_min", v="70%")),
        card(p, "dollar_recall", pct(p4["dollar_recall"]), "ok", p.t("chip.above_min", v="70%")),
        card(p, "precision", pct(p4["precision"]), "ok", p.t("chip.above_rule", v=pct(p4["rule_precision"]))),
    ])
    ttd = C.TTD
    primary, sensitivity = ([ok for name, *_, ok in C.PROMOTIONS if name.startswith(k)] for k in ("p_", "s_"))
    promoted = (sum(primary), len(primary), sum(sensitivity), len(sensitivity))      # labels after 14, then 30 days
    cards8 = "".join([
        card(p, "detected", f"{ttd['detected']} / {ttd['episodes']}", "ok", p.t("chip.all_detected")),
        card(p, "lost", f"${ttd['lost']:,.2f}", "ok", p.t("chip.small_share", v=ttd["lost_share"])),
        card(p, "p90", f"{ttd['p90_test']:.2f}", "warning", p.t("chip.slower", v=f"{ttd['p90_val']:.2f}")),
        card(p, "alarms", "0", "ok", p.t("chip.no_alarm")),
        card(p, "redteam", "5 / 5", "fraud", p.t("chip.all_material")),
        card(p, "promotion", p.raw("card.promotion.value", a=promoted[0], b=promoted[1], c=promoted[2], d=promoted[3]),
             "warning", p.t("chip.depends")),
    ])
    a5 = C.A5
    cards9 = "".join([
        card(p, "a5_fired", f"{a5['fired']} / {a5['attacks']}", "ok", p.t("chip.a5_control")),
        *(card(p, f"a5_{d}", p.raw("card.a5.days", a=a5[d]["days"][0], b=a5[d]["days"][1]), "warning", p.t("chip.a5_late"),
               detail=p.t("card.a5.missed", a=f"${a5[d]['missed'][0]:,.0f}", b=f"${a5[d]['missed'][1]:,.0f}"))
          for d in (14, 30)),
    ])
    return (f"<h2>{p.t('di.title')}</h2><p>{p.t('di.intro')}</p><ul class=\"plain\">{items}</ul><p>{p.t('di.outro')}</p>"
            f"<h2>{p.t('index.p4.title')}</h2><div class=\"cards\">{cards4}</div>"
            f"<h2>{p.t('index.p8.title')}</h2><div class=\"cards\">{cards8}</div>"
            f"<h2>{p.t('index.a5.title')}</h2><p>{p.t('index.a5.text')}</p><div class=\"cards\">{cards9}</div>")


def figure(p: Page, key: str, chart: str) -> str:
    return (f'<section class="figure"><h2>{p.t(f"chart.{key}.title")}</h2><p>{p.t(f"chart.{key}.text")}</p>'
            f'{p.tech_line(f"chart.{key}")}{chart}</section>')


def confusion_chart(p: Page) -> str:
    s, c = p.s, CH.confusion()
    t = lambda k: s[k] if p.lang not in RTL else isolate_numbers(s[k])  # noqa: E731
    return svg.matrix(s["chart.confusion.title"], (t("cm.pred_alert"), t("cm.pred_none")),
                      (t("cm.act_fraud"), t("cm.act_legit")),
                      [(f"{c['tp']:,}", t("cm.tp"), "ok"), (f"{c['fn']:,}", t("cm.fn"), "fraud"),
                       (f"{c['fp']:,}", t("cm.fp"), "hl"), (f"{c['tn']:,}", t("cm.tn"), "plain")],
                      [(t("cm.precision"), f"{c['precision']:.3f}"), (t("cm.recall"), f"{c['recall']:.3f}"),
                       (p.tech["cm.f1"], f"{c['f1']:.3f}")])


def curve_chart(p: Page) -> str:
    s, c = p.s, CH.threshold_curve()
    t = lambda k: s[k] if p.lang not in RTL else isolate_numbers(s[k])  # noqa: E731
    f = c["frozen"]
    return svg.lines(s["chart.curve.title"], c["points"],
                     [("recall", t("curve.recall"), "c-line-model"), ("dollar_recall", t("curve.dollar"), "c-line-rule")],
                     f["alerts_per_day"], p.raw("curve.frozen", n=f"{f['alerts']:,}", r=f"{100 * f['recall']:.1f}%"),
                     t("curve.x"), marker_y=f["recall"])


def shap_chart(p: Page) -> str:
    s = p.s
    rows = [(p.raw(f"feat.{f}"), [v / 100]) for f, v in CH.SHAP]
    return svg.hbars(s["chart.shap.title"], rows, [(s["shap.series"], "c-primary")], lambda v: f"{100 * v:.1f}%",
                     x_max=0.3, ticks=(0, 0.1, 0.2, 0.3),
                     row_classes=[["c-primary"] if i < 2 else ["c-hl"] for i in range(len(rows))])


def page_results(p: Page) -> str:
    s = p.s
    models = svg.hbars(s["chart.models.title"], [(s[f"model.{m}"], [r, d]) for m, r, d in C.MODELS],
                       [(s["chart.series.recall"], "c-primary"), (s["chart.series.dollar"], "c-second")], pct)
    t = C.TTD
    ttd = svg.hbars(s["chart.ttd.title"], [(s["ttd.validation"], [t["median_val"], t["p90_val"]]),
                                           (s["ttd.test"], [t["median_test"], t["p90_test"]])],
                    [(s["ttd.median"], "c-second"), (s["ttd.p90"], "c-primary")], lambda v: f"{v:.2f}",
                    x_max=12, ticks=(0, 2, 4, 6, 8, 10, 12), tick_fmt=lambda v: f"{v:.0f}")
    red = svg.hbars(s["chart.redteam.title"], [(s[f"attack.{a}"], [r]) for a, r in C.REDTEAM],
                    [(s["chart.series.recall"], "c-primary")], pct,
                    row_classes=[["c-primary"] if a == "none" else ["c-fraud"] for a, _ in C.REDTEAM])
    promo = svg.forest(s["chart.promo.title"], [(s[f"promo.{k}"], d, lo, hi, ok) for k, d, lo, hi, ok in C.PROMOTIONS],
                       C.PROMOTION_LIMIT, s["promo.limit"], (s["promo.promoted"], s["promo.not_promoted"]))
    return "".join([figure(p, "confusion", confusion_chart(p)), figure(p, "curve", curve_chart(p)), figure(p, "shap", shap_chart(p)), figure(p, "models", models), figure(p, "ttd", ttd), figure(p, "redteam", red),
                    figure(p, "promo", promo)])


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
    parts = [f"<p>{p.t('notes.intro')}</p>",
             p.tech_line("notes", model=fp["llm_model"], index=fp["index_manifest_sha256"][:12],
                         date=notes["generated_at"][:10])]
    for n in notes["notes"]:
        parts.append(f"<h2>{p.t('notes.week', n=n['week'], start=n['week_start'], end=n['week_end'])}</h2>")
        parts.append(f'<article class="note" lang="en" dir="ltr">{note_html(n["markdown"], n["week"])}</article>')
    return "\n".join(parts)


def page_limits(p: Page) -> str:
    keys = ("simulated", "test_once", "ttd", "redteam", "promotion", "groups", "notes", "cost", "arabic")
    return "<ul class=\"plain\">" + "".join(f"<li>{p.t(f'limits.{k}')}</li>" for k in keys) + "</ul>"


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

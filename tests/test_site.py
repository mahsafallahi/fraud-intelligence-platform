"""Static showcase site (Phase 8, step D): languages, glossary, traceable numbers, no external
requests, no identifiers, contrast, and the committed site/ equal to a fresh build."""

import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from dashboard.brand import contrast_table, css_vars
from src.showcase import content as C
from src.showcase import render as R
from tests.conftest import PROJECT_ROOT

SITE = PROJECT_ROOT / "site"
TEXT_SUFFIXES = {".html", ".css", ".md", ".txt", ".svg", ".js", ".json", ""}
PLACEHOLDER = re.compile(r"\{(\w+)\}")
LATIN = re.compile("[A-Za-z]")
ARABIC_SCRIPT = re.compile(f"[{chr(0x0600)}-{chr(0x06FF)}{chr(0xFB50)}-{chr(0xFDFF)}{chr(0xFE70)}-{chr(0xFEFC)}]")
LOCAL_DIGITS = re.compile(f"[{chr(0x06F0)}-{chr(0x06F9)}{chr(0x0660)}-{chr(0x0669)}]")
MD5_LIKE = re.compile(r"\b[0-9a-f]{32}\b")
URL = re.compile(r"""(?:https?:)?//[^\s"'<>)]+""")
ALLOWED_URLS = (C.REPO, "http://www.w3.org/2000/svg")
LICENCE_FILES = {"OFL.txt", "SOURCES.md"}        # licence texts and their provenance; never loaded by a page


def text_files(root: Path):
    return [p for p in root.rglob("*") if p.is_file() and p.suffix in TEXT_SUFFIXES]


# ---------------------------------------------------------------- strings
def test_i18n_key_parity_and_placeholders():
    en = R.strings("en")
    for lang in R.LANGS:
        s = R.strings(lang)
        assert set(s) == set(en), (lang, sorted(set(s) ^ set(en)))
        for k, v in s.items():
            assert v.strip() and set(PLACEHOLDER.findall(v)) == set(PLACEHOLDER.findall(en[k])), (lang, k)


@pytest.mark.parametrize("lang", sorted(R.RTL))
def test_persian_and_arabic_strings_have_no_english(lang):
    bad = {k: v for k, v in R.strings(lang).items() if LATIN.search(PLACEHOLDER.sub("", v))}
    assert not bad, list(bad.items())[:3]


def test_technical_lines_are_english_and_digits_are_latin():
    assert not any(ARABIC_SCRIPT.search(v) for v in R.tech_strings().values())
    for lang in R.LANGS:
        assert not any(LOCAL_DIGITS.search(v) for v in R.strings(lang).values()), lang


GLOSSARY = {"fa": ("هشدار", "اخطار", "زنگ خطر"), "ar": ("تنبيه", "تحذير", "إنذار"), "en": ("alert", "warning", "alarm")}


@pytest.mark.parametrize("lang", R.LANGS)
def test_glossary(lang):
    alert, warning, alarm = GLOSSARY[lang]
    plural = chr(0x200C) + "ها"                    # Persian plural suffix after a zero-width non-joiner
    s = {k: v.lower().replace(plural + "ی", "").replace(plural, "") for k, v in R.strings(lang).items()}
    assert alarm in s["card.alarms.label"] and alert not in s["card.alarms.label"]
    for k in ("chip.slower", "chip.no_alarm", "chip.depends"):
        assert warning in s[k], (lang, k)
    assert alarm in s["chip.all_material"]
    for k in ("card.alerts_per_day.label", "card.lost.label", "card.p90.label", "chart.ttd.title"):
        assert alert in s[k] and warning not in s[k] and alarm not in s[k], (lang, k)


def test_every_number_is_in_its_source_document():
    for key, (doc, literal) in C.SOURCES.items():
        assert literal in (PROJECT_ROOT / doc).read_text(encoding="utf-8"), key


# ---------------------------------------------------------------- build
@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("site") / "site"
    R.build(out)
    return out


def test_committed_site_equals_a_fresh_build(built):
    fresh = {p.relative_to(built).as_posix(): p.read_bytes() for p in built.rglob("*") if p.is_file()}
    committed = {p.relative_to(SITE).as_posix(): p.read_bytes() for p in SITE.rglob("*") if p.is_file()}
    assert set(fresh) == set(committed), sorted(set(fresh) ^ set(committed))
    stale = [k for k in fresh if fresh[k].replace(b"\r\n", b"\n") != committed[k].replace(b"\r\n", b"\n")]
    assert not stale, f"run scripts/build_site.py: {stale[:5]}"


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.nodes, self.attrs = [], []

    def handle_data(self, data):
        if data.strip():
            self.nodes.append(data)

    def handle_starttag(self, tag, attrs):
        self.attrs += [(tag, k, v) for k, v in attrs if v]


def parse(path: Path) -> Text:
    t = Text()
    t.feed(path.read_text(encoding="utf-8"))
    return t


@pytest.mark.parametrize("lang", R.LANGS)
@pytest.mark.parametrize("page", R.PAGES)
def test_every_page_builds_in_every_language(built, lang, page):
    path = built / lang / f"{page}.html"
    text = path.read_text(encoding="utf-8")
    assert f'<html lang="{lang}" dir="{"rtl" if lang in R.RTL else "ltr"}">' in text
    assert text.count("<h1>") == 1 and text.count('<header class="top glass">') == 1
    assert (R.strings("ar")["note.machine_translation"] in text) == (lang == "ar")
    t = parse(path)
    if lang in R.RTL:      # no text node mixes English with Persian/Arabic
        mixed = [n for n in t.nodes for line in n.split("\n") if LATIN.search(line) and ARABIC_SCRIPT.search(line)]
        assert not mixed, mixed[:3]
    assert not LOCAL_DIGITS.search(text)


CARD_KEYS = ["alerts_per_day", "recall", "dollar_recall", "precision", "detected", "lost", "p90", "alarms", "redteam",
             "promotion", "a5_fired", "a5_14", "a5_30"]


@pytest.mark.parametrize("lang", R.LANGS)
def test_every_published_number_has_a_label_a_date_and_a_source(built, lang):
    """13 marked numbers in three sections; each has its label, its English source line inside the same
    section, and every such section states the date of its data."""
    text, p = (built / lang / "index.html").read_text(encoding="utf-8"), R.Page(lang)
    sections = [s.split("</section>")[0] for s in text.split("<section>")[1:]]
    with_numbers = [s for s in sections if "data-card=" in s]
    assert [k for s in with_numbers for k in re.findall(r'data-card="(\w+)"', s)] == CARD_KEYS
    assert len(with_numbers) == 3 and all(s.count('class="asof"') == 1 and C.TEST_END in s for s in with_numbers)
    for s in with_numbers:
        for k in re.findall(r'data-card="(\w+)"', s):
            assert p.t(f"card.{k}.label") in s and p.tech_line(f"card.{k}") in s, k
    # the rows that need a judgement carry a chip: six in the quarter, one on the label-based alarm
    assert text.count('class="chip"') == 7


def test_dot_grid_equals_the_published_counts(built):
    """One dot per fraud of the test quarter; the switch carries the published count of the hand-made rule."""
    text = (built / "fa" / "index.html").read_text(encoding="utf-8")
    grid = re.search(r'<div class="grid"[^>]*>(.*?)</div>', text).group(1)
    assert (grid.count("<i></i>"), grid.count('<i class="fraud-missed"></i>')) == (800, 136)
    assert re.findall(r'data-caught="(\d+)"', text) == ["800", "591"]
    rule = C.SOURCES["p4_rule"][1]
    assert all(f"| {v} |" in rule for v in (C.RULE["alerts_per_day"], C.RULE["caught"], C.RULE["recall"]))


def test_text_is_never_smaller_than_15px(built):
    css = (built / "style.css").read_text(encoding="utf-8")
    sizes = [float(x) for x in re.findall(r"font(?:-size)?: (?:clamp\()?([\d.]+)px", css)]
    assert len(sizes) > 15 and min(sizes) >= 15 and not re.search(r"font-size: [\d.]+r?em", css)


def test_fourteen_notes_without_alert_ids(built):
    notes = json.loads(R.NOTES.read_text(encoding="utf-8"))["notes"]
    page = (built / "en" / "notes.html").read_text(encoding="utf-8")
    assert page.count('<article class="note"') == 14
    for n in notes:
        assert n["alert_id"] not in page                                  # trans_num prefixes never shown
        assert f"Analyst note, replay week {n['week']}" in page


# ---------------------------------------------------------------- privacy and requests
def test_no_external_urls_except_this_repository(built):
    for p in text_files(built):
        if p.name in LICENCE_FILES:
            assert "fonts" in p.relative_to(built).parts, p      # licence texts only next to the fonts
            continue
        for url in URL.findall(p.read_text(encoding="utf-8")):
            assert url.startswith(ALLOWED_URLS), (p.name, url)


def test_url_check_positive_control():
    assert URL.findall('<script src="https://cdn.example.org/x.js">') and URL.findall("url(//fonts.example.com/a)")


def test_no_script_or_asset_from_elsewhere_and_no_data_download(built):
    for p in built.rglob("*.html"):
        for tag, attr, value in parse(p).attrs:
            if attr in ("src", "href"):
                assert not value.startswith(("http:", "//")) and (not value.startswith("https:") or value.startswith(C.REPO)), (p, value)
                assert not re.search(r"\.(parquet|csv|json|duckdb|zip|xlsx)$", value), (p, value)
            assert attr != "download"
        assert "<img" not in p.read_text(encoding="utf-8")


def test_no_card_or_transaction_identifiers(built):
    notes = json.loads(R.NOTES.read_text(encoding="utf-8"))["notes"]
    ids = [n["alert_id"] for n in notes]
    for p in text_files(built):
        text = p.read_text(encoding="utf-8")
        assert not MD5_LIKE.search(text), p
        assert "card_key" not in text and "card_hash" not in text and "trans_num" not in text, p
        assert not re.search(r"\bc_[0-9a-f]{12}\b", text), p                 # public-extract card ids
        assert not any(i in text for i in ids), p
    assert MD5_LIKE.search("x " + "0123456789abcdef" * 2)                    # positive control


@pytest.mark.gold
def test_no_real_card_key_or_hash_in_the_site():
    import duckdb
    from src.replay.data import GOLD_DEV_DB
    if not GOLD_DEV_DB.is_file():
        pytest.skip("gold: data/gold/fraud_dev.duckdb missing")
    with duckdb.connect(str(GOLD_DEV_DB), read_only=True) as con:
        values = [v for row in con.execute("select card_key, card_hash from dim_card").fetchall() for v in row]
    text = "".join(p.read_text(encoding="utf-8") for p in text_files(SITE))
    assert not any(v in text for v in values)


def test_contrast_pairs():
    """Text >= 4.5:1 and marks/borders >= 3:1 on every background the site uses, both modes."""
    rows = contrast_table()
    assert {r["mode"] for r in rows} == {"light", "dark"}
    bad = [(r["mode"], r["fg"], r["bg"], round(r["ratio"], 2)) for r in rows if r["ratio"] < r["min"]]
    assert not bad, bad


def test_site_css_uses_theme_json_and_red_only_for_fraud(built):
    css = (built / "style.css").read_text(encoding="utf-8")
    for mode in ("light", "dark"):
        v = css_vars(mode)
        assert f"--page: {v['page']};" in css and f"--fraud: {v['fraud']};" in css
    # the only linear gradients are the two that brand.py derives from theme.json (dark page, dark glass)
    ours = "".join(css_vars(m)[k] for m in ("light", "dark") for k in ("glass", "blobs"))
    found = re.findall(r"linear-gradient\([^;]*?\)\)?(?=;)", css)
    assert found and all(g in ours for g in found) and "#4361FF" not in css
    # only fraud classes may use the fraud colour
    for rule in re.findall(r"([^{}]+)\{\{?([^}]*)\}", css):
        if "var(--fraud)" in rule[1]:
            assert "fraud" in rule[0], rule[0]


def test_fonts_bundled_with_licences(built):
    css = (built / "style.css").read_text(encoding="utf-8")
    for url in re.findall(r"url\(([^)]+)\)", css):
        assert (built / url).is_file(), url
    for lic in ("vazirmatn/OFL.txt", "lato/OFL.txt"):
        assert "SIL OPEN FONT LICENSE" in (built / "fonts" / lic).read_text(encoding="utf-8")

"""Phase 9 D2: fonts. The owner's commercial Persian font (Shazde, local use only) never enters the
repository as a file and is never referenced by the public site; Lato carries English and every
digit, Vazirmatn carries Arabic (and Persian where the local font is missing); Persian strings
have no em dash and their numbers are left-to-right isolates."""

import hashlib
import json
import re
import subprocess

import pytest

from dashboard import brand, ui
from src.showcase import render
from tests.conftest import PROJECT_ROOT

FONT_EXT = (".ttf", ".otf", ".woff", ".woff2", ".eot", ".ttc")
SOURCES = PROJECT_ROOT / "dashboard" / "static" / "fonts" / "SOURCES.md"
NAME = re.compile("shazde", re.IGNORECASE)
# Where the name may appear: the dashboard's local() rule, the Power BI theme (and its generator),
# the font notes, and this test.
ALLOWED = {"dashboard/ui.py", "dashboard/static/fonts/SOURCES.md", "src/analyst/pbip.py",
           "powerbi/FraudIntelligence.Report/StaticResources/RegisteredResources/VelvetRouge.json",
           "powerbi/FraudIntelligence.Report/StaticResources/RegisteredResources/VelvetRougeDark.json",
           "tests/test_fonts.py"}
LRI, PDI = brand.LRI, brand.PDI


def tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=PROJECT_ROOT, capture_output=True, text=True, check=True).stdout
    return [x for x in out.splitlines() if x]


def test_no_shazde_font_file_is_tracked_and_every_font_file_is_a_listed_open_font():
    listed = set(re.findall(r"`([0-9a-f]{64})`", SOURCES.read_text(encoding="utf-8")))
    fonts = [f for f in tracked() if f.lower().endswith(FONT_EXT)]
    assert fonts, "positive control: the bundled Lato/Vazirmatn files are tracked"
    for f in fonts:
        assert not NAME.search(f), f
        digest = hashlib.sha256((PROJECT_ROOT / f).read_bytes()).hexdigest()
        assert digest in listed, f"{f} is not one of the OFL font files listed in SOURCES.md"


def test_the_name_appears_only_in_the_allowed_files():
    hits = []
    for f in tracked():
        path = PROJECT_ROOT / f
        if f.lower().endswith(FONT_EXT) or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if NAME.search(text):
            hits.append(f)
    assert set(hits) <= ALLOWED, sorted(set(hits) - ALLOWED)
    assert "dashboard/ui.py" in hits and "dashboard/static/fonts/SOURCES.md" in hits     # positive control


def test_public_site_never_references_it(tmp_path):
    for root in (PROJECT_ROOT / "site", render.build(tmp_path / "site") and tmp_path / "site"):
        for p in root.rglob("*"):
            if p.is_file() and not p.name.lower().endswith(FONT_EXT):
                assert not NAME.search(p.read_text(encoding="utf-8")), p
    css = (tmp_path / "site" / "style.css").read_text(encoding="utf-8")
    assert "local(" not in css and "font: 16px/1.6 Lato, Vazirmatn, sans-serif" in css
    assert "Vazirmatn" in css and "Lato" in css


def css_for(monkeypatch, lang):
    monkeypatch.setattr(ui, "lang", lambda: lang)
    return ui.css()


def test_dashboard_loads_it_only_by_local_name_and_only_for_persian(monkeypatch):
    fa = css_for(monkeypatch, "fa")
    faces = re.findall(r"@font-face \{[^}]*\}", fa)
    assert len(faces) == 3
    for face in faces:
        src = re.search(r"src: ([^;]+);", face).group(1)
        assert all(part.strip().startswith("local(") for part in src.split(",")), face
        assert "url(" not in face
    outside = fa
    for face in faces:
        outside = outside.replace(face, "")
    assert not NAME.search(outside)
    assert 'Lato, "FiPersianLocal", Vazirmatn, sans-serif' in fa          # digits Lato, then local, then Vazirmatn
    for lang in ("en", "ar"):
        other = css_for(monkeypatch, lang)
        assert not NAME.search(other) and "FiPersianLocal" not in other
        assert "Lato, Vazirmatn, sans-serif" in other


def test_persian_text_in_the_local_font_is_at_least_15px(monkeypatch):
    fa = css_for(monkeypatch, "fa")
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", fa):
        for size in re.findall(r"font-size:\s*([\d.]+)(rem|px|em)", body):
            px = float(size[0]) * (16 if size[1] in ("rem", "em") else 1)
            if px < 15:
                assert ".fi-tech" in selector, (selector.strip(), size)          # English technical lines only
    assert "15px" in fa


def test_power_bi_theme_names_the_family_with_a_segoe_fallback():
    from src.analyst.pbip import theme
    th = theme()
    title = th["textClasses"]["title"]["fontFace"]
    assert title.startswith("'Shazde-NoEn'") and title.endswith("'Segoe UI'")
    assert th["textClasses"]["callout"]["fontFace"] == "'Lato', 'Segoe UI'"


PERSIAN_FILES = [PROJECT_ROOT / "dashboard" / "i18n" / "fa.json", PROJECT_ROOT / "src" / "showcase" / "i18n" / "fa.json"]


@pytest.mark.parametrize("path", PERSIAN_FILES, ids=lambda p: str(p.relative_to(PROJECT_ROOT)))
def test_no_em_dash_in_persian_strings(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    bad = [k for k, v in data.items() if "\u2014" in v]
    assert not bad, bad


def outside_isolates(s: str) -> str:
    return re.sub(f"{LRI}[^{PDI}]*{PDI}", "", s)


def fill(template: str) -> dict:
    return {k: "12.5%" for k in re.findall(r"\{(\w+)\}", template)}


def test_isolate_numbers_positive_control():
    assert brand.isolate_numbers("نرخ 0.333% و -0.03") == f"نرخ {LRI}0.333%{PDI} و {LRI}-0.03{PDI}"
    assert brand.isolate_numbers("{v} هشدار") == "{v} هشدار"                 # placeholders untouched
    assert brand.isolate_numbers(f"{LRI}12{PDI}") == f"{LRI}12{PDI}"          # never wrapped twice


@pytest.mark.parametrize("lang", ["fa", "ar"])
def test_every_number_in_a_dashboard_rtl_sentence_is_an_ltr_isolate(monkeypatch, lang):
    monkeypatch.setattr(ui, "lang", lambda: lang)
    checked = 0
    for key, template in ui.strings(lang).items():
        out = ui.t(key, **fill(template))
        assert not re.search(r"\d", outside_isolates(out)), (lang, key, out)
        checked += bool(re.search(r"\d", out))
    assert checked > 30


@pytest.mark.parametrize("lang", ["fa", "ar"])
def test_every_number_in_a_site_rtl_sentence_is_an_ltr_isolate(lang):
    page = render.Page(lang)
    checked = 0
    for key, template in page.s.items():
        out = page.t(key, **fill(template))
        assert not re.search(r"\d", outside_isolates(out)), (lang, key, out)
        checked += bool(re.search(r"\d", out))
    assert checked > 15

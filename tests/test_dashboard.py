"""Phase 8 dashboard: languages, theme, fonts, contrast, privacy, feedback, and every page
rendered with Streamlit's AppTest in every language and theme (synthetic replay data)."""

import html
import json
import re
import tomllib

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest
from streamlit.testing.v1 import app_test as st_app_test

from dashboard import data as dash_data
from dashboard import precompute, ui
from src.replay.config import Config
from src.replay.engine import Replay
from src.replay.store import Store
from tests.conftest import PROJECT_ROOT
from tests.test_replay_engine import bundle, cfg_for, frame, reference  # noqa: F401  (fixtures)

APP = str(PROJECT_ROOT / "dashboard" / "app.py")
LOCAL_DIGITS = re.compile("[۰-۹٠-٩٫٬٪]")
PLACEHOLDER = re.compile(r"\{(\w+)\}")


@pytest.fixture(scope="module", autouse=True)
def cleanup_apptest_tmpdir():
    """Streamlit's AppTest module creates a TemporaryDirectory at import and never removes it."""
    yield
    st_app_test.TMP_DIR.cleanup()


# ---------------------------------------------------------------- i18n
def test_every_key_exists_in_every_language_with_the_same_placeholders():
    en = ui.strings("en")
    for lang in ui.LANGS:
        s = ui.strings(lang)
        assert set(s) == set(en), (lang, sorted(set(en) ^ set(s))[:10])
        for k, v in s.items():
            assert v.strip(), (lang, k)
            assert set(PLACEHOLDER.findall(v)) == set(PLACEHOLDER.findall(en[k])), (lang, k)


def test_latin_digits_in_every_language():
    for lang in ui.LANGS:
        bad = {k: v for k, v in ui.strings(lang).items() if LOCAL_DIGITS.search(v)}
        assert not bad, (lang, list(bad)[:5])


def test_every_category_feature_and_alarm_code_is_translated():
    from src.models.features import CATEGORIES, FINAL_COLUMNS
    for lang in ui.LANGS:
        s = ui.strings(lang)
        assert all(f"cat.{c}" in s for c in CATEGORIES)
        assert all(f"feat.{c}" in s for c in FINAL_COLUMNS)
        assert all(f"alarm.{c}" in s for c in ("A1", "A1w", "A2", "A3", "A4", "A5", "F1", "F2"))


# ---------------------------------------------------------------- colours (Velvet Rouge, src/showcase/theme.json)
def _luminance(hex_colour):
    rgb = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a, b):
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_text_contrast_at_least_4_5_on_every_background(mode):
    """Text tokens on the page, on each blob at its peak, on the card and on glass over each of those."""
    from dashboard import brand
    p, bgs = ui.PALETTE[mode], brand.backgrounds(mode)
    assert len(bgs) == {"light": 14, "dark": 62}[mode]      # every page colour, blob, glass opacity and inner tile
    for fg in brand.TEXT_TOKENS:
        for name, bg in bgs.items():
            assert contrast(p[fg], bg) >= 4.5, (mode, fg, name, round(contrast(p[fg], bg), 2))
    for fg, bg in brand.FILLED_PAIRS:
        assert contrast(p[fg], p[bg]) >= 4.5, (mode, fg, bg, round(contrast(p[fg], p[bg]), 2))


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_chart_marks_and_borders_at_least_3_on_every_background(mode):
    from dashboard import brand
    p, bgs = ui.PALETTE[mode], brand.backgrounds(mode)
    for fg in brand.MARK_TOKENS:
        for name, bg in bgs.items():
            assert contrast(p[fg], bg) >= 3.0, (mode, fg, name, round(contrast(p[fg], bg), 2))


def test_contrast_function_and_compositing_positive_controls():
    from dashboard import brand
    assert round(contrast("#000000", "#FFFFFF"), 1) == 21.0
    assert brand.contrast("#000000", "#FFFFFF") == contrast("#000000", "#FFFFFF")
    assert brand.over("#FFFFFF", 0.5, "#000000") == "#808080"
    assert brand.over("#B21E35", 1.0, "#F2F2EE") == "#B21E35" and brand.over("#B21E35", 0.0, "#F2F2EE") == "#F2F2EE"
    red_glow = brand.backgrounds("light")["blob2/page1"]
    assert contrast("#737373", red_glow) < 3.0            # the earlier rule grey: why it was darkened
    assert contrast("#4A4A4A", red_glow) < 4.5            # the earlier muted text: why it was darkened


def test_palette_is_velvet_rouge_from_theme_json():
    from dashboard import brand
    theme = json.loads((PROJECT_ROOT / "src" / "showcase" / "theme.json").read_text(encoding="utf-8"))
    assert brand.THEME == theme and theme["name"] == "Velvet Rouge"
    light, dark = theme["light"], theme["dark"]
    keys = ("page", "card", "text", "muted", "model", "rule", "highlight", "fraud", "success")
    assert tuple(light[k] for k in keys) == (
        "#ECECE6", "#FAFAF7", "#050505", "#3F3F3F", "#252525", "#5E5E5A", "#3F3F3F", "#B21E35", "#565652")
    assert tuple(dark[k] for k in keys) == (
        "#22050C", "#3A0C18", "#FFF6F1", "#E6C9C6", "#F6E7DF", "#C29AA0", "#E6C9C6", "#FF6E80", "#CDA9AD")
    assert (light["page_gradient"], dark["page_gradient"]) == (["#ECECE6"], ["#3A0914", "#22050C", "#150307"])
    assert (light["glass_alphas"], dark["glass_alphas"]) == ([0.62, 0.62], [0.15, 0.07])
    assert [b["colour"] for b in light["blobs"]] == ["#BDBDB5", "#B21E35", "#FFFFFF"]
    assert [b["colour"] for b in dark["blobs"]] == ["#8E1631", "#A81B3A", "#5E0E22"]
    for mode in ("light", "dark"):
        p = ui.PALETTE[mode]
        assert (p["primary"], p["ok"], p["warning"], p["alarm"]) == (
            theme[mode]["model"], theme[mode]["success"], theme[mode]["highlight"], theme[mode]["text"])


def test_red_only_for_fraud():
    """The fraud colour is no status, series or primary colour. Behind the page, only one light-mode glow uses
    it, faint; the dark page glows in darker burgundies, and the fraud colour stands out from all of them."""
    from dashboard import brand
    for mode in ("light", "dark"):
        p = ui.PALETTE[mode]
        others = {k: v for k, v in p.items() if k not in ("fraud",)}
        assert p["fraud"] not in others.values(), mode
        blobs = [b["opacity"] for b in brand.THEME[mode]["blobs"] if b["colour"] == p["fraud"]]
        assert blobs == ([0.34] if mode == "light" else []), mode
        assert all(contrast(p["fraud"], bg) >= 3.0 for bg in brand.backgrounds(mode).values()), mode


def test_no_old_palette_and_only_the_theme_gradients():
    from dashboard import brand
    css = ui.css()
    for part in [brand.glass(m) for m in brand.MODES] + [brand.page_background(m) for m in brand.MODES]:
        css = css.replace(part, "FROM-THEME")
    assert "linear-gradient" not in css and "FROM-THEME" in css
    old = ("#4361FF", "#FF5B7A", "#7B3FE4", "#E7E9F6", "#0B0F2B", "Infroad")
    for path in list((PROJECT_ROOT / "dashboard").rglob("*.py")) + [PROJECT_ROOT / ".streamlit" / "config.toml"]:
        text = path.read_text(encoding="utf-8")
        assert not any(o in text for o in old), path
    assert "backdrop-filter" in css and "radial-gradient" in ui.css()


def config():
    return tomllib.loads((PROJECT_ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))


def test_config_palettes_equal_the_design_and_fonts_are_bundled():
    c = config()
    for mode in ("light", "dark"):
        t = c["theme"][mode]
        p = ui.PALETTE[mode]
        assert (t["backgroundColor"], t["secondaryBackgroundColor"], t["textColor"], t["primaryColor"]) == (
            p["page"], p["card"], p["text"], p["primary"])
        assert t["borderColor"] == p["line"]
        assert (t["redColor"], t["orangeColor"], t["greenColor"]) == (p["fraud"], p["warning"], p["ok"])
    assert c["server"]["enableStaticServing"] is True
    assert c["server"]["address"] == "127.0.0.1"          # local only, never on the network
    faces = c["theme"]["fontFaces"]
    assert {f["family"] for f in faces} == {"Vazirmatn", "Lato"}
    for f in faces:
        assert f["url"].startswith("app/static/fonts/")
        assert (PROJECT_ROOT / "dashboard" / f["url"].removeprefix("app/")).is_file(), f["url"]
    for licence in ("vazirmatn/OFL.txt", "lato/OFL.txt"):
        assert "SIL OPEN FONT LICENSE" in (PROJECT_ROOT / "dashboard/static/fonts" / licence).read_text(encoding="utf-8")


def test_no_runtime_call_to_a_font_service():
    texts = [p.read_text(encoding="utf-8") for p in (PROJECT_ROOT / "dashboard").rglob("*.py")]
    texts.append((PROJECT_ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert not any("fonts.googleapis" in t or "fonts.gstatic" in t for t in texts)


def test_the_streamlit_theme_storage_key_is_the_one_the_switch_writes():
    """The theme switch relies on Streamlit 1.67's internal key; an upgrade must fail here, not silently."""
    js_dir = PROJECT_ROOT / ".venv" / "Lib" / "site-packages" / "streamlit" / "static" / "static" / "js"
    if not js_dir.is_dir():
        import streamlit
        from pathlib import Path
        js_dir = Path(streamlit.__file__).parent / "static" / "static" / "js"
    pattern = re.compile(r"(\w+)=(\d+),(\w+)=`stActiveTheme-\$\{window\.location\.pathname\}`,\w+=\{CACHED_THEME_VERSION:\1")
    found = [m for p in js_dir.glob("*.js") for m in pattern.finditer(p.read_text(encoding="utf-8", errors="ignore"))]
    assert found, "Streamlit's stored-theme key changed: the theme switch in dashboard/ui.py must be updated"
    assert int(found[0].group(2)) == ui.THEME_STORAGE_VERSION
    script = ui.theme_script("dark")
    assert ui.THEME_STORAGE_KEY_PREFIX in script and '"\\"Dark\\""' in script


# ---------------------------------------------------------------- data
@pytest.fixture(scope="module")
def data_root(tmp_path_factory, frame, bundle, reference):  # noqa: F811
    """A tiny replay of the synthetic snapshot in the layout the dashboard reads."""
    root = tmp_path_factory.mktemp("dashboard_data")
    for run in ("primary", "sensitivity"):
        store = Store(root / f"{run}-batch" / "replay.duckdb")
        Replay(cfg=cfg_for(frame), frame=frame, champion=bundle, store=store,
               references={bundle.bundle_id: reference}).run()
        rule = {"rows": 100, "fraud": 10, "fraud_cards": 5, "days": 16.0,
                "recall": {"diff": 0.01, "diff_low": -0.02, "diff_high": 0.03},
                "dollar_recall": {"diff": 0.0, "diff_low": -0.01, "diff_high": 0.02},
                "checks": {"challenger_alerts_per_day": {"value": 9.5, "pass": True},
                           "gender_gap_growth": {"value": 0.01, "pass": True}},
                "failed": [] if run == "primary" else ["recall_diff_lower"]}
        store.write_promotion("2020-10-03", "abc", bundle.bundle_id, run == "primary",
                              {"challenger": "C1", "rule": rule})
        # model F raises no alert on the 59 synthetic transactions; mark the 3 highest as
        # alerts (test data only) so the queue, the feedback buttons and the note path run
        store.con.execute("""update scores set alert = true where trans_num in (
                                 select trans_num from scores where role = 'champion'
                                 order by probability_raw desc limit 3)""")
        store.close()
    out = root / "dashboard"
    out.mkdir()
    p = root / "primary-batch" / "replay.duckdb"
    precompute.whatif(p, p, capacities=(5, 12, 50)).to_parquet(out / "whatif.parquet", index=False)
    cards = pd.unique(frame["card_key"])
    gender = {c: ("F" if i % 2 else "M") for i, c in enumerate(cards)}
    precompute.fairness({"validation": p, "test": p}, gender, n_boot=20).to_parquet(out / "fairness.parquet", index=False)
    before = [{"run": "primary", "challenger": "C1", "decided_at": "2020-10-03 00:00:00", "promoted": False,
               "rows": 90, "fraud": 9, "fraud_cards": 4, "days": 17.0, "recall_diff": -0.01, "recall_low": -0.04,
               "recall_high": 0.02, "dollar_diff": 0.0, "dollar_low": -0.02, "dollar_high": 0.02,
               "alerts_per_day": 9.0, "gender_growth": 0.0, "failed": ["recall_diff_lower"]}]
    (out / "decisions_before_fix.json").write_text(json.dumps(before), encoding="utf-8")
    return root


@pytest.fixture
def at_env(data_root, monkeypatch):
    monkeypatch.setenv("FRAUD_DASHBOARD_DATA", str(data_root))
    return data_root


def run_app(lang=None, page=None, theme=None):
    at = AppTest.from_file(APP, default_timeout=120)
    for k, v in (("lang", lang), ("page", page), ("theme", theme)):
        if v:
            at.query_params[k] = v
    at.run()
    return at


def all_text(at) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption] + [t.value for t in at.title]
    parts += [s.value for s in at.subheader] + [i.value for i in at.info]
    for df in list(at.dataframe) + list(at.table):
        parts.append(df.value.to_csv())
    return html.unescape("\n".join(str(p) for p in parts))


@pytest.mark.parametrize("lang", ui.LANGS)
@pytest.mark.parametrize("page", ui.PAGES)
def test_every_page_renders_in_every_language(at_env, lang, page):
    at = run_app(lang=lang, page=page)
    assert not at.exception, [e.value for e in at.exception]
    s = ui.strings(lang)
    assert at.title[0].value == s[f"nav.{page}"]
    text = all_text(at)
    assert s[f"{page}.question"] in text
    html_css = "".join(str(h.proto.body) for h in at.get("html"))
    assert ("direction: rtl" in html_css) == (lang in ui.RTL)
    assert (s["note.machine_translation"] in text) == (lang == "ar")
    if lang in ui.RTL:
        assert_no_mixed_script(at)
    assert_every_card_has_chip_and_date(at)


@pytest.mark.parametrize("theme", ui.THEMES)
@pytest.mark.parametrize("page", ui.PAGES)
def test_every_page_renders_in_every_theme(at_env, theme, page):
    at = run_app(page=page, theme=theme)
    assert not at.exception, [e.value for e in at.exception]
    scripts = "".join(str(h.proto.body) for h in at.get("html"))
    assert f'\\"{ui.THEME_STORAGE_VALUE[theme]}\\"' in scripts


def test_default_is_persian_and_system_theme(at_env):
    at = run_app()
    assert not at.exception
    assert at.title[0].value == ui.strings("fa")["nav.overview"]          # Overview is the first page
    assert "stActiveTheme-" not in "".join(str(h.proto.body) for h in at.get("html"))  # no forced theme


def test_missing_data_shows_a_message_not_an_error(tmp_path, monkeypatch):
    monkeypatch.setenv("FRAUD_DASHBOARD_DATA", str(tmp_path))
    for page in ui.PAGES:
        at = run_app(lang="en", page=page)
        assert not at.exception
        if page == "overview":          # built only from committed published numbers: needs no local data
            assert not any("not available yet" in i.value for i in at.info)
            continue
        assert any("not available yet" in i.value for i in at.info), page


def test_no_card_key_and_no_age_band_or_urban_value_is_shown(at_env, frame):  # noqa: F811
    keys = set(pd.unique(frame["card_key"]))
    for page in ui.PAGES:
        text = all_text(run_app(lang="en", page=page))
        assert not any(k in text for k in keys), page
    hidden = ui.t("common.hidden")          # outside a page the language is the default (Persian)
    assert ui.reason_text("age_band", 30).endswith(hidden) and "30" not in ui.reason_text("age_band", 30)
    assert ui.reason_text("urban", 1).endswith(hidden)


def a_day_with_alerts():
    return next(d for d in dash_data.days() if len(dash_data.alerts_of_day(d)))


def queue_with_alerts():
    at = run_app(lang="en", page="queue")
    at.selectbox(key="queue_day").set_value(a_day_with_alerts()).run()
    assert not at.exception
    return at


def test_feedback_buttons_log_only_the_allowed_keys(at_env):
    at = queue_with_alerts()
    before = len(dash_data.feedback())
    at.button(key=next(b.key for b in at.button if b.key.startswith("fb_fraud_"))).click().run()
    assert not at.exception
    fb = dash_data.feedback()
    assert len(fb) == before + 1
    assert set(fb.columns) == set(dash_data.FEEDBACK_KEYS) and fb["decision"].iloc[-1] == "fraud"
    with pytest.raises(ValueError):
        dash_data.record_feedback("x", "maybe", "2020-10-01", "m")


def test_note_not_available_without_ollama(at_env, monkeypatch):
    from dashboard import note
    monkeypatch.setattr(note, "ollama_up", lambda *a, **k: False)
    at = queue_with_alerts()
    assert not at.exception
    assert any(ui.strings("en")["queue.note.unavailable"] == i.value for i in at.info)


def test_live_note_with_ollama(at_env, monkeypatch):
    from dashboard import note
    monkeypatch.setattr(note, "ollama_up", lambda *a, **k: True)
    monkeypatch.setattr(note, "write_note", lambda trans_num, bundle_id: f"# Analyst note: {trans_num[:8]} (baseline)")
    at = queue_with_alerts()
    at.button(key=next(b.key for b in at.button if b.key.startswith("note_"))).click().run()
    assert not at.exception
    assert any("Analyst note:" in m.value for m in at.markdown)


def test_monitoring_shows_both_bug3_tables(at_env):
    at = run_app(lang="en", page="monitoring")
    text = all_text(at)
    s = ui.strings("en")
    assert s["monitoring.bug3.before"] in text and s["monitoring.bug3.after"] in text
    assert len(at.table) >= 3           # official decisions + before + after, stacked, not truncated


# ---------------------------------------------------------------- precompute
def test_whatif_threshold_follows_validation_capacity(data_root):
    w = pd.read_parquet(data_root / "dashboard" / "whatif.parquet")
    v = w[w["period"] == "validation"].set_index("capacity")
    assert v.loc[5, "threshold"] >= v.loc[12, "threshold"] >= v.loc[50, "threshold"]
    assert (w["recall"].between(0, 1)).all()


def test_decisions_before_fix_parser(tmp_path):
    text = """primary exit 0, wall 1 s
DECISION 2020-11-15 00:00:00 C1 promoted: True challenger aaa champion bbb
 rows 10 fraud 2 fraud cards 2 days 17.0
 recall {'challenger': 0.9, 'champion': 0.8, 'diff': 0.1, 'diff_high': 0.2, 'diff_low': 0.0}
 dollar {'challenger': 0.9, 'champion': 0.9, 'diff': 0.0, 'diff_high': 0.1, 'diff_low': -0.01}
 gender gap {'challenger': 0.0, 'champion': 0.0}
 checks {'challenger_alerts_per_day': (9.7, True), 'dollar_recall_diff_lower': (-0.01, True), 'gender_gap_growth': (0.0, True), 'recall_diff_lower': (0.0, True)} failed []
DECISION 2020-11-15 00:00:00 C1 promoted: False challenger aaa champion bbb
 rows 11 fraud 3 fraud cards 3 days 17.0
"""
    p = tmp_path / "out.txt"
    p.write_text(text, encoding="utf-8")
    d = precompute.decisions_before_fix(p)
    assert len(d) == 1 and d[0]["promoted"] is True and d[0]["rows"] == 10 and d[0]["alerts_per_day"] == 9.7


# ---------------------------------------------------------------- round 3 part 2: language rules
ARABIC_SCRIPT = re.compile("[" + "".join(f"{chr(a)}-{chr(b)}" for a, b in (
    (0x0600, 0x06FF), (0x0750, 0x077F), (0xFB50, 0xFDFF), (0xFE70, 0xFEFC))) + "]")   # Arabic script blocks
LATIN = re.compile("[A-Za-z]")
TAG = re.compile(r"<[^>]+>")
TITLE_ATTR = re.compile(r"title='([^']*)'")


def without_placeholders(v: str) -> str:
    return PLACEHOLDER.sub("", v)


@pytest.mark.parametrize("lang", sorted(ui.RTL))
def test_persian_and_arabic_strings_contain_no_english(lang):
    bad = {k: v for k, v in ui.strings(lang).items() if LATIN.search(without_placeholders(v))}
    assert not bad, (lang, list(bad.items())[:5])


def test_technical_lines_are_english_only():
    t = ui.tech_strings()
    assert t and not any(ARABIC_SCRIPT.search(v) for v in t.values())
    assert ui.tech("reason", value="+13.62", feature="amt") == "SHAP +13.62 log-odds (amt)"


def test_script_check_positive_control():
    assert LATIN.search("سهم SHAP برابر") and ARABIC_SCRIPT.search("سهم SHAP برابر")


GLOSSARY_KEYS = {
    "warning": ("monitoring.level.warning", "monitoring.series.warning", "alarm.A1w", "alarm.F1", "alarm.F2",
                "chip.at_warning", "chip.below_warning"),
    "alarm": ("monitoring.level.alarm", "monitoring.series.alarm", "alarm.A1", "alarm.A4", "alarm.A5",
              "chip.at_alarm", "chip.over_limit", "chip.below_limit", "chip.outside", "chip.below_min"),
    "alert": ("nav.queue", "queue.col.alert_id", "queue.why", "metric.alerts_day.label", "monitoring.series.alerts",
              "whatif.capacity", "check.challenger_alerts_per_day"),
}


@pytest.mark.parametrize("lang", ui.LANGS)
def test_glossary_one_word_per_meaning(lang):
    g = ui.GLOSSARY[lang]
    s = {k: v.lower() for k, v in ui.strings(lang).items()}
    for meaning, keys in GLOSSARY_KEYS.items():
        others = [g[m] for m in g if m != meaning]
        for k in keys:
            assert g[meaning] in s[k], (lang, meaning, k)
            assert not any(o in s[k] for o in others), (lang, meaning, k)
    # no string uses the alert word for a monitoring level or the reverse
    for k, v in s.items():
        if k.startswith(("monitoring.level.", "alarm.", "chip.at_", "chip.below_w")):
            assert g["alert"] not in v or k == "alarm.A3", (lang, k)
    if lang == "fa":
        assert not any("آلارم" in v for v in s.values())
        assert s["monitoring.level.warning"] == "اخطار" and s["monitoring.level.alarm"] == "زنگ خطر"


def text_nodes(at):
    """Every visible text piece of a page: HTML split into text nodes, tooltips, table headers and cells."""
    nodes = []
    for el in list(at.markdown) + list(at.caption) + list(at.title) + list(at.subheader) + list(at.info) \
            + list(at.success):
        raw = str(el.value)
        nodes += [html.unescape(x) for x in TITLE_ATTR.findall(raw)]
        nodes += [html.unescape(x) for x in TAG.split(raw)]
    for df in list(at.dataframe) + list(at.table):
        v = df.value
        nodes += [str(c) for c in v.columns]
        nodes += [str(x) for x in v.to_numpy().ravel() if not str(x).startswith("data:image/")]
    return [line for n in nodes for line in n.split("\n") if line.strip()]


def assert_no_mixed_script(at):
    mixed = [n for n in text_nodes(at) if LATIN.search(n) and ARABIC_SCRIPT.search(n)]
    assert not mixed, mixed[:5]


def assert_every_card_has_chip_and_date(at):
    raw = "".join(str(m.value) for m in at.markdown)
    cards = raw.count("class='fi-card'")
    assert raw.count("class='fi-chip fi-chip-") == cards
    # The icons must reach the browser as CSS escapes, not as characters Python made of them.
    css = ui.css()
    assert 'content: "\\2713"' in css and 'content: "\\25B2"' in css
    assert raw.count("class='fi-asof'") == cards
    assert len(re.findall(r"class='fi-asof'>[^<]*" + ui.LRI + r"\d{4}-\d{2}-\d{2}" + ui.PDI, raw)) == cards   # LTR-isolated date


# ---------------------------------------------------------------- queue
def test_probability_display_and_risk_levels():
    assert ui.prob(0.995) == ">0.99" and ui.prob(0.99999) == ">0.99" and ui.prob(1.0) == ">0.99"
    assert ui.prob(0.873) == "0.873" and ui.prob(0.2941) == "0.294"
    assert [ui.risk_level(p) for p in (0.95, 0.90, 0.75, 0.60, 0.31)] == ["high", "high", "medium", "medium", "low"]


def test_queue_table_bars_coloured_by_risk_and_no_1_000(at_env):
    import base64
    from dashboard.views import queue
    alerts = pd.DataFrame({"trans_num": ["a" * 32, "b" * 32, "c" * 32], "trans_ts": pd.to_datetime(["2020-10-01"] * 3),
                           "amt": [10.0, 20.0, 30.0], "category": ["home"] * 3,
                           "probability_raw": [0.9996, 0.7, 0.4]})
    t = queue.queue_table(alerts)
    texts = t.astype(str).to_numpy().ravel()
    assert ">0.99" in texts and "1.000" not in texts
    pal = ui.PALETTE["light"]
    svgs = [base64.b64decode(u.split(",", 1)[1]).decode() for u in t[ui.t("queue.col.bar")]]
    for svg, colour in zip(svgs, (pal["alarm"], pal["warning"], pal["rule"])):
        assert f"fill='{colour}'" in svg


def test_selected_index_follows_the_clicked_row():
    from types import SimpleNamespace
    from dashboard.views import queue
    ev = lambda rows, cells=(): SimpleNamespace(selection=SimpleNamespace(rows=rows, cells=list(cells)))  # noqa: E731
    assert queue.selected_index(ev([2]), 3) == 2
    assert queue.selected_index(ev([], [(1, "Time")]), 3) == 1          # a click on any cell of row 2
    assert queue.selected_index(ev([]), 3) == 0
    assert queue.selected_index(ev([7]), 3) == 0
    assert queue.selected_index(None, 3) == 0


def test_clicking_a_row_selects_that_alert(at_env):
    at = queue_with_alerts()
    key = next(d.key for d in at.dataframe if d.key and d.key.startswith("queue_table_"))
    first = next(b.key for b in at.button if b.key.startswith("fb_fraud_"))
    at.session_state[key] = {"selection": {"rows": [], "columns": [], "cells": [[1, ui.strings("en")["queue.col.time"]]]}}
    at.run()
    assert not at.exception
    second = next(b.key for b in at.button if b.key.startswith("fb_fraud_"))
    assert first != second                         # the panel now shows the clicked fraud alert
    assert not any(s.key == "queue_alert" for s in at.selectbox)   # no separate dropdown


def test_feedback_buttons_side_by_side(at_env):
    at = queue_with_alerts()

    def find_parent(node, key):
        for ch in getattr(node, "children", {}).values():
            if getattr(ch, "key", None) == key:
                return node
            found = find_parent(ch, key)
            if found is not None:
                return found
        return None
    fraud = next(b.key for b in at.button if b.key.startswith("fb_fraud_"))
    ok = next(b.key for b in at.button if b.key.startswith("fb_ok_"))
    parent = find_parent(at.main, fraud)
    assert parent is find_parent(at.main, ok)
    assert "horizontal" in str(parent.proto).lower() or "direction: HORIZONTAL" in str(parent.proto)


def test_header_controls_have_no_visible_labels(at_env):
    at = run_app(lang="en", page="whatif")
    for key in ("lang_switch", "theme_switch_en"):
        assert at.selectbox(key=key).proto.label_visibility.value == 2      # COLLAPSED
    assert at.button_group[0].proto.label_visibility.value == 2
    text = all_text(at)
    assert "Language" not in text and "Theme" not in text and "Page" not in text


# ---------------------------------------------------------------- monitoring
def test_alarm_runs_one_row_per_signal():
    a = pd.DataFrame({
        "day": pd.to_datetime(["2020-12-01", "2020-12-02", "2020-12-03", "2020-12-05", "2020-12-01", "2020-12-14"]),
        "alarm": ["F2", "F2", "F2", "F2", "A1w", "A2"], "level": ["warning"] * 5 + ["info"],
        "variable": ["card_txn_24h"] * 4 + ["score", "score"],
        "value": [0.2, 0.5, 0.3, 0.4, 0.0105, 0.1007], "threshold": [0.1] * 4 + [0.01, 0.1]})
    r = dash_data.alarm_runs(a)
    assert len(r) == 4
    f2 = r[r["alarm"] == "F2"].reset_index(drop=True)
    assert list(f2["days"]) == [3, 1] and f2.loc[0, "max_value"] == 0.5
    assert f2.loc[0, "start"] == pd.Timestamp("2020-12-01") and f2.loc[0, "end"] == pd.Timestamp("2020-12-03")
    assert dash_data.alarm_runs(a.iloc[0:0]).empty


def chart_specs(at):
    return [json.loads(c.proto.spec) for c in at.get("vega_lite_chart")]


def test_time_axes_use_iso_dates(at_env):
    at = run_app(lang="en", page="monitoring")
    specs = json.dumps(chart_specs(at))
    assert specs.count('"format": "%Y-%m-%d"') >= 2


def test_whatif_axis_integers_and_curve_inside(at_env):
    from dashboard.views import whatif
    at = run_app(lang="en", page="whatif")
    spec = json.dumps(chart_specs(at))
    assert '"format": "d"' in spec and '"tickMinStep": 1' in spec
    w = pd.read_parquet(at_env / "dashboard" / "whatif.parquet")
    values = pd.concat([w["recall"], w["dollar_recall"]])
    lo, hi = whatif.y_domain(values)
    assert lo <= values.min() and hi >= values.max()
    assert whatif.y_domain([0.62, 0.9]) == [0.6, 1.0]


def test_numbers_in_rtl_sentences_are_isolated_left_to_right():
    # outside a running app the language is the default, Persian
    s = ui.t("chip.above_rule", v="8.2%")
    assert ui.LRI + "8.2%" + ui.PDI in s
    assert ui.t("queue.feedback.saved", decision=ui.t("queue.feedback.fraud")).count(ui.LRI) == 0   # words stay as they are


# ---------------------------------------------------------------- step B: pre-generated Phase 7 notes
PREGEN = PROJECT_ROOT / "dashboard" / "notes" / "pregenerated.json"
MD5_LIKE = re.compile(r"\b[0-9a-f]{32}\b")


def test_week_selection_takes_the_first_alert_of_each_week():
    import importlib.util
    spec = importlib.util.spec_from_file_location("pregenerate_notes", PROJECT_ROOT / "scripts" / "pregenerate_notes.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    ts = pd.to_datetime(["2020-10-01 23:00", "2020-10-01 22:00", "2020-10-07 01:00", "2020-10-08 00:30",
                         "2020-12-31 03:00", "2020-12-30 05:00", "2020-09-30 10:00"])
    a = pd.DataFrame({"trans_num": list("abcdefg"), "trans_ts": ts, "day": ts.normalize(), "bundle_id": ["x"] * 7})
    f = mod.first_per_week(a)
    assert list(f["week"]) == [1, 2, 13, 14]
    assert list(f["trans_num"]) == ["b", "d", "f", "e"]              # earliest in each week; 09-30 is outside
    assert str(f.loc[3, "week_start"]) == "2020-12-31" and str(f.loc[3, "week_end"]) == "2020-12-31"
    assert str(f.loc[0, "week_end"]) == "2020-10-07"


def test_pregenerated_notes_file():
    p = json.loads(PREGEN.read_text(encoding="utf-8"))
    fp = p["fingerprint"]
    assert fp["llm_model"] == "llama3.1:latest" and len(fp["llm_digest"]) == 64
    assert len(fp["index_manifest_sha256"]) == 64 and p["generated_at"][:4] == "2026"
    assert "baseline" in p["workflow"] and "tool-calling" in p["workflow"]
    weeks = [n["week"] for n in p["notes"]]
    assert weeks == list(range(1, 15))                              # 14 replay weeks, one note each
    for n in p["notes"]:
        assert len(n["alert_id"]) == 8 and n["week_start"] <= n["day"] <= n["week_end"]
        assert n["status"] in ("ALERT", "INCOMPLETE", "FAILED")
        if n["status"] != "FAILED":
            assert n["checks"]["no_pii_to_llm"] is True
            assert "card token" not in n["markdown"]
        if n["status"] == "ALERT":
            assert n["validator_ok"] and n["cited_chunks"] and "## Sources" in n["markdown"]
            assert all(f"[{i}]" in n["markdown"] for i in range(1, len(n["cited_chunks"]) + 1))


def test_pregenerated_notes_hold_no_card_key():
    text = PREGEN.read_text(encoding="utf-8")
    assert "card_key" not in text and "merch_lat" not in text and "home_lat" not in text
    assert not MD5_LIKE.search(text)                                 # card_key is md5(card_hash): 32 hex
    assert MD5_LIKE.search(text + " " + "0123456789abcdef" * 2)      # positive control


def test_pregenerated_note_shown_when_ollama_is_down(at_env, monkeypatch, tmp_path):
    from dashboard import note
    monkeypatch.setattr(note, "ollama_up", lambda *a, **k: False)
    first = dash_data.alerts_of_day(a_day_with_alerts())["trans_num"].iloc[0]
    fake = {"generated_at": "2026-12-07T10:00:00+00:00", "fingerprint": {"llm_model": "llama3.1:latest",
            "index_manifest_sha256": "f" * 64}, "notes": [{"week": 1, "alert_id": first[:8],
            "markdown": "# Analyst note: x (baseline)\n\n## Regulatory context\nText [1].\n\n## Sources\n[1] Doc"}]}
    path = tmp_path / "pregenerated.json"
    path.write_text(json.dumps(fake), encoding="utf-8")
    monkeypatch.setattr(note, "PREGENERATED", path)
    for lang in ui.LANGS:
        at = run_app(lang=lang, page="queue")
        at.selectbox(key="queue_day").set_value(a_day_with_alerts()).run()
        assert not at.exception
        s = ui.strings(lang)
        text = all_text(at)
        assert s["queue.note.unavailable"] in text
        assert "Analyst note" in text and "Text [1]." in text
        assert "llama3.1:latest" in text and "2026-12-07" in text
        assert not any(b.key.startswith("note_") for b in at.button)       # no live button without Ollama
        if lang in ui.RTL:
            assert_no_mixed_script(at)


def test_no_pregenerated_note_for_other_alerts(at_env, monkeypatch, tmp_path):
    from dashboard import note
    monkeypatch.setattr(note, "ollama_up", lambda *a, **k: False)
    monkeypatch.setattr(note, "PREGENERATED", tmp_path / "absent.json")
    at = queue_with_alerts()
    assert ui.strings("en")["queue.note.none_for_alert"] in all_text(at)


def test_missing_reason_value_is_a_dash_not_none():
    assert ui.reason_text("amt_vs_card_median", None).endswith(": –")
    assert ui.reason_text("secs_since_prev", float("nan")).endswith(": –")

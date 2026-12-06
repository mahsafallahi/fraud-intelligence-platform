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


# ---------------------------------------------------------------- colours
def _luminance(hex_colour):
    rgb = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a, b):
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_text_contrast_at_least_4_5(mode):
    p = ui.PALETTE[mode]
    for fg in ("text", "muted", "primary", "alarm", "warning", "ok"):
        for bg in ("background", "surface"):
            assert contrast(p[fg], p[bg]) >= 4.5, (mode, fg, bg, round(contrast(p[fg], p[bg]), 2))


def config():
    return tomllib.loads((PROJECT_ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))


def test_config_palettes_equal_the_design_and_fonts_are_bundled():
    c = config()
    for mode in ("light", "dark"):
        t = c["theme"][mode]
        p = ui.PALETTE[mode]
        assert (t["backgroundColor"], t["secondaryBackgroundColor"], t["textColor"], t["primaryColor"]) == (
            p["background"], p["surface"], p["text"], p["primary"])
        assert (t["redColor"], t["orangeColor"], t["greenColor"]) == (p["alarm"], p["warning"], p["ok"])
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
    for df in at.dataframe:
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
    assert at.title[0].value == ui.strings("fa")["nav.queue"]
    assert "stActiveTheme-" not in "".join(str(h.proto.body) for h in at.get("html"))  # no forced theme


def test_missing_data_shows_a_message_not_an_error(tmp_path, monkeypatch):
    monkeypatch.setenv("FRAUD_DASHBOARD_DATA", str(tmp_path))
    for page in ui.PAGES:
        at = run_app(lang="en", page=page)
        assert not at.exception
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
    at.button(key=next(b.key for b in at.button if b.key.startswith("note_"))).click().run()
    assert not at.exception
    assert any(ui.strings("en")["queue.note.unavailable"] == i.value for i in at.info)


def test_monitoring_shows_both_bug3_tables(at_env):
    at = run_app(lang="en", page="monitoring")
    text = all_text(at)
    s = ui.strings("en")
    assert s["monitoring.bug3.before"] in text and s["monitoring.bug3.after"] in text
    assert len(at.dataframe) >= 3       # official decisions + before + after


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

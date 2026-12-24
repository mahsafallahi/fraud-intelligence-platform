"""Phase 9 D6: the customer step-up message never reveals why a payment was held, never accuses,
has no digits, and tells the customer what to do next, in Persian, English and Arabic."""

import re

import pytest

from dashboard import ui
from src.models.features import FINAL_COLUMNS
from tests.conftest import PROJECT_ROOT

FORBIDDEN_WORDS = ["score", "threshold", "model", "fraud", "suspicious", "flag", "risk",
                   "تقلب", "امتیاز", "آستانه", "مدل", "مشکوک",
                   "احتيال", "درجة", "عتبة", "نموذج", "مشبوه"]
# words of the model's features in plain language (amount, hour/time of day, night, category, distance...)
FEATURE_WORDS = ["amount", "hour", "night", "category", "merchant", "distance", "holiday", "age",
                 "مبلغ", "ساعت", "شب", "دسته", "فروشنده", "فاصله", "تعطیل", "سن",
                 "المبلغ", "الساعة", "ليل", "فئة", "التاجر", "المسافة", "عطلة", "العمر"]
DIGIT = re.compile(r"[0-9۰-۹٠-٩]")
NEXT_STEP = {"en": ("app", "back of your card"), "fa": ("برنامه", "پشت کارت"), "ar": ("تطبيق", "ظهر بطاقتك")}


def texts(lang):
    s = ui.strings(lang)
    return s["customer.title"] + "\n" + s["customer.body"]


@pytest.mark.parametrize("lang", ui.LANGS)
def test_no_feature_name_no_forbidden_word_no_digit(lang):
    text = texts(lang)
    low = text.lower()
    assert not [c for c in FINAL_COLUMNS if c.lower() in low]
    labels = [v for k, v in ui.strings(lang).items() if k.startswith("feat.")]
    assert not [label for label in labels if label.lower() in low]
    assert not [w for w in FORBIDDEN_WORDS if w in low], lang
    assert not [w for w in FEATURE_WORDS if re.search(rf"(?<!\w){re.escape(w)}", low)], lang
    assert not DIGIT.search(text), lang


@pytest.mark.parametrize("lang", ui.LANGS)
def test_tells_the_customer_what_to_do_next_and_is_short(lang):
    text = texts(lang)
    assert all(x in text for x in NEXT_STEP[lang]), lang
    assert len(ui.strings(lang)["customer.body"].split()) <= 60


def test_checks_catch_a_bad_text():
    bad = "Your payment was blocked: our fraud model gave it a high score at 02:00."
    assert [w for w in FORBIDDEN_WORDS if w in bad.lower()] and DIGIT.search(bad)


def test_document_holds_the_same_texts():
    doc = (PROJECT_ROOT / "docs" / "customer_message.md").read_text(encoding="utf-8")
    for lang in ui.LANGS:
        s = ui.strings(lang)
        assert s["customer.title"] in doc and s["customer.body"] in doc, lang
    assert "\u2014" not in ui.strings("fa")["customer.body"]


def test_overview_preview_is_marked_what_the_customer_sees(monkeypatch):
    from dashboard.views import overview
    for lang in ui.LANGS:
        monkeypatch.setattr(ui, "lang", lambda lang=lang: lang)
        html = overview.customer_preview()
        assert ui.strings(lang)["customer.preview"] in html and ui.strings(lang)["customer.title"] in html

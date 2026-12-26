"""Palette, glossary and contrast helpers, shared by the dashboard, the static site, the README
chart script and the Power BI theme.

The colours come from ONE file, src/showcase/theme.json (Velvet Rouge, light and dark). The
fraud colour is used only for fraud, missed fraud and attacks. Monitoring statuses are three
neutrals (ok = success, warning = highlight, alarm = text), each with its own symbol and word.
Kept free of Streamlit so the site generator and scripts can import it.
"""

import json
import re
from pathlib import Path

THEME_FILE = Path(__file__).resolve().parents[1] / "src" / "showcase" / "theme.json"
THEME = json.loads(THEME_FILE.read_text(encoding="utf-8"))
MODES = ("light", "dark")

STATUSES = ("ok", "warning", "alarm")

GLOSSARY = {
    "fa": {"alert": "هشدار", "warning": "اخطار", "alarm": "زنگ خطر"},
    "ar": {"alert": "تنبيه", "warning": "تحذير", "alarm": "إنذار"},
    "en": {"alert": "alert", "warning": "warning", "alarm": "alarm"},
}


LRI, PDI = chr(0x2066), chr(0x2069)      # Unicode left-to-right isolate and its end
NUMBER = re.compile(r"(?<![\w{\u2066])[-+\u2212$]?\d(?:[\d.,:/]*\d)?%?(?![\w}])")


def isolate_numbers(template: str) -> str:
    """Wrap every literal number in a right-to-left sentence as a left-to-right isolate
    (LRI ... PDI), so "0.332%" never renders as "%0.332" and "-0.03" keeps its sign in front.
    Placeholders ({name}) are left alone; their values are isolated when they are filled in."""
    return NUMBER.sub(lambda m: LRI + m.group(0) + PDI, template)


def _palette(t: dict) -> dict:
    """Role names used by the code. The old names (primary, ok, ...) map onto theme.json tokens."""
    return {
        "page": t["page"], "card": t["card"], "raised": t["card"], "line": t["line"],
        "text": t["text"], "muted": t["muted"],
        "primary": t["model"], "on_primary": t["on_model"],          # model F series, buttons, selection
        "model": t["model"], "rule": t["rule"], "highlight": t["highlight"],
        "fraud": t["fraud"], "on_fraud": t["on_fraud"],
        "ok": t["success"], "warning": t["highlight"], "alarm": t["text"], "on_status": t["on_status"],
    }


PALETTE = {m: _palette(THEME[m]) for m in MODES}

# Colour pairs that appear as text on a background, checked at >= 4.5:1 (on every background in
# backgrounds(mode)), and the chips / buttons with their own fill.
# The fraud and status colours are marks and fills, not text on glass: on a solid card they reach
# 4.5:1 too (CARD_TEXT_TOKENS: the README charts write numbers in them).
TEXT_TOKENS = ("text", "muted")
CARD_TEXT_TOKENS = ("fraud", "ok")
FILLED_PAIRS = (("on_primary", "primary"), ("on_fraud", "fraud")) + tuple(("on_status", s) for s in STATUSES)
TEXT_PAIRS = (
    [(fg, bg) for fg in ("text", "muted") for bg in ("page", "card", "raised")] + list(FILLED_PAIRS)
)
# Chart marks and structural borders, checked at >= 3:1 on every background.
MARK_TOKENS = ("model", "rule", "highlight", "fraud", "ok", "line", "muted")


def hex_rgb(h: str) -> tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def rgba(h: str, alpha: float) -> str:
    r, g, b = hex_rgb(h)
    return f"rgba({r},{g},{b},{alpha:g})"


def over(fg: str, alpha: float, bg: str) -> str:
    """The colour of fg at opacity alpha painted over an opaque bg (alpha compositing)."""
    f, b = hex_rgb(fg), hex_rgb(bg)
    return "#" + "".join(f"{round(alpha * x + (1 - alpha) * y):02X}" for x, y in zip(f, b))


for _m in MODES:      # the empty part of a bar (decorative): text colour at the grid opacity on the card
    PALETTE[_m]["track"] = over(THEME[_m]["text"], THEME[_m]["grid_alpha"], THEME[_m]["card"])


def backgrounds(mode: str) -> dict[str, str]:
    """Every opaque colour that text and marks can sit on: each page colour, each blob at its peak
    over each of them, the opaque card, the glass at both ends of its gradient over all of those,
    and the inner tile (glass_strong) over the glass."""
    t = THEME[mode]
    under = {f"page{i}": c for i, c in enumerate(t["page_gradient"], 1)}
    for name, colour in list(under.items()):
        for i, b in enumerate(t["blobs"], 1):
            under[f"blob{i}/{name}"] = over(b["colour"], b["opacity"], colour)
    out = dict(under) | {"page": t["page"], "card": t["card"]}
    for name, colour in under.items():
        for a in sorted(set(t["glass_alphas"])):
            glass = over(t["glass"], a, colour)
            out[f"glass{a:g}/{name}"] = glass
            out[f"strong/glass{a:g}/{name}"] = over(t["glass_strong"], t["glass_strong_alpha"], glass)
    return out


def luminance(hex_colour: str) -> float:
    rgb = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio of two colours."""
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def contrast_table() -> list[dict]:
    """Every checked pair in both modes: token, background, ratio, required minimum."""
    rows = []
    for mode in MODES:
        p, bgs = PALETTE[mode], backgrounds(mode)
        for tok in TEXT_TOKENS:
            for bg_name, bg in bgs.items():
                rows.append({"mode": mode, "fg": tok, "bg": bg_name, "ratio": contrast(p[tok], bg), "min": 4.5})
        for tok in MARK_TOKENS:
            for bg_name, bg in bgs.items():
                rows.append({"mode": mode, "fg": tok, "bg": bg_name, "ratio": contrast(p[tok], bg), "min": 3.0})
        for tok in CARD_TEXT_TOKENS:
            rows.append({"mode": mode, "fg": tok, "bg": "card", "ratio": contrast(p[tok], p["card"]), "min": 4.5})
        for fg, bg in FILLED_PAIRS:
            rows.append({"mode": mode, "fg": fg, "bg": bg, "ratio": contrast(p[fg], p[bg]), "min": 4.5})
    return rows


# ---------------------------------------------------------------- CSS shared by the dashboard and the site
# centre x, centre y and radius of each blob, as shares of the page width / height / width
BLOB_PLACES = ((0.86, 0.06, 0.46), (0.02, 0.66, 0.42), (0.72, 1.00, 0.42))


GLASS_FILTER = f"blur({THEME['glass_blur_px']}px) saturate({THEME['glass_saturate']:g})"


def page_background(mode: str) -> str:
    """The soft blobs as CSS radial gradients (a pre-blurred look; no filter needed) over the page
    colours of theme.json."""
    t = THEME[mode]
    glows = [f"radial-gradient({100 * r:g}vmax {100 * r:g}vmax at {100 * x:g}% {100 * y:g}%, {rgba(b['colour'], b['opacity'])} 0%, "
             f"{rgba(b['colour'], round(0.55 * b['opacity'], 3))} 38%, {rgba(b['colour'], 0)} 78%)"
             for (x, y, r), b in zip(BLOB_PLACES, t["blobs"])]
    if len(t["page_gradient"]) > 1:
        glows.append(f"linear-gradient(165deg, {', '.join(t['page_gradient'])})")
    return ", ".join(glows)


def glass(mode: str) -> str:
    """The glass fill: one semi-transparent colour, or a soft gradient between its two opacities."""
    t = THEME[mode]
    first, last = t["glass_alphas"]
    return rgba(t["glass"], first) if first == last else (
        f"linear-gradient(150deg, {rgba(t['glass'], first)}, {rgba(t['glass'], last)})")


def css_vars(mode: str) -> dict[str, str]:
    """CSS custom properties (without the leading --) for one mode."""
    t, p = THEME[mode], PALETTE[mode]
    out = {k.replace("_", "-"): v for k, v in p.items()}
    out.update({"glass": glass(mode), "glass-strong": rgba(t["glass_strong"], t["glass_strong_alpha"]),
                "glass-line": rgba(t["glass_line"], t["glass_line_alpha"]), "grid": rgba(t["text"], t["grid_alpha"]),
                "shadow": t["shadow"], "glass-filter": GLASS_FILTER, "blobs": page_background(mode)})
    return out


def chart_css(v: str = "--") -> str:
    """CSS for the hand-written SVG charts (src/showcase/svg.py); v is the custom-property prefix
    ("--" on the site, "--fi-" in the dashboard). The fraud colour only on fraud classes."""
    return f"""
.c-text {{ fill: var({v}text); }} .c-muted {{ fill: var({v}muted); }} .c-grid {{ stroke: var({v}grid); stroke-width: 1; }}
.c-axis {{ stroke: var({v}muted); stroke-width: 1.5; }} .c-limit {{ stroke: var({v}text); stroke-width: 2; stroke-dasharray: 5 4; }}
.c-primary {{ fill: var({v}model); }} .c-second {{ fill: var({v}rule); }} .c-hl {{ fill: var({v}highlight); }} .c-ok {{ fill: var({v}ok); }}
.c-fraud {{ fill: var({v}fraud); }} .c-fraud-stroke {{ stroke: var({v}fraud); }} .c-alarm {{ fill: var({v}highlight); }}
.c-hollow {{ fill: var({v}card); stroke: var({v}highlight); stroke-width: 2.5; }}
.c-alarm-text {{ fill: var({v}text); }} .c-ci {{ stroke-width: 3; }} .c-ok-stroke {{ stroke: var({v}ok); }} .c-alarm-stroke {{ stroke: var({v}highlight); }}
.c-line-model {{ stroke: var({v}model); }} .c-line-rule {{ stroke: var({v}rule); stroke-dasharray: 7 4; }}
.c-cell {{ fill: var({v}glass-strong); stroke: var({v}line); stroke-width: 1; }}
.c-cell-ok {{ stroke: var({v}ok); stroke-width: 2; }} .c-cell-hl {{ stroke: var({v}highlight); stroke-width: 2; }}
.c-cell-fraud {{ fill: var({v}fraud); stroke: var({v}fraud); stroke-width: 2; }}
.c-num-ok {{ fill: var({v}text); }} .c-num-fraud, .c-lab-fraud {{ fill: var({v}on-fraud); }} .c-num-hl {{ fill: var({v}text); }} .c-num-plain {{ fill: var({v}text); }}
"""

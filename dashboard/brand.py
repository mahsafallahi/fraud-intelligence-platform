"""Brand palette, glossary and contrast pairs, shared by the dashboard and the static showcase site.

Infroad brand palette (used with permission): primary #4361FF; the brand gradient only as the
4 px line under a page title, never for data or status. Red/amber/green are status colours
only. Kept free of Streamlit so the site generator can import it.
"""

STATUSES = ("ok", "warning", "alarm")

GLOSSARY = {
    "fa": {"alert": "هشدار", "warning": "اخطار", "alarm": "زنگ خطر"},
    "ar": {"alert": "تنبيه", "warning": "تحذير", "alarm": "إنذار"},
    "en": {"alert": "alert", "warning": "warning", "alarm": "alarm"},
}

BRAND_GRADIENT = ("#FF5B7A", "#7B3FE4", "#4361FF")      # right -> left

PALETTE = {
    "light": {"page": "#E7E9F6", "card": "#F0F2FA", "raised": "#F0F2FA", "line": "#D3D6EA",
              "text": "#0B0F2B", "muted": "#5A6083", "primary": "#4361FF", "on_primary": "#FFFFFF",
              "ok": "#0B7A4B", "warning": "#A15C00", "alarm": "#C0262D", "on_status": "#FFFFFF"},
    "dark": {"page": "#0B0F2B", "card": "#1B2150", "raised": "#232A62", "line": "#2F3778",
             "text": "#F0F2FA", "muted": "#AEB3D9", "primary": "#7B8FFF", "on_primary": "#0B0F2B",
             "ok": "#5FD3A0", "warning": "#F5B85C", "alarm": "#FF8C8C", "on_status": "#0B0F2B"},
}

# Colour pairs that appear as text on a background, checked at >= 4.5:1 by the tests.
TEXT_PAIRS = (
    [(fg, bg) for fg in ("text", "muted") for bg in ("page", "card", "raised")]
    + [("on_primary", "primary")] + [("on_status", s) for s in STATUSES]
)


def luminance(hex_colour: str) -> float:
    rgb = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio of two colours."""
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)

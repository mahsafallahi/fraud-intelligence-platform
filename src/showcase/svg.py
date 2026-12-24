"""Static SVG charts for the showcase site, written by hand (no chart library, no JavaScript).

Colours are CSS classes (fill/stroke from the page's CSS variables), so every chart follows
the light or dark theme. Axes and numbers read left to right in every language; labels
are in the page language. All numbers use Latin digits.
"""

from html import escape

WIDTH = 720
LABEL_W = 250
RIGHT_PAD = 70


def _text(x, y, s, cls="c-text", anchor="start", size=13, weight=400):
    return (f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}" text-anchor="{anchor}" font-size="{size}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def _svg(height: int, title: str, body: list[str]) -> str:
    return (f'<svg class="chart" viewBox="0 0 {WIDTH} {height}" width="100%" role="img" direction="ltr" '
            f'xmlns="http://www.w3.org/2000/svg" aria-label="{escape(title, quote=True)}">'
            f"<title>{escape(title)}</title>" + "".join(body) + "</svg>")


def _legend(y, items) -> list[str]:
    out, x = [], LABEL_W
    for name, cls in items:
        out.append(f'<rect x="{x}" y="{y - 10}" width="12" height="12" rx="2" class="{cls}"/>')
        out.append(_text(x + 18, y, name, size=12))
        x += 30 + 7.5 * len(name)
    return out


def hbars(title: str, rows: list[tuple[str, list[float]]], series: list[tuple[str, str]], fmt, x_max=1.0,
          ticks=(0, 0.25, 0.5, 0.75, 1.0), tick_fmt=lambda v: f"{100 * v:.0f}%", row_classes=None) -> str:
    """Horizontal bars: rows of (label, one value per series); series = [(name, css class)].
    row_classes (optional) gives each row its own class per series (e.g. attacks in the fraud colour)."""
    bar_h, gap = 16, 14
    group_h = len(series) * bar_h + gap
    top = 10
    plot_w = WIDTH - LABEL_W - RIGHT_PAD
    height = top + len(rows) * group_h + 60
    x = lambda v: LABEL_W + plot_w * v / x_max  # noqa: E731
    body = []
    for t in ticks:
        body.append(f'<line x1="{x(t):.1f}" x2="{x(t):.1f}" y1="{top}" y2="{top + len(rows) * group_h}" class="c-grid"/>')
        body.append(_text(x(t), top + len(rows) * group_h + 16, tick_fmt(t), "c-muted", "middle", 11))
    for i, (label, values) in enumerate(rows):
        y0 = top + i * group_h
        body.append(_text(LABEL_W - 10, y0 + len(series) * bar_h / 2 + 4, label, anchor="end"))
        for j, ((_, cls), v) in enumerate(zip(series, values)):
            cls = row_classes[i][j] if row_classes else cls
            y = y0 + j * bar_h
            body.append(f'<rect x="{LABEL_W}" y="{y + 2}" width="{max(plot_w * v / x_max, 0):.1f}" height="{bar_h - 4}" '
                        f'rx="3" class="{cls}"/>')
            body.append(_text(x(v) + 6, y + bar_h - 4, fmt(v), "c-text", "start", 11))
    if len(series) > 1:
        body += _legend(height - 14, series)
    return _svg(height, title, body)


def forest(title: str, rows: list[tuple[str, float, float, float, bool]], limit: float, limit_label: str,
           status_labels: tuple[str, str], x_min=-0.10, x_max=0.06) -> str:
    """Point and 95% interval per decision, a zero line and the dashed promotion limit."""
    row_h, top = 34, 14
    plot_w = WIDTH - LABEL_W - RIGHT_PAD - 40
    height = top + len(rows) * row_h + 50
    x = lambda v: LABEL_W + plot_w * (v - x_min) / (x_max - x_min)  # noqa: E731
    bottom = top + len(rows) * row_h
    body = []
    for t in (-0.10, -0.08, -0.06, -0.04, -0.02, 0.0, 0.02, 0.04, 0.06):
        if x_min <= t <= x_max:
            body.append(f'<line x1="{x(t):.1f}" x2="{x(t):.1f}" y1="{top}" y2="{bottom}" class="c-grid"/>')
            body.append(_text(x(t), bottom + 16, f"{t:+.2f}" if t else "0", "c-muted", "middle", 11))
    body.append(f'<line x1="{x(0):.1f}" x2="{x(0):.1f}" y1="{top}" y2="{bottom}" class="c-axis"/>')
    body.append(f'<line x1="{x(limit):.1f}" x2="{x(limit):.1f}" y1="{top - 6}" y2="{bottom}" class="c-limit"/>')
    body.append(_text(x(limit), bottom + 32, limit_label, "c-alarm-text", "middle", 11))
    for i, (label, diff, low, high, promoted) in enumerate(rows):
        y = top + i * row_h + row_h / 2
        cls = "c-ok" if promoted else "c-alarm"
        body.append(_text(LABEL_W - 10, y + 4, label, anchor="end", size=12))
        body.append(f'<line x1="{x(low):.1f}" x2="{x(high):.1f}" y1="{y:.1f}" y2="{y:.1f}" class="c-ci {cls}-stroke"/>')
        body.append(f'<circle cx="{x(diff):.1f}" cy="{y:.1f}" r="5" class="{cls}"/>')
        body.append(_text(x(x_max) + 8, y + 4, status_labels[0] if promoted else status_labels[1], "c-text", "start", 11))
    return _svg(height, title, body)

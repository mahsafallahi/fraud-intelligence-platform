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


def _legend_rows(items, start=LABEL_W) -> list[list[tuple[str, str, float]]]:
    """Legend items laid out left to right, wrapping to a new row when the next would overflow."""
    rows, x = [[]], start
    for name, cls in items:
        w = 30 + 7.5 * len(name)
        if rows[-1] and x + w > WIDTH - 10:
            rows.append([])
            x = start
        rows[-1].append((name, cls, x))
        x += w
    return rows


def _legend(y, items) -> list[str]:
    out = []
    for r, row in enumerate(_legend_rows(items)):
        for name, cls, x in row:
            yy = y + 20 * r
            out.append(f'<rect x="{x}" y="{yy - 10}" width="12" height="12" rx="2" class="{cls}"/>')
            out.append(_text(x + 18, yy, name, size=12))
    return out


def hbars(title: str, rows: list[tuple[str, list[float]]], series: list[tuple[str, str]], fmt, x_max=1.0,
          ticks=(0, 0.25, 0.5, 0.75, 1.0), tick_fmt=lambda v: f"{100 * v:.0f}%", row_classes=None) -> str:
    """Horizontal bars: rows of (label, one value per series); series = [(name, css class)].
    row_classes (optional) gives each row its own class per series (e.g. attacks in the fraud colour)."""
    bar_h, gap = 16, 14
    group_h = len(series) * bar_h + gap
    top = 10
    plot_w = WIDTH - LABEL_W - RIGHT_PAD
    extra = 20 * (len(_legend_rows(series)) - 1) if len(series) > 1 else 0
    height = top + len(rows) * group_h + 60 + extra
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
        body += _legend(height - 14 - extra, series)
    return _svg(height, title, body)


def forest(title: str, rows: list[tuple[str, float, float, float, bool]], limit: float, limit_label: str,
           status_labels: tuple[str, str], x_min=-0.10, x_max=0.06) -> str:
    """Point (filled = promoted, hollow = not) and 95% interval per decision, a zero line and the dashed promotion limit."""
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
        body.append(f'<circle cx="{x(diff):.1f}" cy="{y:.1f}" r="{5 if promoted else 6}" class="{'c-ok' if promoted else 'c-hollow'}"/>')
        body.append(_text(x(x_max) + 8, y + 4, status_labels[0] if promoted else status_labels[1], "c-text", "start", 11))
    return _svg(height, title, body)


def matrix(title: str, col_labels: tuple[str, str], row_labels: tuple[str, str],
           cells: list[tuple[str, str, str]], footer: list[tuple[str, str]]) -> str:
    """A 2x2 confusion matrix. cells = [(number, label, role)] in the order TP, FN, FP, TN, with role
    'ok' (fraud caught), 'fraud' (fraud missed), 'hl' (false alarm) or 'plain'; footer = [(name, value)]."""
    left, top, cw, ch, gap = 170, 34, 250, 92, 10
    body = []
    for j, label in enumerate(col_labels):
        body.append(_text(left + j * (cw + gap) + cw / 2, top - 12, label, "c-muted", "middle", 13))
    for i, label in enumerate(row_labels):
        body.append(_text(left - 12, top + i * (ch + gap) + ch / 2 + 5, label, "c-muted", "end", 13))
    for k, (value, label, role) in enumerate(cells):
        i, j = divmod(k, 2)
        x, y = left + j * (cw + gap), top + i * (ch + gap)
        body.append(f'<rect x="{x}" y="{y}" width="{cw}" height="{ch}" rx="14" class="c-cell c-cell-{role}"/>')
        body.append(_text(x + cw / 2, y + ch / 2 + 2, value, f"c-num-{role}", "middle", 26, 700))
        body.append(_text(x + cw / 2, y + ch / 2 + 26, label, "c-lab-fraud" if role == "fraud" else "c-muted", "middle", 12))
    y = top + 2 * ch + gap + 34
    x = left
    for name, value in footer:
        body.append(_text(x, y, f"{name} {value}", "c-text", "start", 14, 700))
        x += 34 + 8.2 * len(f"{name} {value}")
    return _svg(y + 16, title, body)


def lines(title: str, points: list[dict], series: list[tuple[str, str, str]], marker_x: float, marker_label: str,
          x_label: str, x_max: float = 40.0, marker_y: float | None = None) -> str:
    """Line chart over x = alerts per day; series = [(key in each point, name, css class)], y in 0..1;
    a dashed vertical marker (the frozen threshold) with its label."""
    left, top, plot_w, plot_h = 60, 16, WIDTH - 60 - 30, 250
    x = lambda v: left + plot_w * v / x_max  # noqa: E731
    y = lambda v: top + plot_h * (1 - v)  # noqa: E731
    body = []
    for t in (0, 0.25, 0.5, 0.75, 1.0):
        body.append(f'<line x1="{left}" x2="{left + plot_w}" y1="{y(t):.1f}" y2="{y(t):.1f}" class="c-grid"/>')
        body.append(_text(left - 8, y(t) + 4, f"{100 * t:.0f}%", "c-muted", "end", 11))
    for t in range(0, int(x_max) + 1, 5):
        body.append(_text(x(t), top + plot_h + 18, f"{t}", "c-muted", "middle", 11))
    body.append(_text(left + plot_w / 2, top + plot_h + 38, x_label, "c-muted", "middle", 12))
    body.append(f'<line x1="{left}" x2="{left + plot_w}" y1="{y(0):.1f}" y2="{y(0):.1f}" class="c-axis"/>')
    for key, _, cls in series:
        pts = " ".join(f"{x(p['alerts_per_day']):.1f},{y(p[key]):.1f}" for p in points if p["alerts_per_day"] <= x_max)
        body.append(f'<polyline points="{pts}" fill="none" class="{cls}" stroke-width="2.5"/>')
    body.append(f'<line x1="{x(marker_x):.1f}" x2="{x(marker_x):.1f}" y1="{top}" y2="{y(0):.1f}" class="c-limit"/>')
    if marker_y is not None:
        body.append(f'<circle cx="{x(marker_x):.1f}" cy="{y(marker_y):.1f}" r="5" class="c-primary"/>')
    body.append(_text(x(marker_x) + 8, y(0.12), marker_label, "c-text", "start", 12, 700))
    out = []
    lx = left
    for _, name, cls in series:
        out.append(f'<line x1="{lx}" x2="{lx + 22}" y1="{top + plot_h + 58}" y2="{top + plot_h + 58}" class="{cls}" stroke-width="2.5"/>')
        out.append(_text(lx + 28, top + plot_h + 62, name, "c-text", "start", 12))
        lx += 60 + 7.5 * len(name)
    return _svg(top + plot_h + 74, title, body + out)

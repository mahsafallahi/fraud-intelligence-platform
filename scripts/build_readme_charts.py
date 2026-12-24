"""PNG charts for the README (Phase 9 D3), light mode, from src/showcase/theme.json.

    .venv/Scripts/python.exe scripts/build_readme_charts.py          # writes docs/img/*.png

Numbers come only from src/showcase/charts.py (each checked against its source document by
tests/test_charts.py). Fonts: the bundled Lato only (the README is English), loaded from
dashboard/static/fonts/lato/ so no system font is used. matplotlib (already in
requirements-dev.txt); PNG metadata without a software/version stamp, so a rebuild with the
same library versions gives the same files.
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402,F401
from matplotlib import font_manager  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

from dashboard.brand import PALETTE, THEME  # noqa: E402
from src.showcase import charts as CH  # noqa: E402

OUT = PROJECT_ROOT / "docs" / "img"
LATO = PROJECT_ROOT / "dashboard" / "static" / "fonts" / "lato"
P, T = PALETTE["light"], THEME["light"]
DPI = 150


def setup_fonts() -> None:
    for f in ("Lato-Regular.ttf", "Lato-Bold.ttf"):
        font_manager.fontManager.addfont(str(LATO / f))
    plt.rcParams.update({"font.family": "Lato", "font.size": 11, "text.color": P["text"],
                         "axes.labelcolor": P["muted"], "xtick.color": P["muted"], "ytick.color": P["muted"],
                         "axes.edgecolor": P["line"], "svg.fonttype": "none"})


def figure(w: float, h: float, title: str, subtitle: str):
    fig = plt.figure(figsize=(w, h), dpi=DPI, facecolor=P["page"])
    fig.text(0.04, 0.95, title, fontsize=15, fontweight="bold", va="top", color=P["text"])
    fig.text(0.04, 0.95 - 0.32 / h, subtitle, fontsize=10.5, va="top", color=P["muted"])
    return fig


def save(fig, name: str) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    fig.savefig(path, facecolor=fig.get_facecolor(), metadata={"Software": None})
    plt.close(fig)
    return path


def confusion_png() -> Path:
    c = CH.confusion()
    fig = figure(7.2, 4.6, "What the fraud alerts caught (test quarter)",
                 "Frozen threshold, applied unchanged. Derived from published counts, not a new evaluation.")
    ax = fig.add_axes([0.24, 0.15, 0.72, 0.58])
    ax.set_xlim(0, 2)
    ax.set_ylim(0, 2)
    ax.axis("off")
    cells = [(0, 1, c["tp"], "fraud caught", P["ok"], P["ok"]), (1, 1, c["fn"], "fraud missed", P["fraud"], P["fraud"]),
             (0, 0, c["fp"], "false alerts", P["highlight"], P["text"]), (1, 0, c["tn"], "legitimate, no alert", P["line"], P["text"])]
    for x, y, value, label, edge, ink in cells:
        ax.add_patch(FancyBboxPatch((x + 0.04, y + 0.05), 0.92, 0.9, boxstyle="round,pad=0,rounding_size=0.08",
                                    facecolor=T["card"], edgecolor=edge, linewidth=2))
        ax.text(x + 0.5, y + 0.56, f"{value:,}", ha="center", va="center", fontsize=22, fontweight="bold", color=ink)
        ax.text(x + 0.5, y + 0.28, label, ha="center", va="center", fontsize=10.5, color=P["muted"])
    for x, label in ((0.5, "Alerted"), (1.5, "Not alerted")):
        ax.text(x, 2.07, label, ha="center", va="bottom", fontsize=11, color=P["muted"])
    for y, label in ((1.5, "Actual fraud"), (0.5, "Legitimate")):
        ax.text(-0.06, y, label, ha="right", va="center", fontsize=11, color=P["muted"])
    fig.text(0.24, 0.05, f"Precision {c['precision']:.3f}    Recall {c['recall']:.3f}    F1 {c['f1']:.3f}",
             fontsize=12, fontweight="bold", color=P["text"])
    return save(fig, "confusion_matrix.png")


def curve_png() -> Path:
    c = CH.threshold_curve()
    f = c["frozen"]
    fig = figure(7.2, 4.4, "More alerts per day catch more fraud (validation only)",
                 f"Validation {c['period']}; the dashed line is the threshold frozen on validation.")
    ax = fig.add_axes([0.1, 0.17, 0.86, 0.6], facecolor=T["card"])
    xs = [p["alerts_per_day"] for p in c["points"]]
    ax.plot(xs, [p["recall"] for p in c["points"]], color=P["model"], linewidth=2.2, label="Recall (share of fraud caught)")
    ax.plot(xs, [p["dollar_recall"] for p in c["points"]], color=P["rule"], linewidth=2.2, linestyle=(0, (6, 3)),
            label="Dollar recall (share of fraud money caught)")
    ax.axvline(f["alerts_per_day"], color=P["text"], linewidth=1.4, linestyle=(0, (4, 3)))
    ax.plot([f["alerts_per_day"]], [f["recall"]], "o", color=P["model"], markersize=6)
    ax.annotate(f"Frozen threshold: {f['alerts']:,} alerts, {f['fraud_caught']} caught, recall {f['recall']:.3f}",
                (f["alerts_per_day"], 0.45), xytext=(8, 0), textcoords="offset points", fontsize=10.5,
                fontweight="bold", color=P["text"], va="center")
    ax.set_xlim(0, 40)
    ax.set_ylim(0, 1.02)
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.set_xlabel("Alerts per day")
    ax.grid(True, color=P["text"], alpha=T["grid_alpha"], linewidth=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(loc="lower right", bbox_to_anchor=(1.0, 0.02), frameon=False, fontsize=10)
    return save(fig, "threshold_curve.png")


FEATURE_LABELS = {"amt": "Amount", "category": "Merchant category", "amt_vs_card_median": "Amount vs card's usual amount",
                  "hour": "Hour of day", "secs_since_prev": "Time since previous payment", "is_night": "Night (22 to 3)",
                  "card_txn_24h": "Card payments in 24 h", "age_band": "Age band"}


def shap_png() -> Path:
    fig = figure(7.2, 4.4, "What drives the score (global SHAP, validation)",
                 "Share of mean absolute SHAP over all validation rows; published shares, not recomputed.")
    ax = fig.add_axes([0.36, 0.08, 0.56, 0.7], facecolor=P["page"])
    labels = [FEATURE_LABELS[f] for f, _ in CH.SHAP][::-1]
    values = [v for _, v in CH.SHAP][::-1]
    colours = [P["model"] if i >= len(values) - 2 else P["highlight"] for i in range(len(values))]
    ax.barh(labels, values, color=colours, height=0.62)
    for i, v in enumerate(values):
        ax.text(v + 0.4, i, f"{v:.1f}%", va="center", fontsize=10.5, color=P["text"])
    ax.set_xlim(0, 32)
    ax.xaxis.set_visible(False)
    for side in ("top", "right", "bottom"):
        ax.spines[side].set_visible(False)
    ax.tick_params(axis="y", length=0, labelsize=10.5, labelcolor=P["text"])
    return save(fig, "shap_importance.png")


BUILDERS = [confusion_png, curve_png, shap_png]


def main() -> int:
    setup_fonts()
    for build in BUILDERS:
        print(build().relative_to(PROJECT_ROOT).as_posix())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

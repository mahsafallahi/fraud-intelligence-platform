"""Build the static showcase site into site/ (Phase 8, step D). Nothing is published by this script.

    .venv/Scripts/python.exe scripts/build_site.py
    .venv/Scripts/python.exe -m http.server 8000 --bind 127.0.0.1 --directory site     # local preview

Enabling GitHub Pages is the owner's step (docs/site.md).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.showcase.render import PROJECT_ROOT, build  # noqa: E402


def main() -> int:
    files = build(PROJECT_ROOT / "site")
    print(f"{len(files)} files in site/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

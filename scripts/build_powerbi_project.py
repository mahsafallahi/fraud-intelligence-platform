"""Write the Power BI Project (PBIP, text files) into powerbi/ (Phase 8, item 3).

    .venv/Scripts/python.exe scripts/build_powerbi_project.py

Generated as text by src/analyst/pbip.py; Power BI Desktop was not installed, so the project
has not been opened (docs/powerbi_report.md: how to open and check it).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.analyst.pbip import write  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    files = write(PROJECT_ROOT / "powerbi")
    print(f"{len(files)} files in powerbi/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

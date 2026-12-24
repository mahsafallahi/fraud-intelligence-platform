"""Phase 8 decision dashboard (Streamlit). Run from the project root:

    .venv/Scripts/python.exe -m streamlit run dashboard/app.py

Pages (?page=): overview (the test quarter at a glance, the default), queue (analyst alert queue), whatif (review capacity and cost), fairness
(groups, card-bootstrap intervals), monitoring (replay alarms and promotion decisions).
Language (?lang=fa|en|ar, Persian by default) and theme (?theme=system|light|dark) are
switched at the top of every page. Data: local replay outputs (dashboard/data.py).
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dashboard import ui  # noqa: E402
from dashboard.views import fairness, monitoring, overview, queue, whatif  # noqa: E402

VIEWS = {"overview": overview.render, "queue": queue.render, "whatif": whatif.render, "fairness": fairness.render, "monitoring": monitoring.render}

ui.setup(ui.t("app.title"))
VIEWS[ui.page()]()

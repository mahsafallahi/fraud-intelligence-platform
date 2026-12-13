"""The Phase 8 replay of the test quarter, one simulated day per DAG run (Phase 9, step B2).

Design: docs/phase9_design.md §9. Schedule: a data-interval timetable over
2020-10-01..2020-12-31 with catch-up, so Airflow creates one run per day of the quarter;
the run for D processes day D (data_interval_start). One run at a time and one task at a
time: each day depends on the previous day's state (the engine's checkpoint and the
challengers in cli_state.json). Paused at creation, like every DAG here.

Retraining and promotion are NOT separate tasks: they stay events inside the engine at
their pre-registered simulated dates (2020-10-15, 2020-11-15, 2020-12-15 for the primary
run), so run_day on those dates runs them.

Tasks per run:
- check_prereg: the pre-registration's SHA-256 equals the pinned value (fails fast);
- run_day: the primary run (14-day labels, retraining, shadow, promotion) into
  data/replay/airflow-primary/;
- run_day_champion: model F alone (no retraining or decisions) into
  data/replay/airflow-primary-champion/; stop condition S4 (exactly 969 alerts) is
  checked by the engine on the last day;
- check_day: both checkpoints are D and D has champion rows.
Each calls `python -m src.replay.cli` with /opt/replay-venv's interpreter and an
allow-listed environment (src/pipeline/replay_task.py). Order, state, pre-registration
and stop-condition errors fail at once (AirflowFailException); a crash is retried once.
"""

from datetime import timedelta

import pendulum
from airflow.sdk import dag, task
from airflow.timetables.interval import CronDataIntervalTimetable

RUN = "primary"
OUT = "airflow-primary"
OUT_CHAMPION = "airflow-primary-champion"


@dag(
    dag_id="replay_daily",
    schedule=CronDataIntervalTimetable("@daily", timezone="UTC"),
    start_date=pendulum.datetime(2020, 10, 1, tz="UTC"),
    end_date=pendulum.datetime(2020, 12, 31, tz="UTC"),
    catchup=True,
    max_active_runs=1,
    max_active_tasks=1,
    default_args={
        "retries": 1,
        "retry_delay": timedelta(minutes=1),
    },
    tags=["replay", "phase9"],
)
def replay_daily():
    @task(retries=0)
    def check_prereg() -> dict:
        from airflow.sdk.exceptions import AirflowFailException

        from src.pipeline.replay_task import run_cli

        return run_cli(["check-prereg"], fail_with=AirflowFailException)

    @task
    def run_day(data_interval_start=None) -> dict:
        from airflow.sdk.exceptions import AirflowFailException

        from src.pipeline.replay_task import run_cli

        day = data_interval_start.date().isoformat()
        return run_cli(["run-day", "--run", RUN, "--date", day, "--out", OUT], fail_with=AirflowFailException)

    @task
    def run_day_champion(data_interval_start=None) -> dict:
        from airflow.sdk.exceptions import AirflowFailException

        from src.pipeline.replay_task import run_cli

        day = data_interval_start.date().isoformat()
        return run_cli(["run-day", "--run", RUN, "--date", day, "--out", OUT_CHAMPION, "--champion-only"],
                       fail_with=AirflowFailException)

    @task(retries=0)
    def check_day(data_interval_start=None) -> dict:
        from airflow.sdk.exceptions import AirflowFailException

        from src.pipeline.replay_task import run_cli

        day = data_interval_start.date().isoformat()
        return {out: run_cli(["check-day", "--out", out, "--date", day], fail_with=AirflowFailException)
                for out in (OUT, OUT_CHAMPION)}

    check_prereg() >> run_day() >> run_day_champion() >> check_day()


replay_daily()

"""Phase 8 parameters as one typed object (values pre-registered in src/replay/preregistration.json).

Code never hard-codes a threshold: the replay, monitoring and promotion read a
Config. from_prereg() builds it from the pre-registration file; tests build small
Configs directly. The defaults below are the pre-registered values (§14 of
docs/phase8_design.md) and a test checks that the JSON file says the same.
"""

from dataclasses import dataclass, field, replace

import pandas as pd


@dataclass(frozen=True)
class Alarms:
    score_psi_7d_alarm: float = 0.02
    score_psi_7d_warning: float = 0.01
    score_psi_daily_info: float = 0.10
    f1_psi_7d_warning: float = 0.02
    f2_psi_7d_warning: float = 0.10
    workload_7d_mean_max: float = 21.0
    backlog_max: int = 100
    calibration_window_days: int = 28
    calibration_oe_low: float = 0.67
    calibration_oe_high: float = 1.5
    recall_window_days: int = 28
    recall_upper_min: float = 0.70


@dataclass(frozen=True)
class Retraining:
    dates: tuple = ("2020-10-15", "2020-11-15")
    window_days: int = 28
    gap_days: int = 7
    alerts_per_day: float = 1000 / 85          # F's validation rate
    k: int = 329                               # round(1000 / 85 * 28)
    weak_drill_days: int = 30                  # worse-model drill: last 30 days of L only
    seed: int = 42


@dataclass(frozen=True)
class Promotion:
    recall_diff_lower_min: float = -0.03
    dollar_recall_diff_lower_min: float = -0.03
    alerts_per_day_max: float = 12.0
    gender_gap_growth_max: float = 0.05
    n_boot: int = 500
    seed: int = 42
    parity_rows: int = 3000


@dataclass(frozen=True)
class Config:
    run: str = "primary"
    label_delay_days: int = 14
    start: str = "2020-10-01 00:00:00"
    end: str = "2020-12-31 23:59:59"
    capacity_per_day: int = 12
    champion_bundle_id: str = "be26ca8810f6215e0b24875f80ed063287062e039c2222eda09be08bc426dae9"
    champion_threshold: float = 0.2940968658100669
    expected_champion_alerts: int | None = 969
    decision_dates: tuple = ("2020-11-15", "2020-12-15")
    equality_days: tuple = ("2020-10-01", "2020-11-15", "2020-12-31")
    alarms: Alarms = field(default_factory=Alarms)
    retraining: Retraining = field(default_factory=Retraining)
    promotion: Promotion = field(default_factory=Promotion)

    @property
    def label_delay(self) -> pd.Timedelta:
        return pd.Timedelta(days=self.label_delay_days)

    def with_window(self, start, end, expected_champion_alerts=None, **kwargs) -> "Config":
        """A copy for another window (e.g. the validation dry check)."""
        return replace(self, start=str(pd.Timestamp(start)), end=str(pd.Timestamp(end)),
                       expected_champion_alerts=expected_champion_alerts, **kwargs)


def from_prereg(prereg: dict, run: str = "primary") -> Config:
    """The Config of one pre-registered run ('primary' or 'sensitivity')."""
    r = prereg["runs"][run]
    return Config(
        run=run, label_delay_days=int(r["label_delay_days"]),
        start=prereg["replay"]["start"], end=prereg["replay"]["end"],
        capacity_per_day=int(prereg["capacity_per_day"]),
        champion_bundle_id=prereg["champion"]["bundle_id"],
        champion_threshold=float(prereg["champion"]["threshold"]),
        expected_champion_alerts=int(prereg["replay"]["expected_champion_alerts"]),
        decision_dates=tuple(r["decision_dates"]),
        equality_days=tuple(prereg["replay"]["equality_days"]),
        alarms=Alarms(**prereg["alarms"]),
        retraining=Retraining(**{**prereg["retraining"], "dates": tuple(prereg["retraining"]["dates"])}),
        promotion=Promotion(**prereg["promotion"]),
    )

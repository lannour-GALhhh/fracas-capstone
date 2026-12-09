"""Measure how many hours before a recorded flood the model first flagged it (lead time).

For each flood event, every hour in the lookback window is scored through the production
engine twice: with a perfect forecast (archived future rain fills the forecast inputs, an upper
bound) and observed-only (the future is hidden, a lower bound). Real operation sits between.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from datetime import timedelta

from barangays.services import dominant_susceptibility_by_barangay
from flood_events.models import FloodEvent
from risk_score.constants import RiskCategory

from .engine import RiskEngine
from .hindcast import MANILA, HindcastError, fetch_archive, hindcast_score

DEFAULT_LOOKBACK_HOURS = 24
MODES = ("perfect_forecast", "observed_only")
LEVELS = (RiskCategory.HIGH, RiskCategory.CRITICAL)
LEAD_TARGETS_H = (1, 2, 4)
_RANK = {RiskCategory.LOW: 0, RiskCategory.MEDIUM: 1, RiskCategory.HIGH: 2, RiskCategory.CRITICAL: 3}


@dataclass
class LeadOutcome:
    event: FloodEvent
    # leads[mode][level] = hours before the event of the first flagged hour; None = never flagged
    leads: dict[str, dict[str, float | None]] = field(default_factory=dict)
    error: str | None = None


@dataclass
class LeadTimeReport:
    outcomes: list[LeadOutcome]
    lookback_hours: int

    @property
    def evaluated(self) -> list[LeadOutcome]:
        return [o for o in self.outcomes if o.error is None]

    def summary(self, mode: str, level: RiskCategory) -> dict:
        """Detection share, median/p10 lead, and the share of events flagged >= each target."""
        n = len(self.evaluated)
        leads = [o.leads[mode][level.value] for o in self.evaluated]
        found = sorted(x for x in leads if x is not None)
        return {
            "n": n,
            "detected": len(found),
            "median_h": statistics.median(found) if found else None,
            # p10 of detected events: 90% of them were flagged at least this early.
            "p10_h": found[int(0.1 * (len(found) - 1))] if found else None,
            "share_at_least": {t: (sum(x >= t for x in found) / n if n else None) for t in LEAD_TARGETS_H},
        }


def _first_flag_lead(hours, scores, event_hour, level: RiskCategory) -> float | None:
    for hour, category in zip(hours, scores):
        if _RANK[category] >= _RANK[level]:
            return (event_hour - hour).total_seconds() / 3600
    return None


def _score_hours(barangay, hours, data, susceptibility, engine, *, hide_future: bool) -> list[RiskCategory]:
    times = data.get("hourly", {}).get("time", [])
    precip = data.get("hourly", {}).get("precipitation", [])
    categories = []
    for hour in hours:
        key = hour.strftime("%Y-%m-%dT%H")
        idx = next((i for i, t in enumerate(times) if t.startswith(key)), None)
        if idx is None:
            raise HindcastError(f"Hour {key} not in archive data.")
        end = idx + 1 if hide_future else len(times)
        view = {"hourly": {"time": times[:end], "precipitation": precip[:end]}}
        scored = hindcast_score(barangay, hour, susceptibility, fetcher=lambda *_a, d=view: d, engine=engine)
        categories.append(scored.category)
    return categories


def measure_lead_times(events=None, *, lookback_hours=DEFAULT_LOOKBACK_HOURS, fetcher=None) -> LeadTimeReport:
    susceptibility = dominant_susceptibility_by_barangay()
    engine = RiskEngine.from_active_config()
    fetch = fetcher or fetch_archive
    events = events if events is not None else FloodEvent.objects.select_related("barangay")

    outcomes = []
    for event in events:
        when = event.occurred_at.astimezone(MANILA).replace(minute=0, second=0, microsecond=0)
        hours = [when - timedelta(hours=k) for k in range(lookback_hours, -1, -1)]
        try:
            centroid = event.barangay.boundary.centroid
            data = fetch(centroid.y, centroid.x, when)
            leads = {}
            for mode in MODES:
                cats = _score_hours(
                    event.barangay, hours, data, susceptibility, engine, hide_future=mode == "observed_only"
                )
                leads[mode] = {lv.value: _first_flag_lead(hours, cats, when, lv) for lv in LEVELS}
            outcomes.append(LeadOutcome(event, leads))
        except HindcastError as exc:
            outcomes.append(LeadOutcome(event, error=str(exc)))
    return LeadTimeReport(outcomes, lookback_hours)

from datetime import datetime, timedelta

from django.contrib.gis.geos import MultiPolygon, Polygon
from django.test import TestCase

from barangays.models import Barangay
from flood_events.models import FloodEvent
from risk_score.constants import RiskCategory
from risk_score.services.hindcast import MANILA
from risk_score.services.lead_time import measure_lead_times


def storm(when, start_offset_h, mm=40.0, hours_before=48, hours_after=14):
    """Dry series except `mm`/hr from `start_offset_h` hours before `when` through the event hour."""
    base = when - timedelta(hours=hours_before)
    times, precip = [], []
    for h in range(hours_before + hours_after + 1):
        t = base + timedelta(hours=h)
        times.append(t.strftime("%Y-%m-%dT%H:%M"))
        precip.append(mm if when - timedelta(hours=start_offset_h) <= t <= when else 0.0)
    return {"hourly": {"time": times, "precipitation": precip}}


class LeadTimeTests(TestCase):
    def setUp(self):
        poly = Polygon(((0, 0), (0, 1), (1, 1), (1, 0), (0, 0)))
        self.b = Barangay.objects.create(name="Low", code="L1", province_code="P", boundary=MultiPolygon(poly))
        self.when = datetime(2024, 7, 15, 14, tzinfo=MANILA)
        FloodEvent.objects.create(barangay=self.b, occurred_at=self.when)

    def test_lead_is_non_negative_and_perfect_forecast_not_later_than_observed(self):
        data = storm(self.when.replace(tzinfo=None), start_offset_h=6)
        report = measure_lead_times(fetcher=lambda *_: data, lookback_hours=12)
        out = report.evaluated[0].leads
        for mode in out.values():
            for lead in mode.values():
                self.assertTrue(lead is None or lead >= 0)
        for level in ("high", "critical"):
            perfect, observed = out["perfect_forecast"][level], out["observed_only"][level]
            if observed is not None:
                self.assertIsNotNone(perfect)
                self.assertGreaterEqual(perfect, observed)

    def test_no_rain_is_never_flagged(self):
        data = storm(self.when.replace(tzinfo=None), start_offset_h=0, mm=0.0)
        report = measure_lead_times(fetcher=lambda *_: data, lookback_hours=6)
        s = report.summary("observed_only", RiskCategory.CRITICAL)
        self.assertEqual((s["n"], s["detected"], s["median_h"]), (1, 0, None))

    def test_missing_archive_hours_is_recorded_as_error(self):
        report = measure_lead_times(fetcher=lambda *_: {"hourly": {"time": [], "precipitation": []}})
        self.assertEqual(len(report.evaluated), 0)
        self.assertIsNotNone(report.outcomes[0].error)

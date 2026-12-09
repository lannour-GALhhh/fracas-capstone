"""Validate the risk model against recorded flood events: `python manage.py validate_model`."""

from django.core.management.base import BaseCommand

from risk_score.services.lead_time import LEAD_TARGETS_H, LEVELS, MODES, measure_lead_times
from risk_score.services.validation import validate

MODE_LABELS = {
    "perfect_forecast": "perfect forecast (upper bound)",
    "observed_only": "observed rain only (lower bound)",
}


class Command(BaseCommand):
    help = "Validate the risk model against recorded flood events via hindcasting."

    def add_arguments(self, parser):
        parser.add_argument("--lead-time", action="store_true", help="Also measure warning lead time per event.")
        parser.add_argument("--lookback", type=int, default=24, help="Hours before each event to scan (default 24).")

    def handle(self, *args, **options):
        report = validate()
        if not report.outcomes:
            self.stdout.write("No flood events recorded. Import some with load_flood_events.")
            return

        for o in report.outcomes:
            when = o.event.occurred_at.strftime("%Y-%m-%d %H:%M")
            name = o.event.barangay.name
            if o.error:
                self.stdout.write(self.style.WARNING(f"  skip  {name} @ {when}: {o.error}"))
            else:
                mark = self.style.SUCCESS("  HIT ") if o.hit else "  miss"
                self.stdout.write(f"{mark} {name} @ {when}: predicted {o.category} ({o.score})")

        evaluated = len(report.evaluated)
        self.stdout.write("")
        self.stdout.write(f"Evaluated {evaluated}/{len(report.outcomes)} event(s).")
        if report.recall is not None:
            self.stdout.write(self.style.SUCCESS(f"Detection rate (HIGH/CRITICAL): {report.recall:.0%}"))
            self.stdout.write(f"Mean predicted score: {report.mean_score:.1f}/100")

        if options["lead_time"]:
            self._lead_time(options["lookback"])

    def _lead_time(self, lookback):
        lead = measure_lead_times(lookback_hours=lookback)
        self.stdout.write("")
        self.stdout.write(f"Lead time (scanning {lookback}h before each event, n={len(lead.evaluated)}):")
        for mode in MODES:
            self.stdout.write(f"  {MODE_LABELS[mode]}")
            for level in LEVELS:
                s = lead.summary(mode, level)
                if not s["n"]:
                    continue
                median = "-" if s["median_h"] is None else f"{s['median_h']:.1f}h"
                shares = ", ".join(f">={t}h {s['share_at_least'][t]:.0%}" for t in LEAD_TARGETS_H)
                self.stdout.write(
                    f"    {level.value:<8} flagged {s['detected']}/{s['n']}, median lead {median}; {shares}"
                )

"""Admin system-ops endpoints: status report + manual pipeline / retention runs."""

from rest_framework.response import Response
from rest_framework.views import APIView

from audit.services import log_change
from users.permissions import IsAdmin

from .models import OperationalToggles
from .services import cron, ops


class SystemStatusView(APIView):
    """Full ops picture: readiness + ingestion + pipeline stages + cadence."""

    permission_classes = [IsAdmin]

    def get(self, request):
        return Response(ops.system_status())


class PipelineRunView(APIView):
    """Kick the ingest -> score -> evacuation pipeline off-cycle (async)."""

    permission_classes = [IsAdmin]

    def post(self, request):
        from risk_score.tasks import run_scoring_pipeline

        run_scoring_pipeline.delay()
        log_change(request.user, "System ops", action="pipeline_run")
        return Response({"detail": "Pipeline run queued."})


class RetentionRunView(APIView):
    """Run the retention cleanup off-cycle (async)."""

    permission_classes = [IsAdmin]

    def post(self, request):
        from monitoring.tasks import cleanup_old_data

        cleanup_old_data.delay()
        log_change(request.user, "System ops", action="retention_run")
        return Response({"detail": "Retention cleanup queued."})


class ScheduledJobsPauseView(APIView):
    """Pause / resume scheduled jobs. Body: {"paused_jobs": [names]} — the full new paused set.

    A paused job skips its Beat / external-cron runs (a run already in progress finishes). Manual
    "Run now" actions still work, so an admin can catch up before resuming.
    """

    permission_classes = [IsAdmin]

    def patch(self, request):
        names = request.data.get("paused_jobs")
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            return Response({"paused_jobs": ["Must be a list of job names."]}, status=400)
        unknown = sorted(set(names) - set(cron.JOBS))
        if unknown:
            return Response({"paused_jobs": [f"Unknown job(s): {', '.join(unknown)}."]}, status=400)

        toggles = OperationalToggles.get_solo()
        before = sorted(toggles.paused_jobs)
        after = [name for name in cron.JOBS if name in set(names)]  # registry order, deduplicated
        if set(after) != set(before):
            toggles.paused_jobs = after
            toggles.save()
            log_change(
                request.user, "System ops", action="jobs_paused", field="paused_jobs",
                old_value=", ".join(before) or "none", new_value=", ".join(after) or "none",
            )
        return Response({"paused_jobs": after})

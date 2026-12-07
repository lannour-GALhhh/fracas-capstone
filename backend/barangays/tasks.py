"""Background processing of admin-uploaded GIS layers."""

import logging
import shutil
from pathlib import Path

from billiard.exceptions import WorkerLostError
from celery import shared_task
from celery.signals import task_failure
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from .importers.archive import ArchiveError, extract_archive
from .importers.boundaries import BoundaryImportError, import_boundaries
from .importers.cancel import ImportCancelled
from .importers.streets import StreetDetectionError, detect_high_risk_streets
from .importers.susceptibility import SusceptibilityImportError, import_susceptibility
from .models import GisImport

logger = logging.getLogger(__name__)

EXPECTED_ERRORS = (ArchiveError, BoundaryImportError, SusceptibilityImportError, StreetDetectionError)
# cache_page key prefixes of the views that serve imported geometry.
GEOMETRY_CACHE_PATTERNS = ("*barangay_list*", "*barangay_public*", "*hazard_zone_list*")


def import_dir(import_id: int) -> Path:
    return Path(settings.GIS_IMPORT_DIR) / str(import_id)


def _invalidate_geometry_caches() -> None:
    delete_pattern = getattr(cache, "delete_pattern", None)  # django-redis only
    if delete_pattern:
        for pattern in GEOMETRY_CACHE_PATTERNS:
            delete_pattern(pattern)


def _cancel_check(import_id: int):
    """Raise ImportCancelled once the admin has cancelled job `import_id` (polled at importer checkpoints)."""

    def check() -> None:
        if GisImport.objects.filter(pk=import_id, status=GisImport.Status.CANCELLED).exists():
            raise ImportCancelled

    return check


def _run(job: GisImport, folder: Path) -> dict:
    check = _cancel_check(job.pk)
    if job.kind == GisImport.Kind.STREETS:
        return detect_high_risk_streets(check_cancelled=check)
    layer = extract_archive(folder / "upload.zip", folder / "extracted")
    check()
    if job.kind == GisImport.Kind.BOUNDARY:
        return import_boundaries(layer, check_cancelled=check)
    return import_susceptibility(layer, check_cancelled=check)


@shared_task
def process_gis_import(import_id: int) -> None:
    folder = import_dir(import_id)
    # Claim the job only if it is still pending: it may have been cancelled before a worker picked it up.
    claimed = GisImport.objects.filter(pk=import_id, status=GisImport.Status.PENDING).update(
        status=GisImport.Status.RUNNING
    )
    if not claimed:
        shutil.rmtree(folder, ignore_errors=True)
        return

    job = GisImport.objects.get(pk=import_id)
    result, message = {}, ""
    try:
        result = _run(job, folder)
        outcome = GisImport.Status.SUCCEEDED
    except ImportCancelled:
        logger.info("GIS import %s cancelled", import_id)
        return  # the cancel endpoint already recorded the status; the importer wrote nothing
    except EXPECTED_ERRORS as exc:
        outcome, message = GisImport.Status.FAILED, str(exc)
    except Exception as exc:
        logger.exception("GIS import %s crashed", import_id)
        outcome = GisImport.Status.FAILED
        message = f"Unexpected error while processing the file ({type(exc).__name__}: {exc})"[:500]
    finally:
        shutil.rmtree(folder, ignore_errors=True)

    finished = {"status": outcome, "result": result, "message": message, "finished_at": timezone.now()}
    if not GisImport.objects.filter(pk=import_id, status=GisImport.Status.RUNNING).update(**finished):
        # A cancel landed after the importer's last checkpoint. A failure stays cancelled, but data that
        # was already committed is live, so the record must say so.
        if outcome != GisImport.Status.SUCCEEDED:
            return
        finished["message"] = "Finished before the cancel took effect; the new data is in use."
        GisImport.objects.filter(pk=import_id).update(**finished)

    if outcome == GisImport.Status.SUCCEEDED and job.kind != GisImport.Kind.STREETS:
        _invalidate_geometry_caches()
        from risk_score.tasks import compute_risk_scores  # lazy: risk_score depends on barangays, not vice versa

        compute_risk_scores.delay()


WORKER_LOST_MESSAGE = (
    "The import was stopped because the server ran out of memory or the worker restarted. "
    "Try a smaller or simplified layer, or try again later."
)


@task_failure.connect(sender=process_gis_import)
def _mark_job_failed_on_worker_loss(sender=None, exception=None, args=None, **kwargs) -> None:
    """A SIGKILLed worker (e.g. OOM) never reaches the task's own error handling; without this the job
    would stay RUNNING forever and block new uploads. Runs in the worker's main process."""
    if not isinstance(exception, WorkerLostError) or not args:
        return
    import_id = args[0]
    GisImport.objects.filter(pk=import_id, status=GisImport.Status.RUNNING).update(
        status=GisImport.Status.FAILED, message=WORKER_LOST_MESSAGE, finished_at=timezone.now()
    )
    shutil.rmtree(import_dir(import_id), ignore_errors=True)

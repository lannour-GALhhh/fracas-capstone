"""Admin GIS upload: zip -> Celery task -> boundaries / susceptibility rows."""

import io
import json
import tempfile
import zipfile
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import GEOSGeometry
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from barangays.constants import UTM_51N
from barangays.models import Barangay, BarangaySusceptibility, GisImport

SQUARE = [(122.00, 6.90), (122.00, 6.91), (122.01, 6.91), (122.01, 6.90), (122.00, 6.90)]


def zip_of(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


def boundary_geojson(city_code="PH0907332"):
    return json.dumps({
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "properties": {"adm4_pcode": "PH0001", "adm4_name": "Test Brgy", "adm3_pcode": city_code, "area_sqkm": 1.2},
            "geometry": {"type": "Polygon", "coordinates": [SQUARE]},
        }],
    })


def flood_geojson():
    geom = GEOSGeometry(json.dumps({"type": "Polygon", "coordinates": [SQUARE]}), srid=4326)
    geom.transform(UTM_51N)
    return json.dumps({
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::32651"}},
        "features": [{
            "type": "Feature",
            "properties": {"Flood": 3, "susc_level": "High"},
            "geometry": json.loads(geom.geojson),
        }],
    })


class GisImportTestBase(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        override = override_settings(GIS_IMPORT_DIR=tmp.name, CELERY_TASK_ALWAYS_EAGER=True)
        override.enable()
        self.addCleanup(override.disable)
        patcher = patch("risk_score.tasks.compute_risk_scores.delay")
        self.rescore = patcher.start()
        self.addCleanup(patcher.stop)

        User = get_user_model()
        self.admin = User.objects.create_user(username="admin", password="x", is_staff=True)
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def _upload(self, kind, files, name="layer.zip"):
        return self.client.post(
            "/api/admin/gis-imports/",
            {"kind": kind, "file": SimpleUploadedFile(name, zip_of(files))},
            format="multipart",
        )


class GisImportApiTests(GisImportTestBase):
    def test_non_admin_is_forbidden(self):
        self.client.force_authenticate(get_user_model().objects.create_user(username="res", password="x"))
        self.assertEqual(self._upload("boundary", {"a.geojson": boundary_geojson()}).status_code, 403)

    def test_boundary_import_creates_barangay_and_rescores(self):
        resp = self._upload("boundary", {"nested/a.geojson": boundary_geojson()})
        self.assertEqual(resp.status_code, 202)
        job = GisImport.objects.get()
        self.assertEqual(job.status, "succeeded")
        self.assertEqual(job.result["created"], 1)
        self.assertEqual(Barangay.objects.get().name, "Test Brgy")
        self.rescore.assert_called_once()

    def test_reupload_updates_instead_of_duplicating(self):
        self._upload("boundary", {"a.geojson": boundary_geojson()})
        self._upload("boundary", {"a.geojson": boundary_geojson()})
        self.assertEqual(Barangay.objects.count(), 1)
        self.assertEqual(GisImport.objects.first().result["updated"], 1)

    def test_other_city_is_rejected(self):
        self._upload("boundary", {"a.geojson": boundary_geojson("PH9999999")})
        job = GisImport.objects.get()
        self.assertEqual(job.status, "failed")
        self.assertIn("No Zamboanga City barangays", job.message)

    def test_susceptibility_needs_boundaries_first(self):
        self._upload("susceptibility", {"f.geojson": flood_geojson()})
        self.assertEqual(GisImport.objects.get().status, "failed")

    def test_susceptibility_import_after_boundaries(self):
        self._upload("boundary", {"a.geojson": boundary_geojson()})
        self._upload("susceptibility", {"f.geojson": flood_geojson()})
        job = GisImport.objects.first()
        self.assertEqual(job.status, "succeeded", job.message)
        zone = BarangaySusceptibility.objects.get()
        self.assertEqual(zone.level, "high")

    def test_rejects_non_zip_and_bad_archive(self):
        resp = self.client.post(
            "/api/admin/gis-imports/",
            {"kind": "boundary", "file": SimpleUploadedFile("x.txt", b"hi")},
            format="multipart",
        )
        self.assertEqual(resp.status_code, 400)
        self._upload("boundary", {"readme.txt": "no layer"})
        self.assertEqual(GisImport.objects.get().status, "failed")

    def test_zip_slip_is_blocked(self):
        self._upload("boundary", {"../evil.geojson": boundary_geojson()})
        job = GisImport.objects.get()
        self.assertEqual(job.status, "failed")
        self.assertIn("unsafe", job.message)

    def test_list_and_detail(self):
        self._upload("boundary", {"a.geojson": boundary_geojson()})
        job = GisImport.objects.get()
        self.assertEqual(self.client.get("/api/admin/gis-imports/").json()[0]["id"], job.pk)
        self.assertEqual(self.client.get(f"/api/admin/gis-imports/{job.pk}/").json()["status"], "succeeded")

    def test_active_layers_report_upload_then_seed(self):
        empty = self.client.get("/api/admin/gis-imports/active/").json()
        self.assertEqual(empty, {"boundary": None, "susceptibility": None})

        self._upload("boundary", {"a.geojson": boundary_geojson()}, name="my_brgy.zip")
        active = self.client.get("/api/admin/gis-imports/active/").json()
        self.assertEqual(active["boundary"]["filename"], "my_brgy.zip")
        self.assertEqual(active["boundary"]["source"], "upload")
        self.assertEqual(active["boundary"]["records"], 1)
        self.assertIsNone(active["susceptibility"])

    def test_active_layer_falls_back_to_seed_when_loaded_without_upload(self):
        Barangay.objects.create(name="B", code="B1", province_code="PH0907332",
                                boundary=GEOSGeometry(json.dumps({"type": "MultiPolygon", "coordinates": [[SQUARE]]}), srid=4326))
        active = self.client.get("/api/admin/gis-imports/active/").json()
        self.assertEqual(active["boundary"]["source"], "seed")

    def test_detect_streets_runs_as_job_without_rescoring(self):
        with patch("barangays.tasks.detect_high_risk_streets", return_value={"streets": 3, "barangays": 2, "replaced": 0}):
            resp = self.client.post("/api/admin/gis-imports/detect-streets/")
        self.assertEqual(resp.status_code, 202)
        job = GisImport.objects.get()
        self.assertEqual((job.kind, job.status), ("streets", "succeeded"))
        self.assertEqual(job.result["streets"], 3)
        self.rescore.assert_not_called()

    def test_detect_streets_without_zones_fails_with_message(self):
        self.client.post("/api/admin/gis-imports/detect-streets/")
        job = GisImport.objects.get()
        self.assertEqual(job.status, "failed")
        self.assertIn("susceptibility", job.message)

    def test_streets_kind_cannot_be_uploaded(self):
        self.assertEqual(self._upload("streets", {"a.geojson": boundary_geojson()}).status_code, 400)


class GisImportCancelTests(GisImportTestBase):
    """Cancelling frees the slot for a new upload and leaves the layer in use untouched."""

    def _job(self, status=GisImport.Status.RUNNING, kind=GisImport.Kind.BOUNDARY):
        return GisImport.objects.create(kind=kind, status=status, filename="layer.zip", created_by=self.admin)

    def _cancel(self, job):
        return self.client.post(f"/api/admin/gis-imports/{job.pk}/cancel/")

    def test_cancel_running_job_frees_the_slot_for_a_new_upload(self):
        job = self._job()
        resp = self._cancel(job)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "cancelled")
        job.refresh_from_db()
        self.assertIsNotNone(job.finished_at)

        self.assertEqual(self._upload("boundary", {"a.geojson": boundary_geojson()}).status_code, 202)
        self.assertTrue(Barangay.objects.filter(code="PH0001").exists())

    def test_cannot_cancel_finished_job(self):
        self.assertEqual(self._cancel(self._job(status=GisImport.Status.SUCCEEDED)).status_code, 409)

    def test_non_admin_cannot_cancel(self):
        job = self._job()
        self.client.force_authenticate(get_user_model().objects.create_user(username="res", password="x"))
        self.assertEqual(self._cancel(job).status_code, 403)

    def test_worker_skips_job_cancelled_before_it_started(self):
        from barangays.tasks import process_gis_import

        job = self._job(status=GisImport.Status.CANCELLED)
        process_gis_import(job.pk)
        job.refresh_from_db()
        self.assertEqual(job.status, "cancelled")
        self.rescore.assert_not_called()

    def test_cancel_detected_mid_import_writes_nothing(self):
        """The admin cancels while the worker is processing: it stops at the next checkpoint."""
        from barangays.importers.archive import extract_archive

        def extract_then_get_cancelled(*args):
            layer = extract_archive(*args)
            GisImport.objects.update(status=GisImport.Status.CANCELLED)  # the cancel endpoint, from elsewhere
            return layer

        with patch("barangays.tasks.extract_archive", side_effect=extract_then_get_cancelled):
            self.assertEqual(self._upload("boundary", {"a.geojson": boundary_geojson()}).status_code, 202)
        self.assertEqual(GisImport.objects.get().status, "cancelled")
        self.assertFalse(Barangay.objects.exists())
        self.rescore.assert_not_called()

    def test_boundary_cancel_part_way_rolls_back_earlier_features(self):
        from pathlib import Path

        from barangays.importers.boundaries import import_boundaries
        from barangays.importers.cancel import ImportCancelled

        two = json.loads(boundary_geojson())
        second = json.loads(json.dumps(two["features"][0]))
        second["properties"].update(adm4_pcode="PH0002", adm4_name="Second")
        two["features"].append(second)
        calls = []

        def cancel_on_second_feature():
            calls.append(1)
            if len(calls) == 2:
                raise ImportCancelled

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "b.geojson"
            path.write_text(json.dumps(two))
            with self.assertRaises(ImportCancelled):
                import_boundaries(path, check_cancelled=cancel_on_second_feature)
        self.assertFalse(Barangay.objects.exists())

    def test_cancel_after_last_checkpoint_reports_the_applied_data(self):
        def finish_then_get_cancelled(**_kwargs):
            GisImport.objects.update(status=GisImport.Status.CANCELLED)
            return {"streets": 1, "barangays": 1, "replaced": 0}

        with patch("barangays.tasks.detect_high_risk_streets", side_effect=finish_then_get_cancelled):
            self.client.post("/api/admin/gis-imports/detect-streets/")
        job = GisImport.objects.get()
        self.assertEqual(job.status, "succeeded")
        self.assertIn("before the cancel", job.message)

    def test_killed_worker_marks_running_job_failed(self):
        """An OOM SIGKILL skips the task's own error handling; the main-process signal must close the job."""
        from billiard.exceptions import WorkerLostError
        from celery.signals import task_failure

        from barangays.tasks import process_gis_import

        job = self._job()
        task_failure.send(sender=process_gis_import, task_id="x", exception=WorkerLostError("signal 9"), args=[job.pk])
        job.refresh_from_db()
        self.assertEqual(job.status, "failed")
        self.assertIn("ran out of memory", job.message)
        self.assertIsNotNone(job.finished_at)

    def test_ordinary_task_failure_leaves_job_alone(self):
        from celery.signals import task_failure

        from barangays.tasks import process_gis_import

        job = self._job()
        task_failure.send(sender=process_gis_import, task_id="x", exception=RuntimeError("boom"), args=[job.pk])
        job.refresh_from_db()
        self.assertEqual(job.status, "running")

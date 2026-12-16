from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import MultiPolygon, Polygon
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from barangays.models import Barangay
from flood_events.models import FloodEvent, FloodEventReport, FloodUpdate, ReportStatus
from flood_events.services import updates


class FloodUpdateTests(APITestCase):
    def setUp(self):
        poly = Polygon(((0, 0), (0, 1), (1, 1), (1, 0), (0, 0)))
        self.barangay = Barangay.objects.create(
            name="Tumaga", code="T1", province_code="PH0907332", boundary=MultiPolygon(poly)
        )
        User = get_user_model()
        self.operator = User.objects.create_user("op", password="pw", is_operator=True)
        self.resident = User.objects.create_user("res", password="pw")
        self.url = reverse("flood-updates")
        self.body = {"lat": 0.5, "lng": 0.5, "radius_m": 300}

    def test_resident_cannot_create_but_can_read(self):
        self.client.force_authenticate(self.resident)
        self.assertEqual(self.client.post(self.url, self.body, format="json").status_code, 403)
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_create_makes_pending_event(self):
        self.client.force_authenticate(self.operator)
        resp = self.client.post(self.url, self.body, format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        update = FloodUpdate.objects.get()
        self.assertFalse(update.flood_event.is_confirmed)
        self.assertEqual(update.flood_event.barangay, self.barangay)
        self.assertAlmostEqual(
            (update.expires_at - update.created_at).total_seconds(), 24 * 3600, delta=5
        )
        self.assertEqual([u["id"] for u in self.client.get(self.url).data], [update.id])

    def test_point_outside_any_barangay_rejected(self):
        self.client.force_authenticate(self.operator)
        resp = self.client.post(self.url, {**self.body, "lat": 50, "lng": 50}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(FloodUpdate.objects.count(), 0)

    def test_report_is_verified_and_linked(self):
        report = FloodEventReport.objects.create(
            barangay=self.barangay, status=ReportStatus.PENDING, occurred_at=timezone.now()
        )
        self.client.force_authenticate(self.operator)
        resp = self.client.post(self.url, {**self.body, "report": report.id}, format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        report.refresh_from_db()
        self.assertEqual(report.status, ReportStatus.VERIFIED)
        self.assertEqual(report.flood_event_id, FloodUpdate.objects.get().flood_event_id)

    def test_resolve_closes_update_and_event(self):
        self.client.force_authenticate(self.operator)
        uid = self.client.post(self.url, self.body, format="json").data["id"]
        resp = self.client.post(reverse("flood-update-resolve", args=[uid]))
        self.assertEqual(resp.status_code, 200)
        update = FloodUpdate.objects.get(pk=uid)
        self.assertEqual(update.resolved_by, "operator")
        self.assertIsNotNone(update.flood_event.ended_at)
        self.assertFalse(update.flood_event.is_confirmed)  # still awaiting confirmation
        self.assertEqual(self.client.get(self.url).data, [])
        self.assertEqual(self.client.post(reverse("flood-update-resolve", args=[uid])).status_code, 404)

    def test_auto_resolves_after_24h(self):
        self.client.force_authenticate(self.operator)
        uid = self.client.post(self.url, self.body, format="json").data["id"]
        FloodUpdate.objects.filter(pk=uid).update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.client.get(self.url).data, [])  # hidden at once
        self.assertEqual(updates.expire_due(), 0)  # the GET already closed it
        update = FloodUpdate.objects.get(pk=uid)
        self.assertEqual(update.resolved_by, "expired")
        self.assertIsNotNone(FloodEvent.objects.get(pk=update.flood_event_id).ended_at)

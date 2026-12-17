from django.contrib.auth import get_user_model
from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from barangays.models import Barangay
from evacuation.models import Evacuation, EvacuationCenter
from flood_events.models import FloodEvent

User = get_user_model()


def make_barangay(name, code, x0):
    poly = Polygon(((x0, 0), (x0, 1), (x0 + 1, 1), (x0 + 1, 0), (x0, 0)))
    return Barangay.objects.create(
        name=name, code=code, province_code="PH0907332", boundary=MultiPolygon(poly)
    )


class BarangayScopeTests(APITestCase):
    def setUp(self):
        self.mine = make_barangay("Mine", "M1", 0)
        self.other = make_barangay("Other", "O1", 10)
        self.scoped = User.objects.create_user("scoped", password="pw", is_operator=True)
        self.scoped.barangays.set([self.mine])
        self.open_op = User.objects.create_user("open", password="pw", is_operator=True)
        self.admin = User.objects.create_user("admin", password="pw", is_staff=True)
        self.admin.barangays.set([self.mine])  # admins ignore assignments

    def _event(self, barangay):
        return FloodEvent.objects.create(
            barangay=barangay, occurred_at=timezone.now(), severity="major"
        )

    def _payload(self, barangay):
        return {
            "barangay": barangay.id,
            "occurred_at": timezone.now().isoformat(),
            "severity": "major",
        }

    def test_scope_helper(self):
        self.assertEqual(self.scoped.barangay_scope(), {self.mine.id})
        self.assertIsNone(self.open_op.barangay_scope())
        self.assertIsNone(self.admin.barangay_scope())

    def test_flood_event_create_limited_to_scope(self):
        self.client.force_authenticate(self.scoped)
        url = reverse("flood-event-list")
        self.assertEqual(self.client.post(url, self._payload(self.mine), format="json").status_code, 201)
        self.assertEqual(self.client.post(url, self._payload(self.other), format="json").status_code, 403)

    def test_flood_event_actions_limited_to_scope(self):
        event = self._event(self.other)
        self.client.force_authenticate(self.scoped)
        self.assertEqual(
            self.client.post(reverse("flood-event-confirm", args=[event.pk])).status_code, 403
        )
        self.assertEqual(
            self.client.patch(reverse("flood-event-detail", args=[event.pk]), {"severity": "minor"}, format="json").status_code,
            404,  # not visible to this account, so not editable either
        )
        self.assertEqual(self.client.delete(reverse("flood-event-detail", args=[event.pk])).status_code, 404)
        # Other barangays' records are not even readable.
        self.assertEqual(self.client.get(reverse("flood-event-detail", args=[event.pk])).status_code, 404)

    def test_unscoped_operator_and_admin_unrestricted(self):
        event = self._event(self.other)
        for user in (self.open_op, self.admin):
            self.client.force_authenticate(user)
            self.assertEqual(
                self.client.post(reverse("flood-event-confirm", args=[event.pk])).status_code, 200
            )

    def test_ping_and_stand_down_limited_to_scope(self):
        self.client.force_authenticate(self.scoped)
        resp = self.client.post(reverse("evacuation-ping"), {"barangay_id": self.other.id}, format="json")
        self.assertEqual(resp.status_code, 403)
        evac = Evacuation.objects.create(
            barangay=self.other, trigger=Evacuation.Trigger.OPERATOR, zones=[{"level": "high"}]
        )
        resp = self.client.post(reverse("evacuation-stand-down", args=[evac.pk]))
        self.assertEqual(resp.status_code, 403)

    def test_radius_must_stay_inside_scope(self):
        self.client.force_authenticate(self.scoped)
        url = reverse("radius-evacuations")
        resp = self.client.post(url, {"lat": 0.5, "lng": 10.5, "radius_m": 100}, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_center_writes_limited_to_scope(self):
        center = EvacuationCenter.objects.create(
            name="Far", location=Point(10.5, 0.5, srid=4326), barangay=self.other
        )
        self.client.force_authenticate(self.scoped)
        self.assertEqual(
            self.client.patch(reverse("evacuation-center-detail", args=[center.pk]), {"name": "x"}, format="json").status_code,
            403,
        )
        resp = self.client.post(
            reverse("evacuation-center-list"),
            {"name": "New", "latitude": 0.5, "longitude": 10.5},
            format="json",
        )
        self.assertEqual(resp.status_code, 403)
        resp = self.client.post(
            reverse("evacuation-center-list"),
            {"name": "New", "latitude": 0.5, "longitude": 0.5},
            format="json",
        )
        self.assertEqual(resp.status_code, 201)


class AdminAssignsBarangaysTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user("admin", password="pw", is_staff=True)
        self.b1 = make_barangay("A", "A1", 0)
        self.b2 = make_barangay("B", "B1", 10)
        self.client.force_authenticate(self.admin)

    def test_create_with_barangays_and_edit(self):
        resp = self.client.post(
            reverse("admin-user-list"),
            {
                "email": "op@example.com", "first_name": "Op", "last_name": "Erator",
                "is_operator": True, "barangays": [self.b1.id],
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 201, resp.data)
        user = User.objects.get(pk=resp.data["id"])
        self.assertEqual(user.barangay_scope(), {self.b1.id})

        resp = self.client.patch(
            reverse("admin-user-detail", args=[user.pk]), {"barangays": []}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(User.objects.get(pk=user.pk).barangay_scope())
        self.assertTrue(user.account_changes.filter(field="barangays").exists())


class ScopedReadTests(APITestCase):
    def setUp(self):
        self.mine = make_barangay("Mine", "M1", 0)
        self.other = make_barangay("Other", "O1", 10)
        self.scoped = User.objects.create_user("scoped", password="pw", is_operator=True)
        self.scoped.barangays.set([self.mine])
        self.client.force_authenticate(self.scoped)

    def test_flood_history_and_evacuations_filtered(self):
        for b in (self.mine, self.other):
            FloodEvent.objects.create(barangay=b, occurred_at=timezone.now(), severity="major")
            Evacuation.objects.create(
                barangay=b, trigger=Evacuation.Trigger.OPERATOR, zones=[{"level": "high"}]
            )
            EvacuationCenter.objects.create(name=b.name, location=Point(b.boundary.centroid.x, 0.5, srid=4326), barangay=b)
        rows = self.client.get(reverse("flood-event-list")).data
        rows = rows["results"] if isinstance(rows, dict) else rows
        self.assertEqual({r["barangay"]["id"] if isinstance(r["barangay"], dict) else r["barangay"] for r in rows}, {self.mine.id})
        everything = self.client.get(reverse("evacuation-active")).data
        self.assertEqual(len(everything), 2)  # the map keeps the full picture
        active = self.client.get(reverse("evacuation-active"), {"mine": "true"}).data
        self.assertEqual([e["barangay"]["id"] for e in active], [self.mine.id] if active else [])
        centers = self.client.get(reverse("evacuation-center-list")).data
        self.assertEqual(len(centers["features"]), 2)  # centers stay visible on the map


def make_block(name, code, west):
    """A 0.1-degree square near Zamboanga (metric CRS is only valid out here)."""
    poly = Polygon(((west, 7.0), (west, 7.1), (west + 0.1, 7.1), (west + 0.1, 7.0), (west, 7.0)))
    return Barangay.objects.create(
        name=name, code=code, province_code="PH0907332", boundary=MultiPolygon(poly)
    )


class RadiusNeighborRuleTests(APITestCase):
    def setUp(self):
        self.mine = make_block("Mine", "M2", 122.0)
        self.neighbor = make_block("Neighbor", "N2", 122.1)
        self.far = make_block("Far", "F2", 122.3)
        self.scoped = User.objects.create_user("scoped", password="pw", is_operator=True)
        self.scoped.barangays.set([self.mine])
        self.client.force_authenticate(self.scoped)
        self.url = reverse("radius-evacuations")

    def _post(self, lng, radius, name="preview"):
        url = reverse("radius-preview") if name == "preview" else self.url
        return self.client.post(url, {"lat": 7.05, "lng": lng, "radius_m": radius}, format="json")

    def test_inside_own_barangay_allowed(self):
        self.assertTrue(self._post(122.03, 1000).data["allowed"])

    def test_small_spill_into_neighbor_allowed(self):
        data = self._post(122.08, 5000).data
        self.assertTrue(data["allowed"], data)
        self.assertGreater(data["neighbor_share"], 0)

    def test_over_forty_percent_in_neighbor_rejected(self):
        data = self._post(122.1, 5000).data
        self.assertFalse(data["allowed"])
        self.assertIn("neighboring", data["error"])
        resp = self._post(122.1, 5000, name="declare")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["code"], "radius_out_of_scope")

    def test_non_neighbor_rejected(self):
        self.assertFalse(self._post(122.3, 1000).data["allowed"])

    def test_unrestricted_operator_allowed_anywhere(self):
        op = User.objects.create_user("open", password="pw", is_operator=True)
        self.client.force_authenticate(op)
        self.assertTrue(self._post(122.1, 5000).data["allowed"])

    def test_majority_must_be_in_own_barangay(self):
        # Mostly over open sea west of the assigned block: assigned share <= 50%.
        data = self._post(121.99, 5000).data
        self.assertFalse(data["allowed"], data)
        self.assertIn("Most of the evacuation radius", data["error"])

    def test_flood_update_circle_must_stay_in_scope(self):
        url = reverse("flood-updates")
        ok = self.client.post(url, {"lat": 7.05, "lng": 122.05, "radius_m": 500}, format="json")
        self.assertEqual(ok.status_code, 201, ok.data)
        # Centre is inside the assigned barangay, but the circle mostly isn't.
        resp = self.client.post(url, {"lat": 7.05, "lng": 122.09, "radius_m": 10000}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["code"], "radius_out_of_scope")

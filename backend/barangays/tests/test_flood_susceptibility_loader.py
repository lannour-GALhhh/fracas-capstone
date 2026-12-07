"""Integration tests for `load_flood_susceptibility` geoprocessing correctness."""

import json
import tempfile
from pathlib import Path

from django.contrib.gis.geos import GEOSGeometry, MultiPolygon, Polygon
from django.core.management import call_command
from django.test import TestCase

from barangays.constants import UTM_51N
from barangays.models import Barangay, BarangaySusceptibility


def make_barangay(name, code, coords):
    poly = Polygon(coords)
    return Barangay.objects.create(
        name=name, code=code, province_code="PH0907332", boundary=MultiPolygon(poly)
    )


def build_source_layer(path: Path, features: list[dict]) -> Path:
    """Write `features` to `path`, reprojecting WGS84 input to EPSG:32651."""
    out_features = []
    for f in features:
        geom = GEOSGeometry(json.dumps(f["geometry"]), srid=4326)
        geom.transform(UTM_51N)
        out_features.append(
            {
                "type": "Feature",
                "properties": {"Flood": f["Flood"], "susc_level": f["susc_level"]},
                "geometry": json.loads(geom.geojson),
            }
        )
    path.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::32651"}},
                "features": out_features,
            }
        )
    )
    return path


class FloodSusceptibilityLoaderTests(TestCase):
    # Two adjacent ~1km squares near Zamboanga City, sharing the edge at lng=122.01.
    BARANGAY_A = [(122.00, 6.90), (122.00, 6.91), (122.01, 6.91), (122.01, 6.90), (122.00, 6.90)]
    BARANGAY_B = [(122.01, 6.90), (122.01, 6.91), (122.02, 6.91), (122.02, 6.90), (122.01, 6.90)]

    def setUp(self):
        self.barangay_a = make_barangay("Barangay A", "A1", self.BARANGAY_A)
        self.barangay_b = make_barangay("Barangay B", "B1", self.BARANGAY_B)
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)

    def _load(self, features, **options):
        source = build_source_layer(Path(self.tmpdir.name) / "test.geojson", features)
        call_command("load_flood_susceptibility", shapefile=str(source), **options)

    def test_single_barangay_containment(self):
        # Fully inside Barangay A only.
        contained = {
            "type": "Polygon",
            "coordinates": [[[122.002, 6.902], [122.002, 6.908], [122.008, 6.908], [122.008, 6.902], [122.002, 6.902]]],
        }
        self._load([{"geometry": contained, "Flood": 4.0, "susc_level": "High"}])

        rows = BarangaySusceptibility.objects.all()
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.first().barangay_id, self.barangay_a.id)
        self.assertEqual(rows.first().level, "high")

    def test_cross_barangay_straddling(self):
        # Spans the shared edge at lng=122.01, into both A and B.
        straddling = {
            "type": "Polygon",
            "coordinates": [[[122.005, 6.900], [122.005, 6.910], [122.015, 6.910], [122.015, 6.900], [122.005, 6.900]]],
        }
        self._load([{"geometry": straddling, "Flood": 3.0, "susc_level": "Moderate"}])

        rows = BarangaySusceptibility.objects.all()
        self.assertEqual(rows.count(), 2)
        barangay_ids = set(rows.values_list("barangay_id", flat=True))
        self.assertEqual(barangay_ids, {self.barangay_a.id, self.barangay_b.id})
        self.assertTrue(all(r.level == "moderate" for r in rows))

    def test_invalid_geometry_make_valid_fallback(self):
        # Self-intersecting bowtie, fully within Barangay A's bbox.
        bowtie = {
            "type": "Polygon",
            "coordinates": [[[122.003, 6.903], [122.007, 6.907], [122.007, 6.903], [122.003, 6.907], [122.003, 6.903]]],
        }
        # Should not raise despite the invalid source ring.
        self._load([{"geometry": bowtie, "Flood": 5.0, "susc_level": "Very High"}])

        rows = BarangaySusceptibility.objects.all()
        self.assertEqual(rows.count(), 1)
        self.assertTrue(rows.first().geom.valid)

    def test_idempotent_rerun(self):
        contained = {
            "type": "Polygon",
            "coordinates": [[[122.002, 6.902], [122.002, 6.908], [122.008, 6.908], [122.008, 6.902], [122.002, 6.902]]],
        }
        features = [{"geometry": contained, "Flood": 4.0, "susc_level": "High"}]
        self._load(features)
        self._load(features)  # re-run against the same source

        self.assertEqual(BarangaySusceptibility.objects.count(), 1)

    def test_cancel_part_way_keeps_previous_rows(self):
        from barangays.importers.cancel import ImportCancelled
        from barangays.importers.susceptibility import import_susceptibility

        square = {
            "type": "Polygon",
            "coordinates": [[[122.002, 6.902], [122.002, 6.908], [122.008, 6.908], [122.008, 6.902], [122.002, 6.902]]],
        }
        self._load([{"geometry": square, "Flood": 4.0, "susc_level": "High"}])
        before = set(BarangaySusceptibility.objects.values_list("id", flat=True))

        source = build_source_layer(
            Path(self.tmpdir.name) / "two.geojson",
            [{"geometry": square, "Flood": 1.0, "susc_level": "Low"}, {"geometry": square, "Flood": 5.0, "susc_level": "Very High"}],
        )
        calls = []

        def cancel_on_second_feature():
            calls.append(1)
            if len(calls) == 3:  # feature 1 + its one barangay, then feature 2
                raise ImportCancelled

        with self.assertRaises(ImportCancelled):
            import_susceptibility(source, check_cancelled=cancel_on_second_feature)
        self.assertEqual(set(BarangaySusceptibility.objects.values_list("id", flat=True)), before)

    def test_unknown_level_rejected_before_writing(self):
        from barangays.importers.susceptibility import SusceptibilityImportError, import_susceptibility

        square = {
            "type": "Polygon",
            "coordinates": [[[122.002, 6.902], [122.002, 6.908], [122.008, 6.908], [122.008, 6.902], [122.002, 6.902]]],
        }
        source = build_source_layer(Path(self.tmpdir.name) / "bad.geojson", [{"geometry": square, "Flood": 1.0, "susc_level": "Extreme"}])
        with self.assertRaisesMessage(SusceptibilityImportError, "Extreme"):
            import_susceptibility(source)

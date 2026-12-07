"""Intersect a flood-susceptibility layer with barangay boundaries into BarangaySusceptibility rows."""

from pathlib import Path
from typing import Callable

from django.contrib.gis.db.models.functions import Intersection
from django.contrib.gis.gdal import DataSource
from django.contrib.gis.geos import GEOSGeometry, MultiPolygon
from django.db import transaction

from barangays.constants import SusceptibilityLevel, UTM_51N
from barangays.geometry import rebuild_simplified_geometry
from barangays.models import Barangay, BarangaySusceptibility

from .cancel import CancelCheck, never_cancelled

MIN_AREA_SQM = 1.0  # drop boundary-touching slivers left over from the intersection
REQUIRED_FIELDS = ("susc_level", "Flood")


class SusceptibilityImportError(ValueError):
    pass


def normalize_level(raw: str | None) -> str | None:
    if raw is None:
        return None
    key = raw.strip().lower().replace(" ", "_")
    return key if key in SusceptibilityLevel.values else None


def to_multipolygon(geom):
    """Coerce an Intersection() result down to a MultiPolygon, or None."""
    if geom is None or geom.empty:
        return None
    if geom.geom_type == "MultiPolygon":
        return geom
    if geom.geom_type == "Polygon":
        return MultiPolygon(geom)
    if geom.geom_type == "GeometryCollection":
        polys = []
        for part in geom:
            if part.geom_type == "Polygon":
                polys.append(part)
            elif part.geom_type == "MultiPolygon":
                polys.extend(part)
        return MultiPolygon(polys) if polys else None
    return None


def _class_geometry_4326(feature, source_srid: int) -> tuple[GEOSGeometry, bool]:
    """The feature's polygon in EPSG:4326, made valid. Returns (geometry, was_repaired)."""
    geom = GEOSGeometry(memoryview(feature.geom.wkb), srid=source_srid)  # WKB: no huge WKT string for big zones
    repaired = not geom.valid
    if repaired:
        try:
            geom = geom.make_valid()
        except Exception:
            geom = geom.buffer(0)
    geom.transform(4326)  # in place: no second full-size copy
    return geom, repaired


def _rows_for_class(level, source_flood_value, class_geom, tolerance_m, check_cancelled, stats):
    """Yield one BarangaySusceptibility per barangay the class polygon overlaps (slivers dropped)."""
    candidates = (
        Barangay.objects.filter(boundary__intersects=class_geom)
        .annotate(zone=Intersection("boundary", class_geom))
        .only("pk")  # the boundary itself isn't needed, only the intersection
        .iterator(chunk_size=20)
    )
    for barangay in candidates:
        check_cancelled()
        mp = to_multipolygon(barangay.zone)
        if mp is None:
            continue
        mp.srid = 4326
        zone_utm = mp.transform(UTM_51N, clone=True)
        area_sqm = zone_utm.area
        if area_sqm < MIN_AREA_SQM:
            stats["skipped_slivers"] += 1
            continue

        simplified_utm = zone_utm.simplify(tolerance_m, preserve_topology=True)
        if simplified_utm.geom_type == "Polygon":
            simplified_utm = MultiPolygon(simplified_utm)
            simplified_utm.srid = UTM_51N
        yield BarangaySusceptibility(
            barangay_id=barangay.pk,
            level=level,
            geom=mp,
            geom_simplified=simplified_utm.transform(4326, clone=True),
            area_sqm=area_sqm,
            source_flood_value=source_flood_value,
        )


def import_susceptibility(
    path: Path,
    tolerance_m: float = 10.0,
    log: Callable[[str], None] = lambda _msg: None,
    check_cancelled: CancelCheck = never_cancelled,
) -> dict:
    """Replace all BarangaySusceptibility rows from `path`. Requires barangays to be loaded first.

    Memory stays bounded by one source feature: each class polygon's rows are written as soon as they are
    computed, inside a single transaction, so a cancel or error part-way still leaves the old rows intact.
    """
    if not Barangay.objects.exists():
        raise SusceptibilityImportError("Import barangay boundaries before the susceptibility layer.")

    layer = DataSource(str(path))[0]
    missing = [f for f in REQUIRED_FIELDS if f not in layer.fields]
    if missing:
        raise SusceptibilityImportError(f"Layer is missing required field(s): {', '.join(missing)}.")
    # Attribute-only scan: reject bad level values before any expensive geometry work.
    unmatched_levels = {raw for raw in layer.get_fields("susc_level") if normalize_level(raw) is None}
    if unmatched_levels:
        raise SusceptibilityImportError(f"Unrecognized susc_level value(s): {unmatched_levels}")
    source_srid = layer.srs.srid if layer.srs and layer.srs.srid else UTM_51N

    stats = {"skipped_slivers": 0}
    invalid_fixed = loaded = 0
    with transaction.atomic():
        deleted, _ = BarangaySusceptibility.objects.all().delete()
        for feature in layer:
            check_cancelled()
            level = normalize_level(feature.get("susc_level"))
            source_flood_value = feature.get("Flood")
            class_geom, repaired = _class_geometry_4326(feature, source_srid)
            invalid_fixed += repaired

            log(f"Intersecting {level} (source Flood={source_flood_value}) against barangays...")
            rows = list(_rows_for_class(level, source_flood_value, class_geom, tolerance_m, check_cancelled, stats))
            BarangaySusceptibility.objects.bulk_create(rows, batch_size=50)
            loaded += len(rows)
            log(f"  -> {len(rows)} barangay row(s).")
            del rows, class_geom  # release this feature's geometries before reading the next

        if not loaded:
            raise SusceptibilityImportError("The layer doesn't overlap any imported barangay.")
        check_cancelled()
        rebuilt = rebuild_simplified_geometry()

    return {
        "loaded": loaded,
        "replaced": deleted,
        "skipped_slivers": stats["skipped_slivers"],
        "made_valid": invalid_fixed,
        "rebuilt": rebuilt,
    }

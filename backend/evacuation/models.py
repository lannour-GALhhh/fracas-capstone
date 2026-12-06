from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.contrib.gis.db import models


class EvacuationCenter(models.Model):
    """A designated evacuation center. Shipped to the mobile app as GeoJSON."""

    name = models.CharField(max_length=255)
    location = models.PointField(srid=4326)
    # Nullable — a center may be unmapped or just outside a loaded boundary.
    barangay = models.ForeignKey(
        "barangays.Barangay",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="evacuation_centers",
    )
    capacity = models.PositiveIntegerField(null=True, blank=True)
    # Free text so the unit stays flexible ("beds", "families", "persons"...).
    capacity_unit = models.CharField(
        max_length=30, blank=True, help_text="What `capacity` counts, e.g. 'beds'."
    )
    # Geofence: a resident whose phone enters this radius (metres) around the
    # center is automatically marked as evacuated (safe) during an evacuation.
    radius_m = models.PositiveIntegerField(
        default=200,
        validators=[MinValueValidator(10), MaxValueValidator(5000)],
        help_text="Auto-evacuation radius in metres.",
    )
    is_active = models.BooleanField(default=True, db_index=True)
    # Primary centers are the main designated sites; others are shown lighter.
    is_primary = models.BooleanField(default=True)
    # Set when archived (the operator "delete"); hard-purged after a grace period.
    archived_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class EvacuationCenterContact(models.Model):
    """One contact (phone + optional label) for a center; a center has several."""

    center = models.ForeignKey(
        EvacuationCenter, on_delete=models.CASCADE, related_name="contacts"
    )
    label = models.CharField(
        max_length=100, blank=True, help_text="Who this reaches, e.g. 'Principal'."
    )
    phone = models.CharField(max_length=50)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.label or 'Contact'} {self.phone}"


def center_image_path(instance, filename):
    """Group photos per center in the storage bucket."""
    return f"evacuation_centers/{instance.center_id}/{filename}"


class EvacuationCenterImage(models.Model):
    center = models.ForeignKey(
        EvacuationCenter, on_delete=models.CASCADE, related_name="images"
    )
    image = models.ImageField(upload_to=center_image_path)
    # Display order; the first (lowest) is the center's MAIN photo.
    position = models.PositiveIntegerField(default=0)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position", "id"]

    def __str__(self):
        return f"Image for center #{self.center_id}"


class Evacuation(models.Model):
    """One evacuation activation for a barangay."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        STOOD_DOWN = "stood_down", "Stood down"

    class Trigger(models.TextChoices):
        AUTOMATED = "automated", "Automated"   # retired; kept for historical rows
        OPERATOR = "operator", "Operator"      # manual ping / broadcast

    barangay = models.ForeignKey(
        "barangays.Barangay", on_delete=models.CASCADE, related_name="evacuations"
    )
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.ACTIVE, db_index=True
    )
    trigger = models.CharField(max_length=12, choices=Trigger.choices)
    triggered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text="Operator who pinged; null when automated.",
    )
    # Zones under evacuation: [{level, score, category}], scores as of the
    # declaration. Empty = the whole barangay (legacy rows).
    zones = models.JSONField(default=list, blank=True)
    opened_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    # Frozen at stand-down — the permanent historical record.
    final_roster = models.PositiveIntegerField(null=True, blank=True)
    final_safe = models.PositiveIntegerField(null=True, blank=True)
    final_moving = models.PositiveIntegerField(null=True, blank=True)
    final_unaccounted = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            # At most one open evacuation per barangay at a time.
            models.UniqueConstraint(
                fields=["barangay"],
                condition=models.Q(status="active"),
                name="uniq_active_evacuation_per_barangay",
            )
        ]
        indexes = [models.Index(fields=["status", "-opened_at"])]
        ordering = ["-opened_at"]

    def __str__(self):
        return f"Evacuation<{self.barangay_id} {self.status}>"


class EvacuationStatus(models.Model):
    """One resident's status within an active evacuation."""

    class Status(models.TextChoices):
        NOTIFIED = "notified", "Notified"
        MOVING = "moving", "Moving"
        SAFE = "safe", "Safe"
        UNACCOUNTED = "unaccounted", "Unaccounted"

    class ResolvedVia(models.TextChoices):
        CENTER = "center", "Reached center"
        LEFT_ZONE = "left_zone", "Left danger zone"

    evacuation = models.ForeignKey(
        Evacuation, on_delete=models.CASCADE, related_name="statuses"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+"
    )
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.NOTIFIED
    )
    resolved_via = models.CharField(
        max_length=12, choices=ResolvedVia.choices, blank=True
    )
    center = models.ForeignKey(
        EvacuationCenter,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text="Set when resolved_via=center.",
    )
    # Reduced-precision, latest reported coordinate — operator audit only.
    last_lat = models.FloatField(null=True, blank=True)
    last_lng = models.FloatField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["evacuation", "user"], name="uniq_evacuation_user"
            )
        ]
        indexes = [models.Index(fields=["evacuation", "status"])]

    def __str__(self):
        return f"EvacuationStatus<{self.evacuation_id} u{self.user_id} {self.status}>"


class RadiusEvacuation(models.Model):
    """A point + radius evacuation, independent of barangay/zone boundaries.

    The geography it was established on is recorded on the row: the centre, the
    radius, the exact circle polygon (`area`) and the barangays that circle
    touched at declaration time (`barangays`, a frozen snapshot).
    """

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        STOOD_DOWN = "stood_down", "Stood down"

    name = models.CharField(max_length=120, blank=True)
    center = models.PointField(srid=4326)
    radius_m = models.PositiveIntegerField()
    area = models.PolygonField(srid=4326, help_text="The circle, for map display/audit.")
    barangays = models.JSONField(
        default=list, blank=True, help_text="[{id, name}] barangays the circle touched."
    )
    # The barangay containing the centre — how the evacuation is filed in records.
    origin_barangay = models.ForeignKey(
        "barangays.Barangay",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.ACTIVE, db_index=True
    )
    triggered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    opened_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    # Frozen at stand-down.
    final_inside = models.PositiveIntegerField(null=True, blank=True)
    final_safe = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["status", "-opened_at"])]
        ordering = ["-opened_at"]

    def __str__(self):
        return f"RadiusEvacuation<{self.pk} {self.radius_m}m {self.status}>"


class RadiusEvacuationStatus(models.Model):
    """One resident's status within a radius evacuation (reported by their device)."""

    class Status(models.TextChoices):
        INSIDE = "inside", "Inside the radius"
        SAFE = "safe", "Evacuated (outside the radius)"

    evacuation = models.ForeignKey(
        RadiusEvacuation, on_delete=models.CASCADE, related_name="statuses"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+"
    )
    status = models.CharField(max_length=12, choices=Status.choices)
    last_lat = models.FloatField(null=True, blank=True)
    last_lng = models.FloatField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["evacuation", "user"], name="uniq_radius_evacuation_user"
            )
        ]
        indexes = [models.Index(fields=["evacuation", "status"])]

    def __str__(self):
        return f"RadiusEvacuationStatus<{self.evacuation_id} u{self.user_id} {self.status}>"

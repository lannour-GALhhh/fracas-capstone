"""Recorded real-world flood events — the ground truth for model validation."""

from datetime import timedelta

from django.conf import settings
from django.contrib.gis.db import models as gis_models
from django.db import models
from django.utils import timezone

from barangays.models import Barangay


class FloodSeverity(models.TextChoices):
    MINOR = "minor", "Minor"
    MODERATE = "moderate", "Moderate"
    MAJOR = "major", "Major"


class SourceKind(models.TextChoices):
    MANUAL = "manual", "Manual"
    AUTO = "auto", "Auto-detected"


class SourceType(models.TextChoices):
    """Who reported the event: a console operator or an external party."""

    OPERATOR = "operator", "Operator"
    THIRD_PARTY = "third_party", "3rd-party report"


class FloodEvent(models.Model):
    barangay = models.ForeignKey(
        Barangay, on_delete=models.CASCADE, related_name="flood_events"
    )
    occurred_at = models.DateTimeField(db_index=True, help_text="When flooding occurred (local time).")
    # Optional recession time; with occurred_at it yields the event duration.
    ended_at = models.DateTimeField(
        null=True, blank=True, help_text="When flooding receded / event was closed."
    )
    severity = models.CharField(
        max_length=10, choices=FloodSeverity.choices, default=FloodSeverity.MODERATE
    )
    # Flood depth in feet (kept its historical column name to avoid a rename migration).
    water_depth_m = models.FloatField(null=True, blank=True, help_text="Peak flood depth in feet.")

    peak_rainfall_mm_hr = models.FloatField(
        null=True, blank=True, help_text="Peak rainfall intensity in mm/hr (operator-entered)."
    )

    # --- operator-authored report fields (nullable so ground-truth rows stay valid) ---
    summary = models.TextField(blank=True, help_text="Narrative account of the event.")
    people_affected = models.PositiveIntegerField(null=True, blank=True)
    people_evacuated = models.PositiveIntegerField(null=True, blank=True)

    # --- origin + confirmation lifecycle ---
    source_kind = models.CharField(
        max_length=10, choices=SourceKind.choices, default=SourceKind.MANUAL, db_index=True
    )
    is_confirmed = models.BooleanField(default=True, db_index=True)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="confirmed_flood_events",
    )
    confirmed_at = models.DateTimeField(null=True, blank=True)

    # Soft delete: hidden immediately, hard-purged by a task after a grace window.
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)
    # Archive: hidden from the history, restorable for a longer window, then purged.
    archived_at = models.DateTimeField(null=True, blank=True, db_index=True)

    # --- who reported it ---
    source_type = models.CharField(
        max_length=12, choices=SourceType.choices, default=SourceType.THIRD_PARTY
    )
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reported_flood_events",
    )
    source = models.CharField(max_length=255, blank=True, help_text="e.g. DRRMO report, news, PAGASA.")
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-occurred_at"]
        indexes = [models.Index(fields=["barangay", "-occurred_at"])]

    def __str__(self):
        return f"{self.barangay} flood ({self.severity}) @ {self.occurred_at:%Y-%m-%d}"

    @property
    def duration_hours(self) -> float | None:
        """Event length in hours, when a recession time is recorded."""
        if self.ended_at is None:
            return None
        return (self.ended_at - self.occurred_at).total_seconds() / 3600.0

    @property
    def is_resolved(self) -> bool:
        return self.ended_at is not None

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    @property
    def is_archived(self) -> bool:
        return self.archived_at is not None


class FloodEventChange(models.Model):
    """Append-only audit trail: who changed what on a flood event, and when."""

    class Action(models.TextChoices):
        CREATED = "created", "Created"
        UPDATED = "updated", "Updated"
        CONFIRMED = "confirmed", "Confirmed"
        RESOLVED = "resolved", "Resolved"
        DELETED = "deleted", "Deleted"
        ARCHIVED = "archived", "Archived"
        RESTORED = "restored", "Restored"

    flood_event = models.ForeignKey(
        FloodEvent, on_delete=models.CASCADE, related_name="changes"
    )
    editor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    action = models.CharField(max_length=10, choices=Action.choices, default=Action.UPDATED)
    # For UPDATED rows: which field, and its before/after (blank for whole-event actions).
    field = models.CharField(max_length=50, blank=True)
    old_value = models.TextField(blank=True)
    new_value = models.TextField(blank=True)
    changed_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-changed_at"]
        indexes = [models.Index(fields=["flood_event", "-changed_at"])]

    def __str__(self):
        return f"{self.action} {self.field} on event #{self.flood_event_id}"


class RiskThreshold(models.TextChoices):
    """Risk categories that can arm auto-detection (low is never a flood trigger)."""

    MEDIUM = "medium", "Medium"
    HIGH = "high", "High"
    CRITICAL = "critical", "Critical"


class AutoDetectConfig(models.Model):
    """Singleton: whether the pipeline auto-drafts flood events, and at what risk."""

    enabled = models.BooleanField(default=True)
    threshold_category = models.CharField(
        max_length=10, choices=RiskThreshold.choices, default=RiskThreshold.HIGH
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        state = "on" if self.enabled else "off"
        return f"AutoDetect ({state} @ {self.threshold_category})"

    @classmethod
    def get_solo(cls) -> "AutoDetectConfig":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


def report_image_path(instance, filename):
    """Group evidence images per flood event in the storage bucket."""
    return f"flood_reports/{instance.report.flood_event_id or 'unlinked'}/{filename}"


class ReportStatus(models.TextChoices):
    PENDING = "pending", "Pending review"
    VERIFIED = "verified", "Verified"
    REJECTED = "rejected", "Rejected"


class FloodEventReport(models.Model):
    """Photo evidence report: operator-authored, or submitted by a resident.

    Resident submissions start ``pending`` and may be unlinked from any event
    until an operator verifies them; only verified reports count as evidence.
    """

    flood_event = models.ForeignKey(
        FloodEvent, on_delete=models.CASCADE, related_name="reports", null=True, blank=True
    )
    barangay = models.ForeignKey(
        Barangay, on_delete=models.CASCADE, related_name="flood_reports", null=True, blank=True
    )
    status = models.CharField(
        max_length=10, choices=ReportStatus.choices, default=ReportStatus.VERIFIED, db_index=True
    )
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_flood_reports",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=255, blank=True)
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="flood_reports",
    )
    description = models.TextField(blank=True)
    occurred_at = models.DateTimeField(help_text="When the evidence was captured.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-occurred_at"]
        indexes = [models.Index(fields=["flood_event", "-occurred_at"])]

    def __str__(self):
        return f"Report ({self.status}) on event #{self.flood_event_id} @ {self.occurred_at:%Y-%m-%d %H:%M}"


class FloodEventReportImage(models.Model):
    report = models.ForeignKey(
        FloodEventReport, on_delete=models.CASCADE, related_name="images"
    )
    image = models.ImageField(upload_to=report_image_path)
    caption = models.CharField(max_length=255, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Image for report #{self.report_id}"


class FloodEventTimelineEntry(models.Model):
    """One dated step in an event's response timeline (alert → dispatch → all-clear)."""

    flood_event = models.ForeignKey(
        FloodEvent, on_delete=models.CASCADE, related_name="timeline"
    )
    occurred_at = models.DateTimeField(help_text="When this step happened.")
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["occurred_at"]
        indexes = [models.Index(fields=["flood_event", "occurred_at"])]

    def __str__(self):
        return f"{self.title} @ {self.occurred_at:%Y-%m-%d %H:%M}"


class FloodUpdate(models.Model):
    """A live "there is flooding here" circle shown on the map (violet).

    Created by an operator, with or without a resident report behind it. It
    owns an auto-created, still-pending ``FloodEvent`` for the record, and
    closes itself ``DEFAULT_TTL`` after it opened, or when an operator marks
    the flood resolved.
    """

    DEFAULT_TTL = timedelta(hours=24)

    class ResolvedBy(models.TextChoices):
        OPERATOR = "operator", "Operator"
        EXPIRED = "expired", "Expired after 24 hours"

    flood_event = models.ForeignKey(FloodEvent, on_delete=models.CASCADE, related_name="updates")
    source_report = models.ForeignKey(
        "FloodEventReport", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    name = models.CharField(max_length=120, blank=True)
    center = gis_models.PointField(srid=4326)
    radius_m = models.PositiveIntegerField()
    area = gis_models.PolygonField(srid=4326, help_text="The circle, for map display/audit.")
    barangays = models.JSONField(default=list, blank=True, help_text="[{id, name}] barangays touched.")
    origin_barangay = models.ForeignKey(
        Barangay, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(db_index=True)
    resolved_at = models.DateTimeField(null=True, blank=True, db_index=True)
    resolved_by = models.CharField(max_length=10, choices=ResolvedBy.choices, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"FloodUpdate<{self.pk} {self.radius_m}m>"

    @property
    def is_active(self) -> bool:
        return self.resolved_at is None and self.expires_at > timezone.now()


class ReporterBlock(models.Model):
    """An operator-imposed ban on a resident submitting flood reports.

    ``blocked_until`` of ``None`` means permanent. A block is *active* until it
    expires or an operator lifts it (``lifted_at``); rows are kept as history.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="report_blocks"
    )
    blocked_until = models.DateTimeField(null=True, blank=True, help_text="Empty = permanent.")
    reason = models.CharField(max_length=255, blank=True)
    report = models.ForeignKey(
        "FloodEventReport",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text="The report that triggered the block.",
    )
    blocked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    lifted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "-created_at"])]

    def __str__(self):
        until = self.blocked_until.isoformat() if self.blocked_until else "permanent"
        return f"Report block on user #{self.user_id} ({until})"

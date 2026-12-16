from rest_framework import serializers

from .models import (
    AutoDetectConfig,
    FloodEvent,
    FloodEventChange,
    FloodEventReport,
    FloodEventReportImage,
    FloodEventTimelineEntry,
    FloodSeverity,
    FloodUpdate,
    SourceType,
)
from evacuation.services.radius import MAX_RADIUS_M, MIN_RADIUS_M
from .services import blocking, changes
from .services.telemetry import build_event_telemetry


def display_name(user) -> str | None:
    """Friendly name for audit/confirmation display."""
    if user is None:
        return None
    return user.get_full_name() or user.get_username()


class FloodEventSerializer(serializers.ModelSerializer):
    """Lean shape for the paginated list (no telemetry joins)."""

    barangay_name = serializers.CharField(source="barangay.name", read_only=True)
    confirmed_by_name = serializers.SerializerMethodField()
    reported_by_name = serializers.SerializerMethodField()
    is_resolved = serializers.BooleanField(read_only=True)

    class Meta:
        model = FloodEvent
        fields = [
            "id",
            "barangay",
            "barangay_name",
            "occurred_at",
            "ended_at",
            "severity",
            "water_depth_m",
            "peak_rainfall_mm_hr",
            "people_affected",
            "people_evacuated",
            "source",
            "source_type",
            "reported_by_name",
            "notes",
            "source_kind",
            "is_confirmed",
            "confirmed_by_name",
            "is_resolved",
            "archived_at",
        ]

    def get_confirmed_by_name(self, event) -> str | None:
        return display_name(event.confirmed_by)

    def get_reported_by_name(self, event) -> str | None:
        return display_name(event.reported_by)


class FloodEventTimelineEntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = FloodEventTimelineEntry
        fields = ["id", "occurred_at", "title", "description"]


class FloodEventChangeSerializer(serializers.ModelSerializer):
    editor_name = serializers.SerializerMethodField()

    class Meta:
        model = FloodEventChange
        fields = [
            "id",
            "editor_name",
            "action",
            "field",
            "old_value",
            "new_value",
            "changed_at",
        ]

    def get_editor_name(self, change) -> str | None:
        return display_name(change.editor)


class MyFloodActivitySerializer(serializers.ModelSerializer):
    """One flood-event action by the signed-in operator, for the account feed."""

    barangay_name = serializers.CharField(source="flood_event.barangay.name", read_only=True)

    class Meta:
        model = FloodEventChange
        fields = ["id", "flood_event", "barangay_name", "action", "changed_at"]
        read_only_fields = fields


class FloodEventDetailSerializer(serializers.ModelSerializer):
    """Full report: stored operator fields + response timeline + derived telemetry."""

    barangay_name = serializers.CharField(source="barangay.name", read_only=True)
    duration_hours = serializers.FloatField(read_only=True)
    is_resolved = serializers.BooleanField(read_only=True)
    confirmed_by_name = serializers.SerializerMethodField()
    reported_by_name = serializers.SerializerMethodField()
    timeline = FloodEventTimelineEntrySerializer(many=True, read_only=True)
    telemetry = serializers.SerializerMethodField()

    class Meta:
        model = FloodEvent
        fields = [
            "id",
            "barangay",
            "barangay_name",
            "occurred_at",
            "ended_at",
            "duration_hours",
            "is_resolved",
            "severity",
            "water_depth_m",
            "peak_rainfall_mm_hr",
            "summary",
            "people_affected",
            "people_evacuated",
            "source",
            "source_type",
            "reported_by",
            "reported_by_name",
            "notes",
            "source_kind",
            "is_confirmed",
            "confirmed_by_name",
            "confirmed_at",
            "deleted_at",
            "archived_at",
            "timeline",
            "telemetry",
        ]

    def get_confirmed_by_name(self, event) -> str | None:
        return display_name(event.confirmed_by)

    def get_reported_by_name(self, event) -> str | None:
        return display_name(event.reported_by)

    def get_telemetry(self, event) -> dict:
        return build_event_telemetry(event)


class FloodEventWriteSerializer(serializers.ModelSerializer):
    """Operator create/update; timeline uses replace-all semantics."""

    timeline = FloodEventTimelineEntrySerializer(many=True, required=False)

    class Meta:
        model = FloodEvent
        fields = [
            "id",
            "barangay",
            "occurred_at",
            "ended_at",
            "severity",
            "water_depth_m",
            "peak_rainfall_mm_hr",
            "summary",
            "people_affected",
            "people_evacuated",
            "source",
            "source_type",
            "reported_by",
            "notes",
            "timeline",
        ]

    def validate(self, attrs):
        occurred_at = attrs.get("occurred_at", getattr(self.instance, "occurred_at", None))
        ended_at = attrs.get("ended_at", getattr(self.instance, "ended_at", None))
        if occurred_at and ended_at and ended_at < occurred_at:
            raise serializers.ValidationError({"ended_at": "Must be at or after occurred_at."})

        source_type = attrs.get("source_type", getattr(self.instance, "source_type", None))
        if source_type == SourceType.OPERATOR:
            reported_by = attrs.get("reported_by", getattr(self.instance, "reported_by", None))
            if reported_by is None:
                raise serializers.ValidationError(
                    {"reported_by": "Select the reporting operator."}
                )
        return attrs

    @property
    def _editor(self):
        request = self.context.get("request")
        return getattr(request, "user", None) if request else None

    def _write_timeline(self, event, entries):
        event.timeline.all().delete()
        FloodEventTimelineEntry.objects.bulk_create(
            [FloodEventTimelineEntry(flood_event=event, **entry) for entry in entries]
        )

    def create(self, validated_data):
        entries = validated_data.pop("timeline", [])
        event = FloodEvent.objects.create(**validated_data)
        self._write_timeline(event, entries)
        changes.log_action(event, FloodEventChange.Action.CREATED, self._editor)
        return event

    def update(self, instance, validated_data):
        entries = validated_data.pop("timeline", None)
        before = changes.capture(instance)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()
        changes.record_update(instance, before, self._editor)
        if entries is not None:
            self._write_timeline(instance, entries)
        return instance


class AutoDetectConfigSerializer(serializers.ModelSerializer):
    """Admin-tunable auto-detection settings (singleton)."""

    class Meta:
        model = AutoDetectConfig
        fields = ["enabled", "threshold_category", "updated_at"]
        read_only_fields = ["updated_at"]


class FloodEventReportImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = FloodEventReportImage
        fields = ["id", "image", "caption", "uploaded_at"]


class FloodEventReportSerializer(serializers.ModelSerializer):
    """An evidence report with its photos."""

    MAX_IMAGES = 6

    images = FloodEventReportImageSerializer(many=True, read_only=True)
    reporter_name = serializers.SerializerMethodField()
    reviewed_by_name = serializers.SerializerMethodField()
    reporter_block = serializers.SerializerMethodField()
    barangay_name = serializers.CharField(source="barangay.name", read_only=True, default=None)
    uploaded_images = serializers.ListField(
        child=serializers.ImageField(), write_only=True, required=False
    )

    class Meta:
        model = FloodEventReport
        fields = [
            "id",
            "flood_event",
            "barangay",
            "barangay_name",
            "status",
            "latitude",
            "longitude",
            "reporter",
            "reporter_name",
            "reporter_block",
            "description",
            "occurred_at",
            "created_at",
            "reviewed_by_name",
            "reviewed_at",
            "review_note",
            "images",
            "uploaded_images",
        ]
        read_only_fields = [
            "flood_event",
            "status",
            "reporter",
            "reviewed_at",
            "review_note",
        ]

    def get_reporter_name(self, obj):
        return display_name(obj.reporter)

    def get_reviewed_by_name(self, obj):
        return display_name(obj.reviewed_by)

    def get_reporter_block(self, obj):
        """Active ban on the sender (operators only); ``None`` when not blocked."""
        request = self.context.get("request")
        if not (request and (u := request.user) and u.is_authenticated and (u.is_operator or u.is_staff)):
            return None
        block = blocking.active_block(obj.reporter)
        if block is None:
            return None
        return {
            "until": block.blocked_until,
            "permanent": block.blocked_until is None,
            "reason": block.reason,
        }

    def validate_uploaded_images(self, images):
        if len(images) > self.MAX_IMAGES:
            raise serializers.ValidationError(f"At most {self.MAX_IMAGES} photos per report.")
        return images

    def create(self, validated_data):
        images = validated_data.pop("uploaded_images", [])
        report = FloodEventReport.objects.create(**validated_data)
        FloodEventReportImage.objects.bulk_create(
            [FloodEventReportImage(report=report, image=image) for image in images]
        )
        return report


class FloodReportSubmitSerializer(FloodEventReportSerializer):
    """Resident submission: needs photos, and a barangay or a GPS point to locate it."""

    def validate(self, attrs):
        if not attrs.get("uploaded_images"):
            raise serializers.ValidationError({"uploaded_images": "Attach at least one photo."})
        lat, lng = attrs.get("latitude"), attrs.get("longitude")
        if (lat is None) != (lng is None):
            raise serializers.ValidationError("Provide both latitude and longitude.")
        if lat is not None and not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise serializers.ValidationError("Coordinates out of range.")
        if attrs.get("barangay") is None and lat is None:
            raise serializers.ValidationError({"barangay": "Pick a barangay or share your location."})
        return attrs


class FloodReportReviewSerializer(serializers.Serializer):
    """Operator decision on a pending report."""

    status = serializers.ChoiceField(choices=["verified", "rejected"])
    flood_event = serializers.PrimaryKeyRelatedField(
        queryset=FloodEvent.objects.filter(deleted_at__isnull=True), allow_null=True, required=False
    )
    review_note = serializers.CharField(max_length=255, allow_blank=True, required=False)


class ReporterBlockSerializer(serializers.Serializer):
    """Operator request to ban a report's sender; omit ``days`` for permanent."""

    days = serializers.IntegerField(min_value=1, max_value=3650, required=False, allow_null=True)
    reason = serializers.CharField(max_length=255, allow_blank=True, required=False, default="")


class BlockedSenderSerializer(serializers.Serializer):
    """A block as shown to operators: the photos and expiry, no identity."""

    id = serializers.IntegerField(read_only=True)
    until = serializers.DateTimeField(source="blocked_until", read_only=True)
    permanent = serializers.SerializerMethodField()
    blocked_at = serializers.DateTimeField(source="created_at", read_only=True)
    images = serializers.SerializerMethodField()

    def get_permanent(self, obj):
        return obj.blocked_until is None

    def get_images(self, obj):
        report = obj.report
        if report is None:  # block predates the report link: use the sender's latest photos
            report = (
                FloodEventReport.objects.filter(reporter=obj.user, images__isnull=False)
                .prefetch_related("images")
                .order_by("-created_at")
                .first()
            )
        if report is None:
            return []
        request = self.context.get("request")
        return [
            request.build_absolute_uri(i.image.url) if request else i.image.url
            for i in report.images.all()
        ]


class FloodUpdateCreateSerializer(serializers.Serializer):
    """Operator request to mark a flood on the map (optionally verifying a report)."""

    lat = serializers.FloatField(min_value=-90, max_value=90)
    lng = serializers.FloatField(min_value=-180, max_value=180)
    radius_m = serializers.IntegerField(min_value=MIN_RADIUS_M, max_value=MAX_RADIUS_M)
    name = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    severity = serializers.ChoiceField(choices=FloodSeverity.choices, required=False)
    report = serializers.PrimaryKeyRelatedField(
        queryset=FloodEventReport.objects.all(), required=False, allow_null=True
    )


class FloodUpdateSerializer(serializers.ModelSerializer):
    """What the map needs: geometry, the touched barangays and the 24h expiry."""

    center = serializers.SerializerMethodField()
    origin_barangay = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = FloodUpdate
        fields = [
            "id", "name", "center", "radius_m", "barangays", "origin_barangay",
            "flood_event", "created_by_name", "created_at", "expires_at", "resolved_at",
        ]

    def get_center(self, obj) -> dict:
        return {"lat": obj.center.y, "lng": obj.center.x}

    def get_origin_barangay(self, obj):
        b = obj.origin_barangay
        return {"id": b.id, "name": b.name} if b else None

    def get_created_by_name(self, obj):
        return display_name(obj.created_by)

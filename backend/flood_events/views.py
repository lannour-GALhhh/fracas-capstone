"""Flood-history API. Reads are authenticated; writes are operator-only."""

from datetime import timedelta

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.generics import (
    ListAPIView,
    ListCreateAPIView,
    RetrieveUpdateAPIView,
    RetrieveUpdateDestroyAPIView,
)
from rest_framework.permissions import SAFE_METHODS
from rest_framework.response import Response
from rest_framework.views import APIView

from evacuation.services.radius import build_circle, check_scope
from poi.views import is_operator_user
from users.permissions import IsAdmin, IsOperator, assert_barangay_access, scope_queryset

from .models import AutoDetectConfig, FloodEvent, FloodEventChange, FloodEventReport, ReportStatus
from .serializers import (
    AutoDetectConfigSerializer,
    FloodEventChangeSerializer,
    FloodEventDetailSerializer,
    FloodEventReportSerializer,
    FloodEventSerializer,
    FloodEventWriteSerializer,
    FloodReportReviewSerializer,
    FloodUpdateCreateSerializer,
    FloodUpdateSerializer,
    BlockedSenderSerializer,
    ReporterBlockSerializer,
    FloodReportSubmitSerializer,
    MyFloodActivitySerializer,
)
from .models import FloodUpdate
from .services import blocking, changes, report_linking, updates as flood_updates


class _OperatorWriteMixin:
    """Reads use the default (authenticated) permission; writes require operator."""

    def get_permissions(self):
        if self.request.method in SAFE_METHODS:
            return super().get_permissions()
        return [IsOperator()]


# Live events only (soft-deleted rows are hidden until purged / restored).
def _live_qs():
    return FloodEvent.objects.filter(
        deleted_at__isnull=True, archived_at__isnull=True
    ).select_related("barangay")


class FloodEventListView(_OperatorWriteMixin, ListCreateAPIView):
    def get_queryset(self):
        params = self.request.query_params
        # Archived events are hidden except in the operator archive view.
        if params.get("archived") == "true" and is_operator_user(self.request.user):
            queryset = FloodEvent.objects.filter(
                deleted_at__isnull=True, archived_at__isnull=False
            ).select_related("barangay")
        else:
            queryset = _live_qs()
        # Accepts one id or a comma-separated list (multi-select filter).
        ids = [b for b in (params.get("barangay") or "").split(",") if b.strip().isdigit()]
        if ids:
            queryset = queryset.filter(barangay_id__in=ids)
        if severity := params.get("severity"):
            queryset = queryset.filter(severity=severity)
        if params.get("confirmed") == "true":
            queryset = queryset.filter(is_confirmed=True)
        # Date-range filter (inclusive), accepts ISO date or datetime.
        if after := _parse_dt(params.get("occurred_after")):
            queryset = queryset.filter(occurred_at__date__gte=after)
        if before := _parse_dt(params.get("occurred_before")):
            queryset = queryset.filter(occurred_at__date__lte=before)
        return scope_queryset(queryset, self.request.user)

    def get_serializer_class(self):
        return FloodEventSerializer if self.request.method in SAFE_METHODS else FloodEventWriteSerializer

    def perform_create(self, serializer):
        assert_barangay_access(self.request.user, serializer.validated_data["barangay"].id)
        serializer.save()


class FloodEventDetailView(_OperatorWriteMixin, RetrieveUpdateDestroyAPIView):
    queryset = _live_qs().prefetch_related("timeline")

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    def get_serializer_class(self):
        return FloodEventDetailSerializer if self.request.method in SAFE_METHODS else FloodEventWriteSerializer

    def get_object(self):
        obj = super().get_object()
        if self.request.method not in SAFE_METHODS:
            assert_barangay_access(self.request.user, obj.barangay_id)
        return obj

    def perform_update(self, serializer):
        if barangay := serializer.validated_data.get("barangay"):
            assert_barangay_access(self.request.user, barangay.id)
        serializer.save()

    def perform_destroy(self, instance):
        # Soft delete: hide now, hard-purge later (undo window).
        instance.deleted_at = timezone.now()
        instance.save(update_fields=["deleted_at"])
        changes.log_action(instance, FloodEventChange.Action.DELETED, self.request.user)


class FloodEventChangesView(ListAPIView):
    """Append-only audit trail for one event."""

    serializer_class = FloodEventChangeSerializer
    pagination_class = None

    def get_queryset(self):
        return scope_queryset(
            FloodEventChange.objects.filter(flood_event_id=self.kwargs["pk"]),
            self.request.user,
            "flood_event__barangay_id",
        ).select_related("editor")


class MyReportBlockView(APIView):
    """The signed-in resident's own report-submission ban status (always 200)."""

    def get(self, request):
        block = blocking.active_block(request.user)
        if block is None:
            return Response({"blocked": False, "permanent": False, "until": None, "reason": ""})
        return Response(
            {
                "blocked": True,
                "permanent": block.blocked_until is None,
                "until": block.blocked_until,
                "reason": block.reason,
            }
        )


class MyFloodActivityView(ListAPIView):
    """The signed-in operator's own flood-event actions, newest first."""

    permission_classes = [IsOperator]
    serializer_class = MyFloodActivitySerializer

    def get_queryset(self):
        return FloodEventChange.objects.filter(
            editor=self.request.user
        ).select_related("flood_event", "flood_event__barangay")


class _EventActionView(APIView):
    """Base for operator lifecycle actions on a single event."""

    permission_classes = [IsOperator]
    include_deleted = False

    def get_event(self, pk):
        qs = FloodEvent.objects if self.include_deleted else FloodEvent.objects.filter(
            deleted_at__isnull=True
        )
        event = get_object_or_404(qs, pk=pk)
        assert_barangay_access(self.request.user, event.barangay_id)
        return event

    def detail_response(self, event):
        event = FloodEvent.objects.select_related("barangay").prefetch_related("timeline").get(pk=event.pk)
        return Response(FloodEventDetailSerializer(event, context={"request": self.request}).data)


class FloodEventConfirmView(_EventActionView):
    def post(self, request, pk):
        event = self.get_event(pk)
        if not event.is_confirmed:
            event.is_confirmed = True
            event.confirmed_by = request.user
            event.confirmed_at = timezone.now()
            event.save(update_fields=["is_confirmed", "confirmed_by", "confirmed_at"])
            changes.log_action(event, FloodEventChange.Action.CONFIRMED, request.user)
        return self.detail_response(event)


class FloodEventResolveView(_EventActionView):
    def post(self, request, pk):
        event = self.get_event(pk)
        ended_at = parse_datetime(str(request.data.get("ended_at", "")))
        if ended_at is None:
            return Response({"ended_at": "A valid datetime is required."}, status=status.HTTP_400_BAD_REQUEST)
        if ended_at < event.occurred_at:
            return Response({"ended_at": "Must be at or after occurred_at."}, status=status.HTTP_400_BAD_REQUEST)
        old = event.ended_at
        event.ended_at = ended_at
        event.save(update_fields=["ended_at"])
        changes.log_action(
            event,
            FloodEventChange.Action.RESOLVED,
            request.user,
            field="ended_at",
            old_value="" if old is None else str(old),
            new_value=str(ended_at),
        )
        return self.detail_response(event)


class FloodEventArchiveView(_EventActionView):
    def post(self, request, pk):
        event = self.get_event(pk)
        if event.archived_at is None:
            event.archived_at = timezone.now()
            event.save(update_fields=["archived_at"])
            changes.log_action(event, FloodEventChange.Action.ARCHIVED, request.user)
        return self.detail_response(event)


class FloodEventRestoreView(_EventActionView):
    """Undo a soft-delete or an archive."""

    include_deleted = True

    def post(self, request, pk):
        event = self.get_event(pk)
        if event.deleted_at is not None or event.archived_at is not None:
            event.deleted_at = None
            event.archived_at = None
            event.save(update_fields=["deleted_at", "archived_at"])
            changes.log_action(event, FloodEventChange.Action.RESTORED, request.user)
        return self.detail_response(event)


class AutoDetectConfigView(RetrieveUpdateAPIView):
    """Read/update the auto-detection singleton (admin-only)."""

    permission_classes = [IsAdmin]
    serializer_class = AutoDetectConfigSerializer

    def get_object(self):
        return AutoDetectConfig.get_solo()


def _parse_dt(raw):
    """Parse an ISO date or datetime query param into a date, or None."""
    if not raw:
        return None
    dt = parse_datetime(raw)
    if dt is not None:
        return dt.date()
    return parse_date(raw)


class FloodEventReportsView(_OperatorWriteMixin, ListCreateAPIView):
    """Evidence reports (photos + narrative) for a flood event."""

    serializer_class = FloodEventReportSerializer

    def get_queryset(self):
        return (
            scope_queryset(
                FloodEventReport.objects.filter(
                    flood_event_id=self.kwargs["pk"], status=ReportStatus.VERIFIED
                ),
                self.request.user,
                "flood_event__barangay_id",
            )
            .select_related("reporter", "barangay", "reviewed_by")
            .prefetch_related("images")
        )

    def perform_create(self, serializer):
        event = get_object_or_404(FloodEvent, pk=self.kwargs["pk"])
        assert_barangay_access(self.request.user, event.barangay_id)
        report = serializer.save(
            flood_event=event, barangay=event.barangay, reporter=self.request.user
        )
        changes.log_action(
            event,
            FloodEventChange.Action.UPDATED,
            self.request.user,
            field="report",
            new_value=f"Added evidence report ({report.images.count()} photo(s))",
        )


_REPORT_QS = FloodEventReport.objects.select_related(
    "reporter", "barangay", "reviewed_by"
).prefetch_related("images")

# Residents can't flood the review queue: cap submissions per rolling day.
MAX_SUBMISSIONS_PER_DAY = 20


class FloodReportListCreateView(ListCreateAPIView):
    """Resident photo reports. Operators see the whole queue; residents their own."""

    serializer_class = FloodReportSubmitSerializer

    def get_serializer_class(self):
        return FloodReportSubmitSerializer if self.request.method == "POST" else FloodEventReportSerializer

    def get_queryset(self):
        user, params = self.request.user, self.request.query_params
        queryset = _REPORT_QS.order_by("-created_at")
        if not is_operator_user(user):
            return queryset.filter(reporter=user)
        queryset = scope_queryset(queryset, user)
        if (status_ := params.get("status")) in ReportStatus.values:
            queryset = queryset.filter(status=status_)
        ids = [b for b in (params.get("barangay") or "").split(",") if b.strip().isdigit()]
        if ids:
            queryset = queryset.filter(barangay_id__in=ids)
        if params.get("unlinked") == "true":
            queryset = queryset.filter(flood_event__isnull=True)
        # Date-sent range (inclusive), ISO date or datetime.
        if after := _parse_dt(params.get("sent_after")):
            queryset = queryset.filter(created_at__date__gte=after)
        if before := _parse_dt(params.get("sent_before")):
            queryset = queryset.filter(created_at__date__lte=before)
        return queryset

    def create(self, request, *args, **kwargs):
        if block := blocking.active_block(request.user):
            return Response(
                {
                    "detail": "You are blocked from sending reports."
                    if block.blocked_until is None
                    else f"You are blocked from sending reports until {block.blocked_until:%b %d, %Y}.",
                    "code": "reporter_blocked",
                    "permanent": block.blocked_until is None,
                    "until": block.blocked_until,
                },
                status=status.HTTP_403_FORBIDDEN,
            )
        since =timezone.now() - timedelta(days=1)
        if FloodEventReport.objects.filter(reporter=request.user, created_at__gte=since).count() >= MAX_SUBMISSIONS_PER_DAY:
            return Response(
                {"detail": "Daily report limit reached. Please try again tomorrow."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        data = serializer.validated_data
        barangay = data.get("barangay")
        if barangay is None:  # located by GPS
            barangay = report_linking.barangay_at(data["latitude"], data["longitude"])
            if barangay is None:
                raise ValidationError({"latitude": "That location isn't inside any Zamboanga City barangay."})
        event = report_linking.find_event(barangay.id, data["occurred_at"])
        report = serializer.save(
            barangay=barangay,
            flood_event=event,
            reporter=self.request.user,
            status=ReportStatus.PENDING,
        )
        serializer.instance = _REPORT_QS.get(pk=report.pk)


class FloodReportReviewView(APIView):
    """Operator verifies or rejects a report, optionally (re)linking it to an event."""

    permission_classes = [IsOperator]

    def post(self, request, pk):
        report = get_object_or_404(_REPORT_QS, pk=pk)
        assert_barangay_access(request.user, report.barangay_id)
        form = FloodReportReviewSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        if data.get("flood_event") is not None:
            assert_barangay_access(request.user, data["flood_event"].barangay_id)
        if "flood_event" in data:
            report.flood_event = data["flood_event"]
        if data["status"] == ReportStatus.VERIFIED and report.flood_event is None:
            raise ValidationError({"flood_event": "Link a flood event before verifying."})
        report.status = data["status"]
        report.review_note = data.get("review_note", report.review_note)
        report.reviewed_by = request.user
        report.reviewed_at = timezone.now()
        report.save()
        if report.status == ReportStatus.VERIFIED:
            changes.log_action(
                report.flood_event,
                FloodEventChange.Action.UPDATED,
                request.user,
                field="report",
                new_value=f"Verified resident report #{report.pk} ({report.images.count()} photo(s))",
            )
        return Response(FloodEventReportSerializer(report, context={"request": request}).data)


class _ReporterBlockView(APIView):
    """Shared lookup: the resident who sent a report (never an operator/admin)."""

    permission_classes = [IsOperator]

    def reporter(self, pk):
        report = get_object_or_404(FloodEventReport.objects.select_related("reporter"), pk=pk)
        assert_barangay_access(self.request.user, report.barangay_id)
        user = report.reporter
        if user is None:
            raise ValidationError({"detail": "This report has no sender to block."})
        if user.is_operator or user.is_staff or user.is_superuser:
            raise ValidationError({"detail": "Operators and admins can't be blocked."})
        return user


class FloodReportBlockView(_ReporterBlockView):
    """Block a report's sender from reporting for N days (omit ``days`` = permanent)."""

    def post(self, request, pk):
        user = self.reporter(pk)
        form = ReporterBlockSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        block = blocking.block(
            user,
            days=form.validated_data.get("days"),
            reason=form.validated_data["reason"],
            by=request.user,
            report=get_object_or_404(FloodEventReport, pk=pk),
        )
        return Response(
            {"until": block.blocked_until, "permanent": block.blocked_until is None, "reason": block.reason},
            status=status.HTTP_201_CREATED,
        )


class FloodReportUnblockView(_ReporterBlockView):
    def post(self, request, pk):
        blocking.lift(self.reporter(pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


class BlockedSenderListView(ListAPIView):
    """Anonymised list of currently blocked senders: only their photos, never who they are."""

    permission_classes = [IsOperator]
    serializer_class = BlockedSenderSerializer
    pagination_class = None

    def get_queryset(self):
        return blocking.active_blocks()


class BlockedSenderUnblockView(APIView):
    """Lift a block by its id (the list never reveals the user)."""

    permission_classes = [IsOperator]

    def post(self, request, pk):
        block = get_object_or_404(blocking.active_blocks(), pk=pk)
        blocking.lift(block.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class FloodUpdatesView(APIView):
    """GET live flood circles (any signed-in user); POST marks a flood (operator)."""

    def get_permissions(self):
        return [IsOperator()] if self.request.method == "POST" else super().get_permissions()

    def get(self, request):
        flood_updates.expire_due()
        qs = flood_updates.active_updates().select_related("origin_barangay", "created_by")
        return Response(FloodUpdateSerializer(qs, many=True).data)

    @transaction.atomic
    def post(self, request):
        form = FloodUpdateCreateSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        d = form.validated_data
        origin = report_linking.barangay_at(d["lat"], d["lng"])
        if origin is None:
            raise ValidationError({"detail": "That point isn't inside any Zamboanga City barangay."})
        assert_barangay_access(request.user, origin.id)
        # Same rule as a point evacuation: a scoped operator's circle must stay mostly
        # inside their barangays, with only limited spill into bordering ones.
        _, area = build_circle(d["lat"], d["lng"], d["radius_m"])
        check = check_scope(area, request.user.barangay_scope())
        if not check["allowed"]:
            return Response(
                {"detail": check["error"], "code": "radius_out_of_scope", **check},
                status=status.HTTP_400_BAD_REQUEST,
            )
        report = d.get("report")
        if report is not None:
            assert_barangay_access(request.user, report.barangay_id)
            if report.status == ReportStatus.VERIFIED and report.flood_event_id:
                raise ValidationError({"report": "This report is already verified and linked to an event."})
        update = flood_updates.create(
            lat=d["lat"], lng=d["lng"], radius_m=d["radius_m"], actor=request.user,
            name=d["name"], severity=d.get("severity"), report=report,
        )
        if report is not None:  # marking the flood is the verification
            report.status = ReportStatus.VERIFIED
            report.reviewed_by = request.user
            report.reviewed_at = timezone.now()
            report.save(update_fields=["status", "reviewed_by", "reviewed_at"])
            changes.log_action(
                update.flood_event, FloodEventChange.Action.UPDATED, request.user,
                field="report", new_value=f"Verified resident report #{report.pk} via map flood update",
            )
        return Response(FloodUpdateSerializer(update).data, status=status.HTTP_201_CREATED)


class FloodUpdateResolveView(APIView):
    """Operator marks the flood resolved, removing the circle from the map."""

    permission_classes = [IsOperator]

    def post(self, request, pk):
        update = get_object_or_404(flood_updates.active_updates(), pk=pk)
        assert_barangay_access(request.user, update.flood_event.barangay_id)
        flood_updates.resolve(update, actor=request.user)
        return Response(FloodUpdateSerializer(update).data)

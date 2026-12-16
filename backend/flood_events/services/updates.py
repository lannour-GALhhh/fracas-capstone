"""Flood updates: the violet map circle + its auto-created pending flood event."""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from barangays.models import Barangay
from evacuation.services.radius import affected_barangays, build_circle

from ..models import FloodEvent, FloodEventChange, FloodUpdate, SourceKind, SourceType
from . import changes


def active_updates():
    """Updates still showing: not resolved and not past their 24h expiry."""
    return FloodUpdate.objects.filter(resolved_at__isnull=True, expires_at__gt=timezone.now())


def _close_event(event: FloodEvent, actor, when) -> None:
    """End the linked event (leaving it pending for review) if it is still open."""
    if event.ended_at is None:
        event.ended_at = max(when, event.occurred_at)
        event.save(update_fields=["ended_at"])
        changes.log_action(
            event, FloodEventChange.Action.RESOLVED, actor,
            field="ended_at", new_value=str(event.ended_at),
        )


@transaction.atomic
def create(*, lat, lng, radius_m, actor, name="", severity=None, report=None) -> FloodUpdate:
    center, area = build_circle(lat, lng, radius_m)
    origin = Barangay.objects.filter(boundary__contains=center).first()
    now = timezone.now()
    event = FloodEvent.objects.create(
        barangay=origin,
        occurred_at=now,
        severity=severity or "moderate",
        source_kind=SourceKind.MANUAL,
        source_type=SourceType.OPERATOR,
        reported_by=actor,
        is_confirmed=False,  # pending until an operator confirms it in Flood History
        source="Map flood update" + (f" (report #{report.pk})" if report else ""),
        summary=name,
    )
    changes.log_action(
        event, FloodEventChange.Action.CREATED, actor,
        field="flood_update", new_value=f"{radius_m} m @ {lat:.5f},{lng:.5f} (pending)",
    )
    update = FloodUpdate.objects.create(
        flood_event=event, source_report=report, name=name, center=center,
        radius_m=radius_m, area=area, barangays=affected_barangays(area),
        origin_barangay=origin, created_by=actor, expires_at=now + FloodUpdate.DEFAULT_TTL,
    )
    if report is not None:
        report.flood_event = event
        report.save(update_fields=["flood_event"])
    return update


@transaction.atomic
def resolve(update: FloodUpdate, *, actor=None, expired=False) -> FloodUpdate:
    now = timezone.now()
    if update.resolved_at is None:
        update.resolved_at = min(now, update.expires_at) if expired else now
        update.resolved_by = FloodUpdate.ResolvedBy.EXPIRED if expired else FloodUpdate.ResolvedBy.OPERATOR
        update.save(update_fields=["resolved_at", "resolved_by"])
        _close_event(update.flood_event, actor, update.resolved_at)
    return update


def expire_due() -> int:
    """Close every update past its 24h window. Safe to run any number of times."""
    due = list(
        FloodUpdate.objects.filter(resolved_at__isnull=True, expires_at__lte=timezone.now())
        .select_related("flood_event")
    )
    for update in due:
        resolve(update, expired=True)
    return len(due)

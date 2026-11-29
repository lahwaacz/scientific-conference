import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.conf import settings
from django.core.mail import EmailMessage
from django.db.models import F
from django.utils import timezone

from core.models import Notification

MAX_ATTEMPTS = 3
BACKOFF_BASE_SECONDS = 60
LEASE_SECONDS = 120


def _now() -> datetime:
    return timezone.now()


def _monotonic() -> float:
    return time.monotonic()


@dataclass
class DrainSummary:
    """Mutable counters accumulated while draining one batch."""

    due: int = 0
    reclaimed: int = 0
    sent: int = 0
    retrying: int = 0
    failed: int = 0
    skipped: int = 0
    lost_lease: int = 0
    stopped_early: bool = False


def reclaim_expired(now: datetime | None = None) -> int:
    if now is None:
        now = _now()
    return Notification.objects.filter(
        status="sending", lease_expires_at__lt=now
    ).update(
        status="retrying",
        next_attempt_at=now,
        lease_token=None,
        lease_expires_at=None,
    )


def claim_one(notification_id: int, now: datetime | None = None) -> Notification | None:
    if now is None:
        now = _now()
    token = uuid.uuid4()
    claimed = Notification.objects.filter(
        pk=notification_id,
        status__in=("pending", "retrying"),
        next_attempt_at__lte=now,
    ).update(
        status="sending",
        lease_token=token,
        lease_expires_at=now + timedelta(seconds=LEASE_SECONDS),
    )
    if claimed == 0:
        return None
    return Notification.objects.get(pk=notification_id, lease_token=token)


def _deliver_claimed(notification: Notification) -> str:
    if not notification.recipient:
        updated = Notification.objects.filter(
            pk=notification.pk,
            status="sending",
            lease_token=notification.lease_token,
        ).update(status="skipped", lease_token=None, lease_expires_at=None)
        return "skipped" if updated else "not_claimed"

    try:
        EmailMessage(
            subject=notification.subject,
            body=notification.body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[notification.recipient],
        ).send(using="default")
    except Exception as exc:  # noqa: BLE001
        return _record_failure(notification, exc)

    updated = Notification.objects.filter(
        pk=notification.pk,
        status="sending",
        lease_token=notification.lease_token,
    ).update(
        status="sent",
        attempts=F("attempts") + 1,
        sent_at=_now(),
        last_error="",
        lease_token=None,
        lease_expires_at=None,
    )
    return "sent" if updated else "not_claimed"


def _record_failure(
    notification: Notification, exc: Exception, *, prefix: str = ""
) -> str:
    now = _now()
    attempts = notification.attempts + 1
    terminal = attempts >= MAX_ATTEMPTS
    backoff = BACKOFF_BASE_SECONDS * 2 ** (attempts - 1)
    updated = Notification.objects.filter(
        pk=notification.pk,
        status="sending",
        lease_token=notification.lease_token,
    ).update(
        status="failed" if terminal else "retrying",
        attempts=attempts,
        last_error=f"{prefix}{exc}"[:2000],
        next_attempt_at=now if terminal else now + timedelta(seconds=backoff),
        lease_token=None,
        lease_expires_at=None,
    )
    if not updated:
        return "not_claimed"
    return "failed" if terminal else "retrying"


def _record_unexpected_failure(notification: Notification, exc: Exception) -> str:
    # The row is still ours only while the lease holds; a reclaimed row makes
    # the fenced update a no-op instead of clobbering the new owner.
    return _record_failure(notification, exc, prefix="unexpected delivery error: ")


def _deliver(notification: Notification) -> str:
    try:
        return _deliver_claimed(notification)
    except Exception as exc:  # noqa: BLE001
        return _record_unexpected_failure(notification, exc)


def deliver_one(notification_id: int) -> str:
    notification = claim_one(notification_id)
    if notification is None:
        return "not_claimed"
    return _deliver(notification)


def drain_due(limit: int = 500, max_seconds: float | None = None) -> DrainSummary:
    summary = DrainSummary(reclaimed=reclaim_expired())
    now = _now()
    notification_ids = list(
        Notification.objects.filter(
            status__in=("pending", "retrying"), next_attempt_at__lte=now
        )
        .order_by("next_attempt_at", "pk")
        .values_list("pk", flat=True)[:limit]
    )
    summary.due = len(notification_ids)
    started = _monotonic()

    for notification_id in notification_ids:
        if max_seconds is not None and _monotonic() - started >= max_seconds:
            summary.stopped_early = True
            break
        notification = claim_one(notification_id)
        if notification is None:
            continue
        outcome = _deliver(notification)
        if outcome == "not_claimed":
            summary.lost_lease += 1
        else:
            setattr(summary, outcome, getattr(summary, outcome) + 1)

    return summary


def preview_due(limit: int = 500, now: datetime | None = None) -> tuple[int, int]:
    if now is None:
        now = _now()
    expired_ids = list(
        Notification.objects.filter(
            status="sending", lease_expires_at__lt=now
        ).values_list("pk", flat=True)
    )
    candidates = [
        (row.next_attempt_at, row.pk)
        for row in Notification.objects.filter(
            status__in=("pending", "retrying"), next_attempt_at__lte=now
        ).only("pk", "next_attempt_at")
    ]
    candidates.extend((now, notification_id) for notification_id in expired_ids)
    candidates.sort()
    return min(len(candidates), limit), len(expired_ids)

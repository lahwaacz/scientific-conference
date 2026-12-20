from django.conf import settings
from django.db import IntegrityError, transaction
from django.template.loader import render_to_string
from django.utils import timezone

from core.models import ConferenceManagers, Notification, NotificationPreference

from .compose import absolute_tracking_url as _absolute_tracking_url
from .compose import reference as _reference
from .compose import render_manual
from .delivery import deliver_one


def _truncate_subject(subject):
    # SQLite does not enforce max_length; an overlong subject would still be
    # an invalid (folded) mail header, so cap it here.
    return subject[:200]


def _render(template_name, context):
    return render_to_string(f"notifications/{template_name}", context)


def dispatch(notification_id) -> str | None:
    if settings.NOTIFICATIONS_DELIVERY != "inline":
        return None
    try:
        return deliver_one(notification_id)
    except Exception:  # noqa: BLE001
        # A claim-time failure leaves the row untouched or leased; recovery
        # belongs to the lease, never to an unfenced write from here.
        return None


def _create(
    *,
    conference,
    kind,
    audience,
    recipient,
    subject,
    body,
    submission,
    dedupe_key=None,
):
    if dedupe_key is not None:
        notification, created = Notification.objects.get_or_create(
            dedupe_key=dedupe_key,
            defaults={
                "conference": conference,
                "kind": kind,
                "audience": audience,
                "recipient": recipient,
                "subject": subject,
                "body": body,
                "submission": submission,
            },
        )
        if not created:
            # A duplicate event (retried request, repeated hook) reuses the
            # existing row without dispatching another send. A missed delivery
            # is recovered by the drain command, not by a repeated hook.
            return notification
    else:
        notification = Notification.objects.create(
            conference=conference,
            kind=kind,
            audience=audience,
            recipient=recipient,
            subject=subject,
            body=body,
            submission=submission,
        )
    # Dispatch only after the surrounding transaction commits, so delivery
    # never races an uncommitted row.
    transaction.on_commit(lambda: dispatch(notification.pk))
    return notification


def _organizer_recipients(conference, flag):
    """Ordered, deduplicated organizer recipients for one event kind.

    The info desk (when set) comes first, then opted-in managers by
    ascending user pk; the first candidate per case-insensitively
    normalized address wins, so the info desk beats a manager sharing
    its address and two managers sharing an address collapse to the
    lowest user pk. Each entry is ``(address, user)`` with ``user=None``
    for the info desk. A preference row alone grants nothing: a manager
    is only eligible while active and either a superuser or a current
    grant holder for this conference. Recipients are resolved at
    enqueue time as a snapshot — later preference, grant or e-mail
    changes affect future events only.
    """
    candidates = []
    info_desk = (conference.info_desk_email or "").strip()
    if info_desk:
        candidates.append((info_desk, None))
    granted_user_ids = set(
        ConferenceManagers.objects.filter(conference=conference).values_list(
            "user_id", flat=True
        )
    )
    preferences = NotificationPreference.objects.filter(
        conference=conference, **{flag: True}
    ).select_related("user")
    for preference in sorted(preferences, key=lambda row: row.user.pk):
        user = preference.user
        if not user.is_active:
            continue
        if not (user.is_superuser or user.pk in granted_user_ids):
            continue
        address = (user.email or "").strip()
        if not address:
            continue
        candidates.append((address, user))
    winners = []
    seen = set()
    for address, user in candidates:
        normalized = address.casefold()
        if normalized in seen:
            continue
        seen.add(normalized)
        winners.append((address, user))
    return winners


def notify_submission_received(submission):
    if not submission.email:
        return

    conference = submission.conference
    reference = _reference(submission)
    info_desk_email = conference.info_desk_email

    participant_context = {
        "conference": conference,
        "submission": submission,
        "reference": reference,
        "tracking_url": _absolute_tracking_url(conference, submission),
        "info_desk_email": info_desk_email,
    }
    _create(
        conference=conference,
        kind="submission_received",
        audience="participant",
        recipient=submission.email,
        subject=_truncate_subject(
            f"[{conference.title}] Submission received — {reference}"
        ),
        body=_render("submission_received.txt", participant_context),
        submission=submission,
        dedupe_key=f"submission_received:participant:{submission.pk}",
    )

    # Organizer copies stay token-free: the context deliberately carries no
    # tracking URL, so a shared mailbox never receives a bearer link.
    organizer_context = {
        "conference": conference,
        "submission": submission,
        "reference": reference,
        "info_desk_email": info_desk_email,
    }
    for recipient, user in _organizer_recipients(
        conference, "notify_submission_received"
    ):
        _create(
            conference=conference,
            kind="submission_received",
            audience="organizer",
            recipient=recipient,
            subject=_truncate_subject(
                f"[{conference.title}] New submission {reference}"
            ),
            body=_render("submission_received_organizer.txt", organizer_context),
            submission=submission,
            dedupe_key=(
                f"submission_received:organizer:{submission.pk}:user:{user.pk}"
                if user is not None
                else f"submission_received:organizer:{submission.pk}"
            ),
        )


def notify_submission_published(submission):
    if not submission.email:
        return

    conference = submission.conference
    context = {
        "conference": conference,
        "submission": submission,
    }
    _create(
        conference=conference,
        kind="submission_published",
        audience="participant",
        recipient=submission.email,
        subject=_truncate_subject(
            f"[{conference.title}] Your submission has been published"
        ),
        body=_render("submission_published.txt", context),
        submission=submission,
        dedupe_key=None,
    )


def notify_submission_updated(submission, was_approved):
    if not submission.email:
        return

    conference = submission.conference
    reference = _reference(submission)
    info_desk_email = conference.info_desk_email

    participant_context = {
        "conference": conference,
        "submission": submission,
        "reference": reference,
        "tracking_url": _absolute_tracking_url(conference, submission),
        "info_desk_email": info_desk_email,
        "was_approved": was_approved,
    }
    _create(
        conference=conference,
        kind="submission_updated",
        audience="participant",
        recipient=submission.email,
        subject=_truncate_subject(
            f"[{conference.title}] Submission updated — {reference}"
        ),
        body=_render("submission_updated.txt", participant_context),
        submission=submission,
        dedupe_key=None,
    )

    organizer_context = {
        "conference": conference,
        "submission": submission,
        "reference": reference,
        "info_desk_email": info_desk_email,
        "was_approved": was_approved,
    }
    # No dedupe key: every successful tracking edit notifies again.
    for recipient, _user in _organizer_recipients(
        conference, "notify_submission_updated"
    ):
        _create(
            conference=conference,
            kind="submission_updated",
            audience="organizer",
            recipient=recipient,
            subject=_truncate_subject(
                f"[{conference.title}] Submission {reference} updated"
            ),
            body=_render("submission_updated_organizer.txt", organizer_context),
            submission=submission,
            dedupe_key=None,
        )


class ManualBatchConflict(Exception):
    """The batch_id was already recorded with a different payload."""


def manual_batch_prefix(conference, batch_id):
    return f"manual:{conference.pk}:{batch_id}:"


def manual_dedupe_key(conference, batch_id, submission):
    return f"{manual_batch_prefix(conference, batch_id)}{submission.pk}"


def _existing_manual_batch(conference, batch_id):
    return list(
        Notification.objects.filter(
            conference=conference,
            kind="manual",
            dedupe_key__startswith=manual_batch_prefix(conference, batch_id),
        )
    )


def _verify_manual_replay(existing, rendered, dedupe_keys, created_by):
    """Raise ManualBatchConflict unless ``existing`` is exactly this batch.

    Same submissions, same trimmed recipients, same rendered text and
    the same creator — anything else is a different payload recorded
    under the same batch id.
    """
    expected = {
        dedupe_keys[submission.pk]: (submission, subject, body)
        for submission, subject, body in rendered
    }
    by_key = {row.dedupe_key: row for row in existing}
    if len(by_key) != len(expected) or set(by_key) != set(expected):
        raise ManualBatchConflict(
            "The batch was already recorded with different recipients."
        )
    created_by_id = created_by.pk if created_by is not None else None
    for key, (submission, subject, body) in expected.items():
        row = by_key[key]
        if (
            row.submission_id != submission.pk
            or row.recipient != submission.email.strip()
            or row.subject != subject
            or row.body != body
            or row.created_by_id != created_by_id
        ):
            raise ManualBatchConflict(
                "The batch was already recorded with different contents."
            )


def notify_manual_messages(
    *,
    conference,
    submissions,
    subject_template,
    body_template,
    batch_id,
    created_by,
):
    """Record one manual participant message per selected submission.

    Every recipient is validated and rendered before any row is
    written (all-or-nothing at the database level; SMTP delivery stays
    outside this contract). The client-supplied ``batch_id`` derives
    every dedupe key, so retrying the same request replays the existing
    rows idempotently instead of duplicating them, while a different
    payload under the same ``batch_id`` raises ManualBatchConflict.
    Returns ``(notifications, created)`` with the rows in the supplied
    submission order.
    """
    rendered = []
    for submission in submissions:
        subject, body = render_manual(
            conference, submission, subject_template, body_template
        )
        rendered.append((submission, subject, body))
    keys = {
        submission.pk: manual_dedupe_key(conference, batch_id, submission)
        for submission, _subject, _body in rendered
    }
    existing = _existing_manual_batch(conference, batch_id)
    if existing:
        _verify_manual_replay(existing, rendered, keys, created_by)
        by_key = {row.dedupe_key: row for row in existing}
        return [by_key[keys[submission.pk]] for submission, _, _ in rendered], 0

    rows = []
    try:
        with transaction.atomic():
            for submission, subject, body in rendered:
                # Plain create (not get_or_create): a concurrent same-batch
                # request must surface as IntegrityError so the payload can
                # be compared, never silently swallowed as a replay.
                rows.append(
                    Notification.objects.create(
                        conference=conference,
                        kind="manual",
                        audience="participant",
                        recipient=submission.email.strip(),
                        subject=subject,
                        body=body,
                        submission=submission,
                        dedupe_key=keys[submission.pk],
                        created_by=created_by,
                    )
                )
            for row in rows:
                transaction.on_commit(lambda pk=row.pk: dispatch(pk))
    except IntegrityError:
        existing = _existing_manual_batch(conference, batch_id)
        _verify_manual_replay(existing, rendered, keys, created_by)
        by_key = {row.dedupe_key: row for row in existing}
        return [by_key[keys[submission.pk]] for submission, _, _ in rendered], 0
    return rows, len(rows)


def requeue_notifications(notification_ids):
    """Requeue the pending/failed subset of ``notification_ids``.

    Rows in any other state are left untouched: a ``sending`` row is
    lease-owned by a worker, a ``retrying`` row already has an attempt
    scheduled. The requeue preserves ``attempts`` / ``last_error`` /
    ``sent_at`` (a requeued row at three attempts gets exactly one more
    try, matching the admin action) and merely clears the lease and
    schedules the next attempt now. Dispatch is registered through
    ``transaction.on_commit``, so it runs immediately in autocommit and
    after commit inside an atomic block. Returns the pks actually
    transitioned.
    """
    pks = list(dict.fromkeys(notification_ids))
    if not pks:
        return []
    now = timezone.now()
    transitioned = []
    with transaction.atomic():
        for pk in pks:
            updated = Notification.objects.filter(
                pk=pk, status__in=("pending", "failed")
            ).update(
                status="pending",
                next_attempt_at=now,
                lease_token=None,
                lease_expires_at=None,
            )
            if not updated:
                continue
            transitioned.append(pk)
            transaction.on_commit(lambda pk=pk: dispatch(pk))
    return transitioned

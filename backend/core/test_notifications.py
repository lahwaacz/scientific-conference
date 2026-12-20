"""Tests for database-backed notification delivery."""

import signal
import uuid
from datetime import date, timedelta
from io import StringIO

import pytest
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.mail import EmailMessage
from django.core.management import CommandError, call_command
from django.test import RequestFactory
from django.test import TestCase as _DjangoTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .admin import NotificationAdmin
from .conftest import api
from .models import (
    ConferenceManagers,
    Notification,
    NotificationPreference,
    ParticipantSubmission,
)
from .notifications import (
    delivery,
    notify_submission_received,
    notify_submission_updated,
)
from .notifications.delivery import deliver_one

pytestmark = pytest.mark.django_db

User = get_user_model()

CREATE_PAYLOAD = {
    "name": "Jane Doe",
    "email": "jane@example.com",
    "affiliation": "CTU",
    "abstract_title": "Numerical Methods",
    "abstract_text": "Some abstract text",
    "additional_authors": "",
    "additional_affiliations": "",
    "arrival_date": "2026-09-10",
    "departure_date": "2026-09-12",
    "info": "",
    "is_student": False,
}

INFO_DESK_EMAIL = "info-desk@example.com"


@pytest.fixture(autouse=True)
def _notification_settings(settings):
    settings.PUBLIC_BASE_URL = "https://conf.example/"
    settings.NOTIFICATIONS_DELIVERY = "inline"


def capture_on_commit_callbacks():
    # Django 6.1 removed the standalone
    # django.test.utils.django_capture_on_commit_callbacks helper; the same
    # context manager survives as a (classmethod) TestCase method.
    return _DjangoTestCase.captureOnCommitCallbacks(execute=True)


def make_submission(conference, **overrides):
    data = {
        "name": "Jane Doe",
        "email": "jane@example.com",
        "affiliation": "CTU",
        "abstract_title": "Numerical Methods",
        "abstract_text": "Some abstract text",
        "arrival_date": date(2026, 9, 10),
        "departure_date": date(2026, 9, 12),
        "conference": conference,
    }
    data.update(overrides)
    return ParticipantSubmission.objects.create(**data)


def make_notification(conference, **overrides):
    data = {
        "conference": conference,
        "kind": "submission_received",
        "audience": "participant",
        "recipient": "jane@example.com",
        "subject": "Subject",
        "body": "Body",
    }
    data.update(overrides)
    return Notification.objects.create(**data)


def make_reference(conference, submission):
    return f"{conference.slug}-{submission.pk:04d}"


def make_tracking_url(conference, submission):
    return f"https://conf.example/{conference.slug}/#/track/{submission.tracking_token}"


def messages_to(address):
    return [message for message in mail.outbox if message.to == [address]]


def _raise_mail_error(self, *args, **kwargs):
    raise RuntimeError("smtp connection lost")


def _raise_unexpected(notification):
    raise RuntimeError("database went away")


def test_notification_supports_database_delivery_leases(wsc):
    notification = make_notification(wsc)

    assert notification.next_attempt_at is not None
    assert notification.lease_token is None
    assert notification.lease_expires_at is None
    assert ("sending", "Sending") in Notification.STATUS_CHOICES


class TestSubmissionReceived:
    def setup_method(self):
        self.client = APIClient()

    def test_post_sends_the_participant_confirmation(self, wsc):
        with capture_on_commit_callbacks():
            response = self.client.post(api("submit/"), CREATE_PAYLOAD, format="json")

        assert response.status_code == 201
        submission = ParticipantSubmission.objects.get(conference=wsc)
        reference = make_reference(wsc, submission)

        assert Notification.objects.filter(conference=wsc).count() == 1
        notification = Notification.objects.get(
            conference=wsc, kind="submission_received", audience="participant"
        )
        assert notification.status == "sent"
        assert notification.recipient == "jane@example.com"
        assert notification.submission == submission
        assert notification.sent_at is not None
        assert notification.subject == (
            f"[{wsc.title}] Submission received — {reference}"
        )

        assert len(mail.outbox) == 1
        message = mail.outbox[0]
        assert message.to == ["jane@example.com"]
        assert reference in message.body
        assert make_tracking_url(wsc, submission) in message.body
        assert "Arrival:" in message.body
        assert "Departure:" in message.body

    def test_post_omits_dates_when_registration_does_not_collect_them(self, wsc):
        wsc.registration_collect_dates = False
        wsc.date_start = date(2027, 9, 10)
        wsc.date_end = date(2027, 9, 12)
        wsc.info_desk_email = INFO_DESK_EMAIL
        wsc.save()

        payload = {
            key: value
            for key, value in CREATE_PAYLOAD.items()
            if key not in {"arrival_date", "departure_date"}
        }
        with capture_on_commit_callbacks():
            response = self.client.post(api("submit/"), payload, format="json")

        assert response.status_code == 201, response.data
        assert len(mail.outbox) == 2
        for message in mail.outbox:
            assert "Arrival:" not in message.body
            assert "Departure:" not in message.body

    def test_post_copies_the_organizer_without_the_tracking_link(self, wsc):
        wsc.info_desk_email = INFO_DESK_EMAIL
        wsc.save()

        with capture_on_commit_callbacks():
            response = self.client.post(api("submit/"), CREATE_PAYLOAD, format="json")

        assert response.status_code == 201
        submission = ParticipantSubmission.objects.get(conference=wsc)
        reference = make_reference(wsc, submission)

        assert Notification.objects.filter(conference=wsc).count() == 2
        organizer = Notification.objects.get(
            conference=wsc, kind="submission_received", audience="organizer"
        )
        assert organizer.recipient == INFO_DESK_EMAIL
        assert organizer.status == "sent"
        assert organizer.subject == f"[{wsc.title}] New submission {reference}"

        assert len(mail.outbox) == 2
        organizer_messages = messages_to(INFO_DESK_EMAIL)
        assert len(organizer_messages) == 1
        body = organizer_messages[0].body
        assert reference in body
        assert "jane@example.com" in body
        assert "Arrival:" in body
        assert "Departure:" in body
        assert submission.tracking_token not in body
        assert "/#/track" not in body

    def test_post_without_an_info_desk_sends_no_organizer_copy(self, wsc):
        with capture_on_commit_callbacks():
            response = self.client.post(api("submit/"), CREATE_PAYLOAD, format="json")

        assert response.status_code == 201
        assert not Notification.objects.filter(audience="organizer").exists()
        assert len(mail.outbox) == 1


class TestServiceDedupe:
    def test_repeated_notify_delivers_only_one_message(self, wsc):
        submission = make_submission(wsc)

        with capture_on_commit_callbacks():
            notify_submission_received(submission)
            notify_submission_received(submission)

        participants = Notification.objects.filter(
            kind="submission_received", audience="participant"
        )
        assert participants.count() == 1
        notification = participants.get()
        assert notification.status == "sent"
        assert (
            Notification.objects.filter(
                dedupe_key=f"submission_received:participant:{submission.pk}"
            ).count()
            == 1
        )
        assert len(mail.outbox) == 1


class TestSubmissionUpdated:
    def setup_method(self):
        self.client = APIClient()

    def test_patch_notifies_the_participant_and_the_organizer(self, wsc):
        wsc.info_desk_email = INFO_DESK_EMAIL
        wsc.save()
        submission = make_submission(wsc)

        with capture_on_commit_callbacks():
            response = self.client.patch(
                api(f"track/{submission.tracking_token}/"),
                {"affiliation": "MIT"},
                format="json",
            )

        assert response.status_code == 200

        participant = Notification.objects.get(
            conference=wsc, kind="submission_updated", audience="participant"
        )
        assert participant.status == "sent"
        assert participant.recipient == "jane@example.com"
        assert "Status: Pending" in participant.body
        assert make_tracking_url(wsc, submission) in participant.body

        organizer = Notification.objects.get(
            conference=wsc, kind="submission_updated", audience="organizer"
        )
        assert organizer.recipient == INFO_DESK_EMAIL
        assert organizer.status == "sent"
        # The shared mailbox never sees the tracking link (a bearer capability).
        assert submission.tracking_token not in organizer.body
        assert "/#/track" not in organizer.body

        assert len(mail.outbox) == 2

    def test_patch_after_approval_says_it_went_back_to_review(self, wsc):
        wsc.info_desk_email = INFO_DESK_EMAIL
        wsc.save()
        submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            submission.publish()
        assert len(mail.outbox) == 1  # the queued publication mail
        mail.outbox.clear()

        with capture_on_commit_callbacks():
            response = self.client.patch(
                api(f"track/{submission.tracking_token}/"),
                {"abstract_text": "Participant-edited text"},
                format="json",
            )

        assert response.status_code == 200
        submission.refresh_from_db()
        assert submission.status == "pending"

        participant = Notification.objects.get(
            conference=wsc, kind="submission_updated", audience="participant"
        )
        assert "returned to review" in participant.body

        organizer = Notification.objects.get(
            conference=wsc, kind="submission_updated", audience="organizer"
        )
        assert organizer.recipient == INFO_DESK_EMAIL
        assert "returned it to review" in " ".join(organizer.body.split())

        assert len(mail.outbox) == 2


class TestBlankRecipient:
    def test_blank_submission_email_creates_no_rows(self, wsc):
        # ORM-only on purpose: the API requires an e-mail, so a blank one
        # can only reach the service from a code path outside registration.
        submission = make_submission(wsc)
        submission.email = ""

        with capture_on_commit_callbacks():
            notify_submission_received(submission)

        assert Notification.objects.count() == 0
        assert len(mail.outbox) == 0

    def test_blank_notification_recipient_is_skipped_without_an_attempt(self, wsc):
        notification = make_notification(wsc, recipient="")

        assert deliver_one(notification.pk) == "skipped"

        notification.refresh_from_db()
        assert notification.status == "skipped"
        assert notification.attempts == 0
        assert notification.lease_token is None
        assert notification.lease_expires_at is None
        assert len(mail.outbox) == 0


class TestDeliveryFencing:
    def test_reprocessing_a_sent_row_does_not_resend(self, wsc):
        notification = make_notification(wsc)

        assert deliver_one(notification.pk) == "sent"
        assert deliver_one(notification.pk) == "not_claimed"

        notification.refresh_from_db()
        assert notification.status == "sent"
        assert notification.attempts == 1
        assert notification.lease_token is None
        assert notification.lease_expires_at is None
        assert len(mail.outbox) == 1

    def test_active_lease_prevents_another_claim(self, wsc):
        notification = make_notification(
            wsc,
            status="sending",
            lease_token=uuid.uuid4(),
            lease_expires_at=timezone.now() + timedelta(minutes=5),
        )

        assert deliver_one(notification.pk) == "not_claimed"

        notification.refresh_from_db()
        assert notification.status == "sending"
        assert notification.attempts == 0
        assert len(mail.outbox) == 0

    def test_second_claim_of_the_same_pending_row_is_rejected(self, wsc):
        notification = make_notification(wsc)

        first = delivery.claim_one(notification.pk)
        second = delivery.claim_one(notification.pk)

        assert first is not None
        assert second is None
        notification.refresh_from_db()
        assert notification.status == "sending"
        assert notification.lease_token == first.lease_token

    def test_stale_failure_does_not_clobber_a_reclaimed_lease(self, wsc):
        notification = make_notification(wsc)
        stale = delivery.claim_one(notification.pk)
        assert stale is not None
        Notification.objects.filter(pk=notification.pk).update(
            lease_expires_at=timezone.now() - timedelta(minutes=1)
        )
        assert delivery.reclaim_expired() == 1
        current = delivery.claim_one(notification.pk)
        assert current is not None

        assert (
            delivery._record_unexpected_failure(stale, RuntimeError("late"))
            == "not_claimed"
        )

        notification.refresh_from_db()
        assert notification.status == "sending"
        assert notification.lease_token == current.lease_token
        assert notification.attempts == 0

    def test_stale_success_does_not_clobber_a_reclaimed_lease(self, wsc):
        notification = make_notification(wsc)
        stale = delivery.claim_one(notification.pk)
        assert stale is not None
        Notification.objects.filter(pk=notification.pk).update(
            lease_expires_at=timezone.now() - timedelta(minutes=1)
        )
        assert delivery.reclaim_expired() == 1
        current = delivery.claim_one(notification.pk)
        assert current is not None

        assert delivery._deliver_claimed(stale) == "not_claimed"

        notification.refresh_from_db()
        assert notification.status == "sending"
        assert notification.lease_token == current.lease_token
        assert notification.attempts == 0
        assert len(mail.outbox) == 1


class TestLeaseRecovery:
    def test_expired_lease_is_reclaimed_and_delivered(self, wsc):
        notification = make_notification(
            wsc,
            status="sending",
            lease_token=uuid.uuid4(),
            lease_expires_at=timezone.now() - timedelta(minutes=1),
        )

        assert delivery.reclaim_expired() == 1
        notification.refresh_from_db()
        assert notification.status == "retrying"
        assert notification.lease_token is None
        assert notification.lease_expires_at is None

        out = StringIO()
        call_command("send_pending_notifications", stdout=out)

        notification.refresh_from_db()
        assert notification.status == "sent"
        assert len(mail.outbox) == 1
        assert "Delivered 1" in out.getvalue()


class TestDeliveryRetries:
    def test_first_failure_schedules_a_one_minute_retry(self, wsc, monkeypatch):
        notification = make_notification(wsc)
        monkeypatch.setattr(EmailMessage, "send", _raise_mail_error)
        before = timezone.now()

        assert deliver_one(notification.pk) == "retrying"

        notification.refresh_from_db()
        wait = (notification.next_attempt_at - before).total_seconds()
        assert notification.status == "retrying"
        assert notification.attempts == 1
        assert "smtp connection lost" in notification.last_error
        assert 55 <= wait <= 65
        assert notification.lease_token is None
        assert notification.lease_expires_at is None
        assert len(mail.outbox) == 0

    def test_second_failure_uses_exponential_backoff(self, wsc, monkeypatch):
        notification = make_notification(wsc, attempts=1)
        monkeypatch.setattr(EmailMessage, "send", _raise_mail_error)
        before = timezone.now()

        assert deliver_one(notification.pk) == "retrying"

        notification.refresh_from_db()
        wait = (notification.next_attempt_at - before).total_seconds()
        assert notification.status == "retrying"
        assert notification.attempts == 2
        assert 115 <= wait <= 125
        assert len(mail.outbox) == 0

    def test_third_failure_is_terminal(self, wsc, monkeypatch):
        notification = make_notification(wsc, attempts=2)
        monkeypatch.setattr(EmailMessage, "send", _raise_mail_error)

        assert deliver_one(notification.pk) == "failed"

        notification.refresh_from_db()
        assert notification.status == "failed"
        assert notification.attempts == 3
        assert "smtp connection lost" in notification.last_error
        assert notification.lease_token is None
        assert notification.lease_expires_at is None
        assert deliver_one(notification.pk) == "not_claimed"
        assert len(mail.outbox) == 0

    def test_success_after_a_failure_clears_the_error(self, wsc, monkeypatch):
        notification = make_notification(wsc)
        real_send = EmailMessage.send
        failing = {"active": True}

        def flaky_send(self, *args, **kwargs):
            if failing["active"]:
                raise RuntimeError("smtp connection lost")
            return real_send(self, *args, **kwargs)

        monkeypatch.setattr(EmailMessage, "send", flaky_send)

        assert deliver_one(notification.pk) == "retrying"
        notification.refresh_from_db()
        assert notification.status == "retrying"
        assert notification.attempts == 1

        failing["active"] = False
        Notification.objects.filter(pk=notification.pk).update(
            next_attempt_at=timezone.now() - timedelta(seconds=1)
        )
        assert deliver_one(notification.pk) == "sent"

        notification.refresh_from_db()
        assert notification.status == "sent"
        assert notification.attempts == 2
        assert notification.last_error == ""
        assert notification.sent_at is not None
        assert len(mail.outbox) == 1
        assert mail.outbox[0].to == ["jane@example.com"]

    def test_unexpected_finalisation_error_schedules_a_retry(self, wsc, monkeypatch):
        notification = make_notification(wsc)
        monkeypatch.setattr(delivery, "_deliver_claimed", _raise_unexpected)
        before = timezone.now()

        assert deliver_one(notification.pk) == "retrying"

        notification.refresh_from_db()
        wait = (notification.next_attempt_at - before).total_seconds()
        assert notification.status == "retrying"
        assert notification.attempts == 1
        assert notification.last_error.startswith("unexpected delivery error:")
        assert 55 <= wait <= 65
        assert notification.lease_token is None

    def test_repeated_unexpected_errors_become_terminal(self, wsc, monkeypatch):
        notification = make_notification(wsc, attempts=2)
        monkeypatch.setattr(delivery, "_deliver_claimed", _raise_unexpected)

        assert deliver_one(notification.pk) == "failed"

        notification.refresh_from_db()
        assert notification.status == "failed"
        assert notification.attempts == 3
        assert len(mail.outbox) == 0


class TestTerminalAndFutureRows:
    def test_failed_and_future_retrying_rows_are_not_due(self, wsc):
        failed = make_notification(
            wsc,
            status="failed",
            next_attempt_at=timezone.now() - timedelta(minutes=1),
        )
        retrying = make_notification(
            wsc,
            status="retrying",
            next_attempt_at=timezone.now() + timedelta(minutes=5),
        )
        out = StringIO()

        call_command("send_pending_notifications", stdout=out)

        failed.refresh_from_db()
        retrying.refresh_from_db()
        assert failed.status == "failed"
        assert retrying.status == "retrying"
        assert "of 0 due notification(s)." in out.getvalue()
        assert len(mail.outbox) == 0


class TestOutboxMode:
    def setup_method(self):
        self.client = APIClient()

    def test_post_leaves_a_pending_row_for_the_command(self, wsc, settings):
        settings.NOTIFICATIONS_DELIVERY = "outbox"

        with capture_on_commit_callbacks():
            response = self.client.post(api("submit/"), CREATE_PAYLOAD, format="json")

        assert response.status_code == 201
        notification = Notification.objects.get(conference=wsc)
        assert notification.status == "pending"
        assert len(mail.outbox) == 0

        out = StringIO()
        call_command("send_pending_notifications", stdout=out)

        notification.refresh_from_db()
        assert notification.status == "sent"
        assert len(mail.outbox) == 1
        assert "Delivered 1" in out.getvalue()

    def test_publish_leaves_a_pending_row_for_the_command(self, wsc, settings):
        settings.NOTIFICATIONS_DELIVERY = "outbox"
        submission = make_submission(wsc)

        with capture_on_commit_callbacks():
            submission.publish()

        notification = Notification.objects.get(kind="submission_published")
        assert notification.status == "pending"
        assert len(mail.outbox) == 0

        out = StringIO()
        call_command("send_pending_notifications", stdout=out)

        notification.refresh_from_db()
        assert notification.status == "sent"
        assert len(mail.outbox) == 1


class TestInlineFailureIsolation:
    def setup_method(self):
        self.client = APIClient()

    def test_mail_failure_keeps_the_201_and_schedules_a_retry(self, wsc, monkeypatch):
        monkeypatch.setattr(EmailMessage, "send", _raise_mail_error)

        with capture_on_commit_callbacks():
            response = self.client.post(api("submit/"), CREATE_PAYLOAD, format="json")

        assert response.status_code == 201
        notification = Notification.objects.get(conference=wsc)
        assert notification.status == "retrying"
        assert notification.attempts == 1
        assert "smtp connection lost" in notification.last_error
        assert len(mail.outbox) == 0

    def test_publish_survives_mail_failure_and_schedules_a_retry(
        self, wsc, monkeypatch
    ):
        submission = make_submission(wsc)
        monkeypatch.setattr(EmailMessage, "send", _raise_mail_error)

        with capture_on_commit_callbacks():
            submission.publish()

        submission.refresh_from_db()
        assert submission.status == "approved"
        notification = Notification.objects.get(kind="submission_published")
        assert notification.status == "retrying"
        assert notification.attempts == 1
        assert "smtp connection lost" in notification.last_error
        assert len(mail.outbox) == 0


class TestNotificationCreationAtomicity:
    def setup_method(self):
        self.client = APIClient()

    def test_create_rolls_back_when_notification_creation_fails(self, wsc, monkeypatch):
        def boom(submission):
            raise RuntimeError("template failed")

        monkeypatch.setattr("core.views.notify_submission_received", boom)

        with pytest.raises(RuntimeError), capture_on_commit_callbacks():
            self.client.post(api("submit/"), CREATE_PAYLOAD, format="json")

        assert not ParticipantSubmission.objects.filter(conference=wsc).exists()
        assert not Notification.objects.exists()

    def test_patch_rolls_back_when_notification_creation_fails(self, wsc, monkeypatch):
        submission = make_submission(wsc)

        def boom(submission, was_approved):
            raise RuntimeError("template failed")

        monkeypatch.setattr("core.views.notify_submission_updated", boom)

        with pytest.raises(RuntimeError), capture_on_commit_callbacks():
            self.client.patch(
                api(f"track/{submission.tracking_token}/"),
                {"affiliation": "MIT"},
                format="json",
            )

        submission.refresh_from_db()
        assert submission.affiliation == "CTU"
        assert not Notification.objects.exists()


class TestDrainCommand:
    def test_dry_run_reports_due_rows_and_expired_leases_without_changes(self, wsc):
        due = timezone.now() - timedelta(seconds=1)
        pending = make_notification(wsc, status="pending", next_attempt_at=due)
        retrying = make_notification(wsc, status="retrying", next_attempt_at=due)
        sending = make_notification(
            wsc,
            status="sending",
            lease_token=uuid.uuid4(),
            lease_expires_at=timezone.now() - timedelta(minutes=1),
        )
        out = StringIO()

        call_command("send_pending_notifications", "--dry-run", stdout=out)

        assert out.getvalue() == (
            "Would deliver 3 notification(s); 1 expired lease(s) would be reclaimed.\n"
        )
        assert Notification.objects.get(pk=pending.pk).status == "pending"
        assert Notification.objects.get(pk=retrying.pk).status == "retrying"
        assert Notification.objects.get(pk=sending.pk).status == "sending"
        assert len(mail.outbox) == 0

    def test_dry_run_counts_a_reclaimable_lease_as_deliverable(self, wsc):
        make_notification(
            wsc,
            status="sending",
            lease_token=uuid.uuid4(),
            lease_expires_at=timezone.now() - timedelta(minutes=1),
        )
        out = StringIO()

        call_command("send_pending_notifications", "--dry-run", stdout=out)

        assert out.getvalue() == (
            "Would deliver 1 notification(s); 1 expired lease(s) would be reclaimed.\n"
        )

    def test_dry_run_respects_the_limit(self, wsc):
        base = timezone.now() - timedelta(minutes=1)
        for index in range(3):
            make_notification(wsc, next_attempt_at=base + timedelta(seconds=index))
        out = StringIO()

        call_command(
            "send_pending_notifications", "--dry-run", "--limit", "2", stdout=out
        )

        assert out.getvalue() == (
            "Would deliver 2 notification(s); 0 expired lease(s) would be reclaimed.\n"
        )
        assert Notification.objects.filter(status="pending").count() == 3

    def test_limit_caps_the_batch(self, wsc):
        base = timezone.now() - timedelta(minutes=1)
        notifications = [
            make_notification(wsc, next_attempt_at=base + timedelta(seconds=index))
            for index in range(3)
        ]
        out = StringIO()

        call_command("send_pending_notifications", "--limit", "2", stdout=out)

        assert Notification.objects.get(pk=notifications[0].pk).status == "sent"
        assert Notification.objects.get(pk=notifications[1].pk).status == "sent"
        assert Notification.objects.get(pk=notifications[2].pk).status == "pending"
        assert len(mail.outbox) == 2
        assert "Delivered 2" in out.getvalue()

    def test_max_seconds_stops_before_claiming_untouched_rows(self, wsc, monkeypatch):
        base = timezone.now() - timedelta(minutes=1)
        notifications = [
            make_notification(wsc, next_attempt_at=base + timedelta(seconds=index))
            for index in range(3)
        ]
        ticks = iter([0.0, 0.0, 51.0])
        monkeypatch.setattr(delivery, "_monotonic", lambda: next(ticks))
        out = StringIO()

        call_command("send_pending_notifications", "--max-seconds", "50", stdout=out)

        assert Notification.objects.get(pk=notifications[0].pk).status == "sent"
        assert Notification.objects.get(pk=notifications[1].pk).status == "pending"
        assert Notification.objects.get(pk=notifications[2].pk).status == "pending"
        assert len(mail.outbox) == 1
        assert "(stopped at the time limit)" in out.getvalue()

    @pytest.mark.parametrize("arguments", [("--limit", "0"), ("--max-seconds", "0")])
    def test_non_positive_limits_are_rejected(self, arguments):
        with pytest.raises(CommandError):
            call_command("send_pending_notifications", *arguments)

    def test_loop_repeats_until_interrupted(self, wsc, monkeypatch):
        make_notification(wsc)
        calls = []
        real_drain = delivery.drain_due

        def counting_drain(**kwargs):
            calls.append(kwargs)
            return real_drain(**kwargs)

        class FakeTime:
            def __init__(self):
                self.sleeps = []

            def sleep(self, seconds):
                self.sleeps.append(seconds)
                if len(self.sleeps) == 2:
                    raise KeyboardInterrupt

        fake_time = FakeTime()
        monkeypatch.setattr(
            "core.management.commands.send_pending_notifications.drain_due",
            counting_drain,
        )
        monkeypatch.setattr(
            "core.management.commands.send_pending_notifications.time", fake_time
        )
        out = StringIO()

        call_command(
            "send_pending_notifications", "--loop", "--interval", "5", stdout=out
        )

        assert len(calls) == 2
        assert fake_time.sleeps == [5, 5]
        assert Notification.objects.get(conference=wsc).status == "sent"
        assert "Delivered 1" in out.getvalue()
        assert "Stopped the notification drain." in out.getvalue()

    def test_sigterm_handler_stops_the_drain(self):
        from core.management.commands.send_pending_notifications import (
            _stop_on_sigterm,
        )

        with pytest.raises(KeyboardInterrupt):
            _stop_on_sigterm(signal.SIGTERM, None)

    def test_loop_rejects_a_non_positive_interval(self):
        with pytest.raises(CommandError):
            call_command("send_pending_notifications", "--loop", "--interval", "0")

    def test_dry_run_rejects_loop(self):
        with pytest.raises(CommandError):
            call_command("send_pending_notifications", "--dry-run", "--loop")


class TestAdminResend:
    def test_resend_requeues_only_pending_and_failed_rows(self, wsc, settings):
        settings.NOTIFICATIONS_DELIVERY = "outbox"
        past = timezone.now() - timedelta(minutes=5)
        pending = make_notification(
            wsc, status="pending", next_attempt_at=past, lease_token=uuid.uuid4()
        )
        failed = make_notification(
            wsc,
            status="failed",
            next_attempt_at=past,
            lease_token=uuid.uuid4(),
            lease_expires_at=past,
        )
        sent = make_notification(wsc, status="sent", next_attempt_at=past)
        retrying = make_notification(wsc, status="retrying", next_attempt_at=past)
        unchanged = {
            row.pk: (row.status, row.next_attempt_at) for row in (sent, retrying)
        }
        model_admin = NotificationAdmin(Notification, admin.site)
        reported = []
        request = RequestFactory().get("/admin/core/notification/")

        def capture_message(request, message, level):
            reported.append(message)

        original_message_user = model_admin.message_user
        model_admin.message_user = capture_message
        try:
            model_admin.resend(request, Notification.objects.all())
        finally:
            model_admin.message_user = original_message_user

        before_resend = timezone.now()
        for notification in (pending, failed):
            notification.refresh_from_db()
            assert notification.status == "pending"
            assert past <= notification.next_attempt_at <= before_resend
            assert notification.lease_token is None
            assert notification.lease_expires_at is None
        for notification in (sent, retrying):
            notification.refresh_from_db()
            assert (notification.status, notification.next_attempt_at) == unchanged[
                notification.pk
            ]
        assert reported == ["Queued 2 notification(s) for delivery."]
        assert len(mail.outbox) == 0

    def test_resend_skips_a_row_claimed_by_a_concurrent_drain(self, wsc, settings):
        settings.NOTIFICATIONS_DELIVERY = "outbox"
        notification = make_notification(wsc)
        claimed = delivery.claim_one(notification.pk)
        assert claimed is not None
        model_admin = NotificationAdmin(Notification, admin.site)
        reported = []
        request = RequestFactory().get("/admin/core/notification/")

        def capture_message(request, message, level):
            reported.append(message)

        original_message_user = model_admin.message_user
        model_admin.message_user = capture_message
        try:
            model_admin.resend(request, Notification.objects.all())
        finally:
            model_admin.message_user = original_message_user

        notification.refresh_from_db()
        assert notification.status == "sending"
        assert notification.lease_token == claimed.lease_token
        assert reported == ["Queued 0 notification(s) for delivery."]
        assert len(mail.outbox) == 0

    def test_requeue_returns_only_deduplicated_transitioned_pks(self, wsc, settings):
        from .notifications import requeue_notifications

        settings.NOTIFICATIONS_DELIVERY = "outbox"
        pending = make_notification(wsc, status="pending")
        failed = make_notification(wsc, status="failed", attempts=3)
        sent = make_notification(wsc, status="sent")

        transitioned = requeue_notifications(
            [pending.pk, pending.pk, failed.pk, sent.pk]
        )

        assert transitioned == [pending.pk, failed.pk]
        pending.refresh_from_db()
        failed.refresh_from_db()
        assert pending.status == failed.status == "pending"
        assert failed.attempts == 3

    def test_resend_grants_one_attempt_without_resetting_attempts(
        self, wsc, settings, monkeypatch
    ):
        settings.NOTIFICATIONS_DELIVERY = "outbox"
        notification = make_notification(wsc, status="failed", attempts=3)
        model_admin = NotificationAdmin(Notification, admin.site)
        reported = []
        request = RequestFactory().get("/admin/core/notification/")

        def capture_message(request, message, level):
            reported.append(message)

        original_message_user = model_admin.message_user
        model_admin.message_user = capture_message
        try:
            model_admin.resend(request, Notification.objects.filter(pk=notification.pk))
        finally:
            model_admin.message_user = original_message_user

        notification.refresh_from_db()
        assert notification.status == "pending"
        assert notification.attempts == 3
        assert reported == ["Queued 1 notification(s) for delivery."]

        monkeypatch.setattr(EmailMessage, "send", _raise_mail_error)
        call_command("send_pending_notifications")

        notification.refresh_from_db()
        assert notification.status == "failed"
        assert notification.attempts == 4
        assert len(mail.outbox) == 0


class TestCrossConferenceIsolation:
    def setup_method(self):
        self.client = APIClient()

    def test_other_conference_uses_its_own_slug_and_info_desk(self, wsc, other):
        wsc.info_desk_email = "wsc-desk@example.com"
        wsc.save()
        other.info_desk_email = "other-desk@example.com"
        other.save()

        with capture_on_commit_callbacks():
            response = self.client.post(
                api("submit/", slug=other.slug), CREATE_PAYLOAD, format="json"
            )

        assert response.status_code == 201
        submission = ParticipantSubmission.objects.get(conference=other)

        participant = Notification.objects.get(conference=other, audience="participant")
        assert make_tracking_url(other, submission) in participant.body

        organizer = Notification.objects.get(conference=other, audience="organizer")
        assert organizer.recipient == "other-desk@example.com"
        assert not Notification.objects.filter(
            recipient="wsc-desk@example.com"
        ).exists()


class TestRejectedSubmissionEdit:
    def setup_method(self):
        self.client = APIClient()

    def test_patch_rejected_submission_sends_nothing(self, wsc):
        submission = make_submission(wsc)
        submission.reject("Not accepted")

        with capture_on_commit_callbacks():
            response = self.client.patch(
                api(f"track/{submission.tracking_token}/"),
                {"affiliation": "MIT"},
                format="json",
            )

        assert response.status_code == 403
        assert Notification.objects.count() == 0
        assert len(mail.outbox) == 0


def make_manager_user(username, email="", is_superuser=False, is_active=True):
    return User.objects.create_user(
        username=username,
        email=email,
        password="pw",
        is_superuser=is_superuser,
        is_active=is_active,
    )


def grant_access(conference, user):
    return ConferenceManagers.objects.create(conference=conference, user=user)


def opt_in(conference, user, received=False, updated=False):
    return NotificationPreference.objects.create(
        conference=conference,
        user=user,
        notify_submission_received=received,
        notify_submission_updated=updated,
    )


def organizer_rows(**filters):
    return Notification.objects.filter(audience="organizer", **filters)


class TestOrganizerFanoutReceived:
    def test_opted_in_manager_receives_a_token_free_copy(self, wsc):
        wsc.info_desk_email = INFO_DESK_EMAIL
        wsc.save()
        manager = make_manager_user("fan-manager", email="manager@example.com")
        grant_access(wsc, manager)
        opt_in(wsc, manager, received=True)

        submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_received(submission)

        assert organizer_rows().count() == 2
        manager_row = organizer_rows().get(recipient="manager@example.com")
        assert manager_row.kind == "submission_received"
        assert manager_row.status == "sent"
        assert manager_row.created_by is None
        assert manager_row.dedupe_key == (
            f"submission_received:organizer:{submission.pk}:user:{manager.pk}"
        )
        # Organizer copies never carry the bearer tracking link.
        assert submission.tracking_token not in manager_row.body
        assert "/#/track" not in manager_row.body
        assert make_reference(wsc, submission) in manager_row.body
        assert len(mail.outbox) == 3

    def test_disabled_manager_receives_no_copy(self, wsc):
        manager = make_manager_user("fan-off", email="off@example.com")
        grant_access(wsc, manager)
        opt_in(wsc, manager, received=False)

        submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_received(submission)

        assert organizer_rows().count() == 0
        assert len(mail.outbox) == 1

    def test_flags_toggle_each_event_independently(self, wsc):
        manager = make_manager_user("fan-flags", email="flags@example.com")
        grant_access(wsc, manager)
        opt_in(wsc, manager, received=True)

        received_submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_received(received_submission)
        assert organizer_rows().filter(recipient="flags@example.com").count() == 1

        with capture_on_commit_callbacks():
            notify_submission_updated(received_submission, was_approved=False)
        # received-only opt-in: no updated copy.
        assert organizer_rows().filter(recipient="flags@example.com").count() == 1

    def test_info_desk_and_managers_all_receive_copies(self, wsc):
        wsc.info_desk_email = INFO_DESK_EMAIL
        wsc.save()
        first = make_manager_user("fan-a", email="a@example.com")
        second = make_manager_user("fan-b", email="b@example.com")
        for manager in (first, second):
            grant_access(wsc, manager)
            opt_in(wsc, manager, received=True)

        submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_received(submission)

        assert set(organizer_rows().values_list("recipient", flat=True)) == {
            INFO_DESK_EMAIL,
            "a@example.com",
            "b@example.com",
        }
        assert len(mail.outbox) == 4

    def test_info_desk_wins_over_a_manager_sharing_its_address(self, wsc):
        wsc.info_desk_email = "Info@Example.com"
        wsc.save()
        manager = make_manager_user("fan-shadow", email="info@example.com")
        grant_access(wsc, manager)
        opt_in(wsc, manager, received=True)

        submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_received(submission)

        assert organizer_rows().count() == 1
        row = organizer_rows().get()
        # The info desk keeps the legacy key and its (trimmed) address.
        assert row.recipient == "Info@Example.com"
        assert row.dedupe_key == (f"submission_received:organizer:{submission.pk}")

    def test_two_managers_sharing_an_address_collapse_to_the_lowest_pk(self, wsc):
        # Django's user manager lowercases the domain part, so the two
        # stored addresses differ only in the local part and padding.
        first = make_manager_user("fan-low", email="ShaRed@Example.com")
        second = make_manager_user("fan-high", email=" shared@example.com ")
        assert first.pk < second.pk
        for manager in (first, second):
            grant_access(wsc, manager)
            opt_in(wsc, manager, received=True)

        submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_received(submission)

        assert organizer_rows().count() == 1
        row = organizer_rows().get()
        assert row.recipient == "ShaRed@example.com"
        assert row.dedupe_key == (
            f"submission_received:organizer:{submission.pk}:user:{first.pk}"
        )

    def test_participant_and_organizer_streams_are_never_deduplicated(self, wsc):
        wsc.info_desk_email = "JANE@example.com"
        wsc.save()

        submission = make_submission(wsc, email="jane@example.com")
        with capture_on_commit_callbacks():
            notify_submission_received(submission)

        participant = Notification.objects.get(
            audience="participant", kind="submission_received"
        )
        organizer = organizer_rows().get()
        # The participant copy carries the tracking link; the organizer
        # copy is token-free; both exist despite the shared address.
        assert make_tracking_url(wsc, submission) in participant.body
        assert submission.tracking_token not in organizer.body
        assert Notification.objects.count() == 2

    def test_repeated_hook_does_not_duplicate_rows_or_dispatch(self, wsc):
        manager = make_manager_user("fan-repeat", email="repeat@example.com")
        grant_access(wsc, manager)
        opt_in(wsc, manager, received=True)

        submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_received(submission)
            notify_submission_received(submission)

        assert organizer_rows().filter(recipient="repeat@example.com").count() == 1
        assert len(mail.outbox) == 2  # participant + manager, once each

    def test_replay_does_not_backfill_newly_opted_in_managers(self, wsc):
        manager = make_manager_user("fan-early", email="early@example.com")
        grant_access(wsc, manager)
        opt_in(wsc, manager, received=True)

        submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_received(submission)

        late = make_manager_user("fan-late", email="late@example.com")
        grant_access(wsc, late)
        opt_in(wsc, late, received=True)
        with capture_on_commit_callbacks():
            notify_submission_received(submission)

        # The second event only notifies the new opt-in; the existing
        # rows are untouched and no backfill happens for the early one.
        assert organizer_rows().filter(recipient="early@example.com").count() == 1
        assert organizer_rows().filter(recipient="late@example.com").count() == 1

    def test_legacy_info_desk_behavior_without_preferences(self, wsc):
        wsc.info_desk_email = INFO_DESK_EMAIL
        wsc.save()

        submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_received(submission)

        # Byte-for-byte the pre-fanout behavior: one organizer row with
        # the legacy key, subject and template.
        assert organizer_rows().count() == 1
        organizer = organizer_rows().get()
        assert organizer.recipient == INFO_DESK_EMAIL
        assert organizer.dedupe_key == (
            f"submission_received:organizer:{submission.pk}"
        )
        assert organizer.subject == (
            f"[{wsc.title}] New submission {make_reference(wsc, submission)}"
        )
        assert organizer.body == _render_template(
            "submission_received_organizer.txt",
            {
                "conference": wsc,
                "submission": submission,
                "reference": make_reference(wsc, submission),
                "info_desk_email": INFO_DESK_EMAIL,
            },
        )
        assert len(mail.outbox) == 2


def _render_template(name, context):
    from django.template.loader import render_to_string

    return render_to_string(f"notifications/{name}", context)


class TestOrganizerFanoutEligibility:
    def test_preference_without_a_grant_or_superuser_flag_is_inert(self, wsc):
        manager = make_manager_user("fan-nogrant", email="nogrant@example.com")
        opt_in(wsc, manager, received=True)

        submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_received(submission)

        assert organizer_rows().count() == 0

    def test_revoked_grant_stops_future_copies(self, wsc):
        manager = make_manager_user("fan-revoked", email="revoked@example.com")
        grant_access(wsc, manager)
        opt_in(wsc, manager, received=True)

        first_submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_received(first_submission)
        assert organizer_rows().count() == 1

        ConferenceManagers.objects.filter(conference=wsc, user=manager).delete()
        second_submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_received(second_submission)
        assert organizer_rows().count() == 1  # unchanged

    def test_other_conference_preferences_and_grants_are_excluded(self, wsc, other):
        manager = make_manager_user("fan-foreign", email="foreign@example.com")
        grant_access(other, manager)
        # Preference for the OTHER conference must not fire for wsc.
        opt_in(other, manager, received=True)

        submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_received(submission)
        assert organizer_rows(conference=wsc).count() == 0

        # And a wsc preference for a manager of the other conference.
        local = make_manager_user("fan-misplaced", email="misplaced@example.com")
        grant_access(other, local)
        opt_in(wsc, local, received=True)
        foreign_submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_received(foreign_submission)
        assert organizer_rows(conference=wsc).count() == 0

    def test_inactive_user_is_skipped(self, wsc):
        manager = make_manager_user(
            "fan-inactive", email="inactive@example.com", is_active=False
        )
        grant_access(wsc, manager)
        opt_in(wsc, manager, received=True)

        submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_received(submission)

        assert organizer_rows().count() == 0

    def test_superuser_opt_in_needs_no_grant(self, wsc):
        manager = make_manager_user(
            "fan-super", email="super@example.com", is_superuser=True
        )
        opt_in(wsc, manager, received=True)

        submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_received(submission)

        assert organizer_rows().filter(recipient="super@example.com").count() == 1

    def test_blank_account_email_is_skipped_without_fallback(self, wsc):
        manager = make_manager_user("fan-blank", email="   ")
        grant_access(wsc, manager)
        opt_in(wsc, manager, received=True)

        submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_received(submission)

        assert organizer_rows().count() == 0
        # No fallback to the submission or a Person e-mail.
        assert not Notification.objects.exclude(recipient=submission.email).exists()


class TestOrganizerFanoutUpdated:
    def test_opted_in_manager_receives_update_copies(self, wsc):
        wsc.info_desk_email = INFO_DESK_EMAIL
        wsc.save()
        manager = make_manager_user("fan-upd", email="upd@example.com")
        grant_access(wsc, manager)
        opt_in(wsc, manager, updated=True)

        submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_updated(submission, was_approved=False)

        assert organizer_rows().count() == 2
        for row in organizer_rows():
            assert row.kind == "submission_updated"
            # No dedupe: every edit notifies again.
            assert row.dedupe_key is None
            assert submission.tracking_token not in row.body
            assert "/#/track" not in row.body
        assert len(mail.outbox) == 3

        with capture_on_commit_callbacks():
            notify_submission_updated(submission, was_approved=False)
        assert organizer_rows().count() == 4

    def test_updated_event_ignores_the_received_flag(self, wsc):
        manager = make_manager_user("fan-rx", email="rx@example.com")
        grant_access(wsc, manager)
        opt_in(wsc, manager, received=True)

        submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_updated(submission, was_approved=True)

        assert organizer_rows().filter(recipient="rx@example.com").count() == 0

    def test_snapshot_survives_later_changes(self, wsc):
        manager = make_manager_user("fan-snap", email="snap@example.com")
        grant_access(wsc, manager)
        opt_in(wsc, manager, received=True)

        submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            notify_submission_received(submission)
        row = organizer_rows().get()

        # Later preference, grant and e-mail changes leave the queued
        # row exactly as it was recorded.
        manager.email = "moved@example.com"
        manager.save()
        NotificationPreference.objects.filter(conference=wsc, user=manager).update(
            notify_submission_received=False
        )
        ConferenceManagers.objects.filter(conference=wsc, user=manager).delete()

        row.refresh_from_db()
        assert row.recipient == "snap@example.com"
        assert row.status == "sent"


class TestPublishedHasNoOrganizerCopy:
    def test_publish_notifies_only_the_participant(self, wsc):
        wsc.info_desk_email = INFO_DESK_EMAIL
        wsc.save()
        manager = make_manager_user("fan-pub", email="pub@example.com")
        grant_access(wsc, manager)
        opt_in(wsc, manager, received=True, updated=True)

        submission = make_submission(wsc)
        with capture_on_commit_callbacks():
            submission.publish()

        assert Notification.objects.count() == 1
        assert Notification.objects.get().kind == "submission_published"
        assert organizer_rows().count() == 0
        assert len(mail.outbox) == 1

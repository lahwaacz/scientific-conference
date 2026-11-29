"""Tests for the publish-notification email signal."""

from datetime import date

from django.core import mail
from django.test import TestCase, override_settings

from .models import Conference, Notification, ParticipantSubmission


def wsc_conference():
    return Conference.objects.get_or_create(
        slug="wsc2026-test", defaults={"title": "Winter School"}
    )[0]


def make_submission(**overrides):
    data = {
        "name": "Jane Doe",
        "email": "jane@example.com",
        "affiliation": "CTU",
        "abstract_title": "Numerical Methods",
        "abstract_text": "Some abstract text",
        "arrival_date": date(2026, 9, 10),
        "departure_date": date(2026, 9, 12),
    }
    data.update(overrides)
    data.setdefault("conference", wsc_conference())
    return ParticipantSubmission.objects.create(**data)


@override_settings(NOTIFICATIONS_DELIVERY="inline")
class TestPublishEmailSignal(TestCase):
    def test_publish_queues_and_sends_email_to_participant(self):
        submission = make_submission()

        with self.captureOnCommitCallbacks(execute=True):
            submission.publish()

        notification = Notification.objects.get(kind="submission_published")
        self.assertEqual(notification.status, "sent")
        self.assertEqual(notification.audience, "participant")
        self.assertEqual(notification.recipient, "jane@example.com")
        self.assertIsNone(notification.dedupe_key)

        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(
            message.subject, "[Winter School] Your submission has been published"
        )
        self.assertEqual(message.to, ["jane@example.com"])
        self.assertIn("Jane Doe", message.body)
        self.assertIn("Numerical Methods", message.body)
        self.assertIn("Winter School", message.body)

    def test_resaving_approved_submission_sends_no_email(self):
        submission = make_submission()
        with self.captureOnCommitCallbacks(execute=True):
            submission.publish()
        self.assertEqual(len(mail.outbox), 1)

        with self.captureOnCommitCallbacks(execute=True):
            submission.name = "Jane D."
            submission.save()

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            Notification.objects.filter(kind="submission_published").count(), 1
        )

    def test_submission_without_email_sends_nothing(self):
        submission = make_submission(email="")

        with self.captureOnCommitCallbacks(execute=True):
            submission.publish()

        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(
            Notification.objects.filter(kind="submission_published").exists()
        )

    def test_create_with_approved_status_fires_email(self):
        with self.captureOnCommitCallbacks(execute=True):
            make_submission(status="approved")

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            Notification.objects.filter(kind="submission_published").count(), 1
        )

    def test_bulk_queryset_update_bypasses_signal(self):
        submission = make_submission()
        mail.outbox.clear()

        ParticipantSubmission.objects.filter(pk=submission.pk).update(status="approved")

        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(
            Notification.objects.filter(kind="submission_published").exists()
        )

    def test_republishing_queues_another_email(self):
        submission = make_submission()
        with self.captureOnCommitCallbacks(execute=True):
            submission.publish()

        submission.status = "pending"
        submission.save()

        with self.captureOnCommitCallbacks(execute=True):
            submission.publish()

        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(
            Notification.objects.filter(kind="submission_published").count(), 2
        )

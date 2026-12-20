"""Notification Centre API tests: preferences, compose, history, resend.

The six manager-scoped endpoints under /api/<slug>/admin/ are exercised
through their real HTTP surface, including authorization, conference
isolation, batch idempotency and the outbox/inline delivery modes.
"""

import importlib
import uuid
from datetime import date, timedelta
from io import StringIO

import pytest
from django.contrib import admin as django_admin
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.mail import EmailMessage
from django.core.management import call_command
from django.test import RequestFactory
from django.test import TestCase as _DjangoTestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from .conftest import api
from .models import ConferenceManagers, Notification, NotificationPreference
from .notifications import ManualBatchConflict, notify_manual_messages

User = get_user_model()

pytestmark = pytest.mark.django_db

PREFS_URL = "admin/notification-preferences/me/"
NOTIFICATIONS_URL = "admin/notifications/"
PREVIEW_URL = "admin/notifications/preview/"
SEND_URL = "admin/notifications/send/"


@pytest.fixture(autouse=True)
def _notification_settings(settings):
    settings.PUBLIC_BASE_URL = "https://conf.example/"
    settings.NOTIFICATIONS_DELIVERY = "outbox"


def capture_on_commit_callbacks():
    return _DjangoTestCase.captureOnCommitCallbacks(execute=True)


def make_user(username, email="", **extra):
    return User.objects.create_user(
        username=username, email=email, password="pw", **extra
    )


def bearer_client(user):
    client = APIClient()
    token = RefreshToken.for_user(user)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token.access_token}")
    return client


def make_submission(conference, **overrides):
    from .models import ParticipantSubmission

    fields = {
        "conference": conference,
        "name": "Jane Doe",
        "email": "jane@example.com",
        "affiliation": "CTU",
        "abstract_title": "Numerical Methods",
        "arrival_date": date(2026, 9, 10),
        "departure_date": date(2026, 9, 12),
    }
    fields.update(overrides)
    return ParticipantSubmission.objects.create(**fields)


def make_notification(conference, **overrides):
    fields = {
        "conference": conference,
        "kind": "submission_received",
        "audience": "participant",
        "recipient": "jane@example.com",
        "subject": "Subject",
        "body": "Body",
    }
    fields.update(overrides)
    return Notification.objects.create(**fields)


def send_payload(submission_ids, batch_id=None, subject="Hi {{ name }}", body=None):
    return {
        "batch_id": batch_id or str(uuid.uuid4()),
        "submission_ids": submission_ids,
        "subject_template": subject,
        "body_template": body or "Link: {{ tracking_link }} for {{ name }}",
    }


@pytest.fixture
def manager(wsc):
    user = make_user("centre-manager", email="manager@example.com")
    ConferenceManagers.objects.create(conference=wsc, user=user)
    return user


@pytest.fixture
def manager_client(manager):
    return bearer_client(manager)


@pytest.fixture
def superuser(wsc):
    user = User.objects.create_superuser(
        username="centre-super", email="super@example.com", password="pw"
    )
    return user


@pytest.fixture
def superuser_client(superuser):
    return bearer_client(superuser)


@pytest.fixture
def outsider(other):
    user = make_user("centre-outsider", email="outsider@example.com")
    ConferenceManagers.objects.create(conference=other, user=user)
    return user


@pytest.fixture
def outsider_client(outsider):
    return bearer_client(outsider)


@pytest.fixture
def anon_client():
    return APIClient()


class TestPreferenceAPI:
    def test_get_without_a_row_returns_defaults_and_creates_nothing(
        self, wsc, manager_client
    ):
        wsc.info_desk_email = "desk@example.com"
        wsc.save()

        response = manager_client.get(api(PREFS_URL))

        assert response.status_code == 200
        assert response.json() == {
            "account_email": "manager@example.com",
            "info_desk_email": "desk@example.com",
            "notify_submission_received": False,
            "notify_submission_updated": False,
        }
        assert NotificationPreference.objects.count() == 0
        assert Notification.objects.count() == 0

    def test_get_reflects_a_stored_row(self, wsc, manager, manager_client):
        NotificationPreference.objects.create(
            conference=wsc,
            user=manager,
            notify_submission_received=True,
        )

        response = manager_client.get(api(PREFS_URL))

        assert response.status_code == 200
        body = response.json()
        assert body["notify_submission_received"] is True
        assert body["notify_submission_updated"] is False

    def test_get_never_sends_mail(self, wsc, manager, manager_client, settings):
        settings.NOTIFICATIONS_DELIVERY = "inline"
        NotificationPreference.objects.create(
            conference=wsc, user=manager, notify_submission_updated=True
        )

        with capture_on_commit_callbacks():
            response = manager_client.get(api(PREFS_URL))

        assert response.status_code == 200
        assert len(mail.outbox) == 0

    def test_patch_creates_the_row(self, wsc, manager, manager_client):
        response = manager_client.patch(
            api(PREFS_URL),
            {"notify_submission_received": True},
            format="json",
        )

        assert response.status_code == 200
        assert response.json()["notify_submission_received"] is True
        preference = NotificationPreference.objects.get(conference=wsc, user=manager)
        assert preference.notify_submission_received is True
        assert preference.notify_submission_updated is False

    def test_patch_keeps_omitted_flags(self, wsc, manager, manager_client):
        NotificationPreference.objects.create(
            conference=wsc,
            user=manager,
            notify_submission_received=True,
            notify_submission_updated=True,
        )

        response = manager_client.patch(
            api(PREFS_URL),
            {"notify_submission_updated": False},
            format="json",
        )

        assert response.status_code == 200
        body = response.json()
        assert body["notify_submission_received"] is True
        assert body["notify_submission_updated"] is False

    def test_patch_both_off_without_a_row_creates_nothing(self, wsc, manager_client):
        response = manager_client.patch(api(PREFS_URL), {}, format="json")

        assert response.status_code == 200
        assert response.json()["notify_submission_received"] is False
        assert NotificationPreference.objects.count() == 0

    def test_patch_enabling_with_a_blank_account_email_is_rejected(self, wsc):
        blank = make_user("centre-blank")
        ConferenceManagers.objects.create(conference=wsc, user=blank)

        response = bearer_client(blank).patch(
            api(PREFS_URL),
            {"notify_submission_updated": True},
            format="json",
        )

        assert response.status_code == 400
        assert response.json() == {
            "non_field_errors": [
                "Set an email address on your account before enabling notifications."
            ]
        }
        assert NotificationPreference.objects.count() == 0

    def test_patch_both_off_with_a_blank_account_email_is_allowed(self, wsc):
        blank = make_user("centre-blank")
        ConferenceManagers.objects.create(conference=wsc, user=blank)
        NotificationPreference.objects.create(
            conference=wsc,
            user=blank,
            notify_submission_received=True,
        )

        response = bearer_client(blank).patch(
            api(PREFS_URL),
            {"notify_submission_received": False},
            format="json",
        )

        assert response.status_code == 200
        preference = NotificationPreference.objects.get()
        assert preference.notify_submission_received is False

    def test_patch_rejects_invalid_types_keyed_by_field(self, manager_client):
        response = manager_client.patch(
            api(PREFS_URL),
            {"notify_submission_received": "maybe"},
            format="json",
        )

        assert response.status_code == 400
        assert "notify_submission_received" in response.json()

    def test_patch_ignores_unknown_keys(self, manager_client):
        response = manager_client.patch(
            api(PREFS_URL),
            {"info_desk_email": "evil@example.com", "user": 1},
            format="json",
        )

        assert response.status_code == 200
        assert response.json()["info_desk_email"] == ""
        assert NotificationPreference.objects.count() == 0

    def test_each_manager_only_sees_and_writes_their_own_row(
        self, wsc, manager, manager_client
    ):
        colleague = make_user("centre-colleague", email="colleague@example.com")
        ConferenceManagers.objects.create(conference=wsc, user=colleague)
        NotificationPreference.objects.create(
            conference=wsc, user=colleague, notify_submission_received=True
        )

        response = manager_client.get(api(PREFS_URL))
        assert response.json()["notify_submission_received"] is False

        enabled = manager_client.patch(
            api(PREFS_URL), {"notify_submission_received": True}, format="json"
        )
        assert enabled.status_code == 200

        colleague_row = NotificationPreference.objects.get(user=colleague)
        own_row = NotificationPreference.objects.get(user=manager)
        assert colleague_row.notify_submission_received is True
        assert own_row.notify_submission_received is True

    def test_authorization_matrix(self, wsc, manager, outsider_client, anon_client):
        # A revoked manager loses access immediately (JWT carries no grants).
        ConferenceManagers.objects.filter(conference=wsc, user=manager).delete()

        assert anon_client.get(api(PREFS_URL)).status_code in (401, 403)
        assert outsider_client.get(api(PREFS_URL)).status_code == 403
        assert bearer_client(manager).get(api(PREFS_URL)).status_code == 403

    def test_superuser_is_allowed(self, superuser_client):
        response = superuser_client.get(api(PREFS_URL))

        assert response.status_code == 200

    def test_unknown_slug_404s(self, manager_client):
        response = manager_client.get(api(PREFS_URL, slug="no-such-conference"))

        assert response.status_code == 404


class TestPreviewAPI:
    def payload(self, submission):
        return {
            "submission_id": submission.pk,
            "subject_template": "{{ conference_title }} — {{ reference }}",
            "body_template": "Dear {{ name }},\n\n{{ tracking_link }}\n",
        }

    def test_preview_renders_without_side_effects(self, wsc, manager_client):
        wsc.title = "Preview Conference"
        wsc.save()
        submission = make_submission(wsc)

        response = manager_client.post(
            api(PREVIEW_URL), self.payload(submission), format="json"
        )

        assert response.status_code == 200
        body = response.json()
        assert body["recipient"] == "jane@example.com"
        assert body["subject"] == (
            f"Preview Conference — {wsc.slug}-{submission.pk:04d}"
        )
        tracking_url = (
            f"https://conf.example/{wsc.slug}/#/track/{submission.tracking_token}"
        )
        assert body["body"] == f"Dear Jane Doe,\n\n{tracking_url}\n"
        assert Notification.objects.count() == 0
        assert len(mail.outbox) == 0

    def test_preview_is_repeatable(self, wsc, manager_client):
        submission = make_submission(wsc)

        first = manager_client.post(
            api(PREVIEW_URL), self.payload(submission), format="json"
        )
        second = manager_client.post(
            api(PREVIEW_URL), self.payload(submission), format="json"
        )

        assert first.status_code == second.status_code == 200
        assert first.json() == second.json()

    def test_preview_rejects_unknown_tokens(self, wsc, manager_client):
        submission = make_submission(wsc)
        payload = self.payload(submission)
        payload["body_template"] = "{{ nonsense }}"

        response = manager_client.post(api(PREVIEW_URL), payload, format="json")

        assert response.status_code == 400
        assert "body_template" in response.json()

    def test_preview_rejects_tracking_link_in_the_subject(self, wsc, manager_client):
        submission = make_submission(wsc)
        payload = self.payload(submission)
        payload["subject_template"] = "{{ tracking_link }}"

        response = manager_client.post(api(PREVIEW_URL), payload, format="json")

        assert response.status_code == 400
        assert "subject_template" in response.json()

    @pytest.mark.parametrize(
        "setup",
        ["foreign", "unknown", "blank-email"],
    )
    def test_preview_rejects_invalid_recipients(
        self, wsc, other, manager_client, setup
    ):
        submission = make_submission(wsc)
        if setup == "foreign":
            chosen = make_submission(other)
        elif setup == "blank-email":
            chosen = make_submission(wsc, email="  ")
        else:
            chosen = make_submission(wsc)
            chosen.pk = 10**9

        payload = self.payload(submission)
        payload["submission_id"] = chosen.pk

        response = manager_client.post(api(PREVIEW_URL), payload, format="json")

        assert response.status_code == 400
        assert "submission_id" in response.json()
        assert Notification.objects.count() == 0

    def test_authorization_matrix(self, wsc, manager, outsider_client, anon_client):
        submission = make_submission(wsc)
        payload = self.payload(submission)

        assert anon_client.post(
            api(PREVIEW_URL), payload, format="json"
        ).status_code in (
            401,
            403,
        )
        assert (
            outsider_client.post(api(PREVIEW_URL), payload, format="json").status_code
            == 403
        )

        ConferenceManagers.objects.filter(conference=wsc, user=manager).delete()
        assert (
            bearer_client(manager)
            .post(api(PREVIEW_URL), payload, format="json")
            .status_code
            == 403
        )

    def test_unknown_slug_404s(self, wsc, manager_client):
        submission = make_submission(wsc)

        response = manager_client.post(
            api(PREVIEW_URL, slug="no-such-conference"),
            self.payload(submission),
            format="json",
        )

        assert response.status_code == 404


class TestSendAPI:
    def test_send_records_one_row_per_submission(self, wsc, manager, manager_client):
        submission = make_submission(wsc, email=" trimmed@example.com ")
        batch_id = str(uuid.uuid4())

        response = manager_client.post(
            api(SEND_URL),
            send_payload([submission.pk], batch_id=batch_id),
            format="json",
        )

        assert response.status_code == 202
        body = response.json()
        assert body == {
            "batch_id": batch_id,
            "created": 1,
            "queued": 1,
            "recipients": ["trimmed@example.com"],
        }
        notification = Notification.objects.get()
        assert notification.kind == "manual"
        assert notification.audience == "participant"
        assert notification.recipient == "trimmed@example.com"
        assert notification.submission == submission
        assert notification.created_by == manager
        assert notification.status == "pending"
        assert notification.dedupe_key == (
            f"manual:{wsc.pk}:{batch_id}:{submission.pk}"
        )
        assert notification.subject == "Hi Jane Doe"
        assert (
            f"https://conf.example/{wsc.slug}/#/track/{submission.tracking_token}"
            in notification.body
        )
        # No organizer or info-desk copies of a manual message.
        assert not Notification.objects.exclude(audience="participant").exists()
        assert len(mail.outbox) == 0

    def test_same_address_on_two_submissions_gets_two_messages(
        self, wsc, manager_client
    ):
        first = make_submission(wsc)
        second = make_submission(wsc)

        response = manager_client.post(
            api(SEND_URL), send_payload([first.pk, second.pk]), format="json"
        )

        assert response.status_code == 202
        assert response.json()["queued"] == 2
        rows = Notification.objects.order_by("submission__pk")
        assert [row.recipient for row in rows] == [first.email, second.email]
        assert rows[0].body != rows[1].body  # personal tracking links

    def test_every_submission_status_is_eligible(self, wsc, manager_client):
        pending = make_submission(wsc, email="pending@example.com")
        approved = make_submission(wsc, email="approved@example.com", status="approved")
        rejected = make_submission(wsc, email="rejected@example.com")
        rejected.status = "rejected"
        rejected.save()

        response = manager_client.post(
            api(SEND_URL),
            send_payload([pending.pk, approved.pk, rejected.pk]),
            format="json",
        )

        assert response.status_code == 202
        assert response.json()["queued"] == 3

    def test_recipients_follow_the_supplied_order(self, wsc, manager_client):
        first = make_submission(wsc, email="first@example.com")
        second = make_submission(wsc, email="second@example.com")

        response = manager_client.post(
            api(SEND_URL), send_payload([second.pk, first.pk]), format="json"
        )

        assert response.json()["recipients"] == [
            "second@example.com",
            "first@example.com",
        ]

    @pytest.mark.parametrize(
        "ids",
        [
            pytest.param([], id="empty"),
            pytest.param([1, 1], id="duplicates"),
            pytest.param(["one"], id="non-integer"),
            pytest.param([True], id="boolean"),
            pytest.param([0], id="non-positive"),
            pytest.param(list(range(1, 502)), id="over-cap"),
        ],
    )
    def test_invalid_submission_id_lists_are_rejected(self, wsc, manager_client, ids):
        response = manager_client.post(api(SEND_URL), send_payload(ids), format="json")

        assert response.status_code == 400
        assert "submission_ids" in response.json()
        assert Notification.objects.count() == 0

    @pytest.mark.parametrize("setup", ["foreign", "unknown", "blank-email"])
    def test_all_or_nothing_on_invalid_recipients(
        self, wsc, other, manager_client, setup
    ):
        valid = make_submission(wsc, email="valid@example.com")
        if setup == "foreign":
            invalid = make_submission(other)
        elif setup == "blank-email":
            invalid = make_submission(wsc, email="  ")
        else:
            invalid = make_submission(wsc)
            invalid.pk = 10**9

        response = manager_client.post(
            api(SEND_URL), send_payload([valid.pk, invalid.pk]), format="json"
        )

        assert response.status_code == 400
        assert "submission_ids" in response.json()
        assert Notification.objects.count() == 0

    def test_all_or_nothing_when_one_recipient_fails_to_render(
        self, wsc, manager_client
    ):
        fine = make_submission(wsc, affiliation="Short")
        overlong = make_submission(wsc, affiliation="A" * 250)

        response = manager_client.post(
            api(SEND_URL),
            send_payload(
                [fine.pk, overlong.pk],
                subject="{{ affiliation }}",
                body="Hello",
            ),
            format="json",
        )

        assert response.status_code == 400
        assert "subject_template" in response.json()
        assert Notification.objects.count() == 0

    def test_missing_fields_are_rejected(self, wsc, manager_client):
        response = manager_client.post(api(SEND_URL), {}, format="json")

        assert response.status_code == 400
        assert set(response.json()) == {
            "batch_id",
            "submission_ids",
            "subject_template",
            "body_template",
        }

    def test_creation_failure_rolls_back_every_row(self, wsc, manager, monkeypatch):
        first = make_submission(wsc, email="first@example.com")
        second = make_submission(wsc, email="second@example.com")
        real_create = Notification.objects.create
        calls = {"count": 0}

        def failing_create(**kwargs):
            calls["count"] += 1
            if calls["count"] == 2:
                raise RuntimeError("database went away")
            return real_create(**kwargs)

        monkeypatch.setattr(Notification.objects, "create", failing_create)

        with pytest.raises(RuntimeError):
            notify_manual_messages(
                conference=wsc,
                submissions=[first, second],
                subject_template="S",
                body_template="B",
                batch_id=uuid.uuid4(),
                created_by=manager,
            )

        assert Notification.objects.count() == 0

    def test_replaying_the_same_batch_is_idempotent(self, wsc, manager_client):
        submission = make_submission(wsc)
        payload = send_payload([submission.pk])

        first = manager_client.post(api(SEND_URL), payload, format="json")
        second = manager_client.post(api(SEND_URL), payload, format="json")

        assert first.status_code == second.status_code == 202
        assert first.json()["created"] == 1
        assert second.json() == {
            **first.json(),
            "created": 0,
        }
        assert Notification.objects.count() == 1

    def test_replay_does_not_redispatch(self, wsc, manager_client, settings):
        settings.NOTIFICATIONS_DELIVERY = "inline"
        submission = make_submission(wsc)
        payload = send_payload([submission.pk])

        with capture_on_commit_callbacks():
            first = manager_client.post(api(SEND_URL), payload, format="json")
        with capture_on_commit_callbacks():
            second = manager_client.post(api(SEND_URL), payload, format="json")

        assert first.json()["created"] == 1
        assert second.json()["created"] == 0
        assert len(mail.outbox) == 1

    def test_changed_payload_under_the_same_batch_conflicts(self, wsc, manager_client):
        submission = make_submission(wsc)
        payload = send_payload([submission.pk])
        assert (
            manager_client.post(api(SEND_URL), payload, format="json").status_code
            == 202
        )

        payload["body_template"] = "Different body"
        response = manager_client.post(api(SEND_URL), payload, format="json")

        assert response.status_code == 409
        assert "non_field_errors" in response.json()
        assert Notification.objects.count() == 1

    def test_changed_recipients_under_the_same_batch_conflicts(
        self, wsc, manager_client
    ):
        first = make_submission(wsc, email="first@example.com")
        second = make_submission(wsc, email="second@example.com")
        batch_id = str(uuid.uuid4())

        assert (
            manager_client.post(
                api(SEND_URL),
                send_payload([first.pk], batch_id=batch_id),
                format="json",
            ).status_code
            == 202
        )

        response = manager_client.post(
            api(SEND_URL),
            send_payload([first.pk, second.pk], batch_id=batch_id),
            format="json",
        )

        assert response.status_code == 409
        assert Notification.objects.count() == 1

    def test_subset_of_recorded_recipients_under_the_same_batch_conflicts(
        self, wsc, manager_client
    ):
        first = make_submission(wsc, email="first@example.com")
        second = make_submission(wsc, email="second@example.com")
        batch_id = str(uuid.uuid4())
        assert (
            manager_client.post(
                api(SEND_URL),
                send_payload([first.pk, second.pk], batch_id=batch_id),
                format="json",
            ).status_code
            == 202
        )

        response = manager_client.post(
            api(SEND_URL),
            send_payload([first.pk], batch_id=batch_id),
            format="json",
        )

        assert response.status_code == 409
        assert Notification.objects.count() == 2

    def test_disjoint_recipients_under_the_same_batch_conflict(
        self, wsc, manager_client
    ):
        first = make_submission(wsc, email="first@example.com")
        second = make_submission(wsc, email="second@example.com")
        batch_id = str(uuid.uuid4())
        assert (
            manager_client.post(
                api(SEND_URL),
                send_payload([first.pk], batch_id=batch_id),
                format="json",
            ).status_code
            == 202
        )

        response = manager_client.post(
            api(SEND_URL),
            send_payload([second.pk], batch_id=batch_id),
            format="json",
        )

        assert response.status_code == 409
        assert Notification.objects.count() == 1
        assert Notification.objects.get().recipient == "first@example.com"

    def test_another_creator_under_the_same_batch_conflicts(
        self, wsc, manager, manager_client
    ):
        submission = make_submission(wsc)
        payload = send_payload([submission.pk])
        assert (
            manager_client.post(api(SEND_URL), payload, format="json").status_code
            == 202
        )

        colleague = make_user("centre-sender", email="sender@example.com")
        ConferenceManagers.objects.create(conference=wsc, user=colleague)

        response = bearer_client(colleague).post(api(SEND_URL), payload, format="json")

        assert response.status_code == 409
        assert Notification.objects.count() == 1

    def test_new_batch_id_records_new_rows(self, wsc, manager_client):
        submission = make_submission(wsc)

        first = manager_client.post(
            api(SEND_URL), send_payload([submission.pk]), format="json"
        )
        second = manager_client.post(
            api(SEND_URL), send_payload([submission.pk]), format="json"
        )

        assert first.json()["created"] == 1
        assert second.json()["created"] == 1
        assert Notification.objects.count() == 2

    def test_batches_are_isolated_per_conference(
        self, wsc, other, manager, manager_client, superuser_client
    ):
        own = make_submission(wsc, email="own@example.com")
        foreign = make_submission(other, email="foreign@example.com")
        batch_id = str(uuid.uuid4())

        own_response = manager_client.post(
            api(SEND_URL), send_payload([own.pk], batch_id=batch_id), format="json"
        )
        foreign_response = superuser_client.post(
            api(SEND_URL, slug=other.slug),
            send_payload([foreign.pk], batch_id=batch_id),
            format="json",
        )

        assert own_response.status_code == foreign_response.status_code == 202
        assert Notification.objects.filter(conference=wsc).count() == 1
        assert Notification.objects.filter(conference=other).count() == 1

    def test_concurrent_same_batch_insert_resolves_as_a_replay(
        self, wsc, manager, monkeypatch
    ):
        submission = make_submission(wsc)
        batch_id = uuid.uuid4()
        kwargs = {
            "conference": wsc,
            "submissions": [submission],
            "subject_template": "Hi {{ name }}",
            "body_template": "Link: {{ tracking_link }}",
            "batch_id": batch_id,
            "created_by": manager,
        }
        rows, created = notify_manual_messages(**kwargs)
        assert created == 1
        assert len(rows) == 1

        # Simulate a concurrent winner committing between our pre-check
        # and the insert: the pre-check sees nothing, the unique key
        # then forces the IntegrityError path.
        real_filter = Notification.objects.filter
        prechecks = {"count": 0}

        def blind_first_precheck(*args, **kwargs_filter):
            if "dedupe_key__startswith" in kwargs_filter:
                prechecks["count"] += 1
                if prechecks["count"] == 1:
                    return real_filter(*args, **kwargs_filter).none()
            return real_filter(*args, **kwargs_filter)

        monkeypatch.setattr(Notification.objects, "filter", blind_first_precheck)

        rows, created = notify_manual_messages(**kwargs)

        assert prechecks["count"] == 2
        assert created == 0
        assert len(rows) == 1
        assert Notification.objects.count() == 1

    def test_concurrent_mismatched_batch_raises_a_conflict(
        self, wsc, manager, monkeypatch
    ):
        submission = make_submission(wsc)
        batch_id = uuid.uuid4()
        kwargs = {
            "conference": wsc,
            "submissions": [submission],
            "subject_template": "Hi {{ name }}",
            "body_template": "Link: {{ tracking_link }}",
            "batch_id": batch_id,
            "created_by": manager,
        }
        _rows, created = notify_manual_messages(**kwargs)
        assert created == 1

        real_filter = Notification.objects.filter
        prechecks = {"count": 0}

        def blind_first_precheck(*args, **kwargs_filter):
            if "dedupe_key__startswith" in kwargs_filter:
                prechecks["count"] += 1
                if prechecks["count"] == 1:
                    return real_filter(*args, **kwargs_filter).none()
            return real_filter(*args, **kwargs_filter)

        monkeypatch.setattr(Notification.objects, "filter", blind_first_precheck)

        mismatched = {**kwargs, "body_template": "A different body"}
        with pytest.raises(ManualBatchConflict):
            notify_manual_messages(**mismatched)

        assert prechecks["count"] == 2

    def test_inline_mode_dispatches_after_commit(self, wsc, manager_client, settings):
        settings.NOTIFICATIONS_DELIVERY = "inline"
        submission = make_submission(wsc)

        with capture_on_commit_callbacks():
            response = manager_client.post(
                api(SEND_URL), send_payload([submission.pk]), format="json"
            )

        assert response.status_code == 202
        notification = Notification.objects.get()
        assert notification.status == "sent"
        assert len(mail.outbox) == 1
        assert mail.outbox[0].to == ["jane@example.com"]

    def test_inline_mode_records_failures_instead_of_raising(
        self, wsc, manager_client, settings, monkeypatch
    ):
        settings.NOTIFICATIONS_DELIVERY = "inline"
        monkeypatch.setattr(EmailMessage, "send", self._raise_mail_error)
        submission = make_submission(wsc)

        with capture_on_commit_callbacks():
            response = manager_client.post(
                api(SEND_URL), send_payload([submission.pk]), format="json"
            )

        assert response.status_code == 202
        notification = Notification.objects.get()
        assert notification.status == "retrying"
        assert "smtp connection lost" in notification.last_error
        assert len(mail.outbox) == 0

    @staticmethod
    def _raise_mail_error(_self, *args, **kwargs):
        raise RuntimeError("smtp connection lost")

    def test_authorization_matrix(self, wsc, manager, outsider_client, anon_client):
        submission = make_submission(wsc)
        payload = send_payload([submission.pk])

        assert anon_client.post(api(SEND_URL), payload, format="json").status_code in (
            401,
            403,
        )
        assert (
            outsider_client.post(api(SEND_URL), payload, format="json").status_code
            == 403
        )

        ConferenceManagers.objects.filter(conference=wsc, user=manager).delete()
        assert (
            bearer_client(manager)
            .post(api(SEND_URL), payload, format="json")
            .status_code
            == 403
        )
        assert Notification.objects.count() == 0

    def test_superuser_is_allowed(self, wsc, superuser_client):
        submission = make_submission(wsc)

        response = superuser_client.post(
            api(SEND_URL), send_payload([submission.pk]), format="json"
        )

        assert response.status_code == 202

    def test_unknown_slug_404s(self, wsc, manager_client):
        submission = make_submission(wsc)

        response = manager_client.post(
            api(SEND_URL, slug="no-such-conference"),
            send_payload([submission.pk]),
            format="json",
        )

        assert response.status_code == 404
        assert Notification.objects.count() == 0


LIST_ITEM_KEYS = {
    "id",
    "created_at",
    "kind",
    "audience",
    "recipient",
    "subject",
    "status",
    "attempts",
    "sent_at",
    "submission",
    "created_by",
}


class TestHistoryAPI:
    def test_list_is_scoped_to_the_conference(self, wsc, other, manager_client):
        own = make_notification(wsc, subject="Own subject")
        make_notification(other, subject="Foreign subject")

        response = manager_client.get(api(NOTIFICATIONS_URL))

        assert response.status_code == 200
        body = response.json()
        assert [item["id"] for item in body] == [own.pk]
        assert "Own subject" in response.content.decode()
        assert "Foreign subject" not in response.content.decode()

    def test_list_item_shape_omits_body_and_internals(self, wsc, manager_client):
        make_notification(wsc)

        response = manager_client.get(api(NOTIFICATIONS_URL))

        assert set(response.json()[0]) == LIST_ITEM_KEYS

    def test_list_serializes_submission_and_creator(self, wsc, manager, manager_client):
        submission = make_submission(wsc)
        make_notification(
            wsc,
            kind="manual",
            submission=submission,
            created_by=manager,
        )

        item = manager_client.get(api(NOTIFICATIONS_URL)).json()[0]

        assert item["submission"] == {
            "id": submission.pk,
            "reference": f"{wsc.slug}-{submission.pk:04d}",
        }
        assert item["created_by"] == {"id": manager.pk, "username": "centre-manager"}

    def test_list_submission_and_creator_serialize_null(self, wsc, manager_client):
        # The creator is a separate user: deleting the requester would
        # invalidate their own JWT mid-test.
        creator = make_user("centre-creator", email="creator@example.com")
        submission = make_submission(wsc)
        make_notification(wsc, kind="manual", submission=submission, created_by=creator)
        submission.delete()  # SET_NULL
        creator.delete()  # SET_NULL

        item = manager_client.get(api(NOTIFICATIONS_URL)).json()[0]

        assert item["submission"] is None
        assert item["created_by"] is None

    def test_kind_filter(self, wsc, manager_client):
        make_notification(wsc, kind="submission_received")
        make_notification(wsc, kind="manual")

        matching = manager_client.get(
            api(NOTIFICATIONS_URL), {"kind": "submission_received"}
        )
        invalid = manager_client.get(api(NOTIFICATIONS_URL), {"kind": "nonsense"})

        assert [item["kind"] for item in matching.json()] == ["submission_received"]
        assert invalid.status_code == 400
        assert "kind" in invalid.json()

    def test_status_filter(self, wsc, manager_client):
        make_notification(wsc, status="sent")
        make_notification(wsc, status="pending")

        matching = manager_client.get(api(NOTIFICATIONS_URL), {"status": "sent"})
        invalid = manager_client.get(api(NOTIFICATIONS_URL), {"status": "nonsense"})

        assert [item["status"] for item in matching.json()] == ["sent"]
        assert invalid.status_code == 400
        assert "status" in invalid.json()

    def test_limit_defaults_to_100(self, wsc, manager_client):
        for _ in range(105):
            make_notification(wsc)

        response = manager_client.get(api(NOTIFICATIONS_URL))

        assert len(response.json()) == 100

    def test_limit_caps_at_500_and_accepts_the_range(self, wsc, manager_client):
        for _ in range(3):
            make_notification(wsc)

        high = manager_client.get(api(NOTIFICATIONS_URL), {"limit": 500})
        low = manager_client.get(api(NOTIFICATIONS_URL), {"limit": 1})

        assert len(high.json()) == 3
        assert len(low.json()) == 1

    @pytest.mark.parametrize("limit", ["0", "501", "-1", "abc", ""])
    def test_invalid_limits_are_rejected(self, wsc, manager_client, limit):
        response = manager_client.get(api(NOTIFICATIONS_URL), {"limit": limit})

        assert response.status_code == 400
        assert "limit" in response.json()

    def test_newest_first_with_pk_tiebreak(self, wsc, manager_client):
        rows = [make_notification(wsc) for _ in range(4)]
        Notification.objects.update(created_at=timezone.now())

        body = manager_client.get(api(NOTIFICATIONS_URL)).json()

        assert [item["id"] for item in body] == [
            row.pk for row in sorted(rows, key=lambda row: -row.pk)
        ]

    def test_detail_adds_body_and_last_error(self, wsc, manager_client):
        notification = make_notification(wsc, body="Secret body", last_error="boom")

        response = manager_client.get(api(f"admin/notifications/{notification.pk}/"))

        assert response.status_code == 200
        body = response.json()
        assert set(body) == LIST_ITEM_KEYS | {"body", "last_error"}
        assert body["body"] == "Secret body"
        assert body["last_error"] == "boom"

    def test_detail_unknown_pk_404s(self, wsc, manager_client):
        response = manager_client.get(api("admin/notifications/99999999/"))

        assert response.status_code == 404

    def test_detail_foreign_conference_pk_404s(self, wsc, other, manager_client):
        notification = make_notification(other)

        response = manager_client.get(api(f"admin/notifications/{notification.pk}/"))

        assert response.status_code == 404

    def test_authorization_matrix(self, wsc, manager, outsider_client, anon_client):
        notification = make_notification(wsc)

        assert anon_client.get(api(NOTIFICATIONS_URL)).status_code in (401, 403)
        assert outsider_client.get(api(NOTIFICATIONS_URL)).status_code == 403

        ConferenceManagers.objects.filter(conference=wsc, user=manager).delete()
        assert (
            bearer_client(manager)
            .get(api(f"admin/notifications/{notification.pk}/"))
            .status_code
            == 403
        )

    def test_unknown_slug_404s(self, manager_client):
        assert (
            manager_client.get(api(NOTIFICATIONS_URL, slug="no-such")).status_code
            == 404
        )


class TestResendAPI:
    def resend(self, notification, client):
        return client.post(api(f"admin/notifications/{notification.pk}/resend/"))

    def test_pending_row_is_requeued(self, wsc, manager_client):
        past = timezone.now() - timedelta(minutes=5)
        notification = make_notification(
            wsc,
            status="pending",
            next_attempt_at=past,
            lease_token=uuid.uuid4(),
            lease_expires_at=past,
            attempts=1,
            last_error="previous failure",
        )
        before = timezone.now()

        response = self.resend(notification, manager_client)

        assert response.status_code == 200
        assert "body" in response.json()
        notification.refresh_from_db()
        assert notification.status == "pending"
        assert notification.lease_token is None
        assert notification.lease_expires_at is None
        assert before <= notification.next_attempt_at <= timezone.now()
        assert notification.attempts == 1
        assert notification.last_error == "previous failure"
        assert notification.sent_at is None
        assert len(mail.outbox) == 0

    def test_failed_row_grants_exactly_one_more_attempt(
        self, wsc, manager_client, monkeypatch
    ):
        notification = make_notification(wsc, status="failed", attempts=3)

        response = self.resend(notification, manager_client)

        assert response.status_code == 200
        notification.refresh_from_db()
        assert notification.status == "pending"
        assert notification.attempts == 3

        def raise_mail_error(_self, *args, **kwargs):
            raise RuntimeError("smtp connection lost")

        monkeypatch.setattr(EmailMessage, "send", raise_mail_error)
        call_command("send_pending_notifications", stdout=StringIO())

        notification.refresh_from_db()
        assert notification.status == "failed"
        assert notification.attempts == 4

    @pytest.mark.parametrize("status", ["sending", "retrying", "sent", "skipped"])
    def test_other_states_conflict_without_mutation(self, wsc, manager_client, status):
        notification = make_notification(
            wsc,
            status=status,
            lease_token=uuid.uuid4() if status == "sending" else None,
            lease_expires_at=(
                timezone.now() + timedelta(minutes=5) if status == "sending" else None
            ),
        )
        before = (
            notification.status,
            notification.attempts,
            notification.next_attempt_at,
        )

        response = self.resend(notification, manager_client)

        assert response.status_code == 409
        assert response.json() == {
            "non_field_errors": ["Only pending or failed notifications can be resent."]
        }
        notification.refresh_from_db()
        assert (
            notification.status,
            notification.attempts,
            notification.next_attempt_at,
        ) == before

    def test_row_claimed_mid_request_conflicts(self, wsc, manager_client):
        from .notifications import delivery

        notification = make_notification(wsc)
        claimed = delivery.claim_one(notification.pk)
        assert claimed is not None

        response = self.resend(notification, manager_client)

        assert response.status_code == 409
        notification.refresh_from_db()
        assert notification.status == "sending"

    def test_unknown_and_foreign_pks_404(self, wsc, other, manager_client):
        assert (
            manager_client.post(api("admin/notifications/99999999/resend/")).status_code
            == 404
        )
        foreign = make_notification(other)
        assert self.resend(foreign, manager_client).status_code == 404
        foreign.refresh_from_db()
        assert foreign.status == "pending"

    def test_inline_mode_dispatches_after_commit(self, wsc, manager_client, settings):
        settings.NOTIFICATIONS_DELIVERY = "inline"
        notification = make_notification(wsc)

        with capture_on_commit_callbacks():
            response = manager_client.post(
                api(f"admin/notifications/{notification.pk}/resend/")
            )

        assert response.status_code == 200
        notification = Notification.objects.get()
        assert notification.status == "sent"
        assert len(mail.outbox) == 1

    def test_authorization_matrix(self, wsc, manager, outsider_client, anon_client):
        notification = make_notification(wsc)

        assert self.resend(notification, anon_client).status_code in (401, 403)
        assert self.resend(notification, outsider_client).status_code == 403

        ConferenceManagers.objects.filter(conference=wsc, user=manager).delete()
        assert self.resend(notification, bearer_client(manager)).status_code == 403

    def test_unknown_slug_404s(self, manager_client):
        response = manager_client.post(
            api("admin/notifications/1/resend/", slug="no-such")
        )

        assert response.status_code == 404


class TestCookieAuthCsrf:
    """Cookie-authenticated unsafe requests must carry X-CSRFToken."""

    def login_client(self, wsc):
        client = APIClient(enforce_csrf_checks=True)
        response = client.post(
            "/api/auth/login/",
            {"username": "centre-manager", "password": "pw"},
            format="json",
        )
        assert response.status_code == 200
        return client

    def test_preference_patch_requires_csrf_with_cookies(self, wsc, manager):
        client = self.login_client(wsc)

        denied = client.patch(
            api(PREFS_URL), {"notify_submission_received": True}, format="json"
        )
        assert denied.status_code == 403
        assert NotificationPreference.objects.count() == 0

        allowed = client.patch(
            api(PREFS_URL),
            {"notify_submission_received": True},
            format="json",
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )
        assert allowed.status_code == 200
        assert NotificationPreference.objects.count() == 1

    def test_send_requires_csrf_with_cookies(self, wsc, manager):
        client = self.login_client(wsc)
        submission = make_submission(wsc)
        payload = send_payload([submission.pk])

        denied = client.post(api(SEND_URL), payload, format="json")
        assert denied.status_code == 403
        assert Notification.objects.count() == 0

        allowed = client.post(
            api(SEND_URL),
            payload,
            format="json",
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )
        assert allowed.status_code == 202
        assert Notification.objects.count() == 1


class TestAdminSurfaces:
    def test_notification_admin_exposes_created_by(self):
        model_admin = django_admin.site._registry[Notification]

        assert "created_by" in model_admin.list_display
        assert "created_by__username" in model_admin.search_fields

    def test_notification_preference_admin_is_read_only(self):
        model_admin = django_admin.site._registry[NotificationPreference]
        request = RequestFactory().get("/admin/core/notificationpreference/")

        assert model_admin.has_add_permission(request) is False
        assert set(model_admin.readonly_fields) == {
            field.name for field in NotificationPreference._meta.fields
        }
        assert model_admin.list_display == (
            "conference",
            "user",
            "notify_submission_received",
            "notify_submission_updated",
        )


class TestMigration0046:
    def migration(self):
        return importlib.import_module(
            "core.migrations.0046_notificationpreference_notification_created_by_and_more"
        ).Migration

    def test_depends_on_0045(self):
        assert ("core", "0045_alter_notification_kind") in self.migration().dependencies

    def test_creates_the_preference_model_and_extends_notification(self):
        operations = self.migration().operations

        assert any(
            operation.__class__.__name__ == "CreateModel"
            and operation.name == "NotificationPreference"
            for operation in operations
        )
        added = [
            operation
            for operation in operations
            if operation.__class__.__name__ == "AddField"
            and operation.name == "created_by"
            and operation.model_name == "notification"
        ]
        assert len(added) == 1
        assert added[0].field.remote_field.on_delete.__name__ == "SET_NULL"
        altered = [
            operation
            for operation in operations
            if operation.__class__.__name__ == "AlterField"
            and operation.name == "kind"
            and operation.model_name == "notification"
        ]
        assert len(altered) == 1

    def test_automatic_rows_keep_created_by_empty(self, wsc):
        notification = make_notification(wsc)

        assert notification.created_by is None

    def test_deleting_the_creator_nulls_created_by(self, wsc, manager):
        notification = make_notification(wsc, kind="manual", created_by=manager)

        manager.delete()

        notification.refresh_from_db()
        assert notification.created_by is None

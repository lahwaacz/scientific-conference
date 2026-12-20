"""Tests for the Conference model and the 0014 seed."""

import importlib
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models.fields.reverse_related import ForeignObjectRel
from django.test import TestCase, TransactionTestCase

from .models import (
    Abstract,
    AccommodationOption,
    Conference,
    ConferenceDay,
    ConferenceManagers,
    HikingRoute,
    HikingStop,
    Notification,
    NotificationPreference,
    Participant,
    ParticipantSubmission,
    Person,
    Session,
    Sponsor,
    Talk,
)


def make_conference(slug="wsc2026"):
    return Conference(slug=slug)


def make_info(**overrides):
    fields = {
        "title": "Workshop on Scientific Computing",
        "date_start": None,
        "date_end": None,
        "location": "Děčín",
    }
    fields.update(overrides)
    return Conference(slug="wsc2026", **fields)


class TestRegistrationConfigDefaults(TestCase):
    def test_conference_collects_participant_dates_by_default(self):
        conference = Conference.objects.create(slug="dates-collected-by-default")

        self.assertTrue(conference.registration_collect_dates)

    def test_submission_stay_dates_are_not_derived_by_default(self):
        conference = Conference.objects.create(slug="stay-dates-not-derived")
        submission = ParticipantSubmission.objects.create(
            conference=conference,
            name="Participant",
            email="participant@example.com",
            affiliation="CTU",
            arrival_date=date(2026, 5, 1),
            departure_date=date(2026, 5, 2),
        )

        self.assertFalse(submission.stay_dates_derived)


class TestReservedSlugs(TestCase):
    def test_reserved_slug_auth_rejected(self):
        conference = make_conference(slug="auth")
        with self.assertRaises(ValidationError) as ctx:
            conference.full_clean()
        self.assertIn("slug", ctx.exception.message_dict)
        self.assertIn("auth", "".join(ctx.exception.message_dict["slug"]))

    def test_reserved_slug_conferences_rejected(self):
        conference = make_conference(slug="conferences")
        with self.assertRaises(ValidationError) as ctx:
            conference.full_clean()
        self.assertIn("slug", ctx.exception.message_dict)

    def test_reserved_slug_check_is_case_insensitive(self):
        conference = make_conference(slug="Admin")
        with self.assertRaises(ValidationError) as ctx:
            conference.full_clean()
        self.assertIn("slug", ctx.exception.message_dict)

    def test_normal_slug_accepted(self):
        # The 0014 migration seed already created "wsc2026" in the test
        # DB, so exercise full_clean with a slug that cannot collide.
        make_conference(slug="wsc2027").full_clean()


class TestCleanValidation(TestCase):
    def test_reports_slug_and_deadline_errors_together(self):
        conference = Conference(
            slug="admin",
            registration_deadline=date(2026, 6, 30),
            submission_edit_deadline=date(2026, 6, 1),
        )

        with self.assertRaises(ValidationError) as ctx:
            conference.full_clean()

        self.assertIn("slug", ctx.exception.message_dict)
        self.assertIn("submission_edit_deadline", ctx.exception.message_dict)


class TestYearProperty(TestCase):
    def test_year_derived_from_date_start(self):
        info = make_info(date_start=date(2027, 5, 20), date_end=date(2027, 5, 22))
        self.assertEqual(info.year, 2027)

    def test_year_is_none_when_date_start_missing(self):
        self.assertIsNone(make_info().year)


class TestStatusProperty(TestCase):
    def status_on(self, today, **overrides):
        info = make_info(**overrides)
        with patch("django.utils.timezone.localdate", return_value=today):
            return info.status

    def test_missing_dates_default_to_future(self):
        self.assertEqual(self.status_on(date(2026, 10, 4)), "future")

    def test_missing_end_date_is_future(self):
        self.assertEqual(
            self.status_on(date(2026, 10, 4), date_start=date(2026, 10, 4)),
            "future",
        )

    def test_before_start_is_future(self):
        self.assertEqual(
            self.status_on(
                date(2026, 1, 1),
                date_start=date(2026, 5, 1),
                date_end=date(2026, 5, 2),
            ),
            "future",
        )

    def test_after_end_is_past(self):
        self.assertEqual(
            self.status_on(
                date(2026, 5, 3),
                date_start=date(2026, 5, 1),
                date_end=date(2026, 5, 2),
            ),
            "past",
        )

    def test_first_day_is_running(self):
        self.assertEqual(
            self.status_on(
                date(2026, 5, 1),
                date_start=date(2026, 5, 1),
                date_end=date(2026, 5, 2),
            ),
            "running",
        )

    def test_last_day_is_running(self):
        self.assertEqual(
            self.status_on(
                date(2026, 5, 2),
                date_start=date(2026, 5, 1),
                date_end=date(2026, 5, 2),
            ),
            "running",
        )


class TestStr(TestCase):
    def test_str_returns_slug(self):
        self.assertEqual(str(make_conference(slug="wsc2026")), "wsc2026")


class TestIsReferenced(TestCase):
    # Factories whose rows are metadata (see Conference.METADATA_RELATIONS):
    # grants and preference opt-ins cascade on delete and never make the
    # conference referenced; every other factory must.
    METADATA_FACTORY_NAMES = frozenset({"ConferenceManagers", "NotificationPreference"})

    def factories(self):
        return {
            "AccommodationOption": lambda c: AccommodationOption.objects.create(
                conference=c, name="Hotel"
            ),
            "ConferenceDay": lambda c: ConferenceDay.objects.create(
                conference=c, date=date(2026, 5, 1)
            ),
            "Session": lambda c: Session.objects.create(
                conference=c,
                day=ConferenceDay.objects.create(conference=c, date=date(2026, 5, 1)),
            ),
            "Talk": lambda c: Talk.objects.create(conference=c, title="Talk"),
            "Participant": lambda c: Participant.objects.create(
                conference=c, name="Participant"
            ),
            "Abstract": lambda c: Abstract.objects.create(
                conference=c,
                title="Abstract",
                participant=Participant.objects.create(
                    conference=c, name="Abstract Participant"
                ),
            ),
            "Person": lambda c: Person.objects.create(conference=c, name="Person"),
            "ParticipantSubmission": lambda c: ParticipantSubmission.objects.create(
                conference=c,
                name="Submitter",
                email="submitter@example.com",
                affiliation="CTU",
                arrival_date=date(2026, 5, 1),
                departure_date=date(2026, 5, 2),
            ),
            "Notification": lambda c: Notification.objects.create(
                conference=c,
                kind="submission_received",
                recipient="participant@example.com",
                subject="Submission received",
                body="Body",
            ),
            "NotificationPreference": lambda c: NotificationPreference.objects.create(
                conference=c,
                user=get_user_model().objects.create_user(
                    username=f"notified-{c.pk}", password="pw"
                ),
            ),
            "HikingRoute": lambda c: HikingRoute.objects.create(
                conference=c, name="Route"
            ),
            "HikingStop": lambda c: HikingStop.objects.create(
                conference=c,
                route=HikingRoute.objects.create(conference=c, name="Route"),
                name="Stop",
            ),
            "Sponsor": lambda c: Sponsor.objects.create(conference=c, name="Sponsor"),
            "ConferenceManagers": lambda c: ConferenceManagers.objects.create(
                conference=c,
                user=get_user_model().objects.create_user(
                    username=f"member-{c.pk}", password="pw"
                ),
            ),
        }

    def test_factories_cover_every_reverse_relation(self):
        relations = {
            relation.related_model.__name__
            for relation in Conference._meta.get_fields(include_hidden=True)
            if isinstance(relation, ForeignObjectRel)
        }

        self.assertEqual(set(self.factories()), relations)

    def test_conference_without_rows_is_not_referenced(self):
        conference = Conference.objects.create(slug="unreferenced-conference")

        self.assertFalse(conference.is_referenced())

    def test_each_related_model_marks_the_conference_referenced(self):
        for index, (model_name, create_row) in enumerate(self.factories().items()):
            if model_name in self.METADATA_FACTORY_NAMES:
                continue
            with self.subTest(model=model_name):
                conference = Conference.objects.create(slug=f"referenced-{index}")
                create_row(conference)

                self.assertTrue(conference.is_referenced())

    def test_metadata_rows_alone_do_not_block_deletion(self):
        conference = Conference.objects.create(slug="metadata-only")
        user = get_user_model().objects.create_user(username="member", password="pw")
        ConferenceManagers.objects.create(conference=conference, user=user)
        preference = NotificationPreference.objects.create(
            conference=conference, user=user
        )

        self.assertFalse(conference.is_referenced())

        conference.delete()
        self.assertFalse(ConferenceManagers.objects.filter(user=user).exists())
        self.assertFalse(
            NotificationPreference.objects.filter(pk=preference.pk).exists()
        )


class TestNotificationPreference(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="pref-user", password="pw"
        )
        self.conference = Conference.objects.create(slug="pref-conference")

    def make_preference(self, conference=None, user=None, **overrides):
        return NotificationPreference.objects.create(
            conference=conference or self.conference,
            user=user or self.user,
            **overrides,
        )

    def test_both_flags_default_to_off(self):
        preference = self.make_preference()

        self.assertFalse(preference.notify_submission_received)
        self.assertFalse(preference.notify_submission_updated)

    def test_conference_user_pair_is_unique(self):
        self.make_preference()

        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_preference()

    def test_deleting_the_user_cascades(self):
        preference = self.make_preference()

        self.user.delete()

        self.assertFalse(
            NotificationPreference.objects.filter(pk=preference.pk).exists()
        )

    def test_deleting_the_conference_cascades(self):
        preference = self.make_preference()

        self.conference.delete()

        self.assertFalse(
            NotificationPreference.objects.filter(pk=preference.pk).exists()
        )

    def test_rows_order_by_conference_slug_then_username(self):
        other_conference = Conference.objects.create(slug="aaa-pref-conference")
        other_user = get_user_model().objects.create_user(
            username="aaa-user", password="pw"
        )
        self.make_preference()
        self.make_preference(conference=other_conference, user=other_user)

        ordered = list(NotificationPreference.objects.all())

        self.assertEqual(
            [(row.conference.slug, row.user.username) for row in ordered],
            [("aaa-pref-conference", "aaa-user"), ("pref-conference", "pref-user")],
        )


class TestAbstractParticipant(TestCase):
    def setUp(self):
        self.conference = Conference.objects.create(slug="abstract-participant")

    def test_abstract_requires_a_participant(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Abstract.objects.create(conference=self.conference, title="Orphan")

    def test_deleting_participant_cascades_to_abstract_and_talk(self):
        participant = Participant.objects.create(
            conference=self.conference, name="Presenter"
        )
        abstract = Abstract.objects.create(
            conference=self.conference,
            title="Linked abstract",
            participant=participant,
        )
        talk = Talk.objects.create(
            conference=self.conference,
            title="Linked talk",
            participant=participant,
            abstract=abstract,
        )

        participant.delete()

        self.assertFalse(Abstract.objects.filter(pk=abstract.pk).exists())
        self.assertFalse(Talk.objects.filter(pk=talk.pk).exists())


class TestReferenceForeignKeyBackstop(TransactionTestCase):
    def test_raw_delete_of_a_referenced_conference_fails_at_commit(self):
        conference = Conference.objects.create(slug="fk-backstop")
        Participant.objects.create(conference=conference, name="Participant")

        with (
            self.assertRaises(IntegrityError),
            transaction.atomic(),
            connection.cursor() as cursor,
        ):
            cursor.execute("DELETE FROM core_conference WHERE id = %s", [conference.pk])


class _FakeConferenceTable:
    """In-memory stand-in for the historical Conference model — the
    queryset surface the 0014 seed functions use (get_or_create,
    filter(...).first()), with stable row identities so the info seed
    can attach to the very same conference object."""

    def __init__(self):
        self.rows = []

    @property
    def objects(self):
        return self

    def get_or_create(self, **kwargs):
        for row in self.rows:
            if all(getattr(row, key) == value for key, value in kwargs.items()):
                return row, False
        row = SimpleNamespace(**kwargs)
        self.rows.append(row)
        return row, True

    def filter(self, **kwargs):
        matching = [
            row
            for row in self.rows
            if all(getattr(row, key) == value for key, value in kwargs.items())
        ]
        return SimpleNamespace(first=lambda: matching[0] if matching else None)


class _FakeConferenceInfoTable:
    """In-memory get_or_create for the historical ConferenceInfo seed."""

    def __init__(self):
        self.rows = []

    @property
    def objects(self):
        return self

    def get_or_create(self, conference, defaults):
        for row in self.rows:
            if row.conference == conference:
                return row, False
        row = SimpleNamespace(conference=conference, **defaults)
        self.rows.append(row)
        return row, True


class _MigrationApps:
    """`apps` registry stand-in for the 0014 seed functions: in-memory
    fakes for the historical Conference and ConferenceInfo models."""

    def __init__(self):
        self._conference = _FakeConferenceTable()
        self._conference_info = _FakeConferenceInfoTable()

    def get_model(self, app_label, model_name):
        if model_name == "Conference":
            return self._conference
        if model_name == "ConferenceInfo":
            return self._conference_info
        raise LookupError(f"{app_label}.{model_name}")


def seed_migration():
    return importlib.import_module("core.migrations.0014_conference")


class TestSeedConference(TestCase):
    def test_seed_creates_wsc2026(self):
        apps = _MigrationApps()

        seed_migration().seed_conference(apps, None)

        self.assertEqual([row.slug for row in apps._conference.rows], ["wsc2026"])

    def test_seed_is_idempotent(self):
        apps = _MigrationApps()
        seed = seed_migration().seed_conference

        seed(apps, None)
        seed(apps, None)

        self.assertEqual(len(apps._conference.rows), 1)


class TestSeedConferenceInfo(TestCase):
    def test_no_op_without_wsc2026_conference(self):
        apps = _MigrationApps()

        seed_migration().seed_conference_info(apps, None)

        self.assertEqual(apps._conference_info.rows, [])

    def test_creates_fallback_row(self):
        apps = _MigrationApps()
        seed_migration().seed_conference(apps, None)

        seed_migration().seed_conference_info(apps, None)

        self.assertEqual(len(apps._conference_info.rows), 1)
        row = apps._conference_info.rows[0]
        self.assertEqual(row.conference.slug, "wsc2026")
        self.assertEqual(row.title, "Workshop on Scientific Computing")
        self.assertEqual(row.location, "Děčín")
        self.assertEqual(row.badge_title, "WSC 2026")

    def test_preserves_existing_row(self):
        # The upgrade path: an existing ConferenceInfo already points at
        # wsc2026 (conference FK backfill) — the fallback defaults must
        # not overwrite it.
        apps = _MigrationApps()
        seed_migration().seed_conference(apps, None)
        apps._conference_info.rows.append(
            SimpleNamespace(
                conference=apps._conference.rows[0],
                title="Winter Workshop",
                location="Praha",
                badge_title="WW 2024",
            )
        )

        seed_migration().seed_conference_info(apps, None)

        self.assertEqual(len(apps._conference_info.rows), 1)
        row = apps._conference_info.rows[0]
        self.assertEqual(row.title, "Winter Workshop")
        self.assertEqual(row.location, "Praha")
        self.assertEqual(row.badge_title, "WW 2024")

    def test_is_idempotent(self):
        apps = _MigrationApps()
        seed_migration().seed_conference(apps, None)
        seed = seed_migration().seed_conference_info

        seed(apps, None)
        seed(apps, None)

        self.assertEqual(len(apps._conference_info.rows), 1)

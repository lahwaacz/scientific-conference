"""Exercise migration 0046 through Django's real migration executor."""

from datetime import date

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class TestNotificationCentreMigration0046(TransactionTestCase):
    migrate_from = ("core", "0045_alter_notification_kind")
    migrate_to = (
        "core",
        "0046_notificationpreference_notification_created_by_and_more",
    )

    def setUp(self) -> None:
        super().setUp()
        executor = MigrationExecutor(connection)
        executor.migrate([self.migrate_from])
        historical_apps = executor.loader.project_state([self.migrate_from]).apps
        Conference = historical_apps.get_model("core", "Conference")
        Notification = historical_apps.get_model("core", "Notification")
        self.assertNotIn(
            "created_by", {field.name for field in Notification._meta.fields}
        )
        conference = Conference.objects.create(
            slug="migration-0046",
            date_start=date(2027, 5, 1),
            date_end=date(2027, 5, 3),
        )
        self.conference_id = conference.pk
        self.notification_id = Notification.objects.create(
            conference=conference,
            kind="submission_received",
            audience="participant",
            recipient="old@example.com",
            subject="Old subject",
            body="Old body",
        ).pk

    def tearDown(self) -> None:
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_forward_migration_preserves_notifications_and_adds_preferences(
        self,
    ) -> None:
        executor = MigrationExecutor(connection)
        executor.migrate([self.migrate_to])
        migrated_apps = executor.loader.project_state([self.migrate_to]).apps
        Notification = migrated_apps.get_model("core", "Notification")
        NotificationPreference = migrated_apps.get_model(
            "core", "NotificationPreference"
        )
        User = migrated_apps.get_model("auth", "User")

        row = Notification.objects.get(pk=self.notification_id)
        self.assertEqual(row.kind, "submission_received")
        self.assertIsNone(row.created_by_id)
        self.assertEqual(row.body, "Old body")

        user = User.objects.create(username="migration-0046-manager")
        preference = NotificationPreference.objects.create(
            conference_id=self.conference_id,
            user=user,
            notify_submission_received=True,
        )
        self.assertTrue(preference.notify_submission_received)
        self.assertFalse(preference.notify_submission_updated)

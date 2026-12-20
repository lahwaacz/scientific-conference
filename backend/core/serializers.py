import datetime

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers

from .models import (
    Abstract,
    AccommodationOption,
    Conference,
    ConferenceDay,
    HikingRoute,
    HikingStop,
    Notification,
    NotificationPreference,
    Participant,
    ParticipantSubmission,
    Person,
    Role,
    Session,
    Sponsor,
    Talk,
)
from .notifications.compose import MAX_MANUAL_RECIPIENTS
from .registration import (
    CONFIGURATION_FIELDS,
    DATE_FIELDS,
    normalize_new_submission,
    normalize_submission_update,
    validate_conference_configuration,
)

User = get_user_model()


class ParticipantSerializer(serializers.ModelSerializer):
    abstract_id = serializers.IntegerField(source="abstract.id", read_only=True)
    photo = serializers.ImageField(required=False, allow_null=True)

    class Meta:
        model = Participant
        fields = [
            "id",
            "name",
            "affiliation",
            "email",
            "abstract_id",
            "photo",
            "contribution_type",
        ]


class AbstractSerializer(serializers.ModelSerializer):
    authors_string = serializers.CharField(source="authors")
    talk_id = serializers.IntegerField(source="talk.id", read_only=True)
    session_id = serializers.SerializerMethodField()
    contribution_type = serializers.SerializerMethodField()

    class Meta:
        model = Abstract
        fields = [
            "id",
            "title",
            "text",
            "authors_string",
            "department",
            "talk_id",
            "session_id",
            "contribution_type",
        ]

    def get_contribution_type(self, obj):
        return obj.participant.contribution_type

    def get_session_id(self, obj):
        talk = getattr(obj, "talk", None)
        return talk.session_id if talk is not None else None


class TalkSerializer(serializers.ModelSerializer):
    participant = ParticipantSerializer(read_only=True)
    abstract = AbstractSerializer(read_only=True)
    abstract_id = serializers.IntegerField(source="abstract.id", read_only=True)

    session = serializers.PrimaryKeyRelatedField(
        queryset=Session.objects.all(), required=False, allow_null=True
    )
    day = serializers.PrimaryKeyRelatedField(
        queryset=ConferenceDay.objects.all(), required=False, allow_null=True
    )

    class Meta:
        model = Talk
        fields = [
            "id",
            "title",
            "talk_type",
            "start_time",
            "end_time",
            "participant",
            "abstract",
            "session",
            "day",
            "abstract_id",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        conference = self.context.get("conference")
        if conference is not None:
            self.fields["session"].queryset = Session.objects.filter(
                conference=conference
            )
            self.fields["day"].queryset = ConferenceDay.objects.filter(
                conference=conference
            )


class SessionSerializer(serializers.ModelSerializer):
    talks = serializers.SerializerMethodField()

    class Meta:
        model = Session
        fields = [
            "id",
            "day",
            "kind",
            "chair",
            "start_time",
            "end_time",
            "talks",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        conference = self.context.get("conference")
        if conference is not None:
            self.fields["day"].queryset = ConferenceDay.objects.filter(
                conference=conference
            )

    def validate(self, attrs):
        instance = self.instance
        kind = attrs.get("kind", instance.kind if instance else "talk")
        start = attrs.get("start_time", instance.start_time if instance else None)
        end = attrs.get("end_time", instance.end_time if instance else None)

        if instance is not None and "kind" in attrs and attrs["kind"] != instance.kind:
            raise serializers.ValidationError(
                {"kind": "Session kind cannot be changed."}
            )
        if kind == "poster" and (start is None or end is None):
            raise serializers.ValidationError(
                {"start_time": "Poster sessions require a shared start and end time."}
            )
        if start is not None and end is not None and end <= start:
            raise serializers.ValidationError(
                {"end_time": "End time must be after start time."}
            )
        return attrs

    def get_talks(self, session):
        qs = session.talks.all().order_by("start_time")
        return TalkSerializer(qs, many=True).data


class ConferenceDaySerializer(serializers.ModelSerializer):
    timeline = serializers.SerializerMethodField()

    class Meta:
        model = ConferenceDay
        fields = ["id", "date", "timeline"]

    def get_timeline(self, day):
        items = []

        for t in Talk.objects.filter(day=day, session__isnull=True).order_by(
            "start_time"
        ):
            items.append(
                {
                    "type": t.talk_type,
                    "start_time": t.start_time,
                    "end_time": t.end_time,
                    "data": TalkSerializer(t).data,
                }
            )

        for session in day.sessions.all():
            talks = session.talks.all().order_by("start_time")
            if session.kind == "poster":
                start = session.start_time
                end = session.end_time
            elif talks.exists():
                start = talks.first().start_time
                end = talks.last().end_time
            else:
                start = session.start_time
                end = session.end_time

            if start:
                items.append(
                    {
                        "type": "session",
                        "start_time": start,
                        "end_time": end,
                        "data": SessionSerializer(session).data,
                    }
                )

        items.sort(
            key=lambda x: (
                x["start_time"] is None,
                x["start_time"] or datetime.time.min,
            )
        )
        return items


class PersonSerializer(serializers.ModelSerializer):
    # Public read shape: backs the AllowAny list view, so it deliberately
    # omits the auth-user fields (staff usernames must not leak publicly).
    roles = serializers.SlugRelatedField(
        slug_field="name", many=True, queryset=Role.objects.all(), required=False
    )

    class Meta:
        model = Person
        fields = ["id", "name", "affiliation", "email", "photo", "roles"]


class PersonAdminSerializer(PersonSerializer):
    # Staff shape for admin-gated writes and detail reads: adds the
    # reference-only auth-user link (writable pk, read-only username).
    user = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(), required=False, allow_null=True
    )
    user_username = serializers.CharField(
        source="user.username", read_only=True, allow_null=True
    )

    class Meta(PersonSerializer.Meta):
        fields = [*PersonSerializer.Meta.fields, "user", "user_username"]


class AccommodationOptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = AccommodationOption
        fields = ["id", "name", "description", "url", "photo", "order"]


# Serializes the Conference row; the class name keeps the /accommodation/ contract.
class AccommodationInfoSerializer(serializers.ModelSerializer):
    description = serializers.CharField(
        source="accommodation_description", required=False, allow_blank=True
    )
    options = AccommodationOptionSerializer(
        many=True, read_only=True, source="accommodation_options"
    )

    class Meta:
        model = Conference
        fields = ["id", "description", "options"]


class AccommodationOptionWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = AccommodationOption
        fields = ["id", "name", "description", "url", "photo", "order"]


class SponsorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Sponsor
        fields = ["id", "name", "url", "logo", "order"]


class SponsorWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Sponsor
        fields = ["id", "name", "url", "logo", "order"]


class ParticipantSubmissionSerializer(serializers.ModelSerializer):
    stay_duration = serializers.ReadOnlyField()
    linked_user = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(), allow_null=True, required=False
    )

    class Meta:
        model = ParticipantSubmission
        fields = [
            "id",
            "name",
            "email",
            "affiliation",
            "photo",
            "contribution_type",
            "abstract_title",
            "abstract_text",
            "additional_authors",
            "additional_affiliations",
            "arrival_date",
            "departure_date",
            "stay_duration",
            "stay_dates_derived",
            "status",
            "submitted_at",
            "reviewed_at",
            "rejection_message",
            "admin_notes",
            "published_participant",
            "published_abstract",
            "info",
            "is_student",
            "tracking_token",
            "participant_reference",
            "linked_user",
        ]
        read_only_fields = [
            "status",
            "submitted_at",
            "reviewed_at",
            "rejection_message",
            "published_participant",
            "published_abstract",
            "stay_duration",
            "stay_dates_derived",
            "tracking_token",
            "participant_reference",
        ]

    def validate(self, data):
        new_type = data.get("contribution_type")
        if (
            self.instance is not None
            and self.instance.status == "approved"
            and new_type
            and new_type != self.instance.contribution_type
            and new_type != "talk"
            and self.instance.published_abstract is not None
        ):
            talk = getattr(self.instance.published_abstract, "talk", None)
            if talk is not None and talk.is_scheduled:
                raise serializers.ValidationError(
                    {
                        "contribution_type": (
                            "Unschedule the talk before changing this submission "
                            "to poster or just attend."
                        )
                    }
                )

        try:
            if self.instance is None:
                return normalize_new_submission(
                    data, conference=self.context["conference"]
                )
            conference = self.context.get("conference") or self.instance.conference
            return normalize_submission_update(
                data,
                instance=self.instance,
                conference=conference,
                allow_date_override=True,
            )
        except DjangoValidationError as exc:
            detail = getattr(exc, "message_dict", None) or {
                "non_field_errors": exc.messages
            }
            raise serializers.ValidationError(detail) from exc

    @transaction.atomic
    def update(self, instance, validated_data):
        old_photo = None
        if "photo" in validated_data:
            photo = validated_data.pop("photo")
            if instance.photo:
                old_photo = instance.photo
            instance.photo = photo

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        instance.save()

        if instance.status == "approved" and instance.published_participant:
            try:
                instance.sync_published_data()
            except DjangoValidationError as exc:
                detail = getattr(exc, "message_dict", None) or {
                    "contribution_type": exc.messages
                }
                raise serializers.ValidationError(detail) from exc

        if old_photo:
            # FieldFile.delete() also clears instance.photo, which would null
            # the replacement in the response; delete the old file directly.
            old_photo.storage.delete(old_photo.name)

        return instance


class ParticipantSubmissionCreateSerializer(ParticipantSubmissionSerializer):
    """Anonymous create view: `status`, `rejection_message`, `admin_notes`
    and `linked_user` are read-only so an unauthenticated poster cannot
    pre-approve a submission, inject an organizer message, inject internal
    notes or claim someone else's account."""

    # The child MUST redeclare the field: read_only_fields only feed
    # extra_kwargs, and extra_kwargs are applied solely to auto-built fields
    # (DRF's get_fields takes the declared-fields branch and skips them), so
    # the parent's writable declaration would survive into the public create.
    linked_user = serializers.PrimaryKeyRelatedField(read_only=True)
    arrival_date = serializers.DateField(required=False)
    departure_date = serializers.DateField(required=False)

    class Meta(ParticipantSubmissionSerializer.Meta):
        fields = [*ParticipantSubmissionSerializer.Meta.fields]
        read_only_fields = [
            *ParticipantSubmissionSerializer.Meta.read_only_fields,
            "admin_notes",
        ]

    def to_internal_value(self, data):
        if not self.context["conference"].registration_collect_dates:
            data = data.copy()
            for field in DATE_FIELDS:
                data.pop(field, None)
        return super().to_internal_value(data)

    def validate(self, data):
        try:
            return normalize_new_submission(data, conference=self.context["conference"])
        except DjangoValidationError as exc:
            detail = getattr(exc, "message_dict", None) or {
                "non_field_errors": exc.messages
            }
            raise serializers.ValidationError(detail) from exc


class ParticipantSubmissionImportSerializer(ParticipantSubmissionCreateSerializer):
    """Superuser-only CSV create: internal notes are writable, uploads are not."""

    admin_notes = serializers.CharField(
        required=False, allow_blank=True, trim_whitespace=False
    )
    photo = serializers.ImageField(read_only=True)

    class Meta(ParticipantSubmissionCreateSerializer.Meta):
        read_only_fields = ParticipantSubmissionSerializer.Meta.read_only_fields


class ParticipantTrackingSerializer(serializers.ModelSerializer):
    """Participant-facing read serializer for the tracking endpoint.

    Exposes only what a participant may inspect about their own submission:
    no admin notes, no tracking token, no linked user, no published rows."""

    class Meta:
        model = ParticipantSubmission
        fields = [
            "participant_reference",
            "name",
            "email",
            "affiliation",
            "photo",
            "contribution_type",
            "abstract_title",
            "abstract_text",
            "additional_authors",
            "additional_affiliations",
            "arrival_date",
            "departure_date",
            "stay_duration",
            "stay_dates_derived",
            "status",
            "submitted_at",
            "reviewed_at",
            "rejection_message",
            "info",
            "is_student",
        ]
        read_only_fields = fields


class ParticipantTrackingUpdateSerializer(serializers.ModelSerializer):
    """Participant-facing write serializer for the tracking endpoint.

    Editing an approved submission reverts it to pending (and clears
    reviewed_at) so the admin re-reviews before republication; the published
    Participant/Abstract rows are deliberately left untouched."""

    class Meta:
        model = ParticipantSubmission
        fields = [
            "participant_reference",
            "name",
            "email",
            "affiliation",
            "photo",
            "contribution_type",
            "abstract_title",
            "abstract_text",
            "additional_authors",
            "additional_affiliations",
            "arrival_date",
            "departure_date",
            "status",
            "submitted_at",
            "reviewed_at",
            "rejection_message",
            "info",
            "is_student",
        ]
        read_only_fields = [
            "participant_reference",
            "status",
            "submitted_at",
            "reviewed_at",
            "rejection_message",
        ]

    def to_internal_value(self, data):
        conference = (
            self.instance.conference
            if self.instance is not None
            else self.context.get("conference")
        )
        if conference is not None and not conference.registration_collect_dates:
            data = data.copy()
            for field in DATE_FIELDS:
                data.pop(field, None)
        return super().to_internal_value(data)

    def validate(self, data):
        if self.instance is None:
            raise serializers.ValidationError(
                {"detail": "Tracking updates require an existing submission."}
            )
        conference = self.context.get("conference") or self.instance.conference
        try:
            return normalize_submission_update(
                data,
                instance=self.instance,
                conference=conference,
                allow_date_override=False,
            )
        except DjangoValidationError as exc:
            detail = getattr(exc, "message_dict", None) or {
                "non_field_errors": exc.messages
            }
            raise serializers.ValidationError(detail) from exc

    def update(self, instance, validated_data):
        was_approved = instance.status == "approved"

        if "photo" in validated_data:
            photo = validated_data.pop("photo")

            # Same photo semantics as the admin serializer: absent key keeps
            # the file, explicit null deletes it, a new file replaces it.
            if photo is None and instance.photo:
                instance.photo.delete(save=False)
                instance.photo = None
            elif photo:
                if instance.photo:
                    instance.photo.delete(save=False)
                instance.photo = photo

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        instance.save()

        if was_approved:
            instance.status = "pending"
            instance.reviewed_at = None
            instance.save()

        return instance


class HikingStopSerializer(serializers.ModelSerializer):
    class Meta:
        model = HikingStop
        fields = ["id", "route", "name", "description", "photo", "order"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        conference = self.context.get("conference")
        if conference is not None:
            self.fields["route"].queryset = HikingRoute.objects.filter(
                conference=conference
            )


class HikingRouteSerializer(serializers.ModelSerializer):
    stops = HikingStopSerializer(many=True, read_only=True)

    class Meta:
        model = HikingRoute
        fields = ["id", "name", "way_description", "map_url", "stops"]


class ConferenceCardSerializer(serializers.ModelSerializer):
    year = serializers.ReadOnlyField()
    status = serializers.ReadOnlyField()

    class Meta:
        model = Conference
        fields = [
            "slug",
            "title",
            "date_start",
            "date_end",
            "year",
            "location",
            "card_photo",
            "short_description",
            "status",
        ]


class BlankAsNoneDateField(serializers.DateField):
    """Multipart form posts send an empty string for empty date inputs."""

    def to_internal_value(self, value):
        if value in ("", None):
            return None
        return super().to_internal_value(value)


# Serializes Conference; the name keeps the /conference-info/ contract.
class ConferenceInfoWriteSerializer(serializers.ModelSerializer):
    registration_opening = BlankAsNoneDateField(required=False, allow_null=True)
    registration_deadline = BlankAsNoneDateField(required=False, allow_null=True)
    submission_edit_deadline = BlankAsNoneDateField(required=False, allow_null=True)
    date_start = BlankAsNoneDateField(required=False, allow_null=True)
    date_end = BlankAsNoneDateField(required=False, allow_null=True)

    class Meta:
        model = Conference
        fields = [
            "title",
            "date_start",
            "date_end",
            "location",
            "card_photo",
            "hero_photo",
            "short_description",
            "badge_title",
            "description",
            "registration_collect_dates",
            "registration_opening",
            "registration_deadline",
            "submission_edit_deadline",
            "registration_allow_talk",
            "registration_allow_poster",
            "registration_allow_attend",
            "registration_fee_note",
            "grant_text",
            "venue_text",
            "footer_venue_text",
            "venue_photo",
            "conference_office_text",
            "website_url",
            "poster_url",
            "info_desk_email",
            "venue_map_embed_url",
            "venue_travel_text",
            "copyright_text",
            "program_text",
        ]

    def validate(self, attrs):
        values = {
            field: (
                attrs[field] if field in attrs else getattr(self.instance, field, None)
            )
            for field in CONFIGURATION_FIELDS
        }
        errors = validate_conference_configuration(values)
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class ConferenceInfoSerializer(serializers.ModelSerializer):
    # year is a derived @property on the model (F6), never writable.
    year = serializers.ReadOnlyField()

    class Meta:
        model = Conference
        fields = ["id", *ConferenceInfoWriteSerializer.Meta.fields, "year"]


class NotificationPreferenceSerializer(serializers.Serializer):
    """Read shape for the manager's own preference state.

    ``account_email`` and ``info_desk_email`` are read-only display
    fields (the info desk is edited in the Footer editor); missing
    rows serialize as the virtual defaults (both flags false).
    """

    account_email = serializers.EmailField(read_only=True, allow_blank=True)
    info_desk_email = serializers.EmailField(read_only=True, allow_blank=True)
    notify_submission_received = serializers.BooleanField(read_only=True)
    notify_submission_updated = serializers.BooleanField(read_only=True)


class NotificationPreferenceWriteSerializer(serializers.Serializer):
    """PATCH body for the manager's own preference flags.

    Omitted flags keep their current value (the caller's stored row is
    resolved from the view context: the conference plus the
    authenticated user). A user whose account has no e-mail address
    cannot enable either flag; both-off is always allowed so a user
    whose e-mail disappeared can still disable.
    """

    notify_submission_received = serializers.BooleanField(required=False)
    notify_submission_updated = serializers.BooleanField(required=False)

    def validate(self, attrs):
        user = self.context["request"].user
        preference = NotificationPreference.objects.filter(
            conference=self.context["conference"], user=user
        ).first()
        current = {
            "notify_submission_received": bool(
                preference and preference.notify_submission_received
            ),
            "notify_submission_updated": bool(
                preference and preference.notify_submission_updated
            ),
        }
        flags = {
            "notify_submission_received": attrs.get(
                "notify_submission_received",
                current["notify_submission_received"],
            ),
            "notify_submission_updated": attrs.get(
                "notify_submission_updated",
                current["notify_submission_updated"],
            ),
        }
        if (
            flags["notify_submission_received"] or flags["notify_submission_updated"]
        ) and not user.email.strip():
            raise serializers.ValidationError(
                "Set an email address on your account before enabling notifications."
            )
        return flags


class NotificationListSerializer(serializers.ModelSerializer):
    """History list item; deliberately omits the rendered body.

    Bodies carry personal tracking links, so they are exposed only in
    the manager-scoped detail payload. Delivery internals (dedupe key,
    lease fields, next attempt) are never exposed.
    """

    submission = serializers.SerializerMethodField()
    created_by = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = [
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
        ]

    def get_submission(self, notification):
        submission = notification.submission
        if submission is None:
            return None
        return {"id": submission.pk, "reference": submission.participant_reference}

    def get_created_by(self, notification):
        if notification.created_by_id is None:
            return None
        return {
            "id": notification.created_by_id,
            "username": notification.created_by.username,
        }


class NotificationDetailSerializer(NotificationListSerializer):
    """Detail shape: adds the rendered body and the last delivery error."""

    class Meta(NotificationListSerializer.Meta):
        fields = [
            *NotificationListSerializer.Meta.fields,
            "body",
            "last_error",
        ]


class NotificationPreviewSerializer(serializers.Serializer):
    """Single-recipient sample render; creates no rows."""

    submission_id = serializers.IntegerField(min_value=1)
    subject_template = serializers.CharField(trim_whitespace=False)
    body_template = serializers.CharField(trim_whitespace=False)

    def validate(self, attrs):
        conference = self.context["conference"]
        submission = ParticipantSubmission.objects.filter(
            conference=conference, pk=attrs["submission_id"]
        ).first()
        if submission is None or not submission.email.strip():
            raise serializers.ValidationError(
                {
                    "submission_id": [
                        "Select a submission from this conference with a recorded e-mail address."
                    ]
                }
            )
        attrs["submission"] = submission
        return attrs


class NotificationSendSerializer(serializers.Serializer):
    """Manual batch request body.

    ``submission_ids`` must reference current-conference submissions
    with a recorded e-mail address (any status); the templates are
    validated by the shared renderer inside the service call, so every
    recipient is rendered before any row exists.
    """

    batch_id = serializers.UUIDField()
    submission_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
    )
    subject_template = serializers.CharField(trim_whitespace=False)
    body_template = serializers.CharField(trim_whitespace=False)

    def validate_submission_ids(self, value):
        if len(value) > MAX_MANUAL_RECIPIENTS:
            raise serializers.ValidationError(
                f"Select at most {MAX_MANUAL_RECIPIENTS} submissions per message."
            )
        if len(set(value)) != len(value):
            raise serializers.ValidationError(
                "Duplicate submission ids are not allowed."
            )
        return value

    def validate(self, attrs):
        conference = self.context["conference"]
        submissions = {
            submission.pk: submission
            for submission in ParticipantSubmission.objects.filter(
                conference=conference, pk__in=attrs["submission_ids"]
            )
        }
        if any(
            submission_id not in submissions
            or not submissions[submission_id].email.strip()
            for submission_id in attrs["submission_ids"]
        ):
            raise serializers.ValidationError(
                {
                    "submission_ids": [
                        "Select only submissions from this conference with a recorded e-mail address."
                    ]
                }
            )
        attrs["submissions"] = [
            submissions[submission_id] for submission_id in attrs["submission_ids"]
        ]
        return attrs

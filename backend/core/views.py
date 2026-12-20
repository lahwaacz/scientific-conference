import datetime
import io
import os
import traceback

from dj_rest_auth.jwt_auth import JWTCookieAuthentication
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.functional import cached_property
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from rest_framework import generics, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from core.notifications import (
    ManualBatchConflict,
    notify_manual_messages,
    notify_submission_received,
    notify_submission_updated,
    requeue_notifications,
)
from core.notifications.compose import render_manual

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
    Session,
    Sponsor,
    Talk,
)
from .permissions import IsConferenceManager, can_manage_conference
from .serializers import (
    AbstractSerializer,
    AccommodationInfoSerializer,
    AccommodationOptionWriteSerializer,
    ConferenceCardSerializer,
    ConferenceDaySerializer,
    ConferenceInfoSerializer,
    ConferenceInfoWriteSerializer,
    HikingRouteSerializer,
    HikingStopSerializer,
    NotificationDetailSerializer,
    NotificationListSerializer,
    NotificationPreferenceSerializer,
    NotificationPreferenceWriteSerializer,
    NotificationPreviewSerializer,
    NotificationSendSerializer,
    ParticipantSerializer,
    ParticipantSubmissionCreateSerializer,
    ParticipantSubmissionSerializer,
    ParticipantTrackingSerializer,
    ParticipantTrackingUpdateSerializer,
    PersonAdminSerializer,
    PersonSerializer,
    SessionSerializer,
    SponsorSerializer,
    SponsorWriteSerializer,
    TalkSerializer,
)


def get_conference_or_404(slug):
    # Shared with the function views below.
    return get_object_or_404(Conference, slug=slug)


class ConferenceScopedMixin:
    """Resolves the Conference from the `conference_slug` URL kwarg.

    - unknown slug -> 404 for EVERY scoped view (eager, in initial())
    - get_queryset() filters by conference
    - perform_create() assigns conference
    - get_serializer_context() exposes conference to serializers
    """

    conference_url_kwarg = "conference_slug"

    @cached_property
    def conference(self):
        return get_conference_or_404(self.kwargs[self.conference_url_kwarg])

    def initial(self, request, *args, **kwargs):
        # Resolve (and cache) the conference before authentication and
        # permission checks: IsConferenceManager needs view.conference.
        _ = self.conference
        super().initial(request, *args, **kwargs)

    def get_queryset(self):
        return super().get_queryset().filter(conference=self.conference)

    def perform_create(self, serializer):
        serializer.save(conference=self.conference)

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["conference"] = self.conference
        return ctx


class ConferenceListView(generics.ListAPIView):
    """Public landing-page card list; the only unscoped API view.

    Ordered in Python (no DB annotation gymnastics): running
    (date_start asc) -> future (date_start asc, None dates last) ->
    past (date_end desc). Each card carries `status`; the frontend
    groups by it. No pagination (project convention).
    """

    serializer_class = ConferenceCardSerializer
    queryset = Conference.objects.all()

    def list(self, request, *args, **kwargs):
        conferences = list(Conference.objects.all())
        # None-guarded sort keys: a bare date key would TypeError on
        # undated rows ("past" always has both dates, per Conference.status).
        running = sorted(
            [c for c in conferences if c.status == "running"],
            key=lambda c: (c.date_start is None, c.date_start),
        )
        future = sorted(
            [c for c in conferences if c.status == "future"],
            key=lambda c: (c.date_start is None, c.date_start),
        )
        past = sorted(
            [c for c in conferences if c.status == "past"],
            key=lambda c: c.date_end,
            reverse=True,
        )
        serializer = self.get_serializer(running + future + past, many=True)
        return Response(serializer.data)


def generate_program_pdf(request, conference_slug):
    try:
        auth = JWTCookieAuthentication()
        result = auth.authenticate(request)
    except Exception:  # noqa: BLE001
        return HttpResponse(status=403)

    if result is None:
        return HttpResponse(status=403)

    conference = get_conference_or_404(conference_slug)
    if not can_manage_conference(result[0], conference):
        return HttpResponse(status=403)

    font_path = os.path.join(os.path.dirname(__file__), "fonts", "DejaVuSans.ttf")
    font_bold_path = os.path.join(
        os.path.dirname(__file__), "fonts", "DejaVuSans-Bold.ttf"
    )
    pdfmetrics.registerFont(TTFont("DejaVu", font_path))
    pdfmetrics.registerFont(TTFont("DejaVu-Bold", font_bold_path))

    days = (
        ConferenceDay.objects.filter(conference=conference)
        .prefetch_related("sessions__talks__participant", "items__participant")
        .order_by("date")
    )

    response = HttpResponse(content_type="application/pdf")
    response["Content-Disposition"] = 'attachment; filename="program.pdf"'

    page_width, page_height = A4
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)

    margin_left = 20 * mm
    margin_right = 20 * mm
    content_width = page_width - margin_left - margin_right

    col_time = 30 * mm
    col_name = 38 * mm
    col_title_x = margin_left + col_time + col_name
    col_title_w = content_width - col_time - col_name

    ROW_HEIGHT = 7 * mm
    CHAIR_BEFORE = 6 * mm
    CHAIR_AFTER = 2 * mm
    DAY_AFTER = 10 * mm

    y = page_height - 20 * mm

    BLUE = colors.Color(0 / 255, 101 / 255, 189 / 255)
    DARK = colors.Color(30 / 255, 30 / 255, 30 / 255)

    DAYS_EN = [
        "Monday",
        "Tuesday",
        "Wednesday",
        "Thursday",
        "Friday",
        "Saturday",
        "Sunday",
    ]
    MONTHS_EN = [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ]

    def check_space(needed):
        nonlocal y
        if y < needed:
            c.showPage()
            y = page_height - 20 * mm

    def fmt_time(t):
        return f"{t.hour:02d}:{t.minute:02d}" if t else ""

    def draw_wrapped(text, x, start_y, max_width, font, size, line_h):
        c.setFont(font, size)
        words = text.split()
        line = ""
        cur_y = start_y
        for word in words:
            test = (line + " " + word).strip()
            if c.stringWidth(test, font, size) <= max_width:
                line = test
            else:
                if line:
                    c.drawString(x, cur_y, line)
                    cur_y -= line_h
                line = word
        if line:
            c.drawString(x, cur_y, line)
            cur_y -= line_h
        return cur_y

    for day in days:
        check_space(35 * mm)

        day_label = (
            f"{DAYS_EN[day.date.weekday()].upper()}, "
            f"{day.date.day} {MONTHS_EN[day.date.month - 1].upper()} {day.date.year}"
        )
        c.setFillColor(BLUE)
        c.setFont("DejaVu-Bold", 13)
        c.drawString(margin_left, y, day_label)
        y -= 2.5 * mm
        c.setStrokeColor(BLUE)
        c.setLineWidth(1.5)
        c.line(margin_left, y, margin_left + content_width, y)
        y -= 4 * mm

        def draw_talk_row(obj, show_time):
            nonlocal y
            check_space(12 * mm)

            title = obj.title or ""
            c.setFont("DejaVu", 9)
            words = title.split()
            lines_count = 1
            line = ""
            for word in words:
                test = (line + " " + word).strip()
                if c.stringWidth(test, "DejaVu", 9) <= col_title_w:
                    line = test
                else:
                    lines_count += 1
                    line = word
            row_h = max(ROW_HEIGHT, lines_count * 4.5 * mm + 2 * mm)

            check_space(row_h + 4 * mm)

            if show_time:
                time_str = f"{fmt_time(obj.start_time)} – {fmt_time(obj.end_time)}"
                c.setFillColor(DARK)
                c.setFont("DejaVu-Bold", 9)
                c.drawString(margin_left, y, time_str)

            if hasattr(obj, "participant") and obj.participant:
                c.setFillColor(DARK)
                c.setFont("DejaVu", 9)
                name = obj.participant.name
                while (
                    c.stringWidth(name, "DejaVu", 9) > col_name - 3 * mm
                    and len(name) > 4
                ):
                    name = name[:-2] + "."
                c.drawString(margin_left + col_time, y, name)

            c.setFillColor(DARK)
            draw_wrapped(title, col_title_x, y, col_title_w, "DejaVu", 9, 4.5 * mm)

            y -= row_h

        timeline = []
        for session in day.sessions.all().order_by("start_time"):
            talks = list(session.talks.all().order_by("start_time"))
            if session.kind == "poster":
                start = session.start_time
                end = session.end_time
            elif talks:
                start = talks[0].start_time or session.start_time
                end = talks[-1].end_time or session.end_time
            else:
                start = session.start_time
                end = session.end_time
            timeline.append((session, talks, start, end))

        for item in day.items.filter(session__isnull=True).order_by("start_time"):
            timeline.append((item, [], item.start_time, item.end_time))

        timeline.sort(key=lambda entry: entry[2] or datetime.time(0, 0))

        for obj, talks, start, end in timeline:
            if isinstance(obj, Session):
                check_space(12 * mm)
                y -= CHAIR_BEFORE

                c.setFillColor(DARK)
                c.setFont("DejaVu-Bold", 10)
                if obj.kind == "poster":
                    label = f"{fmt_time(start)} – {fmt_time(end)}  Poster session"
                    if obj.chair:
                        label += f"  |  Chair: {obj.chair}"
                else:
                    label = f"Chair: {obj.chair}" if obj.chair else "Session"
                c.drawString(margin_left, y, label)
                y -= CHAIR_AFTER + 5 * mm

                for talk in talks:
                    draw_talk_row(talk, show_time=obj.kind != "poster")
            else:
                draw_talk_row(obj, show_time=True)

        y -= DAY_AFTER

    c.save()
    response.write(buffer.getvalue())
    return response


class AccommodationInfoView(ConferenceScopedMixin, APIView):
    def get(self, request, *args, **kwargs):
        serializer = AccommodationInfoSerializer(self.conference)
        return Response(serializer.data)


class AccommodationInfoEditView(ConferenceScopedMixin, APIView):
    permission_classes = [IsConferenceManager]
    parser_classes = [JSONParser]

    def patch(self, request, *args, **kwargs):
        serializer = AccommodationInfoSerializer(
            self.conference, data=request.data, partial=True
        )
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=400)


class AccommodationOptionEditView(ConferenceScopedMixin, APIView):
    permission_classes = [IsConferenceManager]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, *args, **kwargs):
        serializer = AccommodationOptionWriteSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save(conference=self.conference)
            return Response(serializer.data, status=201)
        return Response(serializer.errors, status=400)

    def patch(self, request, pk, *args, **kwargs):
        option = AccommodationOption.objects.get(pk=pk, conference=self.conference)
        serializer = AccommodationOptionWriteSerializer(
            option, data=request.data, partial=True
        )
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=400)

    def delete(self, request, pk, *args, **kwargs):
        AccommodationOption.objects.get(pk=pk, conference=self.conference).delete()
        return Response(status=204)


accommodation_info_view = AccommodationInfoView.as_view()


class SponsorListView(ConferenceScopedMixin, generics.ListAPIView):
    serializer_class = SponsorSerializer
    queryset = Sponsor.objects.all()


class SponsorAdminView(ConferenceScopedMixin, APIView):
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, *args, **kwargs):
        serializer = SponsorWriteSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save(conference=self.conference)
            return Response(serializer.data, status=201)
        return Response(serializer.errors, status=400)

    def patch(self, request, pk, *args, **kwargs):
        sponsor = get_object_or_404(Sponsor, pk=pk, conference=self.conference)
        serializer = SponsorWriteSerializer(sponsor, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=400)

    def delete(self, request, pk, *args, **kwargs):
        get_object_or_404(Sponsor, pk=pk, conference=self.conference).delete()
        return Response(status=204)


def generate_badges_pdf(request, conference_slug):
    try:
        auth = JWTCookieAuthentication()
        result = auth.authenticate(request)
    except Exception:  # noqa: BLE001
        return HttpResponse(status=403)

    if result is None:
        return HttpResponse(status=403)

    conference = get_conference_or_404(conference_slug)
    if not can_manage_conference(result[0], conference):
        return HttpResponse(status=403)

    font_path = os.path.join(os.path.dirname(__file__), "fonts", "DejaVuSans.ttf")
    font_bold_path = os.path.join(
        os.path.dirname(__file__), "fonts", "DejaVuSans-Bold.ttf"
    )
    pdfmetrics.registerFont(TTFont("DejaVu", font_path))
    pdfmetrics.registerFont(TTFont("DejaVu-Bold", font_bold_path))

    submissions = ParticipantSubmission.objects.filter(
        status="approved", conference=conference
    ).order_by("sort_key", "name")

    response = HttpResponse(content_type="application/pdf")
    response["Content-Disposition"] = 'attachment; filename="badges.pdf"'

    page_width, page_height = A4

    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)

    badge_w = 85 * mm
    badge_h = 54 * mm
    cols = 2
    rows = 5

    total_w = cols * badge_w
    total_h = rows * badge_h
    offset_x = (page_width - total_w) / 2
    offset_y = (page_height - total_h) / 2

    DARK_BLUE = colors.Color(7 / 255, 67 / 255, 145 / 255)  # rgba(7, 67, 145, 1)
    LIGHT_BLUE = colors.Color(0 / 255, 101 / 255, 189 / 255)  # rgba(0, 101, 189, 1)

    MONTHS = [
        "Jan",
        "Feb",
        "Mar",
        "Apr",
        "May",
        "Jun",
        "Jul",
        "Aug",
        "Sep",
        "Oct",
        "Nov",
        "Dec",
    ]

    badges = list(submissions)
    i = 0

    while i < len(badges):
        for row in range(rows):
            for col in range(cols):
                if i >= len(badges):
                    break
                sub = badges[i]

                x = offset_x + col * badge_w
                y = page_height - offset_y - (row + 1) * badge_h

                accent = LIGHT_BLUE if sub.is_student else DARK_BLUE

                # ── Header ──
                c.setFillColor(accent)
                c.rect(x, y + badge_h - 9 * mm, badge_w, 9 * mm, fill=1, stroke=0)
                c.setFillColor(colors.white)
                c.setFont("DejaVu-Bold", 9)
                c.drawCentredString(
                    x + badge_w / 2,
                    y + badge_h - 6 * mm,
                    conference.badge_title or conference.title,
                )

                # ── Name ──
                c.setFillColor(colors.black)
                name = sub.name
                font_size = (
                    19
                    if len(name) <= 16
                    else 16
                    if len(name) <= 22
                    else 13
                    if len(name) <= 30
                    else 10
                )
                c.setFont("DejaVu-Bold", font_size)
                c.drawCentredString(x + badge_w / 2, y + badge_h - 24 * mm, name)

                # ── Affiliation ──
                c.setFont("DejaVu", 7.5)
                affil = sub.affiliation or ""
                c.drawCentredString(x + badge_w / 2, y + badge_h - 33 * mm, affil)

                # ── Footer ──
                c.setFillColor(accent)
                c.rect(x, y, badge_w, 8 * mm, fill=1, stroke=0)
                c.setFillColor(colors.white)
                c.setFont("DejaVu", 6.5)
                if sub.arrival_date and sub.departure_date:
                    arr = sub.arrival_date
                    dep = sub.departure_date
                    if arr == dep:
                        stay_text = f"{arr.day} {arr.strftime('%B')} {arr.year}"
                    else:
                        arrival_str = f"{arr.day} {MONTHS[arr.month - 1]}"
                        departure_str = f"{dep.day} {MONTHS[dep.month - 1]} {dep.year}"
                        stay_text = f"{arrival_str} – {departure_str}"
                    footer_text = f"{stay_text}  |  {conference.location}"
                else:
                    footer_text = conference.location
                c.drawCentredString(x + badge_w / 2, y + 2.8 * mm, footer_text)

                c.setStrokeColor(colors.HexColor("#aaaaaa"))
                c.setLineWidth(0.3)
                c.setDash(2, 3)
                c.rect(x, y, badge_w, badge_h, fill=0, stroke=1)
                c.setDash()

                i += 1

        if i < len(badges):
            c.showPage()

    c.save()
    response.write(buffer.getvalue())
    return response


# Program: all days with timeline
class ProgramView(ConferenceScopedMixin, generics.ListAPIView):
    queryset = ConferenceDay.objects.all().order_by("date")
    serializer_class = ConferenceDaySerializer


# Participants
class ParticipantListView(ConferenceScopedMixin, generics.ListAPIView):
    queryset = Participant.objects.all().order_by("sort_key", "name")
    serializer_class = ParticipantSerializer


class ParticipantDetailView(ConferenceScopedMixin, generics.RetrieveAPIView):
    queryset = Participant.objects.all()
    serializer_class = ParticipantSerializer


# Abstracts
class AbstractListView(ConferenceScopedMixin, generics.ListAPIView):
    queryset = (
        Abstract.objects.select_related("participant", "talk")
        .filter(participant__contribution_type__in=("talk", "poster"))
        .order_by("participant__sort_key", "title")
    )
    serializer_class = AbstractSerializer


class AbstractDetailView(ConferenceScopedMixin, generics.RetrieveAPIView):
    queryset = Abstract.objects.filter(
        participant__contribution_type__in=("talk", "poster")
    )
    serializer_class = AbstractSerializer


# Talks (optional endpoints)
class TalkListView(ConferenceScopedMixin, generics.ListAPIView):
    queryset = Talk.objects.all().order_by("day", "start_time")
    serializer_class = TalkSerializer


class TalkDetailView(ConferenceScopedMixin, generics.RetrieveAPIView):
    queryset = Talk.objects.all()
    serializer_class = TalkSerializer


class PersonListAPIView(ConferenceScopedMixin, generics.ListCreateAPIView):
    queryset = Person.objects.all()
    serializer_class = PersonSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_serializer_class(self):
        # GET is the public read (it runs without authenticators, so every
        # caller is anonymous there) and must use the user-free shape;
        # writes are admin-gated and carry the auth-user link fields.
        if self.request.method == "GET":
            return PersonSerializer
        return PersonAdminSerializer

    def get_permissions(self):
        if self.request.method == "GET":
            return []
        return [IsConferenceManager()]

    def get_authenticators(self):
        if self.request.method == "GET":
            return []
        return [JWTCookieAuthentication()]

    def get_queryset(self):
        qs = super().get_queryset()
        role = self.request.query_params.get("role", None)
        if role:
            return qs.filter(roles__name=role)
        return qs


class PersonDetailView(ConferenceScopedMixin, generics.RetrieveUpdateDestroyAPIView):
    queryset = Person.objects.all()
    serializer_class = PersonAdminSerializer
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]
    parser_classes = [MultiPartParser, FormParser, JSONParser]


# Admin Panel - JWT
class AdminPanelView(ConferenceScopedMixin, APIView):
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]

    def get(self, request, *args, **kwargs):
        return Response(
            {"message": "Welcome to admin panel", "user": request.user.username}
        )


class SubmissionCreateView(ConferenceScopedMixin, generics.CreateAPIView):
    queryset = ParticipantSubmission.objects.all()
    serializer_class = ParticipantSubmissionCreateSerializer
    permission_classes = [AllowAny]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def perform_create(self, serializer):
        if not self.conference.is_registration_open():
            raise ValidationError(
                {"detail": "Registration is not open for this conference."}
            )
        with transaction.atomic():
            submission = serializer.save(conference=self.conference)
            notify_submission_received(submission)


class SubmissionTrackingView(ConferenceScopedMixin, generics.RetrieveUpdateAPIView):
    """Public tracking endpoint: the tracking token is the capability.

    GET is always allowed (even after the registration window closes) so a
    participant can still inspect their submission; PATCH is gated on the
    separate submission-editing deadline, not the registration window.
    """

    queryset = ParticipantSubmission.objects.all()
    lookup_field = "tracking_token"
    lookup_url_kwarg = "tracking_token"
    permission_classes = [AllowAny]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    http_method_names = ["get", "patch"]

    def get_serializer_class(self):
        if self.request.method == "PATCH":
            return ParticipantTrackingUpdateSerializer
        return ParticipantTrackingSerializer

    def patch(self, request, *args, **kwargs):
        if not self.conference.is_submission_edit_open():
            raise ValidationError(
                {"detail": "Editing submissions is not open for this conference."}
            )
        submission = self.get_object()
        if submission.status == "rejected":
            raise PermissionDenied(
                "This submission has been rejected and can no longer be edited."
            )
        was_approved = submission.status == "approved"
        with transaction.atomic():
            response = super().patch(request, *args, **kwargs)
            if response.status_code == 200:
                notify_submission_updated(self.get_object(), was_approved)
        return response


class SubmissionListView(ConferenceScopedMixin, generics.ListAPIView):
    queryset = ParticipantSubmission.objects.all()
    serializer_class = ParticipantSubmissionSerializer
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]

    def get_queryset(self):
        qs = super().get_queryset()
        status_filter = self.request.query_params.get("status", None)
        valid_statuses = {value for value, _ in ParticipantSubmission.STATUS_CHOICES}
        if status_filter:
            if status_filter not in valid_statuses:
                raise ValidationError({"status": "Unknown submission status."})
            qs = qs.filter(status=status_filter)
        else:
            qs = qs.exclude(status="rejected")
        return qs.order_by("sort_key", "name")


class SubmissionDetailView(ConferenceScopedMixin, generics.RetrieveUpdateAPIView):
    queryset = ParticipantSubmission.objects.all()
    serializer_class = ParticipantSubmissionSerializer
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]
    parser_classes = [MultiPartParser, FormParser, JSONParser]


# Admin: get unscheduled talks (talks without time/day)
class UnscheduledTalksView(ConferenceScopedMixin, generics.ListAPIView):
    queryset = Talk.objects.all()
    serializer_class = TalkSerializer
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]

    def get_queryset(self):
        # Talks без времени или дня
        return (
            super()
            .get_queryset()
            .filter(is_scheduled=False)
            .select_related("participant", "abstract")
        )


# Admin: update talk schedule
class TalkScheduleUpdateView(ConferenceScopedMixin, generics.UpdateAPIView):
    queryset = Talk.objects.all()
    serializer_class = TalkSerializer
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]
    http_method_names = ["patch"]

    def patch(self, request, *args, **kwargs):
        talk = self.get_object()

        serializer = self.get_serializer(talk, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        target_session = serializer.validated_data.get("session", talk.session)
        target_type = serializer.validated_data.get("talk_type", talk.talk_type)
        if target_session is not None:
            if target_session.kind == "poster" and target_type != "poster":
                return Response(
                    {
                        "session": "Only poster items can be assigned to a poster session."
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if target_session.kind == "talk" and target_type == "poster":
                return Response(
                    {"session": "Poster items require a poster session."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        updated_talk = serializer.save()

        poster_session = (
            updated_talk.session is not None and updated_talk.session.kind == "poster"
        )
        if poster_session:
            updated_talk.start_time = None
            updated_talk.end_time = None

        if updated_talk.day and (
            poster_session or (updated_talk.start_time and updated_talk.end_time)
        ):
            updated_talk.is_scheduled = True
        else:
            updated_talk.is_scheduled = False

        updated_talk.save()

        return Response(self.get_serializer(updated_talk).data)


@api_view(["POST"])
@permission_classes([IsConferenceManager])
def unpublish_submission(request, conference_slug, pk):
    conference = get_conference_or_404(conference_slug)

    try:
        submission = ParticipantSubmission.objects.get(pk=pk, conference=conference)
    except ParticipantSubmission.DoesNotExist:
        return Response({"error": "Submission not found"}, status=404)

    if submission.status != "approved":
        return Response(
            {"error": "Submission is not published"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    submission.unpublish()
    return Response({"message": "Unpublished successfully"})


@api_view(["POST"])
@permission_classes([IsConferenceManager])
def reject_submission(request, conference_slug, pk):
    conference = get_conference_or_404(conference_slug)

    try:
        submission = ParticipantSubmission.objects.get(pk=pk, conference=conference)
    except ParticipantSubmission.DoesNotExist:
        return Response({"error": "Submission not found"}, status=404)

    message = request.data.get("message", "") if hasattr(request.data, "get") else ""
    if not isinstance(message, str):
        return Response(
            {"error": "Message must be a string"}, status=status.HTTP_400_BAD_REQUEST
        )

    try:
        submission.reject(message)
    except DjangoValidationError as e:
        return Response({"error": e.messages[0]}, status=400)

    return Response({"message": "Rejected successfully"})


@api_view(["POST"])
@permission_classes([IsConferenceManager])
def restore_submission(request, conference_slug, pk):
    conference = get_conference_or_404(conference_slug)

    try:
        submission = ParticipantSubmission.objects.get(pk=pk, conference=conference)
    except ParticipantSubmission.DoesNotExist:
        return Response({"error": "Submission not found"}, status=404)

    try:
        submission.restore()
    except DjangoValidationError as e:
        return Response({"error": e.messages[0]}, status=400)

    return Response({"message": "Restored to pending"})


# Admin: publish submission
@api_view(["POST"])
@permission_classes([IsConferenceManager])
def publish_submission(request, conference_slug, pk):
    conference = get_conference_or_404(conference_slug)

    try:
        submission = ParticipantSubmission.objects.get(pk=pk, conference=conference)
    except ParticipantSubmission.DoesNotExist:
        return Response({"error": "Submission not found"}, status=404)

    if submission.status == "approved":
        return Response(
            {
                "message": "Already published",
                "participant_id": submission.published_participant.id
                if submission.published_participant
                else None,
                "abstract_id": submission.published_abstract.id
                if submission.published_abstract
                else None,
            },
            status=200,
        )

    try:
        participant, abstract, talk = submission.publish()

        return Response(
            {
                "message": "Published successfully",
                "participant_id": participant.id,
                "abstract_id": abstract.id if abstract else None,
                "participant_name": participant.name,
                "abstract_title": abstract.title if abstract else None,
                "talk_id": talk.id if talk else None,
                "talk_created": talk is not None,
            },
            status=200,
        )
    except DjangoValidationError as e:
        return Response({"error": e.messages[0]}, status=400)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()  # Для отладки
        return Response({"error": f"Failed to publish: {e!s}"}, status=500)


class UnscheduledTalkDeleteView(ConferenceScopedMixin, generics.DestroyAPIView):
    queryset = Talk.objects.all()
    serializer_class = TalkSerializer
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]

    def destroy(self, request, *args, **kwargs):
        talk = self.get_object()

        if talk.talk_type == "break":
            talk.delete()
            return Response(
                {"message": "Break deleted successfully"},
                status=status.HTTP_204_NO_CONTENT,
            )

        if talk.is_scheduled:
            return Response(
                {"error": "Cannot delete a scheduled talk from here"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        talk.delete()
        return Response(
            {"message": "Talk deleted successfully"}, status=status.HTTP_204_NO_CONTENT
        )


class ConferenceDayDeleteView(ConferenceScopedMixin, generics.DestroyAPIView):
    queryset = ConferenceDay.objects.all()
    serializer_class = ConferenceDaySerializer
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]

    def destroy(self, request, *args, **kwargs):
        day = self.get_object()
        day.delete()
        return Response(
            {"message": "Day deleted successfully"}, status=status.HTTP_200_OK
        )


def _get_scoped_day(day_id, conference):
    try:
        return ConferenceDay.objects.get(pk=day_id, conference=conference)
    except (ConferenceDay.DoesNotExist, ValueError, TypeError):
        return None


# Admin: create a break/event in schedule
class ScheduleBreakCreateView(ConferenceScopedMixin, generics.CreateAPIView):
    queryset = Talk.objects.all()
    serializer_class = TalkSerializer
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]

    def create(self, request, *args, **kwargs):
        day_id = request.data.get("day")
        start_time = request.data.get("start_time")
        end_time = request.data.get("end_time")
        title = request.data.get("title", "Break")
        talk_type = request.data.get("talk_type", "break")

        if not day_id or not start_time or not end_time:
            return Response(
                {"error": "day, start_time and end_time are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        day = _get_scoped_day(day_id, self.conference)
        if day is None:
            return Response(
                {"error": "day does not belong to this conference"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        talk = Talk.objects.create(
            conference=self.conference,
            title=title,
            talk_type=talk_type,
            day=day,
            start_time=start_time,
            end_time=end_time,
            is_scheduled=True,
        )

        serializer = self.get_serializer(talk)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


# Admin: create session
class SessionCreateView(ConferenceScopedMixin, generics.CreateAPIView):
    queryset = Session.objects.all()
    serializer_class = SessionSerializer
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session = serializer.save(conference=self.conference)
        return Response(
            self.get_serializer(session).data, status=status.HTTP_201_CREATED
        )


class SessionListView(ConferenceScopedMixin, generics.ListAPIView):
    queryset = Session.objects.all()
    serializer_class = SessionSerializer
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]

    def get_queryset(self):
        qs = super().get_queryset()
        day_id = self.request.query_params.get("day", None)
        if day_id:
            return qs.filter(day_id=day_id)
        return qs


class ConferenceDayCreateView(ConferenceScopedMixin, generics.CreateAPIView):
    queryset = ConferenceDay.objects.all()
    serializer_class = ConferenceDaySerializer
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]


class SessionUpdateTimeView(ConferenceScopedMixin, generics.UpdateAPIView):
    queryset = Session.objects.all()
    serializer_class = SessionSerializer
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]
    http_method_names = ["patch"]


class HikingRouteListView(ConferenceScopedMixin, generics.ListAPIView):
    queryset = HikingRoute.objects.all()
    serializer_class = HikingRouteSerializer


class HikingRouteEditView(ConferenceScopedMixin, APIView):
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]

    def post(self, request, *args, **kwargs):
        serializer = HikingRouteSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save(conference=self.conference)
            return Response(serializer.data, status=201)
        return Response(serializer.errors, status=400)

    def patch(self, request, *args, **kwargs):
        route_id = request.data.get("id")
        if not route_id:
            return Response({"detail": "Route id is required."}, status=400)

        try:
            route = HikingRoute.objects.get(pk=route_id, conference=self.conference)
        except HikingRoute.DoesNotExist:
            return Response({"detail": "Route not found."}, status=404)

        serializer = HikingRouteSerializer(route, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=400)

    def delete(self, request, *args, **kwargs):
        route_id = request.data.get("id")
        if not route_id:
            return Response({"detail": "Route id is required."}, status=400)

        try:
            route = HikingRoute.objects.get(pk=route_id, conference=self.conference)
        except HikingRoute.DoesNotExist:
            return Response({"detail": "Route not found."}, status=404)

        route.delete()
        return Response(status=204)


class HikingStopEditView(ConferenceScopedMixin, APIView):
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, *args, **kwargs):
        serializer = HikingStopSerializer(
            data=request.data, context={"conference": self.conference}
        )
        if serializer.is_valid():
            serializer.save(conference=self.conference)
            return Response(serializer.data, status=201)
        return Response(serializer.errors, status=400)

    def patch(self, request, pk, *args, **kwargs):
        stop = HikingStop.objects.get(pk=pk, conference=self.conference)
        serializer = HikingStopSerializer(
            stop,
            data=request.data,
            partial=True,
            context={"conference": self.conference},
        )
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=400)

    def delete(self, request, pk, *args, **kwargs):
        HikingStop.objects.get(pk=pk, conference=self.conference).delete()
        return Response(status=204)


class ConferenceInfoView(ConferenceScopedMixin, APIView):
    def get(self, request, *args, **kwargs):
        return Response(ConferenceInfoSerializer(self.conference).data)


class ConferenceInfoEditView(ConferenceScopedMixin, APIView):
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]
    # Multipart so the SPA can PATCH FormData with optional photo files
    # (card_photo / hero_photo).
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def patch(self, request, *args, **kwargs):
        serializer = ConferenceInfoWriteSerializer(
            self.conference, data=request.data, partial=True
        )
        if serializer.is_valid():
            serializer.save()
            return Response(ConferenceInfoSerializer(self.conference).data)
        return Response(serializer.errors, status=400)


@api_view(["DELETE"])
@permission_classes([IsConferenceManager])
def delete_session(request, conference_slug, pk):
    conference = get_conference_or_404(conference_slug)
    try:
        session = Session.objects.get(pk=pk, conference=conference)
        session.talks.all().update(
            session=None,
            day=None,
            start_time=None,
            end_time=None,
            is_scheduled=False,
        )
        session.delete()
        return Response(status=204)
    except Session.DoesNotExist:
        return Response({"error": "Not found"}, status=404)


@api_view(["PATCH"])
@permission_classes([IsConferenceManager])
def update_session(request, conference_slug, pk):
    conference = get_conference_or_404(conference_slug)
    try:
        session = Session.objects.get(pk=pk, conference=conference)
        chair = request.data.get("chair")
        if chair is not None:
            session.chair = chair
            session.save()
        return Response({"id": session.id, "chair": session.chair})
    except Session.DoesNotExist:
        return Response({"error": "Not found"}, status=404)


# Notification Centre (manager-scoped): own preferences, manual compose,
# history and resend. Every endpoint resolves the conference through
# ConferenceScopedMixin and authorizes with IsConferenceManager.

NOTIFICATION_HISTORY_DEFAULT_LIMIT = 100
NOTIFICATION_HISTORY_MAX_LIMIT = 500


class NotificationPreferenceView(ConferenceScopedMixin, generics.GenericAPIView):
    """The manager's own organizer-notification opt-ins.

    GET is side-effect free (a missing row serializes the virtual
    defaults and never creates one); PATCH is the only preference
    write path, always for the authenticated user's own pair.
    """

    serializer_class = NotificationPreferenceWriteSerializer
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]
    parser_classes = [JSONParser]

    def get(self, request, *args, **kwargs):
        return Response(self._payload(self._current_preference()))

    def patch(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=400)
        flags = serializer.validated_data
        preference = self._current_preference()
        if preference is not None or any(flags.values()):
            preference = NotificationPreference.objects.update_or_create(
                conference=self.conference,
                user=request.user,
                defaults=flags,
            )[0]
        return Response(self._payload(preference))

    def _current_preference(self):
        return NotificationPreference.objects.filter(
            conference=self.conference, user=self.request.user
        ).first()

    def _payload(self, preference):
        return NotificationPreferenceSerializer(
            {
                "account_email": self.request.user.email,
                "info_desk_email": self.conference.info_desk_email,
                "notify_submission_received": bool(
                    preference and preference.notify_submission_received
                ),
                "notify_submission_updated": bool(
                    preference and preference.notify_submission_updated
                ),
            }
        ).data


class NotificationListView(ConferenceScopedMixin, generics.ListAPIView):
    """Conference notification history, newest first and capped.

    The capped ``limit`` (default 100, max 500) is the sole paginated
    list in the API; the response stays a plain JSON array.
    """

    serializer_class = NotificationListSerializer
    queryset = Notification.objects.all()
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]

    def get_queryset(self):
        queryset = (
            Notification.objects.filter(conference=self.conference)
            .select_related("submission", "submission__conference", "created_by")
            .defer("body", "last_error")
            .order_by("-created_at", "-pk")
        )
        queryset = self._filtered(queryset, "kind", Notification.KIND_CHOICES)
        queryset = self._filtered(queryset, "status", Notification.STATUS_CHOICES)
        return queryset[: self._limit()]

    def _filtered(self, queryset, name, choices):
        value = self.request.query_params.get(name)
        if value is None:
            return queryset
        if value not in {choice for choice, _ in choices}:
            raise ValidationError({name: [f"Unknown {name} '{value}'."]})
        return queryset.filter(**{name: value})

    def _limit(self):
        raw = self.request.query_params.get("limit", NOTIFICATION_HISTORY_DEFAULT_LIMIT)
        try:
            limit = int(raw)
        except (TypeError, ValueError) as exc:
            raise ValidationError({"limit": ["Limit must be an integer."]}) from exc
        if not 1 <= limit <= NOTIFICATION_HISTORY_MAX_LIMIT:
            raise ValidationError(
                {
                    "limit": [
                        f"Limit must be between 1 and {NOTIFICATION_HISTORY_MAX_LIMIT}."
                    ]
                }
            )
        return limit


class NotificationDetailView(ConferenceScopedMixin, generics.RetrieveAPIView):
    serializer_class = NotificationDetailSerializer
    queryset = Notification.objects.all()
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .select_related("submission", "submission__conference", "created_by")
        )


class NotificationPreviewView(ConferenceScopedMixin, generics.GenericAPIView):
    """Sample-render one manual message; records nothing."""

    serializer_class = NotificationPreviewSerializer
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]
    parser_classes = [JSONParser]

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=400)
        submission = serializer.validated_data["submission"]
        subject, body = render_manual(
            self.conference,
            submission,
            serializer.validated_data["subject_template"],
            serializer.validated_data["body_template"],
        )
        return Response(
            {"recipient": submission.email.strip(), "subject": subject, "body": body}
        )


class NotificationSendView(ConferenceScopedMixin, generics.GenericAPIView):
    """Record a manual batch for delivery.

    202 always means "recorded for delivery", never "sent": inline mode
    may already have delivered (or failed) by response time, outbox mode
    leaves the rows to the drain.
    """

    serializer_class = NotificationSendSerializer
    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]
    parser_classes = [JSONParser]

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=400)
        try:
            notifications, created = notify_manual_messages(
                conference=self.conference,
                submissions=serializer.validated_data["submissions"],
                subject_template=serializer.validated_data["subject_template"],
                body_template=serializer.validated_data["body_template"],
                batch_id=serializer.validated_data["batch_id"],
                created_by=request.user,
            )
        except ManualBatchConflict:
            return Response(
                {
                    "non_field_errors": [
                        "This batch was already recorded with different contents; use a new batch id."
                    ]
                },
                status=409,
            )
        return Response(
            {
                "batch_id": str(serializer.validated_data["batch_id"]),
                "created": created,
                "queued": len(notifications),
                "recipients": [
                    notification.recipient for notification in notifications
                ],
            },
            status=202,
        )


class NotificationResendView(ConferenceScopedMixin, APIView):
    """Requeue one pending/failed notification for delivery."""

    authentication_classes = [JWTCookieAuthentication]
    permission_classes = [IsConferenceManager]
    parser_classes = [JSONParser]

    def post(self, request, pk, *args, **kwargs):
        notification = get_object_or_404(
            Notification, pk=pk, conference=self.conference
        )
        conflict = {
            "non_field_errors": ["Only pending or failed notifications can be resent."]
        }
        if notification.status not in ("pending", "failed"):
            return Response(conflict, status=409)
        with transaction.atomic():
            transitioned = requeue_notifications([notification.pk])
        if not transitioned:
            # A concurrent drain claimed the row between the status
            # check and the conditional requeue.
            return Response(conflict, status=409)
        notification.refresh_from_db()
        return Response(NotificationDetailSerializer(notification).data)

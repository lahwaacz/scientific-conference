"""Unit tests for the strict manual-compose renderer.

The renderer is a security boundary: manager-supplied text must never
reach the Django template engine, only allowlisted tokens may be
substituted, the tracking link may never land in a subject, and
substituted values must never be re-scanned for tokens.
"""

from datetime import date

import pytest
from rest_framework.exceptions import ValidationError

from .models import ParticipantSubmission
from .notifications.compose import (
    BODY_TOKENS,
    MAX_BODY_TEMPLATE_CHARS,
    MAX_MANUAL_RECIPIENTS,
    MAX_RENDERED_BODY_CHARS,
    MAX_RENDERED_SUBJECT_CHARS,
    MAX_SUBJECT_TEMPLATE_CHARS,
    SUBJECT_TOKENS,
    manual_context,
    render_manual,
)

pytestmark = pytest.mark.django_db


def make_submission(conference, **overrides):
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


def error_key(exc_info):
    return list(exc_info.value.detail.keys())


class TestTokenSubstitution:
    def test_every_body_token_renders_its_value(self, wsc):
        submission = make_submission(wsc)
        template = " ".join(f"{{{{ {token} }}}}" for token in sorted(BODY_TOKENS))

        _subject, body = render_manual(wsc, submission, "Subject", template)

        values = manual_context(wsc, submission)
        for token in BODY_TOKENS:
            assert values[token] in body

    def test_subject_accepts_every_subject_token(self, wsc):
        submission = make_submission(wsc)
        template = " ".join(f"{{{{ {token} }}}}" for token in sorted(SUBJECT_TOKENS))

        subject, _body = render_manual(wsc, submission, template, "Body")

        values = manual_context(wsc, submission)
        for token in SUBJECT_TOKENS:
            assert values[token] in subject

    def test_compact_and_spaced_placeholders_both_work(self, wsc):
        submission = make_submission(wsc)

        _subject, compact = render_manual(wsc, submission, "S", "{{name}}")
        _subject, spaced = render_manual(wsc, submission, "S", "{{ name }}")

        assert compact == spaced == "Jane Doe"

    def test_repeated_tokens_substitute_every_time(self, wsc):
        submission = make_submission(wsc)

        _subject, body = render_manual(
            wsc, submission, "S", "{{ name }} and {{ name }}"
        )

        assert body == "Jane Doe and Jane Doe"

    def test_literal_single_braces_stay_literal(self, wsc):
        submission = make_submission(wsc)

        _subject, body = render_manual(wsc, submission, "S", "{ Jane } } {")

        assert body == "{ Jane } } {"

    def test_text_outside_placeholders_is_preserved_verbatim(self, wsc):
        submission = make_submission(wsc)

        subject, body = render_manual(
            wsc, submission, "  Hello  ", "Dear {{ name }},\n\nThanks.\n"
        )

        assert subject == "Hello"
        assert body == "Dear Jane Doe,\n\nThanks.\n"

    def test_substituted_values_are_never_rescanned(self, wsc):
        submission = make_submission(wsc, name="Evil {{ tracking_link }} writer")

        _subject, body = render_manual(wsc, submission, "S", "{{ name }}")

        assert body == "Evil {{ tracking_link }} writer"


class TestGrammarRejections:
    def test_unknown_token_is_rejected(self, wsc):
        submission = make_submission(wsc)

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "Hi {{ name }}", "Hello {{ bogus }}")

        assert error_key(exc_info) == ["body_template"]

    def test_filter_expressions_are_rejected(self, wsc):
        submission = make_submission(wsc)

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "{{ name|lower }}", "Body")

        assert error_key(exc_info) == ["subject_template"]

    def test_dotted_attribute_access_is_rejected(self, wsc):
        submission = make_submission(wsc)

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "S", "{{ submission.name }}")

        assert error_key(exc_info) == ["body_template"]

    def test_unclosed_placeholder_is_rejected(self, wsc):
        submission = make_submission(wsc)

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "S", "Hello {{ name")

        assert error_key(exc_info) == ["body_template"]

    def test_unmatched_closing_braces_are_rejected(self, wsc):
        submission = make_submission(wsc)

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "S", "Hello }} world")

        assert error_key(exc_info) == ["body_template"]

    def test_nested_braces_inside_a_placeholder_are_rejected(self, wsc):
        submission = make_submission(wsc)

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "S", "{{ na{{me }}")

        assert error_key(exc_info) == ["body_template"]

    def test_inner_closing_brace_is_rejected(self, wsc):
        submission = make_submission(wsc)

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "S", "{{ name } }}")

        assert error_key(exc_info) == ["body_template"]

    def test_django_template_tags_inside_a_placeholder_are_rejected(self, wsc):
        submission = make_submission(wsc)

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "S", "{{ {% if %} }}")

        assert error_key(exc_info) == ["body_template"]

    def test_empty_placeholder_is_rejected(self, wsc):
        submission = make_submission(wsc)

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "S", "{{ }}")

        assert error_key(exc_info) == ["body_template"]

    def test_newline_inside_a_placeholder_is_rejected(self, wsc):
        submission = make_submission(wsc)

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "S", "{{\nname}}")

        assert error_key(exc_info) == ["body_template"]

    def test_tracking_link_is_rejected_in_the_subject(self, wsc):
        submission = make_submission(wsc)

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "Link: {{ tracking_link }}", "Body")

        assert error_key(exc_info) == ["subject_template"]

    def test_django_tags_outside_placeholders_stay_literal(self, wsc):
        # Not interpreted, not rejected: the template engine never runs.
        submission = make_submission(wsc)

        _subject, body = render_manual(wsc, submission, "S", "{% if x %}{# c #}")

        assert body == "{% if x %}{# c #}"


class TestTokenValues:
    def test_reference_uses_the_slug_pk_format(self, wsc):
        submission = make_submission(wsc)

        _subject, body = render_manual(wsc, submission, "S", "{{ reference }}")

        assert body == f"{wsc.slug}-{submission.pk:04d}"

    def test_tracking_link_uses_the_public_base_url(self, wsc, settings):
        settings.PUBLIC_BASE_URL = "https://conf.example/"
        submission = make_submission(wsc)

        _subject, body = render_manual(wsc, submission, "S", "{{ tracking_link }}")

        assert body == (
            f"https://conf.example/{wsc.slug}/#/track/{submission.tracking_token}"
        )

    def test_blank_abstract_title_renders_empty(self, wsc):
        submission = make_submission(wsc, abstract_title="")

        _subject, body = render_manual(wsc, submission, "S", "[{{ abstract_title }}]")

        assert body == "[]"

    def test_dates_render_iso_when_collected(self, wsc):
        submission = make_submission(wsc)

        _subject, body = render_manual(wsc, submission, "S", "{{ arrival_date }}")

        assert body == "2026-09-10"

    def test_dates_render_empty_when_not_collected(self, wsc):
        wsc.registration_collect_dates = False
        wsc.save()
        submission = make_submission(wsc)

        _subject, body = render_manual(wsc, submission, "S", "[{{ arrival_date }}]")

        assert body == "[]"

    def test_missing_dates_render_empty(self, wsc):
        # The model requires dates, so blank the value in memory only —
        # the renderer reads the instance, never the database.
        submission = make_submission(wsc)
        submission.arrival_date = None

        _subject, body = render_manual(wsc, submission, "S", "[{{ arrival_date }}]")

        assert body == "[]"

    def test_empty_conference_title_renders_empty(self, wsc):
        wsc.title = ""
        wsc.save()
        submission = make_submission(wsc)

        _subject, body = render_manual(wsc, submission, "S", "[{{ conference_title }}]")

        assert body == "[]"

    def test_manual_context_does_not_query_the_submission_conference(
        self, wsc, django_assert_num_queries
    ):
        submission = make_submission(wsc)
        detached = ParticipantSubmission.objects.only(
            "pk",
            "name",
            "email",
            "affiliation",
            "abstract_title",
            "arrival_date",
            "departure_date",
            "tracking_token",
        ).get(pk=submission.pk)

        with django_assert_num_queries(0):
            values = manual_context(wsc, detached)

        assert values["reference"] == f"{wsc.slug}-{submission.pk:04d}"


class TestRenderLimits:
    def test_blank_subject_template_is_rejected(self, wsc):
        submission = make_submission(wsc)

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "", "Body")

        assert error_key(exc_info) == ["subject_template"]

    def test_whitespace_only_render_is_rejected(self, wsc):
        submission = make_submission(wsc)

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "   ", "Body")

        assert error_key(exc_info) == ["subject_template"]

    def test_blank_body_is_rejected(self, wsc):
        submission = make_submission(wsc)

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "S", "   ")

        assert error_key(exc_info) == ["body_template"]

    def test_raw_line_break_in_subject_is_rejected(self, wsc):
        submission = make_submission(wsc)

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "Two\nlines", "Body")

        assert error_key(exc_info) == ["subject_template"]

    def test_carriage_return_in_subject_is_rejected(self, wsc):
        submission = make_submission(wsc)

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "Two\rlines", "Body")

        assert error_key(exc_info) == ["subject_template"]

    def test_line_break_injected_through_a_token_is_rejected(self, wsc):
        submission = make_submission(wsc, name="Jane\nDoe")

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "Hi {{ name }}", "Body")

        assert error_key(exc_info) == ["subject_template"]

    def test_overlong_rendered_subject_is_rejected_not_truncated(self, wsc):
        submission = make_submission(wsc)
        template = "x" * MAX_RENDERED_SUBJECT_CHARS + "{{ name }}"

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, template, "Body")

        assert error_key(exc_info) == ["subject_template"]

    def test_subject_at_the_limit_is_accepted(self, wsc):
        submission = make_submission(wsc)
        template = "x" * (MAX_RENDERED_SUBJECT_CHARS - 1) + "!"

        subject, _body = render_manual(wsc, submission, template, "Body")

        assert len(subject) == MAX_RENDERED_SUBJECT_CHARS

    def test_overlong_raw_templates_are_rejected(self, wsc):
        submission = make_submission(wsc)

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "x" * (MAX_SUBJECT_TEMPLATE_CHARS + 1), "B")
        assert error_key(exc_info) == ["subject_template"]

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "S", "x" * (MAX_BODY_TEMPLATE_CHARS + 1))
        assert error_key(exc_info) == ["body_template"]

    def test_overlong_rendered_body_is_rejected(self, wsc):
        # A short template still renders past the cap through a long
        # token value.
        submission = make_submission(
            wsc, affiliation="B" * (MAX_RENDERED_BODY_CHARS + 10)
        )

        with pytest.raises(ValidationError) as exc_info:
            render_manual(wsc, submission, "S", "{{ affiliation }}")

        assert error_key(exc_info) == ["body_template"]


def test_constants_match_the_contract():
    assert MAX_MANUAL_RECIPIENTS == 500
    assert MAX_SUBJECT_TEMPLATE_CHARS == 1000
    assert MAX_BODY_TEMPLATE_CHARS == 50_000
    assert SUBJECT_TOKENS | {"tracking_link"} == BODY_TOKENS

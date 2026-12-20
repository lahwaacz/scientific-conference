"""Strict plain-text renderer for manager-composed notification e-mails.

Manual messages are rendered per recipient through a small ``{{ token }}``
grammar. The renderer is deliberately strict: only allowlisted token
names are accepted, no Django template machinery (filters, ``{% %}``
tags, attribute access) ever evaluates manager-supplied text, and
values are substituted exactly once — a participant name containing
``{{ tracking_link }}`` stays literal text. The same code path serves
the preview and the send endpoints, so a preview is authoritative for
what a send would record.

Every violation raises a DRF ``ValidationError`` keyed to
``subject_template`` / ``body_template`` (a flat field-errors dict), so
callers surface it as a 400 without touching the database.
"""

import re

from django.conf import settings
from rest_framework.exceptions import ValidationError

MAX_MANUAL_RECIPIENTS = 500
MAX_SUBJECT_TEMPLATE_CHARS = 1000
MAX_BODY_TEMPLATE_CHARS = 50_000
MAX_RENDERED_SUBJECT_CHARS = 200
MAX_RENDERED_BODY_CHARS = 50_000

BODY_TOKENS = frozenset(
    {
        "name",
        "email",
        "affiliation",
        "reference",
        "tracking_link",
        "conference_title",
        "abstract_title",
        "arrival_date",
        "departure_date",
    }
)
# The tracking link is a bearer capability: it may appear in a body but
# never in a subject (subjects surface in mail headers and history
# lists, bodies do not).
SUBJECT_TOKENS = BODY_TOKENS - {"tracking_link"}

_OPENING = "{{"
_CLOSING = "}}"
_HORIZONTAL_WHITESPACE = " \t"
_TOKEN_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def reference(submission, conference=None):
    if conference is None:
        conference = submission.conference
    return f"{conference.slug}-{submission.pk:04d}"


def absolute_tracking_url(conference, submission):
    return (
        f"{settings.PUBLIC_BASE_URL}"
        f"{conference.slug}/#/track/{submission.tracking_token}"
    )


def manual_context(conference, submission):
    """Token values for one manual recipient."""
    return {
        "name": submission.name,
        "email": submission.email,
        "affiliation": submission.affiliation,
        "reference": reference(submission, conference),
        "tracking_link": absolute_tracking_url(conference, submission),
        "conference_title": conference.title or "",
        "abstract_title": submission.abstract_title or "",
        "arrival_date": _date_token(conference, submission.arrival_date),
        "departure_date": _date_token(conference, submission.departure_date),
    }


def _date_token(conference, value):
    # Stay dates are only meaningful when the conference collects them;
    # with collection off the stored dates are derived conference dates
    # and the tokens stay empty, matching the automatic templates.
    if not conference.registration_collect_dates or value is None:
        return ""
    return value.isoformat()


def _compose_error(field, message):
    return ValidationError({field: [message]})


def _check_raw_template(template, field, limit):
    if not template:
        raise _compose_error(field, "This field may not be blank.")
    if len(template) > limit:
        raise _compose_error(field, f"Must be at most {limit} characters long.")


def _substitute(template, values, allowed, field):
    """Single-pass strict ``{{ token }}`` substitution.

    Ordinary single braces and text outside placeholders stay literal;
    anything that looks like a placeholder but is not a bare allowed
    token name (unknown names, filters, dotted access, nested or
    unmatched braces) is a validation error, never silent output.
    """
    parts = []
    position = 0
    length = len(template)
    while position < length:
        character = template[position]
        if character == "{":
            if not template.startswith(_OPENING, position):
                parts.append(character)
                position += 1
                continue
            closing = template.find(_CLOSING, position + 2)
            if closing == -1:
                raise _compose_error(field, "Unclosed '{{' in the template.")
            content = template[position + 2 : closing]
            token = content.strip(_HORIZONTAL_WHITESPACE)
            if "{" in content or "}" in content:
                raise _compose_error(
                    field, "Braces are not allowed inside a placeholder."
                )
            if _TOKEN_NAME.fullmatch(token) is None:
                raise _compose_error(
                    field,
                    "Invalid placeholder "
                    f"'{content.strip()}': only a plain token name is allowed.",
                )
            if token not in values:
                raise _compose_error(field, f"Unknown token '{token}'.")
            if token not in allowed:
                raise _compose_error(
                    field, f"The token '{token}' is not allowed in the subject."
                )
            parts.append(values[token])
            position = closing + 2
            continue
        if character == "}" and template.startswith(_CLOSING, position):
            raise _compose_error(field, "Unmatched '}}' in the template.")
        parts.append(character)
        position += 1
    return "".join(parts)


def render_manual(conference, submission, subject_template, body_template):
    """Render one manual message; returns ``(subject, body)``.

    The subject is stored trimmed; line breaks are rejected outright
    (raw or injected through a token value) rather than truncated, and
    the 200-character cap of the automatic subjects is enforced the
    same way. The body is stored exactly as rendered.
    """
    _check_raw_template(
        subject_template, "subject_template", MAX_SUBJECT_TEMPLATE_CHARS
    )
    _check_raw_template(body_template, "body_template", MAX_BODY_TEMPLATE_CHARS)
    values = manual_context(conference, submission)
    raw_subject = _substitute(
        subject_template, values, SUBJECT_TOKENS, "subject_template"
    )
    body = _substitute(body_template, values, BODY_TOKENS, "body_template")
    if "\r" in raw_subject or "\n" in raw_subject:
        raise _compose_error(
            "subject_template", "The subject must not contain line breaks."
        )
    subject = raw_subject.strip()
    if not subject:
        raise _compose_error("subject_template", "The rendered subject is empty.")
    if len(subject) > MAX_RENDERED_SUBJECT_CHARS:
        raise _compose_error(
            "subject_template",
            "The rendered subject must be at most "
            f"{MAX_RENDERED_SUBJECT_CHARS} characters long.",
        )
    if not body.strip():
        raise _compose_error("body_template", "The rendered body is empty.")
    if len(body) > MAX_RENDERED_BODY_CHARS:
        raise _compose_error(
            "body_template",
            f"The rendered body must be at most {MAX_RENDERED_BODY_CHARS} "
            "characters long.",
        )
    return subject, body

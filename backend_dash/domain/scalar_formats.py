"""Scalar formatting and XSD lexical checks, shared by the writer and the validator.

One home for the value-to-XML-text arithmetic both sides need, so
`shared/xml_serializer.py` and `shared/validation.py` can never disagree about
what a stored value means: what its element text should be, and whether that text
is a legal `xs:decimal`, `xs:date` or `xs:dateTime`.

Deliberately dependency-free (standard library only, no project imports), so it
can be imported from anywhere under `shared/` without forming a cycle. Nothing
here validates a document, builds an element, or renders anything: it converts
and inspects single scalar values.

Two rules the whole module keeps:

- An invalid value is PRESERVED, never repaired. A number that will not parse is
  returned as the user typed it, so the export still carries what they entered
  and the diagnostics can describe it. Nothing here rounds, truncates, extracts a
  number out of prose, invents a unit, or substitutes a default boolean.
- `False` and `0` are real answers. Only the callers' own blank test decides
  emptiness; nothing here treats a falsy value as missing.
"""

from __future__ import annotations

import datetime
import re
from decimal import Decimal, InvalidOperation

# xs:decimal has NO exponent form: "1e-6" is a lexically invalid decimal even
# though Python parses it happily, which is exactly why `float()` is not the
# check used anywhere below.
_DECIMAL_RE = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")

# The optional trailing timezone shared by xs:date and xs:dateTime. A MISSING
# timezone is perfectly legal in both, so this is optional on purpose.
_TIMEZONE = r"(?:Z|[+-](?:(?:0[0-9]|1[0-3]):[0-5][0-9]|14:00))?"
_DATE_RE = re.compile(rf"(-?[0-9]{{4,}})-([0-9]{{2}})-([0-9]{{2}}){_TIMEZONE}")
_DATETIME_RE = re.compile(
    rf"(-?[0-9]{{4,}})-([0-9]{{2}})-([0-9]{{2}})"
    rf"T([0-9]{{2}}):([0-9]{{2}}):([0-9]{{2}})(?:\.[0-9]+)?{_TIMEZONE}"
)

# The `xml_format` values a descriptor leaf may declare (see the leaves in
# descriptors/), and which this module knows how to check.
FORMAT_DECIMAL = "decimal"
FORMAT_DATE = "date"
FORMAT_DATETIME = "dateTime"


def text_of(value) -> str:
    """A store value as element text.

    `True`/`False` become the schema's lowercase spelling rather than Python's
    capitalized repr; a string is trimmed; anything else is stringified as-is.
    """
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return value.strip()
    return str(value)


def parse_optional_bool(value):
    """A yes/no answer as `True`/`False`, or None when it is absent or not a
    recognizable yes/no (in which case the caller leaves the field unset rather
    than guessing). A Python bool is passed through; text is matched the same
    way `bool_text` spells it, so the two are inverses.

    Shared by the importer (element text) and the Variables tab's snapshot
    capture (a three-state select's "true"/"false"/"" value).
    """
    if isinstance(value, bool):
        return value
    text = text_of(value).lower()
    if text in ("true", "yes", "y", "1"):
        return True
    if text in ("false", "no", "n", "0"):
        return False
    return None


def bool_text(value) -> str:
    """A checkbox / yes-no value as the schema's "true"/"false", or "" when the
    stored value is not a recognizable yes/no.

    An unrecognized or absent answer returns "" so the caller writes NOTHING; a
    boolean is never defaulted on the user's behalf.
    """
    if isinstance(value, bool):
        return "true" if value else "false"
    text = text_of(value).lower()
    if text in ("true", "yes", "y", "1"):
        return "true"
    if text in ("false", "no", "n", "0"):
        return "false"
    return ""


def decimal_text(value) -> str:
    """A store value as `xs:decimal` element text.

    A stored NUMBER is rendered exponent-free, because `str(1e-06)` is "1e-06"
    and xs:decimal has no exponent notation. Anything else _ including text the
    user typed that is not a number at all _ comes back unchanged, so an invalid
    entry survives into the export and its diagnostic instead of being dropped or
    silently rounded.
    """
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        try:
            number = Decimal(str(value))
        except InvalidOperation:
            return text_of(value)
        if number.is_finite():
            return format(number, "f")
    return text_of(value)


def is_decimal_text(value) -> bool:
    """True when `value` renders as a lexically valid `xs:decimal`.

    NaN and infinity are NOT decimals and are reported as invalid rather than
    quietly omitted.
    """
    return _DECIMAL_RE.fullmatch(decimal_text(value).strip()) is not None


def decimal_value(value):
    """`value` as a `Decimal` for range comparison, or None when it is not a
    lexically valid xs:decimal. Never used to rewrite the exported text."""
    if not is_decimal_text(value):
        return None
    try:
        return Decimal(decimal_text(value).strip())
    except InvalidOperation:
        return None


def _calendar_is_real(year: str, month: str, day: str) -> bool:
    try:
        datetime.date(int(year), int(month), int(day))
    except ValueError:
        return False
    return True


def is_date_text(value) -> bool:
    """True when `value` is a lexically valid `xs:date` (a bare calendar date,
    with an optional timezone). A full timestamp is NOT an xs:date."""
    match = _DATE_RE.fullmatch(text_of(value))
    if match is None:
        return False
    return _calendar_is_real(*match.groups())


def is_datetime_text(value) -> bool:
    """True when `value` is a lexically valid `xs:dateTime`.

    A date-only value can never satisfy a dateTime element: no midnight and no
    timezone is invented for it here or anywhere else.
    """
    match = _DATETIME_RE.fullmatch(text_of(value))
    if match is None:
        return False
    year, month, day, hour, minute, second = match.groups()
    if not _calendar_is_real(year, month, day):
        return False
    hour, minute, second = int(hour), int(minute), int(second)
    if (hour, minute, second) == (24, 0, 0):
        # XSD's legal end-of-day form.
        return True
    return hour <= 23 and minute <= 59 and second <= 59


def matches_format(value, xml_format: str) -> bool:
    """True when `value` satisfies the named XSD lexical form. An unknown format
    name checks nothing, so a leaf can carry metadata this module has not been
    taught without turning into a false error."""
    if xml_format == FORMAT_DECIMAL:
        return is_decimal_text(value)
    if xml_format == FORMAT_DATE:
        return is_date_text(value)
    if xml_format == FORMAT_DATETIME:
        return is_datetime_text(value)
    return True

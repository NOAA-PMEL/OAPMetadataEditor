"""Editor-level validation.

Three layers live here, sharing one set of predicates so they can never disagree:

1. The per-field, per-person cues the Investigators tab shows after a Save
   attempt, plus Dataset Information's advisory Save toast (the original
   contents of this module). These stay ADVISORY: they never block a Save.
2. `validate_document`, the dataset-wide check the Overview tab runs before it
   will export XML. This one DOES gate: Download XML refuses to serialize an
   invalid document.
3. `export_preflight`, the conditions that are about SERIALIZING rather than
   editing: a field the finalized OCADS v4.9 structure can hold only once but
   the editor renders as an array, an ambiguous document-level relationship, an
   organization identity conflict. It runs as part of `validate_document`, so
   Validate XML and Download XML gate on the same snapshot and the same rules.

Still no XSD. `validate_document` reports only what the current
editor model can actually decide: descriptor-declared required fields (including
the conditional ones a populated optional block turns on), the descriptor's own
option lists / numeric bounds / conditional visibility, the XSD lexical forms the
touched leaves are written as (`xs:decimal`, and `xs:date` as distinct from
`xs:dateTime` _ see `shared/scalar_formats.py`), emails and web URLs, reference
integrity for every `personSelect` and cited-author id, and the date-range pairs
the descriptors already imply. It invents no scientific or business rules, and
formal OCADS v4.9 XSD validation is deliberately NOT part of it.

Two rules here are role- and row-sensitive rather than flat:

- Email is required only for a person whose roles include `Data Submitter`
  (template row 15 requires it of the submitter, row 26 leaves it optional for
  an ordinary investigator). Dropping the role removes the requirement on the
  next validation pass, since every check reads the draft's current roles.
- Affiliation is a "at least one meaningful row" rule, not a per-row one: extra
  affiliation rows are optional, so adding a blank one can never make an
  otherwise-valid person unsaveable.
"""

import datetime
import re
import urllib.parse

from backend_dash.services import document_assembler, xml_serializer
from backend_dash.descriptors.citation import CITATION_DESCRIPTOR
from backend_dash.descriptors.special_sections import SPECIAL_SECTIONS_DESCRIPTOR
from backend_dash.descriptors.variable_types import (
    VARIABLE_TYPES,
    resolve_variable_schema_type,
    variable_type,
)
from backend_dash.descriptors.vocab import BOOLEAN_VALUE_TYPE, vocab_options

# The Investigators tab's own pure model, imported for the cited-author payload
# helpers so the author-presence check below reads the citation relationship
# through the same normalization the tab uses, rather than re-deriving its shape
# here. Same one-way dependency (and same reasoning) as shared/import_service.py's
# import of the Variables model: that module has no imports of its own beyond
# shared/mock_data.py, so this cannot cycle back. The other section models come in
# through `document_assembler` for the same reason.
from backend_dash.models import investigators as investigators_model
from backend_dash.models import variables as variables_model
from backend_dash.domain import (
    descriptor_index,
    organization_fields,
    field_rules,
    reference_integrity,
    row_paths,
    scalar_formats,
)
from backend_dash.domain.mock_data import (
    DATA_SUBMITTER_REQUIRED_FIELDS,
    REQUIRED_PERSON_FIELDS,
    RESEARCHER_ID_TYPES,
    ROLE_AUTHOR,
    ROLE_DATA_SUBMITTER,
    person_display_name,
)
from backend_dash.services.orcid_service import normalize_orcid
from backend_dash.domain.value_units import unit_path

# The three Dataset Information fields (descriptors/citation.py) that carry
# the same required treatment as any other descriptor-required field, plus
# their advisory labels, as field -> label, in descriptor order.
CITATION_REQUIRED_FIELDS = {
    "dataset_type": "Data product type",
    "dataset_data_type": "Dataset data type",
    "mcdr": "mCDR study",
}


# The affiliation requirement isn't a person field, so it carries its own label
# for the "saved with issues" summary.
AFFILIATION_LABEL = "Affiliation"


def required_person_fields(person: dict) -> dict:
    """The identity fields required of THIS person → label.

    The always-required set, plus the Data-Submitter-only additions when that
    contextual role is on the record being validated.
    """
    fields = dict(REQUIRED_PERSON_FIELDS)
    if ROLE_DATA_SUBMITTER in ((person or {}).get("roles") or []):
        fields.update(DATA_SUBMITTER_REQUIRED_FIELDS)
    return fields


def field_is_required(person: dict, field: str) -> bool:
    """True when `field` is required for this person (drives the asterisk)."""
    return field in required_person_fields(person)


def field_is_missing(person: dict, field: str) -> bool:
    """True when a field required for this person is empty (drives the red
    outline)."""
    return field_is_required(person, field) and not ((person or {}).get(field) or "").strip()


def affiliation_is_satisfied(affiliations) -> bool:
    """True when the person has at least one meaningful affiliation.

    ANY row with a non-blank institution name satisfies the requirement, so the
    rule is about the person, not about a particular row.
    """
    return any((row or {}).get("name", "").strip() for row in affiliations or [])


def affiliation_row_is_required(idx: int) -> bool:
    """Only the first affiliation row carries the requirement; every additional
    row is optional (adding one must never invalidate a valid person)."""
    return idx == 0


def person_issues(person: dict) -> list[str]:
    """Labels of everything currently missing on `person`, in editor order.

    Derived from the SAME predicates the red field cues use, with no second set
    of rules, so a listed issue is always one the editor is also highlighting.
    Returns [] when the person is complete.
    """
    person = person or {}
    issues = [
        label
        for field, label in required_person_fields(person).items()
        if not (person.get(field) or "").strip()
    ]
    if not affiliation_is_satisfied(person.get("affiliations")):
        issues.append(AFFILIATION_LABEL)
    return issues


def affiliation_is_missing(affiliations, idx: int) -> bool:
    """True when affiliation row `idx` should show the red "Required" cue.

    Only ever the first row, and only while no row anywhere has a name, so a
    blank second/third row is silent, and a person who filled in a later row
    instead of the first is still valid.
    """
    return affiliation_row_is_required(idx) and not affiliation_is_satisfied(affiliations)


def citation_issues(values: dict) -> list[str]:
    """Labels of the CITATION_REQUIRED_FIELDS still missing from `values` (the
    Dataset Information tab's logical draft-or-committed document), in
    descriptor order. Shared by Save and Save & continue so the two can't
    diverge. Returns [] when all three are present.

    Every one of these fields is a select storing a plain, always-truthy
    string (e.g. mcdr stores "true"/"false", never a bare Python bool), so a
    simple strip-and-check never mistakes a real "false" answer for missing.
    """
    values = values or {}
    return [
        label
        for field, label in CITATION_REQUIRED_FIELDS.items()
        if not (values.get(field) or "").strip()
    ]


def has_author(cited, cited_draft, people) -> bool:
    """True when the dataset's EFFECTIVE cited-author list names at least one
    registered person.

    Read from the canonical citation relationship (its draft when one exists,
    else the committed list), NOT by scanning People for the Author role: that
    list is what actually decides authorship and its order, and a person's
    `roles` entry is only the synchronized UI projection of it. A reference to
    someone no longer registered does not count, so a stale id can't satisfy the
    check. Purely advisory (see Dataset Information's save boundary): never
    modifies any investigator or the citation list, and never gates Save or
    Save & continue.
    """
    refs = investigators_model.effective_cited(cited, cited_draft)
    known = {p.get("object_id") for p in people or []}
    return any(object_id in known for object_id in investigators_model.author_ids(refs))


# ===========================================================================
# Dataset-wide editor validation (Overview's Validate / Download XML gate)
# ===========================================================================
# Section labels used in the grouped report. They match the tab labels the user
# sees, not the internal module names.
SECTION_INVESTIGATORS = "Investigators"
SECTION_CITATION = "Dataset Information"
SECTION_VARIABLES = "Variables"
SECTION_SPECIAL = "Special Sections"
# Not a tab: findings about the imported archive history an archival copy would
# carry (shared/provenance.py). Reported only for that export profile.
SECTION_ARCHIVE = "Imported archive history"

# Leaf `name`s (or path suffixes) that carry a WEB address, so a scheme check is
# meaningful. `doi` is deliberately absent: the descriptor accepts a bare DOI as
# well as a resolver URL, so requiring a scheme there would reject valid input.
_URL_NAMES = ("uri", "url", "link")
# Leaf `name` suffixes that carry a calendar date / timestamp when the leaf does
# not say so itself. A leaf whose XSD type disagrees with its name (a
# calibration event's `date`, which is an xs:dateTime) declares `xml_format`
# explicitly instead; see `_leaf_format`.
_DATE_SUFFIX = "_date"
_DATETIME_SUFFIX = "_time"
# Pairs the descriptors already imply must be ordered, as
# (path_of_start, path_of_end). Row-scoped pairs are given relative to the row.
_DATE_RANGES_CITATION = (
    (
        "data_coverage.temporal_extents.start_date",
        "data_coverage.temporal_extents.end_date",
    ),
)
_DATE_RANGES_CITATION_ROWS = {
    "funding_source": (("project_duration.start_date", "project_duration.end_date"),),
}
_DATE_RANGES_SPECIAL = (
    (
        "physiological_response_study.treatment_duration.start_time",
        "physiological_response_study.treatment_duration.end_time",
    ),
    ("field_trial.dosing_duration.start_time", "field_trial.dosing_duration.end_time"),
)

# Deliberately permissive: one @, a dot in the domain, no spaces. An RFC-grade
# pattern rejects addresses that work in practice, which is worse here than
# letting an exotic one through.
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# What each non-resolving reference status means to the user, appended after the
# field's label. One wording per status, shared by every reference check, so a
# dangling id reads the same wherever it is found.
_REFERENCE_MESSAGES = {
    reference_integrity.MISSING: (
        "refers to a person who is no longer in the People list."
    ),
    reference_integrity.AMBIGUOUS: (
        "refers to an id that names more than one record, so it can't identify one person."
    ),
    reference_integrity.WRONG_CLASS: (
        "refers to something that is not a person in the People list."
    ),
}


def _issue(
    section, label, code, message, *, entity_id=None, field_path=None, blocks_export=False
) -> dict:
    """One structured finding. The UI groups on `section` + the entity, and never
    parses `message`; nothing here returns a component.

    `blocks_export` marks the few findings the exporter cannot get past: data it
    would have to pick between, merge, or throw away to produce a file at all.
    It defaults to False, so an ordinary editor finding stays advisory _ it is
    shown in Overview and still allows a download (an XSD-invalid file downloads
    with its diagnostics attached; see shared/schema_validation.py).
    """
    return {
        "section": section,
        "entity_id": entity_id,
        "field_path": field_path,
        "label": label,
        "code": code,
        "message": message,
        "blocks_export": blocks_export,
    }


def _is_blank(value) -> bool:
    return document_assembler.is_blank(value)


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ("" if value is None else str(value))


def _option_values(leaf: dict) -> list:
    """The values a select/vocab leaf actually offers, from its inline `options`
    or its `vocabulary` id. Options may be plain strings or {value,label} dicts;
    both are accepted. An empty list means "unconstrained", so nothing is checked."""
    options = leaf.get("options")
    if not options and leaf.get("vocabulary"):
        options = vocab_options(leaf["vocabulary"])
    values = []
    for option in options or []:
        if isinstance(option, dict):
            if "value" in option:
                values.append(option["value"])
        else:
            values.append(option)
    return values


def _leaf_name(path: str) -> str:
    return (path or "").rsplit(".", 1)[-1]


def _leaf_format(leaf: dict, path: str) -> str:
    """The XSD lexical form this leaf's element is written as.

    A leaf states it directly with `xml_format` whenever its type does not follow
    from how it is edited or named _ an `xs:dateTime` called `date`, an
    `xs:decimal` held in a plain text box. Otherwise it is derived:

    - `number` and `value_unit` leaves are the schema's decimal-based types
      (decimal_value, dimensioned_quantity, measured_value, depth_m, degrees_c);
    - a name ending `_date` is an `xs:date`, one ending `_time` an
      `xs:dateTime`, which is what the two duration types actually declare.

    "" means "no lexical form this module checks", so a leaf is never rejected by
    a rule it was not given.
    """
    declared = leaf.get("xml_format")
    if declared:
        return declared
    if leaf.get("kind") in ("number", "value_unit"):
        return scalar_formats.FORMAT_DECIMAL
    name = _leaf_name(path)
    if name.endswith(_DATE_SUFFIX):
        return scalar_formats.FORMAT_DATE
    if name.endswith(_DATETIME_SUFFIX):
        return scalar_formats.FORMAT_DATETIME
    return ""


def _parse_iso(text: str):
    """`text` as a date/datetime, or None when it isn't ISO-8601. Accepts a bare
    date and a full timestamp, which is what the descriptors' inputs allow."""
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        pass
    try:
        return datetime.datetime.fromisoformat(text)
    except ValueError:
        return None


def _comparable(text: str):
    """An ISO date/datetime reduced to a plain date, so a date and a timestamp in
    the same pair can still be ordered."""
    parsed = _parse_iso(text)
    if isinstance(parsed, datetime.datetime):
        return parsed.date()
    return parsed


def _check_leaf(leaf, path, value, section, *, entity_id=None, prefix="") -> list:
    """Format, option and bound checks for ONE non-blank leaf value.

    Required-ness is handled by the caller, which knows whether the leaf is
    visible and whether its row is a blank placeholder. `prefix` is prepended to
    the label so a repeatable row can say which row it means.
    """
    label = f"{prefix}{leaf.get('label') or _leaf_name(path)}"
    kind = leaf.get("kind")
    issues = []

    if kind == "checkbox":
        if not isinstance(value, bool):
            issues.append(
                _issue(
                    section,
                    label,
                    "type",
                    f"{label} must be a yes/no value.",
                    entity_id=entity_id,
                    field_path=path,
                )
            )
        return issues

    text = _text(value)
    xml_format = _leaf_format(leaf, path)

    if xml_format == scalar_formats.FORMAT_DECIMAL:
        # xs:decimal has NO exponent form and no NaN/infinity, so "1e-6" and
        # "10 m" are both lexical errors here even though Python would read the
        # first as a number. The stored text is left exactly as entered: the
        # export still carries it, with this finding attached.
        number = scalar_formats.decimal_value(value)
        if number is None:
            return [
                _issue(
                    section,
                    label,
                    "type",
                    f"{label} must be a decimal number, written in full "
                    "(for example 0.000001, not 1e-6).",
                    entity_id=entity_id,
                    field_path=path,
                )
            ]
        # Bounds are checked ONLY when the descriptor declares them; no range is
        # invented for a field that never carried one, so a signed altitude or an
        # ordinary uncertainty is never forced positive.
        low, high = leaf.get("min"), leaf.get("max")
        if isinstance(low, (int, float)) and not isinstance(low, bool) and number < low:
            issues.append(
                _issue(
                    section,
                    label,
                    "range",
                    f"{label} must be {low} or greater.",
                    entity_id=entity_id,
                    field_path=path,
                )
            )
        if isinstance(high, (int, float)) and not isinstance(high, bool) and number > high:
            issues.append(
                _issue(
                    section,
                    label,
                    "range",
                    f"{label} must be {high} or less.",
                    entity_id=entity_id,
                    field_path=path,
                )
            )
        return issues

    if kind == "select":
        allowed = _option_values(leaf)
        if leaf.get("value_type") == BOOLEAN_VALUE_TYPE:
            # The store holds True/False; the choices are spelled "true"/"false".
            # Compare through the same formatter the writer uses, so a real
            # False is an answer, not "False" failing the option check.
            text = scalar_formats.bool_text(value)
        if allowed and text not in allowed:
            issues.append(
                _issue(
                    section,
                    label,
                    "option",
                    f"{label} is not one of the available options.",
                    entity_id=entity_id,
                    field_path=path,
                )
            )
        return issues

    name = _leaf_name(path)
    if name == "email" and not _EMAIL_RE.match(text):
        issues.append(
            _issue(
                section,
                label,
                "format",
                f"{label} is not a valid email address.",
                entity_id=entity_id,
                field_path=path,
            )
        )
    elif name in _URL_NAMES:
        parsed = urllib.parse.urlparse(text)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            issues.append(
                _issue(
                    section,
                    label,
                    "format",
                    f"{label} must be a full web address starting with http:// or https://.",
                    entity_id=entity_id,
                    field_path=path,
                )
            )
    elif xml_format == scalar_formats.FORMAT_DATE and not scalar_formats.is_date_text(text):
        issues.append(
            _issue(
                section,
                label,
                "format",
                f"{label} must be a date (YYYY-MM-DD).",
                entity_id=entity_id,
                field_path=path,
            )
        )
    elif xml_format == scalar_formats.FORMAT_DATETIME and not scalar_formats.is_datetime_text(text):
        # A date on its own can never satisfy a dateTime element, and no midnight
        # or timezone is supplied on the user's behalf to make it fit. A missing
        # timezone is fine; a missing time is not.
        issues.append(
            _issue(
                section,
                label,
                "format",
                f"{label} must be a date AND time (YYYY-MM-DDThh:mm:ss, "
                "with an optional timezone).",
                entity_id=entity_id,
                field_path=path,
            )
        )
    return issues


def _check_range_pair(
    values,
    start_path,
    end_path,
    leaves,
    section,
    *,
    entity_id=None,
    prefix="",
    applicability=None,
):
    """Start must not fall after end, when BOTH are present, both parse and
    both apply (a range inside a hidden container is not compared)."""
    if applicability is not None and not all(
        _applicable(applicability, path, values) for path in (start_path, end_path)
    ):
        return []
    start = _comparable(_text(values.get(start_path)))
    end = _comparable(_text(values.get(end_path)))
    if start is None or end is None or start <= end:
        return []
    start_leaf = descriptor_index.leaf_for(leaves, start_path) or {}
    end_leaf = descriptor_index.leaf_for(leaves, end_path) or {}
    start_label = f"{prefix}{start_leaf.get('label') or _leaf_name(start_path)}"
    end_label = end_leaf.get("label") or _leaf_name(end_path)
    return [
        _issue(
            section,
            start_label,
            "range",
            f"{start_label} must not be after {end_label}.",
            entity_id=entity_id,
            field_path=start_path,
        )
    ]


def _applicable(applicability, path, values) -> bool:
    """Whether a leaf APPLIES: every `when` from its card down to itself holds,
    each `./relative` path read from the scope that clause was written in. A
    field hidden by any container is not validated at all (its retained value
    is neither demanded nor checked), which is separate from whether an
    applicable field is required (`field_rules.is_required`)."""
    return all(
        field_rules.evaluate_condition(when, field_rules.condition_reader(values, scope=scope))
        for when, scope in descriptor_index.applicability_for(applicability, path)
    )


def _validate_values(
    *,
    values,
    arrays,
    leaves,
    applicability,
    array_items,
    section,
    entity_id=None,
    reference_index=None,
    paths=None,
) -> list:
    """Validate one flat `{dotted_path: value}` document against its descriptor.

    Walks the descriptor's own leaf index rather than the values, so a required
    field that was never typed is still reported. Repeatable groups are expanded
    over their effective row ids, in order; a row where every leaf is blank is the
    form engine's placeholder and is skipped entirely, while a partially filled
    row is validated in full so nothing half-entered is quietly accepted.

    `applicability` is the descriptor's inherited-`when` index
    (`descriptor_index.applicability_index`); a leaf that does not apply is
    skipped before any check. `paths` limits the walk to a permitted set of
    leaves (a Special Sections module; the profile-selected current-event
    branch) _ a different rule, kept separate.
    """
    issues = []
    reference_index = reference_index or {}
    scalars = []
    row_leaves: dict = {}
    for path, leaf in leaves.items():
        if paths is not None and path not in paths:
            continue
        # Group the leaf under the array path it belongs to (the segment run
        # before its first wildcard); None means there is no wildcard, so the
        # leaf is an ordinary scalar.
        array_path = row_paths.template_array_path(path)
        if array_path is None:
            scalars.append((path, leaf))
        else:
            row_leaves.setdefault(array_path, []).append((path, leaf))

    def _leaf_issues(leaf, concrete_path, template_path, value, prefix):
        label = f"{prefix}{leaf.get('label') or _leaf_name(template_path)}"
        found = []
        # A `value_unit` pair with an editable unit: a value with no unit, or a
        # unit with no value, can never be serialized (the `units` attribute is
        # required whenever the element is written), so BOTH-or-NEITHER is
        # checked ahead of the ordinary required/type checks below, regardless of
        # whether the pair itself is required. A fixed-unit pair has nothing to
        # pair against: the unit is a label, never user input.
        if leaf.get("kind") == "value_unit" and leaf.get("unit_mode") != "fixed":
            unit_value = values.get(unit_path(concrete_path))
            value_blank = _is_blank(value)
            unit_blank = _is_blank(unit_value)
            if value_blank != unit_blank:
                found.append(
                    _issue(
                        section,
                        label,
                        "unit",
                        f"{label} needs a unit." if not value_blank else f"{label} has a unit but no value.",
                        entity_id=entity_id,
                        field_path=concrete_path,
                    )
                )
                return found
        if _is_blank(value):
            # `is_required` is the SAME predicate the field-level asterisk uses
            # (see `shared/form_engine.is_required`), so a conditionally required
            # field (`requiredWhen`) can never be demanded here while it reads as
            # optional on screen, or vice versa. The CONCRETE path goes with it so
            # a `./sibling` condition inside a repeatable row resolves against
            # that row rather than the form root.
            if field_rules.is_required(leaf, values, concrete_path):
                found.append(
                    _issue(
                        section,
                        label,
                        "required",
                        f"{label} is required.",
                        entity_id=entity_id,
                        field_path=concrete_path,
                    )
                )
            return found
        if leaf.get("kind") == "personSelect":
            # The expected class comes from the FIELD (a personSelect names a
            # person), never from an imported `object_class`, and the lookup is
            # the document's ONE definition index rather than a private id set.
            status = reference_integrity.resolve_reference(
                reference_index, _text(value), reference_integrity.KIND_PERSON
            )
            if status != reference_integrity.RESOLVED:
                found.append(
                    _issue(
                        section,
                        label,
                        "reference",
                        f"{label} {_REFERENCE_MESSAGES[status]}",
                        entity_id=entity_id,
                        field_path=concrete_path,
                    )
                )
            return found
        found.extend(
            _check_leaf(
                leaf, concrete_path, value, section, entity_id=entity_id, prefix=prefix
            )
        )
        return found

    for path, leaf in scalars:
        if not _applicable(applicability, path, values):
            continue
        issues.extend(_leaf_issues(leaf, path, path, values.get(path), ""))

    for array_path, entries in row_leaves.items():
        item = array_items.get(array_path) or {}
        row_label = item.get("label") or (item.get("name") or _leaf_name(array_path))
        for position, row in enumerate(
            document_assembler.row_ids_for(array_path, values, arrays), start=1
        ):
            if document_assembler.row_is_blank(array_path, row, values):
                continue
            prefix = f"{row_label} {position}: "
            for template_path, leaf in entries:
                # Substitution only: the rows were discovered ONCE for this array
                # above, so every leaf of a row is validated against the same row
                # list and the issue order stays the descriptor's.
                partial = row_paths.path_for_row(template_path, array_path, row)
                # A leaf inside an array NESTED in this row still carries a
                # wildcard after that substitution, so it is expanded over the
                # nested array's own stored rows (`concrete_paths` yields a
                # wildcard-free path unchanged, which is every other leaf here).
                # Its applicability, and any `./sibling` condition, then resolve
                # against the concrete NESTED row.
                for concrete in row_paths.concrete_paths(partial, values, arrays):
                    if not _applicable(applicability, concrete, values):
                        continue
                    issues.extend(
                        _leaf_issues(leaf, concrete, template_path, values.get(concrete), prefix)
                    )
    return issues


def _person_label(person: dict) -> str:
    return person_display_name(person)


# `<address>` is optional in contact_info, but a POPULATED one requires
# delivery_address, city and country together (contact_info.xsd); administrative
# area and postal code stay optional. The person store is not descriptor-driven,
# so the rule lives here, as person field -> exported element label, in the
# schema's own order.
_ADDRESS_PARTS = ("address1", "address2", "city", "state", "zip", "country")
_ADDRESS_REQUIRED = (
    (("address1", "address2"), "Street address"),
    (("city",), "City"),
    (("country",), "Country"),
)


def _address_issues(person: dict) -> list:
    """Missing required parts of a person's address, and nothing at all when the
    person entered no address: an absent optional block demands nothing, while a
    partially filled one is completed."""
    person = person or {}
    if not any(not _is_blank(person.get(field)) for field in _ADDRESS_PARTS):
        return []
    name = _person_label(person)
    oid = person.get("object_id")
    issues = []
    for fields, label in _ADDRESS_REQUIRED:
        if any(not _is_blank(person.get(field)) for field in fields):
            continue
        issues.append(
            _issue(
                SECTION_INVESTIGATORS,
                label,
                "required",
                f"{name}: {label} is required once an address is entered.",
                entity_id=oid,
                field_path=fields[0],
            )
        )
    return issues


def export_identity(document: dict, *, profile: str = xml_serializer.PROFILE_SUBMISSION) -> dict:
    """The document's id space, derived ONCE per validation pass.

    This IS `xml_serializer.prepare_export`'s plan _ the same builder, the same
    shared allocator and, for an archival copy, the same frozen-definition
    decisions the serializer writes from _ so validation and serialization can
    never derive a different set of organizations, a different deduplication
    outcome, different ids, or a different answer about which history can be
    carried. The keys this module reads: `organizations`, `org_references`,
    `org_conflicts`, `index` (every emitted definition, keyed by id with
    duplicates retained, which is what lets a reference be resolved by lookup
    and an id that names two records be reported instead of silently picking
    one) and, for an archival copy, `problems`.

    Variables and inline instruments are definitions too, but their ids are
    generated at write time and nothing in the editor references them, so they
    cannot be dangling and are not indexed here.
    """
    return xml_serializer.prepare_export(document or {}, profile=profile)


def _validate_definitions(index: dict) -> list:
    """An id that names more than one definition.

    Blocking: the writer would emit two elements with the same `xs:ID`, and every
    reference to that id could not name either of them. Reported, never resolved
    by dropping one.
    """
    return [
        _issue(
            SECTION_INVESTIGATORS,
            "Investigator ID",
            "ambiguous",
            f"The id {object_id!r} is used by more than one record in this dataset. "
            "Give each one its own id before exporting.",
            entity_id=object_id,
            blocks_export=True,
        )
        for object_id in reference_integrity.duplicate_definition_ids(index)
    ]


def _validate_affiliation_references(people: list, identity: dict) -> list:
    """Every `<person><organization object_id="…"/>` the export will write.

    Checked against the same definition index by the same resolver as every
    other reference, with the expected class coming from the FIELD (an
    affiliation names an organization).
    """
    index = identity["index"]
    org_references = identity["org_references"]
    issues = []
    for person in people or []:
        oid = person.get("object_id")
        for position, _affiliation in enumerate(person.get("affiliations") or []):
            target = org_references.get((oid, position))
            if not target:
                continue
            status = reference_integrity.resolve_reference(
                index, target, reference_integrity.KIND_ORGANIZATION
            )
            if status == reference_integrity.RESOLVED:
                continue
            issues.append(
                _issue(
                    SECTION_INVESTIGATORS,
                    AFFILIATION_LABEL,
                    "reference",
                    f"{_person_label(person)}: affiliation {position + 1} does not resolve to "
                    "one organization in the exported record.",
                    entity_id=oid,
                    field_path=f"affiliations.{position}.name",
                )
            )
    return issues


def _validate_organizations(people: list, identity: dict) -> list:
    """Every organization the export will actually emit needs a `<name>`.

    Read from the shared `export_identity` result, the SAME derivation the writer
    uses, so an affiliation that carries only a ROR but resolves unambiguously onto
    one already-named organization draws nothing, while one that becomes an
    organization of its own with no name is reported against the person it came
    from. Deduplication is not repeated or second-guessed here, and an
    unmergeable pair stays the export preflight's blocking finding.
    """
    entries = identity["organizations"]
    references = identity["org_references"]
    unnamed = {
        entry["object_id"] for entry in entries if _is_blank(entry.get("name"))
    }
    if not unnamed:
        return []
    issues = []
    # The dataset-level relationships are organizations too: an active provider or
    # organizational contact with no name is reported in the tab that owns it.
    for prefix, reference in (identity.get("organization_relations") or {}).items():
        if reference.get("object_id") not in unnamed:
            continue
        issues.append(
            _issue(
                SECTION_CITATION,
                ORGANIZATION_LABELS.get(prefix, prefix),
                "required",
                f"{ORGANIZATION_LABELS.get(prefix, prefix)} is exported as an "
                "organization, which needs a name.",
                field_path=organization_fields.field_path(prefix, organization_fields.NAME),
            )
        )
    for person in people or []:
        oid = person.get("object_id")
        for position, _affiliation in enumerate(person.get("affiliations") or []):
            if references.get((oid, position)) not in unnamed:
                continue
            issues.append(
                _issue(
                    SECTION_INVESTIGATORS,
                    AFFILIATION_LABEL,
                    "required",
                    f"{_person_label(person)}: affiliation {position + 1} is exported as an "
                    "organization, which needs a name.",
                    entity_id=oid,
                    field_path=f"affiliations.{position}.name",
                )
            )
    return issues


def _validate_people(people: list) -> list:
    """Every person's own required fields, plus the format and researcher-ID rules.

    Required identity and affiliation come from `person_issues`, the SAME
    predicates the Investigators tab's red cues use, so the report can never
    contradict the editor.
    """
    issues = []
    for person in people:
        name = _person_label(person)
        oid = person.get("object_id")
        for label in person_issues(person):
            issues.append(
                _issue(
                    SECTION_INVESTIGATORS,
                    label,
                    "required",
                    f"{name}: {label} is required.",
                    entity_id=oid,
                )
            )
        issues.extend(_address_issues(person))
        email = _text(person.get("email"))
        if email and not _EMAIL_RE.match(email):
            issues.append(
                _issue(
                    SECTION_INVESTIGATORS,
                    "Email address",
                    "format",
                    f"{name}: Email address is not a valid email address.",
                    entity_id=oid,
                    field_path="email",
                )
            )
        for index, rid in enumerate(person.get("researcher_ids") or [], start=1):
            value = _text((rid or {}).get("value"))
            rid_type = _text((rid or {}).get("type"))
            if not value:
                continue
            if rid_type not in RESEARCHER_ID_TYPES:
                issues.append(
                    _issue(
                        SECTION_INVESTIGATORS,
                        "Researcher ID",
                        "required",
                        f"{name}: Researcher ID {index} needs an ID type.",
                        entity_id=oid,
                        field_path=f"researcher_ids.{index - 1}.type",
                    )
                )
            elif rid_type == "ORCID" and not normalize_orcid(value):
                issues.append(
                    _issue(
                        SECTION_INVESTIGATORS,
                        "Researcher ID",
                        "format",
                        f"{name}: Researcher ID {index} is not a valid ORCID iD.",
                        entity_id=oid,
                        field_path=f"researcher_ids.{index - 1}.value",
                    )
                )
    return issues


def _validate_cited_authors(document: dict, people: list) -> list:
    """The citation relationship: membership, resolvability, uniqueness, and that
    it agrees with the Author chip the People cards show.

    Order is never checked against the People list; the two are independent by
    design, and only the citation list decides rank.
    """
    issues = []
    refs = document.get("cited_authors_raw")
    if not isinstance(refs, list):
        return [
            _issue(
                SECTION_INVESTIGATORS,
                "Cited authors",
                "type",
                "The cited-author list is not a valid ordered list.",
            )
        ]
    known = {p.get("object_id") for p in people}
    seen = set()
    listed = []
    for position, ref in enumerate(refs, start=1):
        if not isinstance(ref, dict):
            issues.append(
                _issue(
                    SECTION_INVESTIGATORS,
                    "Cited authors",
                    "type",
                    f"Cited author {position} is not a valid author reference.",
                )
            )
            continue
        oid = _text(ref.get("object_id"))
        if not oid:
            issues.append(
                _issue(
                    SECTION_INVESTIGATORS,
                    "Cited authors",
                    "reference",
                    f"Cited author {position} does not name a person.",
                )
            )
            continue
        if oid not in known:
            issues.append(
                _issue(
                    SECTION_INVESTIGATORS,
                    "Cited authors",
                    "reference",
                    f"Cited author {position} refers to a person who is no longer "
                    "in the People list.",
                    entity_id=oid,
                )
            )
            continue
        if oid in seen:
            issues.append(
                _issue(
                    SECTION_INVESTIGATORS,
                    "Cited authors",
                    "duplicate",
                    f"Cited author {position} is listed more than once.",
                    entity_id=oid,
                )
            )
            continue
        seen.add(oid)
        listed.append(oid)

    if not listed:
        issues.append(
            _issue(
                SECTION_INVESTIGATORS,
                "Cited authors",
                "required",
                "The dataset needs at least one cited author. Give someone the "
                "Author role in the People list.",
            )
        )

    # The Author chip is a projection of this list, so a disagreement means the
    # two drifted apart and the citation would not match what the People cards show.
    for person in people:
        oid = person.get("object_id")
        has_role = ROLE_AUTHOR in (person.get("roles") or [])
        if has_role and oid not in seen:
            issues.append(
                _issue(
                    SECTION_INVESTIGATORS,
                    "Cited authors",
                    "sync",
                    f"{_person_label(person)} has the Author role but is not in the "
                    "cited-author list.",
                    entity_id=oid,
                )
            )
        elif not has_role and oid in seen:
            issues.append(
                _issue(
                    SECTION_INVESTIGATORS,
                    "Cited authors",
                    "sync",
                    f"{_person_label(person)} is a cited author but no longer has the "
                    "Author role.",
                    entity_id=oid,
                )
            )
    return issues


# The identity elements the finalized variable types REQUIRE but the editor
# renders as repeatable arrays, as (array path, row leaf, label).
# `dataset_variable_name` belongs to minimum_unitless_variable_fields and
# `observation_type` to common_var_additional_fields, and every type registered
# in descriptors/variable_types.py extends both groups _ which is why the
# existing type registry stays the only source of truth about branches and no
# second one is kept here. A row leaf's own `required` reports a row the user
# started and left blank; this reports the array that has no row at all.
_VARIABLE_REQUIRED_ARRAYS = (
    ("dataset_variable_names", "term", "Variable abbreviation"),
    ("observation_types", "term", "Observation type"),
)


def _variable_identity_issues(variable: dict, values: dict, arrays: dict, name: str) -> list:
    """The required identity elements this variable carries no value for.

    Uses the serializer's own definition of a real row (a non-placeholder row
    with a meaningful value), so the finding and the empty element the writer
    emits always agree.
    """
    issues = []
    for array_path, leaf, label in _VARIABLE_REQUIRED_ARRAYS:
        filled = [
            row
            for row in document_assembler.row_ids_for(array_path, values, arrays)
            if not document_assembler.row_is_blank(array_path, row, values)
            and not _is_blank(values.get(f"{array_path}.{row}.{leaf}"))
        ]
        if filled:
            continue
        issues.append(
            _issue(
                SECTION_VARIABLES,
                label,
                "required",
                f"{name}: {label} is required.",
                entity_id=variable.get("instance_id"),
                field_path=array_path,
            )
        )
    return issues


def validate_document(
    document: dict, *, profile: str = xml_serializer.PROFILE_SUBMISSION
) -> dict:
    """Validate the canonical effective document (see shared/document_assembler.py).

    `profile` is the export the findings are for (`xml_serializer.EXPORT_PROFILES`):
    both names select the SAME rules: the imported content an export preserves is
    checked for every export (the archive owns submission information, so nothing
    about a current event is validated at all).

    Returns `{"valid": bool, "issues": [<issue>, ...]}` where each issue is the
    structured dict `_issue` builds; the caller formats them. Nothing here
    mutates `document`, touches a store, or performs I/O.

    This is the EDITOR's view: what the descriptors and the app's own rules can
    decide. Formal OCADS v4.9 XSD validation is a separate step that runs on the
    serialized bytes at the export boundary (`shared/schema_validation.py`), and
    neither result replaces the other.

    `valid` means "no findings at all" and drives the Overview attention card. It
    is NOT the download gate: only the `blocks_export` findings stop a download
    (see `export_preflight`).
    """
    document = document or {}
    people = document.get("people") or []
    # ONE id space for the whole pass: the definitions every reference below is
    # resolved against, and the organizations the serializer will build from the
    # same helper and the same allocator.
    identity = export_identity(document, profile=profile)
    reference_index = identity["index"]
    issues = []

    issues.extend(_validate_people(people))
    issues.extend(_validate_definitions(reference_index))
    issues.extend(_validate_organizations(people, identity))
    issues.extend(_validate_affiliation_references(people, identity))
    issues.extend(_validate_cited_authors(document, people))

    # --- Dataset Information -------------------------------------------------
    citation_values = document.get("citation") or {}
    citation_arrays = document.get("citation_arrays") or {}
    # Submission information is not an editor field any more (the archive owns
    # it), so there is no event branch to filter out of this walk.
    issues.extend(
        _validate_values(
            values=citation_values,
            arrays=citation_arrays,
            leaves=_CITATION_LEAVES,
            applicability=_CITATION_APPLICABILITY,
            array_items=_CITATION_ARRAYS,
            section=SECTION_CITATION,
            reference_index=reference_index,
        )
    )
    for start_path, end_path in _DATE_RANGES_CITATION:
        issues.extend(
            _check_range_pair(
                citation_values,
                start_path,
                end_path,
                _CITATION_LEAVES,
                SECTION_CITATION,
                applicability=_CITATION_APPLICABILITY,
            )
        )
    for array_path, pairs in _DATE_RANGES_CITATION_ROWS.items():
        item = _CITATION_ARRAYS.get(array_path) or {}
        row_label = item.get("label") or array_path
        for position, row in enumerate(
            document_assembler.row_ids_for(array_path, citation_values, citation_arrays), start=1
        ):
            if document_assembler.row_is_blank(array_path, row, citation_values):
                continue
            for start_rel, end_rel in pairs:
                issues.extend(
                    _check_range_pair(
                        citation_values,
                        f"{array_path}.{row}.{start_rel}",
                        f"{array_path}.{row}.{end_rel}",
                        _CITATION_LEAVES,
                        SECTION_CITATION,
                        prefix=f"{row_label} {position}: ",
                        applicability=_CITATION_APPLICABILITY,
                    )
                )

    # --- Variables -----------------------------------------------------------
    # `<variables>` is a required collection and needs at least one `<variable>`.
    # A partially completed variable still counts as one entry (its own missing
    # fields are reported below); only an empty Variables tab draws this. The
    # export is NOT blocked: the wrapper is still written and the export
    # boundary's schema validation reports the empty collection on its own.
    if not (document.get("variables") or []):
        issues.append(
            _issue(
                SECTION_VARIABLES,
                "Variables",
                "required",
                "The dataset needs at least one variable. Add one in the Variables tab.",
                field_path="variables",
            )
        )
    for position, variable in enumerate(document.get("variables") or [], start=1):
        registered = variable_type(variable.get("xsi_type"))
        if registered is None:
            issues.append(
                _issue(
                    SECTION_VARIABLES,
                    "Variable type",
                    "type",
                    f"Variable {position} has an unknown type "
                    f"({variable.get('xsi_type')!r}).",
                    entity_id=variable.get("instance_id"),
                )
            )
            continue
        descriptor = registered.get("descriptor") or {}
        indexes = _variable_indexes(variable["xsi_type"], descriptor)
        values = variable.get("values") or {}
        name = variables_model.display_name(values) or registered.get("label") or "Variable"
        for issue in _validate_values(
            values=values,
            arrays=variable.get("arrays") or {},
            leaves=indexes["leaves"],
            applicability=indexes["applicability"],
            array_items=indexes["arrays"],
            section=SECTION_VARIABLES,
            entity_id=variable.get("instance_id"),
            reference_index=reference_index,
        ):
            issue["message"] = f"{name}: {issue['message']}"
            issues.append(issue)
        issues.extend(
            _variable_identity_issues(variable, values, variable.get("arrays") or {}, name)
        )

    # --- Special Sections ----------------------------------------------------
    # ONE descriptor validation pass over every card's leaves, restricted to
    # _SPECIAL_CARD_PATHS (every anchored card, never the bare `specialized_type`
    # selector). Applicability and requiredness come only from the descriptor's
    # own `when`/`requiredWhen` (an active selection, or a legacy
    # `specialized_conflict`), through the SAME `_validate_values` walk every
    # other section uses: a card that applies but holds nothing still reports its
    # required fields, and a card that does not apply demands nothing, with no
    # second, content-presence-gated loop deciding that first. Blank repeatable
    # placeholders are still skipped by `_validate_values` itself.
    special_values = (document.get("special") or {}).get("values") or {}
    special_arrays = (document.get("special") or {}).get("arrays") or {}
    issues.extend(
        _validate_values(
            values=special_values,
            arrays=special_arrays,
            leaves=_SPECIAL_LEAVES,
            applicability=_SPECIAL_APPLICABILITY,
            array_items=_SPECIAL_ARRAYS,
            section=SECTION_SPECIAL,
            reference_index=reference_index,
            paths=_SPECIAL_CARD_PATHS,
        )
    )
    # The date-range checks are their own guard: `_check_range_pair` already
    # returns nothing unless both ends apply (via `_SPECIAL_APPLICABILITY`) and
    # hold comparable values, so no outer presence gate is needed here either.
    for start_path, end_path in _DATE_RANGES_SPECIAL:
        issues.extend(
            _check_range_pair(
                special_values,
                start_path,
                end_path,
                _SPECIAL_LEAVES,
                SECTION_SPECIAL,
                applicability=_SPECIAL_APPLICABILITY,
            )
        )

    issues.extend(export_preflight(document, identity, profile=profile))

    return {"valid": not issues, "issues": issues}


# ---------------------------------------------------------------------------
# Export preflight
#
# The rules that are about SERIALIZING, not about editing: places where the
# finalized OCADS v4.9 structure can hold less than the editor can, or where
# writing the document would mean guessing. They run as part of
# `validate_document`, so the Overview review and Download XML see exactly the
# same snapshot and the same rules.
#
# Every finding here is `blocks_export=True`, but that is a per-finding judgement
# rather than a property of this function: each one is a case where the writer
# would otherwise pick between conflicting values, drop populated data, or raise.
# An ordinary missing or schema-invalid field is NOT blocking _ it is reported
# and the file still downloads, with its XSD diagnostics attached.
#
# Everything the editor can decide on its own (required fields, option lists,
# reference integrity, date ranges) stays above; nothing is duplicated here.
# ---------------------------------------------------------------------------
def _preservation_issues(identity: dict) -> list:
    """What stops an export from carrying the imported content safely: more than
    one root alternative in the source, a preserved reference that does not
    resolve in its source scope (missing, repeated, empty-id or wrong-class), a
    repeated source id, or a frozen definition with no id.

    All decided by the shared plan (`xml_serializer.prepare_export`), reported
    here with the location the plan recorded, and refused by the serializer; the
    current, edited people are never substituted for a missing frozen definition.
    A dataset with nothing imported produces nothing here.

    Ordinary XSD problems inside a preserved fragment (an invalid date, an empty
    revision, a missing required child) are NOT blockers: the fragment is copied
    as imported and the download-time schema check reports them.
    """
    return [
        _issue(
            SECTION_ARCHIVE,
            problem.get("location") or "",
            "ambiguous",
            problem["message"],
            blocks_export=True,
        )
        for problem in identity.get("problems") or []
    ]


# The label the Dataset Information descriptor gives the repeatable
# `reference_or_description` these findings are about.
PUBLICATIONS_LABEL = "References / publications"

# The two dataset-level organization relationships, as the Dataset Information
# descriptor labels them.
ORGANIZATION_LABELS = {
    organization_fields.DATA_PROVIDER: "Data provider",
    organization_fields.ORGANIZATION_CONTACT: "Dataset contact organization",
}
ORGANIZATION_CONTACT_LABEL = ORGANIZATION_LABELS[organization_fields.ORGANIZATION_CONTACT]


def _organization_conflict_target(conflict: dict) -> tuple:
    """`(section, label)` for one organization planning conflict: the tab that owns
    the row it came from, so the finding points at where the fix is."""
    location = conflict.get("location") or ()
    where = location[0] if location else xml_serializer.LOCATION_AFFILIATION
    if where in ORGANIZATION_LABELS:
        return SECTION_CITATION, ORGANIZATION_LABELS[where]
    return SECTION_INVESTIGATORS, AFFILIATION_LABEL


def _publication_preflight(document: dict) -> list:
    """What stops a `<publication>` from being written.

    Every finding comes from `xml_serializer.resolve_publication_row`, the SAME
    call the writer resolves each row through (and so from the one shared
    `reference_fields` resolver), so the structure the editor holds is judged
    once: content in the arm that is NOT selected (whether or not the selected arm
    holds anything, and including an imported empty component), an unknown format
    or component type, a component holding a field its type cannot write, a
    component with no type, and more components than `general_reference` permits.

    Blocking, because each one is a case where the writer would otherwise have to
    choose an arm, drop a component, or truncate the list. Nothing is repaired
    here: the values stay exactly as stored, and re-selecting the format or
    component type they belong to brings them back into view to be corrected.
    Both export profiles write publications, so this runs for both.
    """
    values = document.get("citation") or {}
    arrays = document.get("citation_arrays") or {}
    issues: list = []
    for position, row in enumerate(
        document_assembler.row_ids_for("publications", values, arrays), start=1
    ):
        if document_assembler.row_is_blank("publications", row, values):
            continue
        resolved = xml_serializer.resolve_publication_row(row, values, arrays)
        for problem in resolved.problems:
            issues.append(
                _issue(
                    SECTION_CITATION,
                    PUBLICATIONS_LABEL,
                    problem["code"],
                    f"Reference {position}: {problem['message']}",
                    field_path=problem["field_path"],
                    blocks_export=True,
                )
            )
    return issues


def export_preflight(
    document: dict,
    identity: dict | None = None,
    *,
    profile: str = xml_serializer.PROFILE_SUBMISSION,
) -> list:
    """Blocking export conditions, as the same structured issues `_issue` builds.

    Reported, never resolved: an ambiguous single-valued field is not narrowed to
    its first value, and two organizations that disagree are not merged.

    `identity` is the shared `export_identity` result when the caller already has
    one (`validate_document` does), so the organizations are derived exactly
    once per pass instead of being rebuilt here with a second call. It must have
    been built for the same `profile`.
    """
    document = document or {}
    issues: list = []
    identity = identity if identity is not None else export_identity(document, profile=profile)

    # Imported submission information is preserved for every export, so its
    # problems are checked for every export.
    issues.extend(_preservation_issues(identity))

    issues.extend(_publication_preflight(document))

    # `<dataset_contact>` names ONE person OR ONE organization (a choice of one).
    # The decision is `xml_serializer.resolve_dataset_contact`, the same call the
    # writer resolves the element from, so the gate and the export can never
    # disagree about which arm is written; the selection rule is not repeated here.
    contact = xml_serializer.resolve_dataset_contact(document)
    for problem in contact.problems:
        if problem["scope"] == "people":
            section, label = SECTION_INVESTIGATORS, "Point of Contact"
        else:
            section, label = SECTION_CITATION, ORGANIZATION_CONTACT_LABEL
        issues.append(
            _issue(
                section,
                label,
                "ambiguous",
                problem["message"],
                field_path=problem.get("field_path"),
                blocks_export=True,
            )
        )

    # The two dataset-level organization relationships: an unsupported type, or a
    # populated relationship with no type selected, would be written as nothing.
    # Same resolver the planner and the writer use.
    for prefix in organization_fields.RELATION_PREFIXES:
        relation = organization_fields.resolve_relation(document.get("citation") or {}, prefix)
        for problem in relation.problems:
            issues.append(
                _issue(
                    SECTION_CITATION,
                    ORGANIZATION_LABELS[prefix],
                    "ambiguous",
                    f"{ORGANIZATION_LABELS[prefix]} {problem['message']}",
                    field_path=problem.get("field_path"),
                    blocks_export=True,
                )
            )

    # Organizations are planned from the affiliations and the two dataset-level
    # relationships at export time. Two references that share a name but carry
    # different identifiers are not the same organization and are never merged;
    # role/comment text on a reference that names no organization has no target.
    for conflict in identity["org_conflicts"]:
        section, label = _organization_conflict_target(conflict)
        if conflict.get("kind") == xml_serializer.CONFLICT_ORPHAN_ANNOTATION:
            message = (
                "A role or comment is filled in for an organization that has no name "
                "and no identifier, so there is nothing to attach it to. Name the "
                "organization or clear the note."
            )
        else:
            message = (
                f"Organization {conflict['name']!r} appears with two different "
                f"identifiers ({conflict['other_ror']} and {conflict['ror']}). Correct "
                "one of them before exporting."
            )
        issues.append(
            _issue(
                section,
                label,
                "conflict",
                message,
                entity_id=conflict.get("person_id") or None,
                # `serialize_ocads_v49` refuses an organization it cannot plan.
                blocks_export=True,
            )
        )

    # The finalized variable types carry ONE <dataset_variable_name> and ONE
    # <observation_type>; the editor renders both as repeatable arrays.
    for position, variable in enumerate(document.get("variables") or [], start=1):
        values = variable.get("values") or {}
        arrays = variable.get("arrays") or {}
        registered = variable_type(variable.get("xsi_type")) or {}
        name = variables_model.display_name(values) or registered.get("label") or (
            f"Variable {position}"
        )
        # The concrete xsi:type is resolved by the SAME registry call the
        # writer makes; a branch the editor type cannot write (a calculated
        # discrete pCO2, say) is unrepresentable, so it blocks here and the
        # writer refuses it. Ordinary missing fields stay advisory above.
        resolved = resolve_variable_schema_type(variable.get("xsi_type") or "", values)
        if resolved.conflict:
            issues.append(
                _issue(
                    SECTION_VARIABLES,
                    name,
                    "branch",
                    f"{name}: {resolved.conflict}",
                    entity_id=variable.get("instance_id"),
                    field_path="reporting_method",
                    blocks_export=True,
                )
            )
        for array_path, leaf, label in (
            ("dataset_variable_names", "term", "Variable abbreviation"),
            ("observation_types", "term", "Observation type"),
        ):
            filled = [
                row
                for row in document_assembler.row_ids_for(array_path, values, arrays)
                if not document_assembler.row_is_blank(array_path, row, values)
            ]
            if len(filled) > 1:
                written = ", ".join(
                    repr(_text(values.get(f"{array_path}.{row}.{leaf}"))) for row in filled
                )
                issues.append(
                    _issue(
                        SECTION_VARIABLES,
                        label,
                        "ambiguous",
                        f"{name}: the exported record carries one {label.lower()}, but "
                        f"{len(filled)} are entered ({written}). Keep the one that applies.",
                        entity_id=variable.get("instance_id"),
                        field_path=array_path,
                        # `_single_row_value` refuses to choose one of them.
                        blocks_export=True,
                    )
                )

    # dataset_metadata.xsd allows AT MOST ONE specialized dataset section, and
    # the record's own selector has to agree with the section that holds data.
    # Both cases come from the ONE shared resolver the writer uses, so the gate
    # and the writer can never disagree about which section is in force.
    resolution = xml_serializer.resolve_specialized_section(document)
    if resolution.conflict:
        labels = ", ".join(s.replace("_", " ") for s in resolution.conflict)
        issues.append(
            _issue(
                SECTION_SPECIAL,
                "Specialized section",
                "ambiguous",
                f"The exported record can carry one specialized dataset section, but this "
                f"one does not resolve to a single choice ({labels}). Clear the sections "
                "that do not apply, or set the specialized dataset type to the one that does.",
                # Writing either would silently discard the other's values.
                blocks_export=True,
            )
        )

    issues.extend(_model_output_issues(document))

    return issues


# `<model_output>` is a specialized dataset type the finalized schema carries
# only inside XML comments: `dataset_metadata.xsd`'s specialized `<xs:choice>`
# has it commented out, so there is no confirmed slot to write it into and
# `shared/xml_serializer.py` deliberately does not write one. Its values are
# still IMPORTED and still editable, so a record that holds them cannot be
# exported without losing them, and that is a blocker rather than a silent
# omission.
#
# This is about the `<model_output>` BLOCK. The ordinary dataset classification
# `dataset_data_type="Model Output"` is a valid enumerated value on an ordinary
# record and never triggers anything here.
MODEL_OUTPUT_PATH = "model_output"


def _model_output_issues(document: dict) -> list:
    """The blocker for populated Model Output content, and nothing for an empty
    placeholder.

    Presence uses the same populated-content predicate every other Special
    Sections module goes through (`_module_is_present`), so blank rows and
    untouched fields never trip it.
    """
    special = document.get("special") or {}
    values = special.get("values") or {}
    arrays = special.get("arrays") or {}
    module = _MODEL_OUTPUT_MODULE
    if module is None or not _module_is_present(module, values, arrays):
        return []
    return [
        _issue(
            SECTION_SPECIAL,
            module["label"],
            "unrepresentable",
            "The workbook defines Model Output fields, but the current XML schema "
            "(XSD) has no active slot for that block, so these details cannot be "
            "exported. They are kept in the editor; clear them to export. The "
            "dataset classification \"Model Output\" alone still exports normally.",
            field_path=MODEL_OUTPUT_PATH,
            blocks_export=True,
        )
    ]


# ---------------------------------------------------------------------------
# Descriptor indexes, derived ONCE from the static descriptors (see
# shared/descriptor_index.py: same descriptor in, same index out, no caching
# semantics to reason about). Module-level constants, never mutated.
# ---------------------------------------------------------------------------
_CITATION_LEAVES = descriptor_index.leaf_index(CITATION_DESCRIPTOR)
_CITATION_APPLICABILITY = descriptor_index.applicability_index(CITATION_DESCRIPTOR)
_CITATION_ARRAYS = descriptor_index.array_items(CITATION_DESCRIPTOR)

_SPECIAL_LEAVES = descriptor_index.leaf_index(SPECIAL_SECTIONS_DESCRIPTOR)
_SPECIAL_APPLICABILITY = descriptor_index.applicability_index(SPECIAL_SECTIONS_DESCRIPTOR)
_SPECIAL_ARRAYS = descriptor_index.array_items(SPECIAL_SECTIONS_DESCRIPTOR)


def _variable_indexes(xsi_type: str, descriptor: dict) -> dict:
    """The three indexes for one variable type. Registered types are pre-built
    below; anything else is indexed on the spot rather than failing."""
    found = _VARIABLE_INDEXES.get(xsi_type)
    if found is not None:
        return found
    return _build_variable_indexes(descriptor)


def _build_variable_indexes(descriptor: dict) -> dict:
    return {
        "leaves": descriptor_index.leaf_index(descriptor),
        "applicability": descriptor_index.applicability_index(descriptor),
        "arrays": descriptor_index.array_items(descriptor),
    }


_VARIABLE_INDEXES: dict = {
    v["xsi_type"]: _build_variable_indexes(v.get("descriptor") or {}) for v in VARIABLE_TYPES
}


def _special_modules() -> list:
    """One entry per top-level Special Sections card: its label and the set of
    descriptor leaf paths it owns.

    Card paths bound `_module_is_present`'s populated-content check (used by
    `_model_output_issues` and, via `xml_serializer.specialized_sections`, by
    what actually gets serialized) and, unioned into `_SPECIAL_CARD_PATHS`,
    they also bound the shared descriptor validation walk. Those are two
    different questions: applicability and requiredness come from the
    descriptor's own `when`/`requiredWhen` (an active `specialized_type`
    selection, or a legacy `specialized_conflict`), evaluated per leaf by
    `_validate_values`/`field_rules.is_required`, while "does this card hold
    anything" is the separate, content-only predicate `_module_is_present`
    tests for. A selected-but-empty card can therefore be VALIDATED (and
    serialized, per the resolver) while reading as content-absent to
    `_module_is_present`.
    """
    modules = []
    for field in SPECIAL_SECTIONS_DESCRIPTOR.get("fields", []):
        if field.get("kind") != "group" or not field.get("anchor"):
            continue
        sub = {"fields": [field]}
        modules.append(
            {
                "anchor": field["anchor"],
                "label": field.get("label") or field["anchor"],
                "paths": set(descriptor_index.leaf_index(sub)),
            }
        )
    return modules


_SPECIAL_MODULES = _special_modules()

# The union of every card's leaf paths, computed once: what bounds the single
# descriptor validation walk over Special Sections. Deliberately every module's
# paths, not a presence-filtered subset _ restricting to `_module_is_present`
# cards would reintroduce the same redundant content gate this replaces _ and
# deliberately not `_SPECIAL_LEAVES` whole, which would also validate the
# unanchored `specialized_type` selector itself (excluded from every module by
# `_special_modules`'s `anchor` filter), a different rule outside this fix.
_SPECIAL_CARD_PATHS = frozenset(
    path for module in _SPECIAL_MODULES for path in module["paths"]
)

# The Model Output card, looked up once by its descriptor anchor. Its leaf paths
# are what `_model_output_issues` tests for populated content, through the same
# `_module_is_present` predicate every other module uses.
_MODEL_OUTPUT_MODULE = next(
    (module for module in _SPECIAL_MODULES if module["anchor"] == "model_output"), None
)


def _module_is_present(module: dict, values: dict, arrays: dict) -> bool:
    """True when the user has entered anything at all in this Special Section.

    A repeatable group whose rows are all blank placeholders does not count, so
    simply opening the tab never turns an empty module into a required one.
    """
    for template in module["paths"]:
        for concrete in row_paths.concrete_paths(template, values, arrays):
            if not _is_blank(values.get(concrete)):
                return True
    return False

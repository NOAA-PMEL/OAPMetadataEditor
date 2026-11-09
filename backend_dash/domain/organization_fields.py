"""Organizations as the editor actually holds them: ONE field vocabulary, one
adapter, one identifier rule.

Organizations are still not a tab, a registry or a store. The schema needs an
`<organizations>` collection so a person's affiliation, the dataset's provider and
an organizational dataset contact can all be REFERENCES; the editor keeps the
content of those references where the user edits it:

    affiliations        one row per `<person><organization>` reference
                        (sections/investigators, `ids.aff_field`)
    data_provider.*     the root `<data_provider>` reference
    organization_contact.*  the `<dataset_contact><organization>` arm
                        (both in the Dataset Information values, flat prefixes)

One row shape serves all three (`ROW_FIELDS`):

    name                organization_definition/name       (definition)
    identifier_value    organization_definition/identifier  (definition)
    identifier_type     that identifier's `pid_type`        (definition)
    description         organization_definition/description (definition)
    role                the REFERENCE's own <role>          (annotation)
    comment             the REFERENCE's own <comment>       (annotation)

The split matters: two references to one organization may carry different
role/comment text, so an annotation never belongs to the definition and never
splits one (see `xml_serializer.plan_organizations`).

`typed_pid` (common_types.xsd) is text plus an OPTIONAL `pid_type`, so the
identifier is a value and its own type, not a ROR field. `identifier_type` is free
text, kept as written; only an identifier explicitly typed ROR gets ROR
normalization, and nothing infers ROR from the shape of a URI.

Pure: `shared/scalar_formats.py` (itself dependency-free) is the only import, so
the descriptors, the investigators model, the importer, the validator and the
writer can all share this without a cycle. No Dash, no XML, no store, no state.
"""

from typing import NamedTuple

from backend_dash.domain import scalar_formats

# --- row fields -------------------------------------------------------------
NAME = "name"
IDENTIFIER_VALUE = "identifier_value"
IDENTIFIER_TYPE = "identifier_type"
DESCRIPTION = "description"
ROLE = "role"
COMMENT = "comment"

# What the organization IS, and what one reference to it SAYS.
DEFINITION_FIELDS = (NAME, IDENTIFIER_VALUE, IDENTIFIER_TYPE, DESCRIPTION)
ANNOTATION_FIELDS = (ROLE, COMMENT)
ROW_FIELDS = DEFINITION_FIELDS + ANNOTATION_FIELDS

# The pre-pass-4A affiliation row carried one ROR-only field. Rows stored in a
# browser session, and the ORCID service's own rows, still arrive in that shape;
# `normalize_organization_row` is the ONE place that converts them, and the key is
# dropped afterwards so a cleared canonical identifier can never be repopulated
# from it.
LEGACY_IDENTIFIER = "ror_uri"
ROR = "ROR"

# Minimal internal presence metadata, written by the importer for an organization
# it actually read and by nothing else: it marks a row that came from a source
# `<organization>` definition, so a deliberately sparse one (`<name/>`) is still
# exported, while an untouched blank editor row is not. Never a descriptor leaf
# and never rendered.
IMPORTED = "imported"

# --- dataset-level relationships -------------------------------------------
# The two flat prefixes in the Dataset Information values. Internal editor paths:
# the XML is still root <data_provider> and <dataset_contact><organization>.
DATA_PROVIDER = "data_provider"
ORGANIZATION_CONTACT = "organization_contact"
RELATION_PREFIXES = (DATA_PROVIDER, ORGANIZATION_CONTACT)

# The branch control each relationship carries, and its values. A blank mode is
# NOT "none": like the submission event's type, an unselected relationship with
# populated fields is reported rather than quietly dropped (see `resolve_relation`).
MODE = "mode"
MODE_NONE = "none"
MODE_ORGANIZATION = "organization"
MODE_OPTIONS = [
    {"value": MODE_NONE, "label": "Not specified"},
    {"value": MODE_ORGANIZATION, "label": "Organization"},
]


def _text(value) -> str:
    return scalar_formats.text_of(value)


def mode_path(prefix: str) -> str:
    return f"{prefix}.{MODE}"


def field_path(prefix: str, field: str) -> str:
    return f"{prefix}.{field}"


def empty_row() -> dict:
    """The canonical blank row: every field present and empty.

    Used for the editor's placeholder affiliation row and as the seed for a row
    rebuilt from mounted controls, so no field is ever missing from a stored row.
    """
    return {field: "" for field in ROW_FIELDS}


def normalize_organization_row(row) -> dict:
    """One organization row in the canonical shape, idempotent.

    A pre-pass-4A `{"name", "ror_uri"}` row becomes `identifier_value` plus an
    `identifier_type` of "ROR" _ that field only ever held a ROR _ but ONLY when
    the row has no canonical identifier of its own. A row that already carries
    `identifier_value`, including an explicitly emptied one, wins and the legacy
    key is dropped, which is what stops a cleared identifier being resurrected.

    Every `ROW_FIELDS` entry is present afterwards, as text; unrelated retained
    metadata (the `IMPORTED` marker) is carried through untouched.
    """
    result = dict(row or {})
    if IDENTIFIER_VALUE not in result:
        legacy = _text(result.get(LEGACY_IDENTIFIER))
        result[IDENTIFIER_VALUE] = legacy
        result.setdefault(IDENTIFIER_TYPE, ROR if legacy else "")
    else:
        result.setdefault(IDENTIFIER_TYPE, "")
    result.pop(LEGACY_IDENTIFIER, None)
    for field in ROW_FIELDS:
        result[field] = _text(result.get(field))
    return result


def normalize_rows(rows) -> list:
    """`normalize_organization_row` over a list, keeping order and count."""
    return [normalize_organization_row(row) for row in rows or []]


# --- comparison keys (never the exported spelling) --------------------------
def normalize_name(value) -> str:
    """Exact-match key for an organization name: case-folded, whitespace runs
    collapsed. Deliberately NOT fuzzy _ two spellings that differ by more than
    case and spacing stay two organizations."""
    return " ".join(_text(value).split()).casefold()


def normalize_ror(value) -> str:
    """Comparison key for a ROR identifier: no trailing slash, case-folded.

    Only ever applied to an identifier explicitly typed ROR; an arbitrary
    identifier URI is NOT lowercased, because its authority may be
    case-sensitive.
    """
    return _text(value).rstrip("/").lower()


def normalize_identifier_type(value) -> str:
    return _text(value).casefold()


def is_ror_type(value) -> bool:
    return normalize_identifier_type(value) == ROR.casefold()


def identifier_key(row) -> tuple:
    """`(type key, value key)` for one row's identifier, or `("", "")` when it has
    none.

    ROR values are compared through `normalize_ror`; every other type keeps its
    exact (stripped) text, so two different identifiers can never look equal. The
    TYPE is part of the key, so the same string under two authorities stays two
    identifiers.
    """
    value = _text((row or {}).get(IDENTIFIER_VALUE))
    kind = _text((row or {}).get(IDENTIFIER_TYPE))
    if not value and not kind:
        return ("", "")
    if is_ror_type(kind):
        return (normalize_identifier_type(kind), normalize_ror(value))
    return (normalize_identifier_type(kind), value)


def has_identifier(row) -> bool:
    return identifier_key(row) != ("", "")


def has_definition_content(row) -> bool:
    """True when the row says anything about the organization ITSELF.

    Whitespace-only text is nothing (`scalar_formats.text_of` strips), so a
    placeholder row the form engine rendered never counts as an organization.
    """
    return any(_text((row or {}).get(field)) for field in DEFINITION_FIELDS)


def has_annotations(row) -> bool:
    """True when the row carries reference role/comment text."""
    return any(_text((row or {}).get(field)) for field in ANNOTATION_FIELDS)


def is_imported(row) -> bool:
    """Presence, never truthiness of the content: an imported `<organization>`
    with an empty `<name/>` is a real definition."""
    return bool((row or {}).get(IMPORTED))


def description_key(value) -> str:
    """Comparison key for an organization description: the scalar text policy
    and nothing more.

    A description is CONTENT, not an identifier, so it is compared as written:
    only the outer whitespace `scalar_formats.text_of` strips is ignored, while
    case and internal spacing are significant. Deliberately NOT `normalize_name`,
    which would case-fold and collapse runs and so merge "Measures CO" with
    "Measures Co", or "Group  A" with "Group A", into one definition.
    """
    return scalar_formats.text_of(value)


def definition_key(row) -> tuple:
    """The grouping identity of one row's DEFINITION: `(name key, description
    key, identifier key)`.

    The description is part of the identity, compared through `description_key`:
    two rows naming the same organization with different descriptions are two
    definitions, a description differing only in case or internal spacing is a
    different description, and a blank description is never filled in from
    another row. Reference annotations are NOT part of it.
    """
    return (
        normalize_name((row or {}).get(NAME)),
        description_key((row or {}).get(DESCRIPTION)),
        identifier_key(row),
    )


# --- external enrichment (ORCID) -------------------------------------------
def enrichment_key(row) -> tuple | None:
    """The identity an EXTERNAL affiliation row is matched on, or None when it
    has none: `(name key, identifier key)`.

    Deliberately not `definition_key`: that includes the description, which an
    enrichment response (ORCID supplies a name and, sometimes, a ROR) usually
    does not carry, so a row with a local description would never match. A
    non-empty normalized name is REQUIRED _ an identifier alone, a fuzzy name or a
    list position is never an identity here.
    """
    name = normalize_name((row or {}).get(NAME))
    return (name, identifier_key(row)) if name else None


def merge_affiliations(existing, incoming) -> list:
    """Enrich `existing` affiliation rows with an external response's `incoming`
    rows, without losing anything the editor already holds.

    An enrichment response is not a synchronization instruction, so:

    - existing order is kept, and a row the response does not mention SURVIVES;
    - a row matches when its `enrichment_key` occurs exactly ONCE among the
      existing rows and exactly once among the meaningful incoming rows; anything
      ambiguous leaves every existing row untouched and is appended instead, so
      two annotated references to one organization are never collapsed;
    - a match overwrites only the fields the incoming row EXPLICITLY supplies,
      read from the raw row before normalization (which would otherwise fill in
      empty text for every field), with the legacy `ror_uri` precedence
      `normalize_organization_row` uses; an absent description/role/comment, the
      `IMPORTED` marker and any other retained metadata stay as they were, while
      a supplied empty value may legitimately clear a field;
    - a wholly blank, unimported incoming row is ignored: the ORCID service
      returns one when it has no affiliation data, and an empty response must
      never wipe affiliations;
    - unmatched incoming rows are appended in incoming order.

    Pure, and focused on this one enrichment case: no ordering rules, no
    deletions, no general two-way merge.
    """
    rows = normalize_rows(existing)
    by_key: dict = {}
    for index, row in enumerate(rows):
        key = enrichment_key(row)
        if key is not None:
            by_key.setdefault(key, []).append(index)

    # One pass to normalize, drop placeholders and record what each raw row
    # actually supplied; the counts below then need no rescan of either list.
    staged: list = []
    incoming_counts: dict = {}
    for raw in incoming or []:
        raw = raw or {}
        row = normalize_organization_row(raw)
        if (
            not has_definition_content(row)
            and not has_annotations(row)
            and not is_imported(row)
        ):
            continue
        supplied = set(raw).intersection(ROW_FIELDS)
        if IDENTIFIER_VALUE not in raw and LEGACY_IDENTIFIER in raw:
            supplied.add(IDENTIFIER_VALUE)
            supplied.add(IDENTIFIER_TYPE)
        key = enrichment_key(row)
        if key is not None:
            incoming_counts[key] = incoming_counts.get(key, 0) + 1
        staged.append((key, row, supplied))

    appended: list = []
    for key, row, supplied in staged:
        targets = by_key.get(key) or [] if key is not None else []
        if len(targets) != 1 or incoming_counts.get(key) != 1:
            appended.append(row)
            continue
        index = targets[0]
        merged = dict(rows[index])
        for field in supplied:
            merged[field] = row[field]
        if row.get(IMPORTED) and not merged.get(IMPORTED):
            merged[IMPORTED] = row[IMPORTED]
        rows[index] = merged
    return rows + appended


# --- dataset-level relationship resolution ---------------------------------
class RelationResolution(NamedTuple):
    """What one dataset-level organization relationship currently says.

    - `active`   the relationship is written: mode is explicitly Organization.
    - `row`      its normalized row (definition fields plus annotations).
    - `problems` `[{"prefix", "field_path", "message"}, …]`; non-empty means the
      stored state cannot be written as it stands. Reported by validation and
      refused by the writer _ never resolved by choosing a mode.
    """

    active: bool
    row: dict
    problems: tuple


def row_from_values(values: dict, prefix: str) -> dict:
    """The normalized row a flat-prefixed relationship holds in `values`."""
    return normalize_organization_row(
        {field: (values or {}).get(field_path(prefix, field)) for field in ROW_FIELDS}
    )


def resolve_relation(values: dict, prefix: str) -> RelationResolution:
    """Decide one dataset-level organization relationship from the citation values.

    - `MODE_ORGANIZATION` _ active, written with whatever it holds (an active
      relationship with a sparse definition is still the relationship the user
      asked for, and its missing name is the ordinary advisory finding).
    - `MODE_NONE` _ an explicit omission: not written, and its fields are left
      exactly as they are so the user can select it again.
    - no mode at all _ nothing is written, but populated content would be lost
      silently, so a populated relationship with no mode is a problem, the same
      rule the submission event uses for an unspecified type with values.
    - anything else _ an unsupported mode, reported rather than guessed.
    """
    mode = _text((values or {}).get(mode_path(prefix)))
    row = row_from_values(values, prefix)
    populated = has_definition_content(row) or has_annotations(row)
    if mode == MODE_ORGANIZATION:
        return RelationResolution(True, row, ())
    if mode == MODE_NONE:
        return RelationResolution(False, row, ())
    if not mode:
        if populated:
            return RelationResolution(
                False,
                row,
                (
                    {
                        "prefix": prefix,
                        "field_path": mode_path(prefix),
                        "message": "is filled in but has no type selected, so it would "
                        "not be written. Choose Organization to include it, or "
                        "Not specified to leave it out.",
                    },
                ),
            )
        return RelationResolution(False, row, ())
    return RelationResolution(
        False,
        row,
        (
            {
                "prefix": prefix,
                "field_path": mode_path(prefix),
                "message": f"has an unsupported type ({mode!r}), so it cannot be written.",
            },
        ),
    )

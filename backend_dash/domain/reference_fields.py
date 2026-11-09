"""The schema's `reference_or_description`, as ONE representation and ONE resolver.

`common_types.xsd` gives a `reference_or_description` element two mutually
exclusive arms:

    <publication><description>free text</description></publication>

    <publication><reference>
        <doi>https://doi.org/…</doi><citation>…</citation>
    </reference></publication>

and `general_reference` (the `<reference>` arm) is ONE repeated choice, 1 to 4
occurrences, of `doi` | `uri` | `citation` | (`name` then an optional
`description`). The choice repeats, so two `<citation>`s, or a `<doi>` beside a
`<citation>`, are legal and ORDERED: the structure is a LIST of components, not
one scalar per tag name, and nothing here collapses it into one.

The editor stores that list in the ordinary flat dotted-path form, with the
components as a nested repeatable array (`shared/row_structure.py`'s row
contract, stable monotonic row ids):

    publications.0.kind                        "reference"
    publications.0.reference.parts.0.kind      "doi"
    publications.0.reference.parts.0.value     "https://doi.org/example"
    publications.0.reference.parts.1.kind      "citation"
    publications.0.reference.parts.1.value     "Citation text"

    publications.1.kind                        "description"
    publications.1.description                 "Free-text description"

    publications.2.reference.parts.0.kind      "named"
    publications.2.reference.parts.0.name      "Reference name"
    publications.2.reference.parts.0.description "Optional explanation"

`resolve_reference_or_description` is the single reader of that shape: the
validator turns its `problems` into issues and the serializer refuses to write a
row that still has any, so neither side can decide a branch, drop a component, or
truncate the list on its own. It builds no XML _ the writer keeps its own
element helpers.

Pure: `shared/scalar_formats.py` (itself dependency-free) is the only import, so
this module can be read by a descriptor, a section model, the importer, the
validator and the writer without a cycle. It knows nothing about Dash, the
descriptor tree, the document assembler, or which field happens to use it; row
DISCOVERY stays with the callers' `row_ids_for`, which is why the resolver is
handed the component rows it should read.

Only `publications` uses this today. Nothing here names that field, so the next
`reference_or_description` (a related dataset, a QC scheme reference) can reuse
it as it stands.
"""

from typing import NamedTuple

from backend_dash.domain import scalar_formats

# --- store keys ------------------------------------------------------------
# The row-level branch control, and the two arms it selects.
KIND = "kind"
KIND_DESCRIPTION = "description"
KIND_REFERENCE = "reference"

# The description arm's own leaf (row level), and the reference arm's component
# array. PARTS_PATH is relative to the row: `<row path>.reference.parts`.
DESCRIPTION = "description"
REFERENCE = "reference"
PARTS = "parts"
PARTS_PATH = f"{REFERENCE}.{PARTS}"

# A component's own leaves.
PART_KIND = "kind"
VALUE = "value"
NAME = "name"

# Minimal internal presence metadata, written by the importer for every
# publication it reads and by nothing else: it marks a row that came from a
# source document, so an EMPTY imported arm (`<description/>`, `<reference/>`)
# is still written back, while an untouched blank form row, and a row where the
# user has only picked a format, stay placeholders. Not a descriptor leaf: it is
# never rendered, captured or reviewed.
#
# The same key on a COMPONENT row marks a component the source really wrote, so an
# explicitly empty `<doi/>`, `<uri/>`, `<citation/>` or `<name/>` keeps its element
# and its position in the choice, while a component the user added and left empty
# still writes nothing.
IMPORTED = "imported"

# Which of a component's leaves its kind actually uses. The named arm is the
# XSD's `name` + optional `description` sequence, which counts as ONE occurrence
# of the choice, not two.
REFERENCE_PART_FIELDS = {
    "doi": (VALUE,),
    "uri": (VALUE,),
    "citation": (VALUE,),
    "named": (NAME, DESCRIPTION),
}
# Every leaf a component row can hold, in editor order: what a row is read from
# and what an incompatible-content check looks at.
PART_FIELDS = (VALUE, NAME, DESCRIPTION)
# `<xs:choice minOccurs="1" maxOccurs="4">` in general_reference.
MAX_REFERENCE_PARTS = 4

PART_DOI = "doi"
PART_URI = "uri"
PART_CITATION = "citation"
PART_NAMED = "named"
# The single-element component kinds, in the XSD's own order.
VALUE_PART_KINDS = (PART_DOI, PART_URI, PART_CITATION)

# The two select controls' options, so the descriptor renders exactly the kinds
# this module can resolve and write.
KIND_OPTIONS = [
    {"value": KIND_DESCRIPTION, "label": "Text description"},
    {"value": KIND_REFERENCE, "label": "Structured reference"},
]
PART_KIND_OPTIONS = [
    {"value": PART_DOI, "label": "DOI"},
    {"value": PART_URI, "label": "Web link (URI)"},
    {"value": PART_CITATION, "label": "Citation"},
    {"value": PART_NAMED, "label": "Named reference"},
]


def _text(value) -> str:
    """The comparison/emptiness form of a stored value. The value ITSELF is
    carried through to the writer unchanged, which strips it exactly as every
    other element's text is stripped."""
    return scalar_formats.text_of(value)


class ReferencePart(NamedTuple):
    """One occurrence of the `general_reference` choice, ready to write.

    `kind` is one of `REFERENCE_PART_FIELDS`. A single-element kind carries
    `value`; `named` carries `name` (its `<name>` element is structurally
    required, so it is written even when the text is empty) and an optional
    `description`. Values are the stored ones, unmodified.
    """

    kind: str
    value: object = ""
    name: object = ""
    description: object = ""
    # True for a component read from a source document: its element is written
    # even when its text is empty (see `xml_serializer._write_reference_part`).
    imported: bool = False


class ResolvedReference(NamedTuple):
    """What one `reference_or_description` row says, decided once.

    - `kind`          the arm to write: `KIND_DESCRIPTION` or `KIND_REFERENCE`
                      ("" when `problems` made that undecidable).
    - `description`   the description arm's stored value.
    - `parts`         the reference arm's components, IN STORED ORDER.
    - `is_placeholder` nothing to write at all: an untouched form row, or one
                      where only the format select has been touched. The caller
                      emits no element for it.
    - `problems`      structural findings, each `{"code", "message",
                      "field_path"}`. Non-empty means the row cannot be
                      represented: the validator reports every one of them as
                      export-blocking and the writer refuses the document. NOTHING
                      is dropped, reordered or narrowed to make a row writable.
    """

    kind: str
    description: object
    parts: tuple
    is_placeholder: bool
    problems: tuple


def _problem(code: str, message: str, field_path: str) -> dict:
    return {"code": code, "message": message, "field_path": field_path}


def parts_from_values(values: dict, parts_path: str, row_ids) -> list:
    """The component rows under `parts_path`, in the order `row_ids` gives.

    `row_ids` are the nested array's effective row ids, discovered by the caller
    with the same `row_ids_for` the validator and the writer walk every other
    repeatable group with; this module never re-derives them. Each returned dict
    carries the stable row id, which a finding's `field_path` needs, and its
    1-based POSITION in this walk, which is what a finding's message names,
    because that is the component the user is looking at.
    """
    out = []
    for position, row_id in enumerate(row_ids or [], start=1):
        prefix = f"{parts_path}.{row_id}."
        part = {
            "row": row_id,
            "position": position,
            PART_KIND: values.get(f"{prefix}{PART_KIND}"),
            IMPORTED: values.get(f"{prefix}{IMPORTED}"),
        }
        for field in PART_FIELDS:
            part[field] = values.get(f"{prefix}{field}")
        out.append(part)
    return out


def _resolve_parts(parts, parts_path: str):
    """One pass over the stored component rows: `(kept, populated, problems)`.

    `kept` are the writable components in stored order, `populated` says whether
    any row held content at all (a conflicting or unusable row counts, so its
    content can never be silently ignored when the branch is decided).
    """
    kept: list = []
    problems: list = []
    populated = False
    for part in parts or []:
        row_id = part.get("row")
        position = part.get("position")
        base = f"{parts_path}.{row_id}"
        kind = _text(part.get(PART_KIND))
        imported = bool(part.get(IMPORTED))
        content = {field: part.get(field) for field in PART_FIELDS}
        filled = [field for field in PART_FIELDS if _text(content[field])]
        if filled or imported:
            populated = True
        if not kind:
            if not filled and not imported:
                # An untouched component row: the form engine's placeholder.
                continue
            # Content, or an imported component whose type has been cleared. A
            # component the source really wrote is not a fresh placeholder: its
            # type is reported, never inferred from what it happens to hold.
            problems.append(
                _problem(
                    "required",
                    f"component {position} has no component type; "
                    "choose the type its content belongs to.",
                    f"{base}.{PART_KIND}",
                )
            )
            continue
        allowed = REFERENCE_PART_FIELDS.get(kind)
        if allowed is None:
            problems.append(
                _problem(
                    "type",
                    f"component {position} has an unknown component type ({kind!r}).",
                    f"{base}.{PART_KIND}",
                )
            )
            continue
        extra = [field for field in filled if field not in allowed]
        if extra:
            # Retained content the chosen type cannot write. Reported, never
            # dropped: re-selecting the type it belongs to brings the field back
            # into view so the user can move or clear it.
            problems.append(
                _problem(
                    "conflict",
                    f"component {position} is a {kind} component but also holds "
                    f"{', '.join(extra)}; clear that content or change the component type.",
                    f"{base}.{extra[0]}",
                )
            )
            continue
        if kind == PART_NAMED:
            if not _text(content[NAME]) and not _text(content[DESCRIPTION]) and not imported:
                continue
            kept.append(
                ReferencePart(
                    kind,
                    name=content[NAME],
                    description=content[DESCRIPTION],
                    imported=imported,
                )
            )
            continue
        if not _text(content[VALUE]) and not imported:
            # Type chosen, nothing entered: no element, and no phantom component.
            continue
        # An imported component with no text is a real, empty element: kept here,
        # counted toward MAX_REFERENCE_PARTS like any other, and written as
        # `<doi/>` in its original position.
        kept.append(ReferencePart(kind, value=content[VALUE], imported=imported))
    return kept, populated, problems


def resolve_reference_or_description(
    *,
    kind,
    description,
    parts,
    imported=False,
    path: str = "",
) -> ResolvedReference:
    """Decide one `reference_or_description` row from its stored leaves.

    `kind` is the row's format select, `description` the description arm's stored
    value, `parts` the assembled component rows (see `parts_from_values`),
    `imported` the presence marker, and `path` the row's own dotted path, which
    the findings' `field_path`s are built from.

    The rules:

    - a blank `kind` reads as the REFERENCE arm, which is what the editor
      rendered before this field had a format select and what the compatibility
      normalizer converts an old row into, so no stored row changes meaning;
    - content in the arm that is NOT selected is a conflict, reported with
      everything kept: the XSD writes one arm, so content in the other would be
      discarded, and nothing here selects an arm, moves content or clears it.
      This covers both arms populated AND the destructive one-sided cases _ a
      description with the structured arm selected, or retained components
      (imported empty ones included) with the description arm selected;
    - an unknown `kind`, an unknown or untyped component (an imported component
      whose type has been cleared included), content a component's type cannot
      write, and more than `MAX_REFERENCE_PARTS` components are all reported,
      never repaired;
    - a row with no content is a placeholder UNLESS it was imported, so an empty
      arm that arrived in a source document is written back while an untouched
      form row and a format-only row write nothing.
    """
    parts_path = f"{path}.{PARTS_PATH}" if path else PARTS_PATH
    kept, parts_populated, problems = _resolve_parts(parts, parts_path)
    if len(kept) > MAX_REFERENCE_PARTS:
        problems.append(
            _problem(
                "conflict",
                f"a structured reference can hold {MAX_REFERENCE_PARTS} components; "
                f"this one has {len(kept)}. Remove the ones that do not belong.",
                parts_path,
            )
        )

    selected = _text(kind)
    described = _text(description) != ""
    if selected and selected not in (KIND_DESCRIPTION, KIND_REFERENCE):
        problems.append(
            _problem(
                "type",
                f"unknown publication format ({selected!r}).",
                f"{path}.{KIND}" if path else KIND,
            )
        )
        return ResolvedReference("", description, tuple(kept), False, tuple(problems))

    resolved_kind = selected or KIND_REFERENCE
    # The XSD writes ONE arm, so anything held by the arm that is NOT selected
    # would be discarded by the export. That is true whether or not the selected
    # arm also holds something: a description with a structured reference
    # selected, or retained components with a description selected, are both
    # content the writer has no place for. Reported with everything kept; the
    # other arm's fields come back into view by re-selecting its format.
    inactive_content = (
        described if resolved_kind == KIND_REFERENCE else bool(parts_populated or kept)
    )
    if inactive_content:
        problems.append(
            _problem(
                "conflict",
                "the unselected publication format still contains content. "
                "Re-select that format to review or clear it before exporting.",
                f"{path}.{KIND}" if path else KIND,
            )
        )

    if resolved_kind == KIND_DESCRIPTION:
        placeholder = not described and not bool(imported)
    else:
        placeholder = not kept and not bool(imported)
    return ResolvedReference(
        resolved_kind, description, tuple(kept), placeholder, tuple(problems)
    )


def resolve_from_values(values: dict, path: str, part_row_ids) -> ResolvedReference:
    """`resolve_reference_or_description` for the row stored at `path`.

    The one call the validator and the writer both make, so the decision is
    literally the same code for the review, the preflight and the export.
    `part_row_ids` are the component array's effective row ids, in order, from
    the caller's own row discovery.
    """
    prefix = f"{path}." if path else ""
    return resolve_reference_or_description(
        kind=values.get(f"{prefix}{KIND}"),
        description=values.get(f"{prefix}{DESCRIPTION}"),
        parts=parts_from_values(values, f"{prefix}{PARTS_PATH}", part_row_ids),
        imported=values.get(f"{prefix}{IMPORTED}"),
        path=path,
    )


def migrate_legacy_rows(values: dict, array_path: str) -> dict:
    """Old session rows of the repeatable `reference_or_description` at
    `array_path`, brought onto the representation above.

    A row stored before the format select existed holds nothing but
    `{array_path}.N.description`, and which XML arm it came from is NOT
    recoverable from that flattened text. It keeps the behaviour it had, which
    was to export as `<reference><citation>`:

        {"publications.0.description": "Existing text"}
        ->
        {"publications.0.kind": "reference",
         "publications.0.reference.parts.0.kind": "citation",
         "publications.0.reference.parts.0.value": "Existing text"}

    The consumed `description` key is removed from the returned copy, so the row
    does not then read as content in both arms. Idempotent, and deliberately
    narrow: a row that already carries `kind` or any component (a NEW-format
    description row included) is left exactly as it is, an empty or absent
    description migrates nothing, and no row is created, revived or reordered.

    This recovers no DOI or URI that the earlier importer never stored; only
    re-importing the source XML can.
    """
    prefix = f"{array_path}."
    parts_marker = f"{PARTS_PATH}."
    rows: dict = {}
    for key in values or {}:
        if not key.startswith(prefix):
            continue
        head, _, tail = key[len(prefix) :].partition(".")
        if not head.isdigit() or not tail:
            continue
        rows.setdefault(head, set()).add(tail)

    out = None
    for row, relatives in rows.items():
        if KIND in relatives or any(rel.startswith(parts_marker) for rel in relatives):
            continue
        base = f"{prefix}{row}"
        legacy = values.get(f"{base}.{DESCRIPTION}")
        if _text(legacy) == "":
            continue
        if out is None:
            out = dict(values)
        out.pop(f"{base}.{DESCRIPTION}", None)
        out[f"{base}.{KIND}"] = KIND_REFERENCE
        out[f"{base}.{PARTS_PATH}.0.{PART_KIND}"] = PART_CITATION
        out[f"{base}.{PARTS_PATH}.0.{VALUE}"] = legacy
    return out if out is not None else values

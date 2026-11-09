"""OCADS v4.9 XML export: the canonical document -> bytes.

Element names, nesting, attributes and child ORDER come from the finalized OCADS
v4.9 bundle in `designref/xmlxsdfiles/`: the `OCADS_XML_Schema_v4.9-submission.xml`
and `-archival.xml` examples first, then the confirmed parts of the XSD files
(`dataset_metadata.xsd`, `variables.xsd`, `variable_fields.xsd`,
`instrumentation.xsd`, `calibration.xsd`, `common_types.xsd`, `people.xsd`,
`organizations.xsd`). Where the two disagree the finalized example wins; where a
structure appears only inside an XML comment it is NOT written.

The mapping tables live in `shared/import_service.py` and are shared with the
parser, so a field the importer reads is a field this writes back to the same
element path. This module owns the ORDER (it walks the tables in sequence) and
the structural wrappers; the parser only needs the pairs.

Pure and deterministic: `xml.etree.ElementTree` only, no string concatenation, no
clock, no I/O, no `dash` import, no module-level mutable state. The same document
always yields byte-identical output _ including every generated organization and
instrument id _ which is what lets a caller generate once and hand the bytes
straight to `dcc.Download`.

Scope, on purpose:

- This builds XML from the CURRENT form state. It never returns, patches or
  merges the XML a record was originally imported from.
- The export PREFLIGHT lives in `shared/validation.export_preflight`, and the
  caller runs it first (through `validate_document`) and stops on the findings it
  marks `blocks_export`. This module raises only on a condition preflight should
  already have caught.
- Serialization does not validate. The export boundary runs local XSD validation
  on these bytes afterwards and appends diagnostics when needed
  (`shared/schema_validation.py`); nothing here loads a schema or renders UI, and
  an ordinary schema error does not stop a document from being written.
- No `xsi:schemaLocation`: the published schema URL is unconfirmed, so none is
  claimed.
- Absent OPTIONAL elements are omitted rather than emitted empty, and the blank
  placeholder rows the form engine renders for an untouched repeatable group are
  never serialized. A partially filled row IS serialized, in full.
- An element the schema REQUIRES in the position being written is kept even when
  the editor has nothing for it (`_put(..., required=True)` / `_attach(...,
  required=True)`), which is how a partially completed structure keeps the
  content it does have instead of being dropped whole. That opt-in is used only
  at schema-confirmed sites, only for elements an empty value is legal for
  (unrestricted strings and all-optional wrappers), and never for a numeric,
  boolean, enumerated or identity element _ those are left missing and reported
  rather than defaulted. Whether an OPTIONAL block exists at all is always
  decided from the stored values first, so a required child can never make an
  untouched block look populated.
- `<model_output>` is deliberately NOT written: the finalized examples carry it
  only inside XML comments and the specialized-dataset `<xs:choice>` has it
  commented out, so there is no confirmed slot for it. Its stored values are left
  untouched in the editor.
"""

from __future__ import annotations

import re
from typing import NamedTuple
from xml.etree import ElementTree as ET

from backend_dash.descriptors.variable_types import resolve_variable_schema_type
from backend_dash.services import document_assembler as assembler
from backend_dash.domain import organization_fields, provenance, reference_fields, reference_integrity
from backend_dash.domain import scalar_formats
from backend_dash.services.import_service import (
    ANALYSIS_TAIL_SCALARS,
    ATM_CO2_SCALARS,
    CALIBRATION_CERTIFICATE_SCALARS,
    CALIBRATION_CO2_TEMPERATURE_SCALARS,
    CALIBRATION_CRM_SCALARS,
    CALIBRATION_HEAD_SCALARS,
    CALIBRATION_PH_DYE_SCALARS,
    CALIBRATION_PH_TEMPERATURE_SCALARS,
    EQUILIBRATOR_SCALARS,
    FIELD_TRIAL_HEAD_SCALARS,
    FIELD_TRIAL_TAIL_SCALARS,
    IDENTIFIER_ARRAYS,
    INSTRUMENT_QUANTITY_FIELDS,
    INSTRUMENT_SCALARS,
    NS,
    PHYSIOLOGICAL_SCALARS,
    ROOT_CONTEXT_ID_FIELDS,
    SEDIMENT_SCALARS,
    SENSOR_MEASUREMENT_BLOCKS,
    STANDARD_GAS_QUANTITY_FIELDS,
    STANDARD_GAS_SCALARS,
    VARIABLE_CALCULATED_SCALARS,
    VARIABLE_INTAKE_SCALARS,
    VARIABLE_MEASURED_SCALARS,
    VARIABLE_PRESERVATION_SCALARS,
    VARIABLE_QUALITY_SCALARS,
    VARIABLE_RESEARCHERS,
    VARIABLE_SAMPLING_SCALARS,
    VARIABLE_UNITS_SCALARS,
    VOCABULARY_ITEM_FIELDS,
)
from backend_dash.domain.mock_data import (
    ROLE_AUTHOR,
    ROLE_POINT_OF_CONTACT,
    person_display_name,
)
from backend_dash.domain.value_units import (
    UNITS_DEGREES_C,
    UNITS_LITERS_PER_MINUTE,
    UNITS_METERS,
    unit_path,
)

XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
METADATA_STANDARD = "Ocean Carbon Metadata"
METADATA_VERSION = "v4.9"

DEFAULT_FILENAME = "ocads_metadata.xml"

# There is ONE export: the current editor content plus whatever the source
# record was imported with _ its preserved root alternative (archive history, or
# an imported initial submission / revision), its `<archive_specific_content>`,
# and the frozen source definitions that content names. The archive owns official
# events, dates and versions, so nothing is manufactured for a record that has
# none, nothing is appended to a history, no version is bumped and no historical
# submitter is replaced.
#
# `profile` survives only as the two LEGACY names for that one policy, so existing
# callers keep working; neither value means "drop imported history", and there is
# no other profile selector. An unknown value is still an error.
PROFILE_SUBMISSION = "submission"
PROFILE_ARCHIVAL_COPY = "archival_copy"
EXPORT_PROFILES = (PROFILE_SUBMISSION, PROFILE_ARCHIVAL_COPY)
# Prefix for a frozen person definition whose source id collides with an
# emitted one (the editor's own ID001-style convention, see mock_data).
FROZEN_PERSON_ID_PREFIX = "ID"

# Fixed unit values the schema itself pins (depth_m/altitude_m are
# `fixed="meters" use="required"`) come from `shared/value_units.py`, shared
# with the importer's fixed-unit check. Writing them is not inventing data: the
# element cannot legally carry any other unit. Units the schema leaves open
# (dimensioned_quantity on uncertainty, accuracy, precision, gas concentrations)
# are NEVER invented, so those elements are written without a `units` attribute
# when the editor has no source for one; the editable unit lives beside the
# value at `unit_path(key)`, the same key the importer stores it under.

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_WHITESPACE_RE = re.compile(r"\s+")

# The concrete xsi:type per editor type and branch is the registry's
# `schema_types` table (descriptors/variable_types.py), resolved through
# `resolve_variable_schema_type` in `_write_variable`; nothing is dispatched
# from a table here.

# Which calibration flavour an analyzing instrument carries, by variable type:
# standard_calibration (== crm_calibration) for the generic/DIC/TA instruments,
# pH_calibration for pH, co2_calibration on the CO2 gas detector.
_CALIBRATION_KIND = {
    "std_observed_variable": "crm",
    "DIC": "crm",
    "TALK": "crm",
    "pH": "ph",
    "co2_discrete_variable": "co2",
    "co2_continuous_variable": "co2",
}

# The sampling mode a CO2 type states by its own name. Every other type reads the
# editor's explicit `discrete_or_continuous` field instead.
_IMPLIED_SAMPLING = {
    "co2_discrete_variable": "discrete",
    "co2_continuous_variable": "continuous",
}


def _q(tag: str) -> str:
    """Namespace-qualify a local tag name (the document's default namespace)."""
    return f"{{{NS}}}{tag}"


# The scalar arithmetic below lives in `shared/scalar_formats.py`, shared with
# `shared/validation.py` so the text this module writes and the text the
# validator judges are produced by the same code.
def _text_of(value) -> str:
    """A store value as element text. `True`/`False` become the schema's
    lowercase "true"/"false" rather than Python's capitalized repr."""
    return scalar_formats.text_of(value)


def _bool_text(value) -> str:
    """A checkbox/yes-no value as the schema's "true"/"false", or "" when the
    stored value isn't a recognizable yes/no (in which case nothing is written
    rather than a guessed boolean)."""
    return scalar_formats.bool_text(value)


def _decimal_text(value):
    """A value bound for an xs:decimal-based element: a stored NUMBER without an
    exponent (xs:decimal has no exponent form), invalid text preserved verbatim
    so the export still carries it and the diagnostics can describe it."""
    return scalar_formats.decimal_text(value)


def _blank(value) -> bool:
    return assembler.is_blank(value)


def _branch(parent: ET.Element, path: str, cache: dict) -> ET.Element:
    """The element at a "/"-separated path below `parent`, creating each level
    once and REUSING it afterwards, so `calibration/method_reference/description`
    and `calibration/frequency` land under one shared `<calibration>`.

    Document order therefore follows first use, which is why the mapping tables
    are walked in their declared (schema-sequence) order: same document in, same
    element order out.
    """
    el = parent
    accumulated: list[str] = []
    for segment in path.split("/"):
        accumulated.append(segment)
        key = "/".join(accumulated)
        found = cache.get(key)
        if found is None:
            found = ET.SubElement(el, _q(segment))
            cache[key] = found
        el = found
    return el


def _put(
    parent: ET.Element,
    cache: dict,
    path: str,
    value,
    attrs: dict | None = None,
    *,
    required: bool = False,
):
    """Write `value` at a "/"-separated element path.

    A blank value writes nothing at all, so no empty optional element (and no
    empty ancestor) is created for it _ that omission is the default and stays
    the behaviour for every optional field.

    `required=True` is the narrow opt-in for an element the schema makes
    MANDATORY in this exact position: the element is written even when the editor
    has nothing to put in it, producing `<field/>`, and the editor's own
    validation reports the missing content separately. Only ever passed at a
    schema-confirmed call site, and never for a numeric, boolean, enumerated or
    identity element, where an empty value is neither legal nor meaningful.
    """
    if _blank(value) and not required:
        return None
    if "/" in path:
        head, _, leaf = path.rpartition("/")
        container = _branch(parent, head, cache)
    else:
        container, leaf = parent, path
    el = ET.SubElement(container, _q(leaf), attrs or {})
    el.text = _text_of(value)
    return el


def _put_bool(parent: ET.Element, cache: dict, path: str, value):
    return _put(parent, cache, path, _bool_text(value))


def _unit_attrs(values: dict, key: str) -> dict:
    """The `units` attribute for a dimensioned element, taken ONLY from the unit
    the editor collected alongside the value (`<value key>.units`, the sibling
    the descriptor's `value_unit` control writes). No unit is ever invented: a
    value entered without one is written without the attribute."""
    unit = _text_of(values.get(unit_path(key)))
    return {"units": unit} if unit else {}


def _put_mapped(
    parent: ET.Element,
    cache: dict,
    values: dict,
    full: str,
    key: str,
    xml_path: str,
    required,
    decimals,
    attrs,
) -> None:
    """One mapping-table entry, with the typed formatting and the fixed
    attributes that entry's element carries.

    Shared by `_put_scalars` and `_put_relative` so a leaf's type, unit and
    requiredness are decided in exactly one place regardless of which table walk
    reaches it.
    """
    value = values.get(full)
    if key in decimals:
        value = _decimal_text(value)
    # The editable unit the descriptor's `value_unit` control collected, then any
    # unit the SCHEMA pins on this element (a fixed unit is never user input, so
    # it wins).
    unit_attrs = _unit_attrs(values, full)
    element_attrs = dict(unit_attrs)
    element_attrs.update((attrs or {}).get(key) or {})
    # A units-only entry is half of a quantity the user really did supply:
    # writing `<accuracy units="ppm"/>` keeps that half (and its diagnostic)
    # instead of discarding it.
    _put(
        parent,
        cache,
        xml_path,
        value,
        element_attrs,
        required=(key in required) or (bool(unit_attrs) and _blank(value)),
    )


def _put_scalars(
    parent: ET.Element,
    cache: dict,
    values: dict,
    table,
    prefix: str = "",
    *,
    required=(),
    decimals=(),
    attrs: dict | None = None,
) -> None:
    """Apply one `(dotted_key, xml_path)` mapping table, in table order.

    `required` names the table keys the schema makes mandatory in THIS position,
    `decimals` the keys whose element type is xs:decimal-based, and `attrs`
    (`{key: {"units": ...}}`) the attributes the schema pins on a key. All three
    are per-call, because the same table is legal in more than one parent.
    """
    for key, xml_path in table:
        full = f"{prefix}{key}" if prefix else key
        _put_mapped(parent, cache, values, full, key, xml_path, required, decimals, attrs)


def _put_relative(
    parent: ET.Element,
    cache: dict,
    values: dict,
    table,
    prefix: str = "",
    *,
    required=(),
    decimals=(),
    attrs: dict | None = None,
) -> None:
    """Apply a mapping table whose xml paths are rooted at an element `parent`
    already IS, dropping that first path segment (e.g. "calibration/frequency"
    written onto an existing `<calibration>` becomes "frequency")."""
    for key, xml_path in table:
        _, _, relative = xml_path.partition("/")
        if not relative:
            continue
        full = f"{prefix}{key}" if prefix else key
        _put_mapped(parent, cache, values, full, key, relative, required, decimals, attrs)


def _rows(path: str, values: dict, arrays: dict):
    """The meaningful rows of a repeatable group, in order: `(position, row_id,
    row_values)`, skipping the all-blank placeholder rows the form engine renders
    for an untouched group."""
    out = []
    for position, row in enumerate(assembler.row_ids_for(path, values, arrays), start=1):
        if assembler.row_is_blank(path, row, values):
            continue
        out.append((position, row, assembler.row_values(path, row, values)))
    return out


def _attach(parent: ET.Element, child: ET.Element, *, required: bool = False) -> None:
    """Append a detached element only when it actually holds something, so an
    optional wrapper never appears empty.

    `required=True` keeps a wrapper the schema makes MANDATORY inside `parent`
    even when it came out empty (`<calibration/>` on a standard instrument,
    `<analysis_method/>` inside an emitted analysis). The caller decides that the
    parent is being emitted at all from the SOURCE data first, so a required
    child never makes an unused optional block look populated.
    """
    if required or len(child) or child.attrib or _text_of(child.text):
        parent.append(child)


def _has_any(values: dict, keys) -> bool:
    return any(not _blank(values.get(key)) for key in keys)


# ---------------------------------------------------------------------------
# Person and cited-author references
# ---------------------------------------------------------------------------
def cited_author_index(position: int) -> int:
    """The `index` attribute for the cited author at zero-based `position`.

    `ordered_person_ref/@index` is a required xs:nonNegativeInteger, and neither
    the XSD nor the finalized examples state what the number means: the examples
    carry hash-like values (1177183275), which are plainly not ordinals. This
    pass emits a ZERO-BASED sequence, which is a legal nonNegativeInteger and
    matches the "zero-based indexing" note `common_types.xsd` puts on the sibling
    `ordered_string_element` type.

    Deliberately one small replaceable function: if NCEI confirms a different
    convention, only this changes. The index exists ONLY here, in final XML
    mapping _ application state keys people by their stable `object_id` and must
    never be re-keyed by array position.
    """
    return position


def _element_reference(
    parent: ET.Element,
    tag: str,
    object_id: str,
    object_class: str,
    role: str = "",
    comment: str = "",
    index: int | None = None,
) -> ET.Element:
    """One inline reference (`element_reference`): the id is the `object_id`
    ATTRIBUTE, `role` and `comment` are its optional children, and
    `object_class` says which collection it points into.

    The same shape serves a person reference and an organization reference _ the
    schema restricts one `element_reference` for both _ so `<submitted_by>`, an
    `<author>`, a `<dataset_contact>` of either kind, a person's
    `<organization>` and the root `<data_provider>` are all written here.
    """
    attrs = {}
    if index is not None:
        attrs["index"] = str(index)
    attrs["object_class"] = object_class
    attrs["object_id"] = object_id
    el = ET.SubElement(parent, _q(tag), attrs)
    if role:
        ET.SubElement(el, _q("role")).text = role
    if comment:
        ET.SubElement(el, _q("comment")).text = comment
    return el


def _person_reference(
    parent: ET.Element,
    tag: str,
    object_id: str,
    role: str = "",
    comment: str = "",
    index: int | None = None,
) -> ET.Element:
    """`_element_reference` for a person (`object_class="Person"`)."""
    return _element_reference(
        parent, tag, object_id, reference_integrity.KIND_PERSON, role, comment, index
    )


def _organization_reference(
    parent: ET.Element,
    tag: str,
    object_id: str,
    role: str = "",
    comment: str = "",
) -> ET.Element:
    """`_element_reference` for an organization (`object_class="Organization"`)."""
    return _element_reference(
        parent, tag, object_id, reference_integrity.KIND_ORGANIZATION, role, comment
    )


def _people_with_role(people: list, role: str) -> list:
    return [p for p in people if role in (p.get("roles") or [])]


# ---------------------------------------------------------------------------
# Generated organizations
#
# Organizations are NOT an editor concept: there is no Organizations store and no
# Organizations UI. The schema needs `<person><organization object_id="…"/>`
# references resolving into an `<organizations>` collection, so the collection is
# DERIVED here, at serialization time, from the affiliations people already carry.
# ---------------------------------------------------------------------------
ORG_ID_PREFIX = "ORG"
VARIABLE_ID_PREFIX = "VAR"
INSTRUMENT_ID_PREFIX = "INST"


class IdAllocator:
    """One collision-safe `object_id` allocator per exported document.

    Every generated id in a document _ organizations, variables, inline
    instruments _ comes from ONE of these, so a generated `ORG002` can never
    collide with a RETAINED id an imported record already carries (a person kept
    as `INST001`, an organization the source called `VAR003`). A prefix
    difference is not a guarantee of uniqueness: the ids share one `xs:ID`
    namespace, and the reservation set is what actually keeps them apart.

    Deterministic for a given effective snapshot: the reserved set and the order
    the writers ask in fully decide the result, and nothing here reads a clock, a
    process-global counter, or the previous export. Two different datasets are
    free to reuse the same ids _ the reservation is per document, and this object
    lives only for the length of one serialization.

    `reserve` is passed the retained ids AFTER identity conflicts have been
    detected; a duplicate among them is not concealed here, because a set is
    built from ids the caller has already checked.
    """

    def __init__(self, reserved=()):
        self.used = {oid for oid in reserved if oid}
        self.counters: dict = {}

    def reserve(self, object_id: str) -> bool:
        """Retain `object_id` as-is. False when it is already taken by a retained
        or generated id, in which case the caller must allocate instead."""
        if not object_id or object_id in self.used:
            return False
        self.used.add(object_id)
        return True

    def allocate(self, prefix: str) -> str:
        """The next free `<prefix>NNN`, reserved as it is handed out."""
        number = self.counters.get(prefix, 1)
        while True:
            candidate = f"{prefix}{number:03d}"
            number += 1
            if candidate not in self.used:
                self.counters[prefix] = number
                self.used.add(candidate)
                return candidate


def retained_definition_ids(document: dict) -> list:
    """Every `object_id` this export will REUSE rather than generate.

    Today that is the People registry: a person is written under the id the
    editor (or the imported record) gave them, while organizations, variables and
    instruments are all generated. Returned as a list, not a set, so a caller can
    still see a duplicate; `validation` reports one rather than letting the
    reservation quietly swallow it.
    """
    return [
        _text_of(person.get("object_id"))
        for person in document.get("people") or []
        if _text_of(person.get("object_id"))
    ]


def prepare_export(document: dict, *, profile: str = PROFILE_SUBMISSION) -> dict:
    """The ONE identity plan an export is written from, shared with the validator.

    Every decision that could otherwise be made twice, differently, is made
    here: the live organizations and affiliation references, the retained and
    generated ids, the definition index references resolve against and _ for an
    archival copy _ which frozen source definitions are emitted, under which
    ids, with which references rewritten, and what stops the export. Both
    `validation.validate_document` and `serialize_ocads_v49` call this on the
    same effective document and get the same answer: nothing here reads a clock
    or a counter outside the returned allocator, and the allocator is only
    consumed FURTHER (variables, inline instruments) by the writer, after every
    decision recorded in the plan has been taken.

    Returns:
        {
          "profile":        the profile the plan was built for,
          "allocator":      IdAllocator, retained + generated + frozen ids reserved,
          "organizations":  live `<organizations>` entries (plan_organizations),
          "org_references": {(person_id, affiliation_position): org_id},
          "organization_relations":
                            {"data_provider" | "organization_contact":
                             {"object_id", "role", "comment"}} for the
                            dataset-level relationships that are active,
          "org_conflicts":  live organizations that could not be planned,
          "index":          {object_id: (kind, …)} of EVERY emitted definition,
          "preserved":      provenance.PreservedContent: the ONE imported root
                            alternative to re-insert, the preserved extension
                            content, and its own problems,
          "frozen":         [{"object_class", "source_id", "object_id", "xml"}, …]
                            the source definitions the preserved content needs,
                            rewritten onto their exported ids,
          "source_id_map":  {kind: {source_id: exported_id}} for the preserved
                            fragments' declared references,
          "problems":       [{"location", "message"}, …] preservation blockers:
                            imported content the export cannot carry safely,
        }

    The live definitions are prepared FIRST, so the current content is identical
    whatever the record was imported with. Frozen definitions then keep their
    source id when nothing emitted already uses it and otherwise receive a
    deterministic replacement; a frozen definition is never merged with a live one
    because a name, identifier or source URL matches _ their contents may
    legitimately differ, and imported history must keep pointing at what was
    imported. A dataset with no imported content plans nothing and is exported
    exactly as it stands.
    """
    if profile not in EXPORT_PROFILES:
        raise ValueError("Unknown export profile")
    document = document or {}
    people = document.get("people") or []
    allocator = IdAllocator(retained_definition_ids(document))
    # ONE planning run for every live organization reference _ affiliations and
    # the two dataset-level relationships _ so an organization referenced from
    # both is defined once and both references resolve to it.
    candidates = organization_candidates(document)
    organizations, references, org_conflicts = plan_organizations(candidates, allocator)
    org_references = affiliation_references(references)
    organization_relations = {}
    for candidate in candidates:
        location = candidate["location"]
        object_id = references.get(location)
        if object_id is None or location[0] not in organization_fields.RELATION_PREFIXES:
            continue
        row = candidate["row"]
        organization_relations[location[0]] = {
            "object_id": object_id,
            # The REFERENCE's own annotations, from the row that produced it, so
            # two references to one organization keep their own text.
            "role": row[organization_fields.ROLE],
            "comment": row[organization_fields.COMMENT],
        }
    definitions = [(person.get("object_id"), reference_integrity.KIND_PERSON) for person in people]
    definitions += [
        (entry.get("object_id"), reference_integrity.KIND_ORGANIZATION) for entry in organizations
    ]

    # The imported content this export carries, and the source definitions it
    # needs. Always, for every profile name: preservation is the policy, not an
    # option. A record with nothing imported resolves to nothing and plans nothing.
    history = document.get("provenance")
    preserved = provenance.resolve_preserved_content(history)
    frozen, source_id_map, problems = _plan_frozen_definitions(history, allocator, preserved)
    definitions += [(entry["object_id"], entry["object_class"]) for entry in frozen]

    return {
        "profile": profile,
        "preserved": preserved,
        "allocator": allocator,
        "organizations": organizations,
        "org_references": org_references,
        "organization_relations": organization_relations,
        "org_conflicts": org_conflicts,
        "index": reference_integrity.index_definitions(definitions),
        "frozen": frozen,
        "source_id_map": source_id_map,
        "problems": problems,
    }


_FROZEN_PREFIX = {
    reference_integrity.KIND_PERSON: FROZEN_PERSON_ID_PREFIX,
    reference_integrity.KIND_ORGANIZATION: ORG_ID_PREFIX,
}


def _plan_frozen_definitions(
    history: dict, allocator: IdAllocator, preserved=None
) -> tuple:
    """`(frozen, source_id_map, problems)` for the imported content being exported.

    Source ids are reference identities INSIDE the imported record, not editor
    identities, so every declared reference of the PRESERVED content (the selected
    root alternative, plus each frozen person's `<organization>`) is first resolved
    in that source scope _ the frozen definitions only, never the edited live
    people: a missing, repeated, empty-id or wrong-class target is a problem,
    reported with its location and never settled by taking the first match or
    falling back to a current person. Then each definition is given its exported
    id _ retained when free, allocated otherwise _ in payload order, and finally
    every fragment's declared references are re-pointed through the resulting map.
    The preserved root fragment itself is rewritten by the writer through the same
    map.

    `preserved` is the plan's `resolve_preserved_content` result, so its own
    problems (more than one root alternative, an unreadable snapshot) travel with
    these. A dataset with no imported content returns nothing, with no problems.
    """
    if preserved is not None:
        problems_from_resolution = list(preserved.problems)
    else:
        problems_from_resolution = []
    if not history:
        return [], {
            reference_integrity.KIND_PERSON: {},
            reference_integrity.KIND_ORGANIZATION: {},
        }, problems_from_resolution
    definitions = history.get("definitions") or []
    source_index = reference_integrity.index_definitions(
        (entry.get("object_id"), entry.get("object_class")) for entry in definitions
    )
    problems: list = list(problems_from_resolution)
    for object_id in reference_integrity.duplicate_definition_ids(source_index):
        problems.append(
            {
                "location": f"source definitions {object_id!r}",
                "message": f"The imported record defines more than one object with the id "
                f"{object_id!r}, so its history cannot say which one it refers to. "
                "Re-import a corrected source record.",
            }
        )
    for ref in provenance.exported_references(history):
        status = reference_integrity.resolve_reference(
            source_index, ref["object_id"], ref["object_class"]
        )
        if status == reference_integrity.RESOLVED:
            continue
        if status == reference_integrity.EMPTY:
            # A PRESENT reference with an empty id is not an absent one: the
            # element names nobody, and no current person may stand in for it.
            problems.append(
                {
                    "location": f"{ref['scope']}: {ref['location']}",
                    "message": "Imported submission information carries a reference with "
                    "no object_id, so the export cannot say who it names. Re-import the "
                    "original XML.",
                }
            )
            continue
        problems.append(
            {
                "location": f"{ref['scope']}: {ref['location']}",
                "message": f"Imported submission information refers to "
                f"{ref['object_class'].lower()} {ref['object_id']!r}, whose definition this "
                "dataset does not carry"
                + {
                    reference_integrity.MISSING: "",
                    reference_integrity.AMBIGUOUS: " once (it is defined more than once)",
                    reference_integrity.WRONG_CLASS: " as that kind of object",
                }[status]
                + ". Re-import the original XML so the definition is preserved with it; "
                "the current, edited people are never used in its place.",
            }
        )

    # Exported ids: retained when nothing emitted already uses the source id,
    # otherwise the next free generated id of that kind. Deterministic: payload
    # order and the allocator's reservation decide everything.
    source_id_map: dict = {
        reference_integrity.KIND_PERSON: {},
        reference_integrity.KIND_ORGANIZATION: {},
    }
    duplicates = set(reference_integrity.duplicate_definition_ids(source_index))
    planned: list = []
    for entry in definitions:
        kind = entry.get("object_class")
        source_id = _text_of(entry.get("object_id"))
        if kind not in _FROZEN_PREFIX:
            continue
        if not source_id:
            problems.append(
                {
                    "location": f"source {kind.lower()} definition",
                    "message": f"An imported {kind.lower()} definition that history needs has "
                    "no object_id, so it cannot be referenced in the archival copy.",
                }
            )
            continue
        if source_id in duplicates:
            # Reported above; no single exported id can stand for two records.
            continue
        exported = source_id if allocator.reserve(source_id) else allocator.allocate(
            _FROZEN_PREFIX[kind]
        )
        source_id_map[kind][source_id] = exported
        planned.append((kind, source_id, exported, entry.get("xml")))

    frozen = []
    for kind, source_id, exported, xml in planned:
        if kind == reference_integrity.KIND_PERSON:
            xml = provenance.rewrite_references(
                xml, provenance.PERSON_DEFINITION_REFERENCES, source_id_map
            )
        frozen.append(
            {
                "object_class": kind,
                "source_id": source_id,
                "object_id": exported,
                "xml": provenance.retag_definition(xml, exported),
            }
        )
    return frozen, source_id_map, problems


# The three places a live organization reference comes from, and the shape of a
# candidate's `location`:
#
#   ("affiliation", person_object_id, affiliation_position)
#   ("data_provider",)
#   ("organization_contact",)
#
# `org_references` keeps the affiliation form the person writer already uses
# (`(person_id, position)`); the two dataset-level relationships are handed to
# their writers through `plan["organization_relations"]`.
LOCATION_AFFILIATION = "affiliation"
LOCATION_DATA_PROVIDER = organization_fields.DATA_PROVIDER
LOCATION_ORGANIZATION_CONTACT = organization_fields.ORGANIZATION_CONTACT

# What a planning conflict is about. `identifier` is pass 1's long-standing
# unmergeable-organization finding (its payload keys are unchanged); an
# `orphan_annotation` is reference role/comment text on a row that names no
# organization at all, so the text would have no target.
CONFLICT_IDENTIFIER = "identifier"
CONFLICT_ORPHAN_ANNOTATION = "orphan_annotation"


def affiliation_candidates(people: list) -> list[dict]:
    """One planning candidate per affiliation row, in People-registry then
    affiliation order.

    Each is `{"location", "row", "explicit"}`: the row NORMALIZED once here (so
    nothing downstream sees a legacy `ror_uri` key or an unstripped value), and
    `explicit` True for a row the importer marked, which is what keeps a
    deliberately sparse imported definition (`<organization><name/></organization>`)
    apart from an untouched blank editor row.
    """
    out: list[dict] = []
    for person in people or []:
        person_id = _text_of(person.get("object_id"))
        for position, affiliation in enumerate(person.get("affiliations") or []):
            row = organization_fields.normalize_organization_row(affiliation)
            out.append(
                {
                    "location": (LOCATION_AFFILIATION, person_id, position),
                    "row": row,
                    "explicit": organization_fields.is_imported(row),
                }
            )
    return out


def organization_candidates(document: dict) -> list[dict]:
    """Every LIVE organization reference the document currently holds, in export
    order: the affiliations, then the dataset-level provider and organizational
    contact.

    Derived from the effective document each time it is asked for; nothing here
    stores a second copy of a row. A dataset-level relationship contributes a
    candidate only while it is explicitly active
    (`organization_fields.resolve_relation`), so retained fields behind an
    explicit "Not specified" never become an organization, and its problems are
    reported by the validator through the same resolver.
    """
    document = document or {}
    candidates = affiliation_candidates(document.get("people") or [])
    citation = document.get("citation") or {}
    for prefix in organization_fields.RELATION_PREFIXES:
        relation = organization_fields.resolve_relation(citation, prefix)
        if relation.active:
            # An explicitly active relationship is written even when its
            # definition is sparse: the user asked for the relationship, and a
            # missing name is the ordinary advisory finding, not a reason to drop it.
            candidates.append({"location": (prefix,), "row": relation.row, "explicit": True})
    return candidates


def _definition_group(candidate: dict) -> dict:
    """A fresh group for `candidate`'s definition: its first-seen spellings, plus
    the identifiers seen under it."""
    row = candidate["row"]
    name_key, description_key, _identifier = organization_fields.definition_key(row)
    return {
        "name": row[organization_fields.NAME],
        "description": row[organization_fields.DESCRIPTION],
        "name_key": name_key,
        "description_key": description_key,
        # identifier key -> (original value, original type), first spelling kept.
        "identifiers": {},
        "conflict": False,
    }


def _prepare_organization_groups(candidates: list) -> tuple[list, dict, list]:
    """First pass of `plan_organizations`: the DEFINITION groups the candidates
    imply, so a grouping decision never depends on whether an incomplete row is
    traversed before a complete one.

    A group is one distinct definition: the same normalized NAME and the same
    normalized DESCRIPTION. `identifiers` holds every distinct identifier key seen
    under it with its first original spelling, so a second, different identifier
    (a different value, or the same value under a different `pid_type`) is visible
    as a conflict here instead of being merged away later, and `conflict` stays
    True for the whole group, which keeps it out of identifier-only resolution.

    Returns `(rows, groups, conflicts)` where `rows` is one
    `(candidate, group_key_or_None, conflicted)` entry per candidate in the given
    order; a `conflicted` row is reported and gets no definition and no reference.
    """
    rows: list = []
    groups: dict = {}
    conflicts: list = []

    for candidate in candidates or []:
        row = candidate["row"]
        name_key, description_key, identifier = organization_fields.definition_key(row)
        conflicted = False
        group_key = None

        if name_key:
            group_key = ("named", name_key, description_key)
            group = groups.get(group_key)
            if group is None:
                group = groups[group_key] = _definition_group(candidate)
            if identifier != ("", "") and identifier not in group["identifiers"]:
                if group["identifiers"]:
                    first_key = next(iter(group["identifiers"]))
                    first_value, first_type = group["identifiers"][first_key]
                    conflicts.append(
                        {
                            "kind": CONFLICT_IDENTIFIER,
                            "location": candidate["location"],
                            "person_id": _conflict_person_id(candidate["location"]),
                            "name": row[organization_fields.NAME],
                            # `ror`/`other_ror` are the long-standing payload keys
                            # the validator's message reads; they carry whatever
                            # identifier disagreed, ROR or not.
                            "ror": row[organization_fields.IDENTIFIER_VALUE],
                            "other_ror": first_value,
                            "identifier_type": row[organization_fields.IDENTIFIER_TYPE],
                            "other_identifier_type": first_type,
                        }
                    )
                    group["conflict"] = True
                    conflicted = True
                else:
                    # The same organization, named twice, identified once.
                    group["identifiers"][identifier] = (
                        row[organization_fields.IDENTIFIER_VALUE],
                        row[organization_fields.IDENTIFIER_TYPE],
                    )

        rows.append((candidate, group_key, conflicted))

    return rows, groups, conflicts


def _organization_entry(group: dict, allocator: "IdAllocator") -> dict:
    """One `<organizations>` entry for a prepared group, carrying the group's
    complete values even when its FIRST reference was a row that omitted the name,
    the identifier or the description.

    `ror`/`ror_key` are kept as DERIVED compatibility values for a ROR identifier
    only: they are not a second, independent identifier, and a non-ROR identifier
    leaves them empty rather than being presented as a ROR.
    """
    identifier_key = next(iter(group["identifiers"]), ("", ""))
    value, kind = group["identifiers"].get(identifier_key, ("", ""))
    is_ror = organization_fields.is_ror_type(kind)
    return {
        "object_id": allocator.allocate(ORG_ID_PREFIX),
        "name": group["name"],
        "description": group["description"],
        "identifier_value": value,
        "identifier_type": kind,
        "name_key": group["name_key"],
        "description_key": group["description_key"],
        "identifier_key": identifier_key,
        "ror": value if is_ror else "",
        "ror_key": identifier_key[1] if is_ror else "",
    }


def _conflict_person_id(location: tuple) -> str:
    """The investigator a conflict belongs to, or "" for a dataset-level
    relationship (kept so the long-standing conflict payload shape is unchanged)."""
    return location[1] if location and location[0] == LOCATION_AFFILIATION else ""


def plan_organizations(
    candidates: list, allocator: "IdAllocator | None" = None
) -> tuple[list[dict], dict, list[dict]]:
    """Derive the `<organizations>` collection from every live candidate.

    ONE planner for all three usages (affiliations, `<data_provider>`,
    `<dataset_contact><organization>`), so the same organization referenced from
    two of them is defined once and every reference resolves.

    Returns `(entries, references, conflicts)`:

    - `entries`  one dict per distinct organization, in first-appearance order,
                 each with a deterministic `object_id` from the shared allocator.
    - `references` `{location: org_object_id}` for every candidate that resolved.
    - `conflicts` what could NOT be planned safely; the caller reports it and
                 refuses to export rather than picking a value. Each carries a
                 `kind` and its `location`.

    Grouping is conservative and driven by the DEFINITION, never by an identifier
    alone:

    1. rows with the same normalized name AND description share one definition,
       identified by the single distinct identifier of that group (rows of it that
       omit the identifier included);
    2. different populated names stay SEPARATE definitions even when their
       identifier matches _ an institution's ROR is shared by its institutes;
    3. different DESCRIPTIONS also stay separate, and a blank description is never
       filled in from another row: a description is content, not an id;
    4. the same name and description with two DIFFERENT identifiers is a conflict,
       never a merge (a different value, or the same value under another
       `pid_type`);
    5. a row with no name joins a named definition only when its identifier
       resolves to exactly ONE non-conflicting group WITH THE SAME description
       (so a blank description resolves only against a blank one, and an equal
       populated description matches without either being rewritten); with none
       or several compatible candidates it stays its own definition, which the
       existing missing-name check reports. Ambiguity never picks the first.
    6. reference role/comment never split a definition: they belong to the
       reference, and two references to one organization may differ.

    A row with no definition content at all is the form engine's placeholder and
    is skipped, UNLESS the candidate is explicit (an imported definition, or an
    active dataset-level relationship). A skipped row carrying reference
    annotations is reported: the text would have no target.

    No fuzzy name matching, ever, and a department's name is never replaced by its
    parent institution's.
    """
    # Callers inside an export always pass the document's shared allocator; a
    # bare call (a caller with candidates and no document) gets a private one.
    allocator = allocator if allocator is not None else IdAllocator()

    rows, groups, conflicts = _prepare_organization_groups(candidates)

    # Candidates for an identifier-only row. Several NAMES may legitimately share
    # one identifier, so this is a list per identifier key rather than a
    # first-wins entry, and a conflicting group resolves nothing.
    groups_by_identifier: dict = {}
    for group_key, group in groups.items():
        if group["conflict"] or len(group["identifiers"]) != 1:
            continue
        identifier = next(iter(group["identifiers"]))
        groups_by_identifier.setdefault(identifier, []).append(group_key)

    entries: list[dict] = []
    references: dict = {}
    emitted: dict = {}
    identifier_only: dict = {}

    for candidate, group_key, conflicted in rows:
        if conflicted:
            # An unmergeable organization is reported, not invented: the row gets
            # no definition and no reference, and `conflicts` blocks the export.
            continue
        row = candidate["row"]
        location = candidate["location"]
        _name_key, description_key, identifier = organization_fields.definition_key(row)

        if group_key is None:
            if not organization_fields.has_definition_content(row) and not candidate.get(
                "explicit"
            ):
                if organization_fields.has_annotations(row):
                    conflicts.append(
                        {
                            "kind": CONFLICT_ORPHAN_ANNOTATION,
                            "location": location,
                            "person_id": _conflict_person_id(location),
                            "name": "",
                            "ror": "",
                            "other_ror": "",
                        }
                    )
                # A whitespace-only placeholder row: no organization, no
                # reference, nothing reported.
                continue
            if identifier != ("", ""):
                # Only groups whose DESCRIPTION matches this row can resolve it:
                # joining a group with a different description would either fill
                # this row's blank description in from another row or silently
                # replace its own text. A blank description matches only blank.
                targets = [
                    key
                    for key in groups_by_identifier.get(identifier, [])
                    if groups[key]["description_key"] == description_key
                ]
                if len(targets) == 1:
                    group_key = targets[0]
                else:
                    # Zero or several COMPATIBLE named definitions carry this
                    # identifier: nothing here chooses between them or invents a
                    # name. Rows that share the identifier AND the description
                    # share this definition; they never merge the named ones
                    # together.
                    group_key = ("identifier_only", identifier, description_key)
                    groups.setdefault(group_key, _definition_group(candidate))
                    groups[group_key]["identifiers"].setdefault(
                        identifier,
                        (
                            row[organization_fields.IDENTIFIER_VALUE],
                            row[organization_fields.IDENTIFIER_TYPE],
                        ),
                    )
            else:
                # Explicit but with nothing to identify it by (an imported
                # `<organization><name/></organization>`, or an active provider
                # with no content yet): its own definition, per reference. Two
                # such rows are not merged _ there is nothing to merge them on.
                group_key = ("location", location)
                groups.setdefault(group_key, _definition_group(candidate))

        entry = emitted.get(group_key)
        if entry is None:
            entry = _organization_entry(groups[group_key], allocator)
            emitted[group_key] = entry
            entries.append(entry)

        references[location] = entry["object_id"]

    return entries, references, conflicts


def build_organizations(
    people: list, allocator: "IdAllocator | None" = None
) -> tuple[list[dict], dict, list[dict]]:
    """The affiliation-only view of `plan_organizations`, kept for callers that
    have people and nothing else.

    Same implementation, same rules, same allocator contract; the references come
    back in the long-standing affiliation form
    `{(person_object_id, affiliation_position): org_object_id}`.

    `allocator` is the export's shared `IdAllocator`, so a generated organization
    id never collides with a retained one. Called without it, one is built from
    the people's own ids, the SAME reservation the serializer uses, so both sides
    see identical ids.
    """
    if allocator is None:
        allocator = IdAllocator(
            _text_of(person.get("object_id")) for person in people or []
        )
    entries, references, conflicts = plan_organizations(
        affiliation_candidates(people), allocator
    )
    return entries, affiliation_references(references), conflicts


def affiliation_references(references: dict) -> dict:
    """The `{(person_id, position): org_id}` map the person writer consumes, from
    a planner result keyed by location."""
    return {
        location[1:]: object_id
        for location, object_id in (references or {}).items()
        if location and location[0] == LOCATION_AFFILIATION
    }


# ---------------------------------------------------------------------------
# Dataset Information
# ---------------------------------------------------------------------------
# dataset_base_fields, in the schema's own sequence. Split where a wrapper or a
# repeatable block has to be interleaved.
_CITATION_TITLE_BLOCK = (
    ("dataset_title", "dataset_title"),
    ("dataset_description", "dataset_description"),
    ("dataset_purpose", "dataset_purpose"),
    ("data_license", "data_license"),
    ("fair_use_request", "fair_use_request"),
    ("dataset_type", "dataset_type"),
    ("dataset_data_type", "dataset_data_type"),
)
# <dataset_observation_types> sits between <dataset_data_type> and <mcdr>, so the
# classification block is written in two halves with the repeatable list in
# between. It is the DATASET's own observation type and is never derived from the
# variables' `<observation_type>` elements.
_CITATION_MCDR_BLOCK = (("mcdr", "mcdr"),)
_DATA_COVERAGE = (
    ("data_coverage.temporal_extents.start_date", "data_coverage/temporal_extents/start_date"),
    ("data_coverage.temporal_extents.end_date", "data_coverage/temporal_extents/end_date"),
    (
        "data_coverage.geospatial_extents.bounds.western_bound",
        "data_coverage/geospatial_extents/bounds/western_bound",
    ),
    (
        "data_coverage.geospatial_extents.bounds.eastern_bound",
        "data_coverage/geospatial_extents/bounds/eastern_bound",
    ),
    (
        "data_coverage.geospatial_extents.bounds.northern_bound",
        "data_coverage/geospatial_extents/bounds/northern_bound",
    ),
    (
        "data_coverage.geospatial_extents.bounds.southern_bound",
        "data_coverage/geospatial_extents/bounds/southern_bound",
    ),
)
_CITATION_TAIL = (
    ("default_qc_flagging_scheme.description", "default_qc_flagging_scheme/description"),
    ("default_missing_value_indicator", "default_missing_value_indicator"),
    ("supplemental_information", "supplemental_information"),
)
# <gridded_product> is a root-level SPECIALIZED section, so these values are read
# from the Special Sections snapshot, never from the citation one. Table order is
# the XSD's child order: longitudinal, latitudinal, vertical, temporal.
_GRIDDED_PRODUCT = tuple(
    (f"gridded_product.grid_resolution.{name}", f"grid_resolution/{name}")
    for name in (
        "longitudinal_resolution",
        "latitudinal_resolution",
        "vertical_resolution",
        "temporal_resolution",
    )
)
GRIDDED_PRODUCT_KEYS = tuple(key for key, _path in _GRIDDED_PRODUCT)

# The repeatable identifier lists are `import_service.IDENTIFIER_ARRAYS`, the
# one mapping both directions share. The dataset-level observation types use
# the same (array path, container tag, item tag, child key) shape.
_DATASET_OBSERVATION_TYPES = (
    "dataset_observation_types",
    "dataset_observation_types",
    "observation_type",
    "observation_type",
)
# `platform`, in schema order. <identifier> carries its scheme in a `type`
# ATTRIBUTE (typed_identifier), held by the row's `identifier_type` leaf and
# written only when supplied _ never guessed, and distinct from <type>.
_PLATFORM_FIELDS = (
    ("name", "name"),
    ("identifier", "identifier"),
    ("type", "type"),
    ("owner", "owner"),
    ("country.term", "country/term"),
)
# funding_source. NOTE: `funding_agency` has only <name> and <country> in the
# confirmed schema, and the finalized example comments its <uri> out, so the
# editor's funding-agency URI has no confirmed target and is not written.
_FUNDING_FIELDS = (
    ("funding_agency.name", "funding_agency/name"),
    ("funding_agency.country.term", "funding_agency/country/term"),
    ("project_title", "project_title"),
    ("project_identifier", "project_identifier"),
    ("project_duration.start_date", "project_duration/start_date"),
    ("project_duration.end_date", "project_duration/end_date"),
)
_RESEARCH_PROJECT_FIELDS = (
    ("title", "title"),
    ("description", "description"),
    ("url", "url"),
)
# `<geographic_names><name>` and a variable's `<standard_name>` are both
# vocabulary_item_reference, so both write the one shared
# `import_service.VOCABULARY_ITEM_FIELDS` table (<uri>, <term>, <description>)
# rather than a private copy of it.


def _write_simple_list(root: ET.Element, values: dict, arrays: dict, mapping) -> None:
    """One `<container><item>text</item>…</container>` repeatable list, walked
    through the shared row helpers so the writer and the validator agree about
    which rows are real. The container is omitted when there are none."""
    path, container_tag, item_tag, child = mapping
    rows = _rows(path, values, arrays)
    if not rows:
        return
    container = ET.SubElement(root, _q(container_tag))
    for _position, _row, row in rows:
        _put(container, {}, item_tag, row.get(child))


def _write_identifier_arrays(root: ET.Element, values: dict, arrays: dict) -> None:
    for mapping in IDENTIFIER_ARRAYS:
        _write_simple_list(root, values, arrays, mapping)


def _write_citation(root: ET.Element, document: dict, plan: dict | None = None) -> None:
    """Every Dataset Information field, in dataset_base_fields order.

    `<doi>` and the root submission event (`<initial_submission>` /
    `<revision>`) are written by `_write_head`, ahead of the identifier lists,
    because the schema puts them there.

    `<project_id>` and `<experiment_id>` come FIRST here: the schema sequences
    them right after the root event (which is `_write_head`'s last element, and
    the position an archival copy's preserved `<archival_info>` is inserted at)
    and before `<archive_specific_content>` and the observation identifiers, so
    both export profiles put them in the same place.
    """
    values = document.get("citation") or {}
    arrays = document.get("citation_arrays") or {}
    cache: dict = {}

    _put_scalars(root, cache, values, ROOT_CONTEXT_ID_FIELDS)
    _write_identifier_arrays(root, values, arrays)
    _write_relationships(root, document, plan or {})
    _put_scalars(root, cache, values, _CITATION_TITLE_BLOCK)
    _write_simple_list(root, values, arrays, _DATASET_OBSERVATION_TYPES)
    _put_scalars(root, cache, values, _CITATION_MCDR_BLOCK)

    coverage_cache: dict = {}
    coverage = ET.Element(_q("data_coverage"))
    for key, xml_path in _DATA_COVERAGE:
        _, _, relative = xml_path.partition("/")
        # The four bounds are longitude_180 / latitude, both xs:decimal; the two
        # dates are xs:date and stay plain text.
        value = _decimal_text(values.get(key)) if key.endswith("_bound") else values.get(key)
        _put(coverage, coverage_cache, relative, value)
    # depth_m pins units="meters"; the element cannot carry any other unit.
    _put(
        coverage,
        coverage_cache,
        "depth_extents/min_depth",
        _decimal_text(values.get("data_coverage.depth_extents.min_depth")),
        {"units": UNITS_METERS},
    )
    _put(
        coverage,
        coverage_cache,
        "depth_extents/max_depth",
        _decimal_text(values.get("data_coverage.depth_extents.max_depth")),
        {"units": UNITS_METERS},
    )
    _attach(root, coverage)

    rows = _rows("geographic_names", values, arrays)
    if rows:
        container = ET.SubElement(root, _q("geographic_names"))
        for _position, _row, row in rows:
            name = ET.SubElement(container, _q("name"))
            _put_scalars(name, {}, row, VOCABULARY_ITEM_FIELDS)

    rows = _rows("sections", values, arrays)
    if rows:
        container = ET.SubElement(root, _q("sections"))
        for _position, _row, row in rows:
            _put(container, {}, "section", row.get("section"))

    # <platforms> is an unbounded CHOICE of bare <platform_type> and full
    # <platform> entries; the editor keeps the two kinds as separate lists and
    # they share this one container. Type-only entries are written first; the
    # schema does not constrain their interleaving.
    type_rows = _rows("platform_types", values, arrays)
    rows = _rows("platforms", values, arrays)
    if type_rows or rows:
        container = ET.SubElement(root, _q("platforms"))
        for _position, _row, row in type_rows:
            _put(container, {}, "platform_type", row.get("term"))
        for _position, _row, row in rows:
            # A `platform` requires name, identifier and type; a partially filled
            # row keeps what it has and carries the empty required elements, so
            # nothing entered is dropped.
            platform = ET.SubElement(container, _q("platform"))
            scheme = _text_of(row.get("identifier_type"))
            _put_scalars(
                platform,
                {},
                row,
                _PLATFORM_FIELDS,
                required=("name", "identifier", "type"),
                attrs={"identifier": {"type": scheme}} if scheme else None,
            )

    rows = _rows("funding_source", values, arrays)
    if rows:
        container = ET.SubElement(root, _q("funding"))
        for _position, _row, row in rows:
            source = ET.SubElement(container, _q("funding_source"))
            # funding_agency, and its <name>, are required inside a funding_source.
            _put_scalars(source, {}, row, _FUNDING_FIELDS, required=("funding_agency.name",))

    rows = _rows("research_projects", values, arrays)
    if rows:
        container = ET.SubElement(root, _q("research_projects"))
        for _position, _row, row in rows:
            # research_project's repeated child is <project>, not <research_project>.
            project = ET.SubElement(container, _q("project"))
            # research_project order: title, (organization), description, url.
            _put_scalars(project, {}, row, _RESEARCH_PROJECT_FIELDS, required=("title",))

    # <publication> is reference_or_description. Which arm each row writes, and
    # which components the reference arm holds, is decided ONCE by
    # `reference_fields.resolve_from_values` - the same call the export preflight
    # makes - so the writer never picks a branch, drops a component, or reorders
    # one. Resolved before the container is created, so a form whose only
    # publication rows are placeholders writes no empty <publications> wrapper.
    resolved_publications = []
    for _position, row_id, _row in _rows("publications", values, arrays):
        resolved = resolve_publication_row(row_id, values, arrays)
        if resolved.problems:
            raise ValueError(
                "unrepresentable publication; export preflight should have blocked"
            )
        if not resolved.is_placeholder:
            resolved_publications.append(resolved)
    if resolved_publications:
        container = ET.SubElement(root, _q("publications"))
        for resolved in resolved_publications:
            publication = ET.SubElement(container, _q("publication"))
            if resolved.kind == reference_fields.KIND_DESCRIPTION:
                # The arm's one element, written even when an imported <description/>
                # was empty: the choice has to be satisfied by something.
                _put(publication, {}, "description", resolved.description, required=True)
                continue
            reference = ET.SubElement(publication, _q("reference"))
            for part in resolved.parts:
                _write_reference_part(reference, part)

    rows = _rows("related_datasets", values, arrays)
    if rows:
        container = ET.SubElement(root, _q("related_datasets"))
        for _position, _row, row in rows:
            # described_uri: a REQUIRED <uri> then an optional <description>, so a
            # row that only carries a description still writes the empty <uri>
            # rather than losing the description with it.
            dataset = ET.SubElement(container, _q("dataset"))
            _put(dataset, {}, "uri", row.get("doi"), required=True)
            _put(dataset, {}, "description", row.get("description"))

    _put_scalars(root, cache, values, _CITATION_TAIL)

    rows = _rows("keywords", values, arrays)
    if rows:
        container = ET.SubElement(root, _q("keywords"))
        for _position, _row, row in rows:
            _put(container, {}, "keyword", row.get("keyword"))


def resolve_publication_row(row_id, values: dict, arrays: dict):
    """One publication row of `values`, resolved through the shared reader.

    Public because `shared/validation.py` calls it for the export preflight: one
    function decides a row's arm, its components and its problems for the review,
    the preflight and the writer, so they cannot disagree.

    The component array's rows are discovered with the SAME `row_ids_for` every
    other repeatable group is walked with, at the row's own concrete nested path,
    so a nested row structure (an explicitly emptied component list included) is
    honoured here exactly as the editor and the validator see it. Blank component
    rows are left to the resolver, which treats a row with nothing but a chosen
    type as the placeholder it is.
    """
    row_path = f"publications.{row_id}"
    parts_path = f"{row_path}.{reference_fields.PARTS_PATH}"
    return reference_fields.resolve_from_values(
        values, row_path, assembler.row_ids_for(parts_path, values, arrays)
    )


def _write_reference_part(reference: ET.Element, part) -> None:
    """One occurrence of the `general_reference` choice, as its own element(s).

    A fresh `{}` cache per `_put`, and a SubElement per component: a second
    `<doi>` or `<citation>` must be a second element, never a reused one whose
    text gets overwritten (which is exactly what a shared `_branch` cache would
    do). A named component writes its structurally required `<name>` even when the
    text is empty, then its optional `<description>`.

    An IMPORTED component is written even when its text is empty: the source
    really carried `<doi/>`, and dropping it would change the choice's contents
    and the position of everything after it. A component the user merely left
    blank is not kept by the resolver and never reaches here.
    """
    if part.kind == reference_fields.PART_NAMED:
        _put(reference, {}, reference_fields.NAME, part.name, required=True)
        _put(reference, {}, reference_fields.DESCRIPTION, part.description)
        return
    _put(reference, {}, part.kind, part.value, required=bool(part.imported))


# ---------------------------------------------------------------------------
# Document head and document-level person relationships
# ---------------------------------------------------------------------------
def _write_head(root: ET.Element, document: dict) -> None:
    """`<document_metadata>` and `<doi>`.

    `<document_metadata>` describes THIS generated document: its date comes from
    the export's own policy (the caller-supplied `document_date`), and the source
    record's `<document_source>` / `<comment>` are never copied onto it, in
    either profile _ they describe the original producer and are retained as
    imported context only (see shared/provenance.py). No producer organization
    is invented when none is configured.

    NO root event is written here. The archive owns submission information: the
    imported root alternative (archive history, or an imported initial submission
    or revision) is inserted at this position by the final assembly step, from its
    preserved snapshot, and a record that was imported with none carries none _
    `document_date` above is the GENERATED document's date and is never used as a
    submission or revision date.
    """
    document_date = document.get("document_date")
    if not _blank(document_date):
        _put(root, {}, "document_metadata/document_date", document_date)

    _put(root, {}, "doi", (document.get("citation") or {}).get("doi"))


CONTACT_NONE = ""
CONTACT_PERSON = "person"
CONTACT_ORGANIZATION = "organization"


class ContactResolution(NamedTuple):
    """Which arm of `<dataset_contact>` the record names.

    `kind` is `CONTACT_PERSON`, `CONTACT_ORGANIZATION` or `CONTACT_NONE`;
    `person` is the investigator for the person arm and `row` the normalized
    organization row for the organization arm. `problems`
    (`[{"scope", "field_path", "message"}, …]`) is non-empty when the record
    names more than one contact: the schema allows exactly one, so it is reported
    and refused rather than resolved by picking an arm.
    """

    kind: str
    person: dict | None
    row: dict | None
    problems: tuple


def resolve_dataset_contact(document: dict) -> ContactResolution:
    """The ONE dataset-contact decision, shared by the writer and the preflight.

    The person arm is an investigator holding `ROLE_POINT_OF_CONTACT` (pass 3's
    `dataset_contact_role` / `dataset_contact_comment` are that person's own
    annotations); the organization arm is the Dataset Information
    `organization_contact` relationship while it is explicitly active. Two people
    with the role, or a person and an active organization, are both conflicts _
    nothing here chooses, and annotations never move between the arms.
    """
    document = document or {}
    people = document.get("people") or []
    contacts = _people_with_role(people, ROLE_POINT_OF_CONTACT)
    relation = organization_fields.resolve_relation(
        document.get("citation") or {}, organization_fields.ORGANIZATION_CONTACT
    )
    problems: list = []
    if len(contacts) > 1:
        names = ", ".join(person_display_name(person) for person in contacts)
        problems.append(
            {
                "scope": "people",
                "field_path": None,
                "message": f"The exported record can name one Point of Contact, but "
                f"{len(contacts)} people have that role ({names}). Leave the role on one "
                "person.",
            }
        )
    if contacts and relation.active:
        problems.append(
            {
                "scope": "citation",
                "field_path": organization_fields.mode_path(
                    organization_fields.ORGANIZATION_CONTACT
                ),
                "message": "The dataset contact can be one person or one organization, and "
                "this record names both. Clear the Point of Contact role, or set the "
                "organization contact to Not specified.",
            }
        )
    if problems:
        return ContactResolution(CONTACT_NONE, None, None, tuple(problems))
    if contacts:
        return ContactResolution(CONTACT_PERSON, contacts[0], None, ())
    if relation.active:
        return ContactResolution(CONTACT_ORGANIZATION, None, relation.row, ())
    return ContactResolution(CONTACT_NONE, None, None, ())


def _write_relationships(root: ET.Element, document: dict, plan: dict) -> None:
    """`<dataset_contact>`, `<data_provider>` and `<cited_authors>`, in schema
    order.

    The contact is `resolve_dataset_contact`'s decision, the same one the preflight
    reported, so the writer never picks between a person and an organization. Its
    person arm carries that person's own annotation fields; its organization arm
    and the provider are references into the planned `<organizations>` collection
    (`plan["organization_relations"]`), with each reference's own role/comment.

    Author membership and ORDER come from the canonical cited-author list only;
    the People list's order is never consulted, and `Author` is never written as a
    plain `<person><role>` in its place (the finalized `person_definition` has no
    `<role>` child at all). The Data Submitter relationship is written by
    NOT written at all: the archive owns submission information, so a preserved
    root event carries its own `<submitted_by>` from its snapshot and the Data
    Submitter role is local workflow information only.
    """
    relations = (plan or {}).get("organization_relations") or {}

    contact = resolve_dataset_contact(document)
    if contact.problems:
        raise ValueError("ambiguous dataset contact; export preflight should have blocked")
    if contact.kind == CONTACT_PERSON:
        # dataset_contact is a choice of exactly one person or organization. The
        # contextual role SELECTS the person; the reference's optional <role> and
        # <comment> are that person's own annotation fields, so they are never
        # overwritten with the role name and never move to another person when the
        # contact changes. No selected contact means no element at all, whatever
        # annotations an unselected person still holds.
        container = ET.SubElement(root, _q("dataset_contact"))
        _person_reference(
            container,
            "person",
            _text_of(contact.person.get("object_id")),
            _text_of(contact.person.get("dataset_contact_role")),
            _text_of(contact.person.get("dataset_contact_comment")),
        )
    elif contact.kind == CONTACT_ORGANIZATION:
        reference = relations.get(organization_fields.ORGANIZATION_CONTACT)
        if reference:
            container = ET.SubElement(root, _q("dataset_contact"))
            _organization_reference(
                container,
                "organization",
                reference["object_id"],
                reference["role"],
                reference["comment"],
            )

    provider = relations.get(organization_fields.DATA_PROVIDER)
    if provider:
        _organization_reference(
            root,
            "data_provider",
            provider["object_id"],
            provider["role"],
            provider["comment"],
        )

    authors = document.get("cited_authors") or []
    if authors:
        container = ET.SubElement(root, _q("cited_authors"))
        for position, ref in enumerate(authors):
            _person_reference(
                container,
                "author",
                _text_of(ref.get("object_id")),
                _text_of(ref.get("role")) or ROLE_AUTHOR,
                _text_of(ref.get("comment")),
                index=cited_author_index(position),
            )


# ---------------------------------------------------------------------------
# People and organizations collections
# ---------------------------------------------------------------------------
_ADDRESS_FIELDS = (
    ("city", "city"),
    ("state", "administrative_area"),
    ("zip", "postal_code"),
    ("country", "country"),
)


def _write_people(root: ET.Element, people: list, org_references: dict) -> None:
    """The canonical `<people>` collection (`person_collection`): one `<person>`
    per registry entry, in registry order, each keyed by its stable `object_id`
    so every reference above resolves.

    `person_definition` order: identifier*, name, organization*, contact_info,
    url/link. Always emitted, even empty, since the collection is a required
    structural wrapper.
    """
    container = ET.SubElement(root, _q("people"))
    for person in people:
        person_id = _text_of(person.get("object_id"))
        el = ET.SubElement(
            container,
            _q("person"),
            {"object_class": "Person", "object_id": person_id},
        )

        for rid in person.get("researcher_ids") or []:
            value = _text_of((rid or {}).get("value"))
            if not value:
                continue
            scheme = _text_of((rid or {}).get("type"))
            identifier = ET.SubElement(
                el, _q("identifier"), {"pid_type": scheme} if scheme else {}
            )
            identifier.text = value

        # person_name is structured: <first>, <middle>, <last>, <suffix>, in that
        # order. Nothing is written when the person has none of them.
        name = ET.Element(_q("name"))
        _put(name, {}, "first", person.get("first_name"))
        _put(name, {}, "middle", person.get("middle"))
        _put(name, {}, "last", person.get("last_name"))
        _put(name, {}, "suffix", person.get("suffix"))
        _attach(el, name)

        # Affiliations become REFERENCES into the generated <organizations>
        # collection, which is what the schema's organization_ref requires.
        for position, affiliation in enumerate(person.get("affiliations") or []):
            org_id = org_references.get((person_id, position))
            if not org_id:
                continue
            # The affiliation's own optional role/comment: this reference's
            # annotation, not the organization's, so two people affiliated with
            # one organization keep their own text.
            row = organization_fields.normalize_organization_row(affiliation)
            _organization_reference(
                el,
                "organization",
                org_id,
                row[organization_fields.ROLE],
                row[organization_fields.COMMENT],
            )

        contact = ET.Element(_q("contact_info"))
        contact_cache: dict = {}
        # `delivery_address` is ONE free-text block that "should preserve
        # formatting", so a second address line is kept as a second line rather
        # than dropped or silently merged into the first.
        lines = [_text_of(person.get("address1")), _text_of(person.get("address2"))]
        delivery = "\n".join(x for x in lines if x)
        # <address> is optional, but once ANY part of it is entered the schema
        # requires delivery_address, city and country together (administrative
        # area and postal code stay optional). Presence is decided from the
        # person's own values first, so an untouched address stays absent
        # entirely rather than appearing as three empty elements.
        has_address = bool(delivery) or _has_any(person, [key for key, _tag in _ADDRESS_FIELDS])
        _put(
            contact,
            contact_cache,
            "address/delivery_address",
            delivery,
            required=has_address,
        )
        for key, tag in _ADDRESS_FIELDS:
            _put(
                contact,
                contact_cache,
                f"address/{tag}",
                person.get(key),
                required=has_address and tag in ("city", "country"),
            )
        # `address/@type` is optional and has no vocabulary: written only when the
        # record actually carries one, never defaulted to "office" or anything
        # else. The attribute goes on the element the writes above created.
        address_type = _text_of(person.get("address_type"))
        address_el = contact_cache.get("address")
        if address_type and address_el is not None:
            address_el.set("type", address_type)

        phone = _text_of(person.get("phone"))
        extension = _text_of(person.get("extension"))
        if phone or extension:
            # No schema element exists for the extension on its own, so it is
            # appended to the number rather than dropped.
            _put(
                contact,
                contact_cache,
                "phone",
                f"{phone} ext. {extension}".strip() if extension else phone,
            )
        _put(contact, contact_cache, "email", person.get("email"))
        # contact_info's own optional `<link>` (a bare URI), distinct from the
        # repeatable person-level url/link choice written after it.
        _put(contact, contact_cache, "link", person.get("contact_link"))
        _attach(el, contact)

        # person_definition ends with a repeatable `<xs:choice>` of `<url>` (a
        # bare URI) and `<link>` (uri + optional name/description). One ordered
        # list drives both, so the record's own order survives and a `<url>` and
        # a `<link>` sharing a URI are BOTH written: they are different
        # structures and can carry different information. Nothing is
        # de-duplicated, and a record with no rows writes nothing.
        for row in person.get("links") or []:
            if not isinstance(row, dict):
                continue
            uri = _text_of(row.get("uri"))
            if not uri:
                continue
            if _text_of(row.get("kind")) == "link":
                # URI_reference: <uri>, then optional <name> and <description>.
                link = ET.SubElement(el, _q("link"))
                _put(link, {}, "uri", uri)
                _put(link, {}, "name", row.get("name"))
                _put(link, {}, "description", row.get("description"))
            else:
                _put(el, {}, "url", uri)


def _write_organizations(root: ET.Element, entries: list) -> None:
    """The generated `<organizations>` collection (`organization_collection`), in
    `organization_definition` order: `<identifier>`, `<name>`, `<description>`.

    The identifier is a `typed_pid`: its `pid_type` is written only when the row
    carries one, never defaulted to "ROR" _ an identifier of another authority
    keeps its own type, and an untyped one is written untyped. Always emitted,
    even empty, since the collection is a structural wrapper."""
    container = ET.SubElement(root, _q("organizations"))
    for entry in entries:
        el = ET.SubElement(container, _q("organization"), {"object_id": entry["object_id"]})
        value = _text_of(entry.get("identifier_value"))
        kind = _text_of(entry.get("identifier_type"))
        if value or kind:
            identifier = ET.SubElement(el, _q("identifier"), {"pid_type": kind} if kind else {})
            identifier.text = value
        # <name> is required in organization_definition: an identifier-only
        # affiliation that resolved to no name still writes the empty element, and
        # the validator reports the missing name against the reference it came from.
        _put(el, {}, "name", entry.get("name"), required=True)
        _put(el, {}, "description", entry.get("description"))


# ---------------------------------------------------------------------------
# Special Sections
#
# The schema allows AT MOST ONE specialized dataset type
# (physiological_response_study | field_trial | gridded_product | sediment_study),
# so `specialized_sections` reports what the record holds and the preflight
# blocks an export that would need more than one. <biological_subjects> is a
# separate top-level group and is not part of that choice.
# ---------------------------------------------------------------------------
SPECIALIZED_SECTIONS = (
    "sediment_study",
    "physiological_response_study",
    "field_trial",
    "gridded_product",
)


def specialized_sections(document: dict) -> list[str]:
    """Which specialized dataset sections currently hold data, in a fixed order.

    Shared with `shared/validation.export_preflight` so the gate and the writer
    can never disagree about what the record contains.
    """
    special = document.get("special") or {}
    values = special.get("values") or {}
    arrays = special.get("arrays") or {}

    found = []
    if _has_any(values, [key for key, _path in SEDIMENT_SCALARS]):
        found.append("sediment_study")
    prefix = "physiological_response_study."
    if _has_any(values, [f"{prefix}{key}" for key, _path in PHYSIOLOGICAL_SCALARS]):
        found.append("physiological_response_study")
    trial_keys = [
        f"field_trial.{key}"
        for key, _path in (FIELD_TRIAL_HEAD_SCALARS + FIELD_TRIAL_TAIL_SCALARS)
    ]
    if _has_any(values, trial_keys) or _rows("field_trial.permits", values, arrays):
        found.append("field_trial")
    if _has_any(values, GRIDDED_PRODUCT_KEYS):
        found.append("gridded_product")
    return found


# The Special Sections tab's own discriminator, a plain value in that tab's flat
# values dict. Declared here, next to the registry it selects from, so the
# importer, the tab's exclusivity guard, the validator and the writer all read it
# through one name and one rule.
SPECIALIZED_TYPE_KEY = "specialized_type"


class SpecializedResolution(NamedTuple):
    """What the record says its one specialized dataset section is.

    `section` is the section to write ("" for none). `conflict` names the
    sections that could not be reconciled and is empty on success; when it is
    non-empty NOTHING is written for the choice and the export preflight blocks,
    so no populated content is ever discarded to make a file come out.
    """

    section: str
    conflict: tuple


def resolve_specialized_section(document: dict) -> SpecializedResolution:
    """Reconcile the Special Sections selector with the content actually stored.

    ONE rule, shared by import, validation, the tab's switching guard and the
    writer, so none of them can disagree about which of the four mutually
    exclusive sections a record carries:

    - more than one section populated -> unresolved conflict (all data kept);
    - one populated, selector empty or agreeing -> that section;
    - one populated, selector naming a DIFFERENT one -> unresolved conflict;
    - none populated -> whatever the selector names, so a section the user chose
      but has not filled in yet is still written (incompletely) and its missing
      required fields are reported, rather than the choice silently vanishing;
    - nothing populated and nothing selected -> no specialized block at all.

    A selector value outside the registry names no section and is ignored, which
    is the same as no selection.
    """
    present = specialized_sections(document)
    values = (document.get("special") or {}).get("values") or {}
    selected = _text_of(values.get(SPECIALIZED_TYPE_KEY))
    if selected not in SPECIALIZED_SECTIONS:
        selected = ""

    if len(present) > 1:
        return SpecializedResolution("", tuple(present))
    if present:
        actual = present[0]
        if selected and selected != actual:
            return SpecializedResolution("", (selected, actual))
        return SpecializedResolution(actual, ())
    return SpecializedResolution(selected, ())


def _write_biological_subjects(root: ET.Element, values: dict, arrays: dict) -> None:
    rows = _rows("biological_subjects", values, arrays)
    if not rows:
        return
    container = ET.SubElement(root, _q("biological_subjects"))
    for _position, _row, row in rows:
        subject = ET.SubElement(container, _q("subject"))
        _put(subject, {}, "organism_description", row.get("organism_description"))
        identifier = row.get("species_identifier")
        if not _blank(identifier):
            # The taxonomic system is the identifier's `type` ATTRIBUTE
            # (typed_identifier).
            code_system = _text_of(row.get("taxonomic_code_system"))
            el = ET.SubElement(
                subject, _q("species_identifier"), {"type": code_system} if code_system else {}
            )
            el.text = _text_of(identifier)
        _put(subject, {}, "life_stage", row.get("life_stage"))
        _put(subject, {}, "collection_location", row.get("collection_location"))


def _write_specialized(root: ET.Element, document: dict, section: str) -> None:
    """The one specialized dataset section this record carries, through its own
    confirmed wrapper and child nesting."""
    special = document.get("special") or {}
    values = special.get("values") or {}
    arrays = special.get("arrays") or {}

    if section == "sediment_study":
        el = ET.SubElement(root, _q("sediment_study"))
        _put_scalars(el, {}, values, SEDIMENT_SCALARS)
        return

    if section == "physiological_response_study":
        el = ET.SubElement(root, _q("physiological_response_study"))
        _put_scalars(
            el, {}, values, PHYSIOLOGICAL_SCALARS, prefix="physiological_response_study."
        )
        return

    if section == "field_trial":
        prefix = "field_trial."
        el = ET.SubElement(root, _q("field_trial"))
        cache: dict = {}
        # `dosing_depth` is depth_m: xs:decimal with units pinned to "meters". The
        # unit rides along with the ordered table walk, at the element's own
        # schema position, rather than being patched on afterwards.
        _put_scalars(
            el,
            cache,
            values,
            FIELD_TRIAL_HEAD_SCALARS,
            prefix=prefix,
            decimals=("dosing_depth",),
            attrs={"dosing_depth": {"units": UNITS_METERS}},
        )
        permit_rows = _rows(f"{prefix}permits", values, arrays)
        if permit_rows:
            container = ET.SubElement(el, _q("permits"))
            for _position, _row, row in permit_rows:
                # permit_information: a required <number>, optional repeatable
                # <document>, then a required <permitting_authority>.
                permit = ET.SubElement(container, _q("permit"))
                _put(permit, {}, "number", row.get("number"), required=True)
                # <document> is a URI_reference: a required <uri>, then optional
                # <name> and <description>. It is written only when the row
                # actually carries a document.
                permit_cache: dict = {}
                has_document = _has_any(row, ("document.uri", "document.description"))
                if has_document:
                    _put(permit, permit_cache, "document/uri", row.get("document.uri"), required=True)
                    _put(
                        permit,
                        permit_cache,
                        "document/description",
                        row.get("document.description"),
                    )
                _put(
                    permit,
                    {},
                    "permitting_authority",
                    row.get("permitting_authority"),
                    required=True,
                )
        _put_scalars(el, cache, values, FIELD_TRIAL_TAIL_SCALARS, prefix=prefix)
        return

    if section == "gridded_product":
        # <grid_resolution> is required inside <gridded_product> and all four of
        # its children are required inside it. A partial set keeps everything the
        # user entered and writes the missing siblings empty, so a selected
        # section is never dropped whole over one blank field; `validate_document`
        # reports each missing resolution.
        el = ET.SubElement(root, _q("gridded_product"))
        _put_scalars(
            el, {}, values, _GRIDDED_PRODUCT, required=tuple(key for key, _p in _GRIDDED_PRODUCT)
        )
        return


# ---------------------------------------------------------------------------
# Instruments
#
# The finalized examples keep FULL instrument definitions inline, in their
# variable/measurement position, and still emit an empty top-level <instruments/>
# collection. Both are done here, and an inline definition is never duplicated
# into that collection.
# ---------------------------------------------------------------------------
def _next_instrument_id(allocator: IdAllocator) -> str:
    """The next inline-instrument id, from the export's ONE shared allocator, so
    it can never land on a retained id or on a generated organization id."""
    return allocator.allocate(INSTRUMENT_ID_PREFIX)


# base_instrument's two dimensioned_quantity leaves: xs:decimal with a required
# `units` attribute the editor collects alongside the value.
_INSTRUMENT_DECIMALS = INSTRUMENT_QUANTITY_FIELDS
# standard_gas: <concentration> and <uncertainty> are dimensioned_quantity;
# <manufacturer> and <batch> are plain strings.
_STANDARD_GAS_DECIMALS = STANDARD_GAS_QUANTITY_FIELDS
# Both calibration flavours' temperature element is degrees_c: xs:decimal with
# `units` FIXED to "degrees C", so the attribute is pinned rather than collected.
_PH_TEMPERATURE_KEY = CALIBRATION_PH_TEMPERATURE_SCALARS[0][0]
_CO2_TEMPERATURE_KEY = CALIBRATION_CO2_TEMPERATURE_SCALARS[0][0]
_DEGREES_C_ATTRS = {"units": UNITS_DEGREES_C}

# Which calibration flavours the schema makes MANDATORY on their instrument:
# standard_instrument and pH_instrument both declare `<calibration>` without a
# minOccurs, while co2_gas_detector's is minOccurs="0".
_CALIBRATION_REQUIRED_KINDS = ("crm", "ph")


def _build_calibration(values: dict, arrays: dict, prefix: str, kind: str) -> ET.Element:
    """One DETACHED `<calibration>`, in the flavour the instrument's type
    requires: `crm`/`standard` (generic, DIC, TA), `ph` (pH_calibration) or `co2`
    (co2_calibration). All three share the basic_calibration_info head.

    Returned rather than appended so the caller can decide whether the instrument
    exists at all before a required-but-empty calibration would make it look
    populated.
    """
    cal = ET.Element(_q("calibration"))
    cache: dict = {}
    _put_relative(cal, cache, values, CALIBRATION_HEAD_SCALARS, prefix=f"{prefix}.")

    history_path = f"{prefix}.calibration.calibration_history"
    history_rows = _rows(history_path, values, arrays)
    if history_rows:
        history = ET.SubElement(cal, _q("calibration_history"))
        for _position, _row, row in history_rows:
            entry = ET.SubElement(history, _q("calibration"))
            for name in ("date", "location", "description"):
                _put(entry, {}, name, row.get(name))

    _put_relative(cal, cache, values, CALIBRATION_CERTIFICATE_SCALARS, prefix=f"{prefix}.")

    if kind == "ph":
        standard_rows = _rows(f"{prefix}.calibration.pH_standards", values, arrays)
        if standard_rows:
            standards = ET.SubElement(cal, _q("ph_standards"))
            for _position, _row, row in standard_rows:
                # <standard><value> is xs:decimal.
                standard = ET.SubElement(standards, _q("standard"))
                _put(standard, {}, "value", _decimal_text(row.get("value")))
        # <indicator_dye_information> is REQUIRED in a pH_calibration, and so are
        # its <dye_type>, <manufacturer> and <purified>. The two strings are
        # written empty when missing; `purified` is a boolean, so an unanswered
        # one is left out rather than defaulted, and the validator reports it.
        #
        # "Required" applies only once the calibration itself is being written:
        # whether it is comes from the SOURCE values (its head, history,
        # certificate, standards, dye and temperature), so an instrument with no
        # calibration at all never acquires one through its required child.
        dye_keys = [f"{prefix}.{key}" for key, _p in CALIBRATION_PH_DYE_SCALARS]
        dye_keys.append(f"{prefix}.calibration.pH_indicator_dye.purified")
        calibration_present = bool(
            len(cal)
            or standard_rows
            or _has_any(values, dye_keys)
            or not _blank(values.get(f"{prefix}.{_PH_TEMPERATURE_KEY}"))
        )
        dye = ET.Element(_q("indicator_dye_information"))
        dye_cache: dict = {}
        dye_required = (
            "calibration.pH_indicator_dye.type",
            "calibration.pH_indicator_dye.manufacturer",
        )
        for key, xml_path in CALIBRATION_PH_DYE_SCALARS:
            # Drop "calibration/indicator_dye_information/": `dye` IS that element.
            relative = xml_path.split("/", 2)[2]
            _put(
                dye,
                dye_cache,
                relative,
                values.get(f"{prefix}.{key}"),
                required=calibration_present and key in dye_required,
            )
            if key.endswith(".manufacturer"):
                # <purified> sits between <manufacturer> and
                # <correction_for_unpurified_dye> (calibration.xsd, ph_dye_info).
                # It is a boolean ELEMENT, never an attribute.
                _put_bool(
                    dye,
                    dye_cache,
                    "purified",
                    values.get(f"{prefix}.calibration.pH_indicator_dye.purified"),
                )
        _attach(cal, dye, required=calibration_present)
        _put_relative(
            cal,
            cache,
            values,
            CALIBRATION_PH_TEMPERATURE_SCALARS,
            prefix=f"{prefix}.",
            decimals=(_PH_TEMPERATURE_KEY,),
            attrs={_PH_TEMPERATURE_KEY: _DEGREES_C_ATTRS},
        )
    elif kind == "co2":
        _put_relative(
            cal,
            cache,
            values,
            CALIBRATION_CO2_TEMPERATURE_SCALARS,
            prefix=f"{prefix}.",
            decimals=(_CO2_TEMPERATURE_KEY,),
            attrs={_CO2_TEMPERATURE_KEY: _DEGREES_C_ATTRS},
        )
        gas_rows = _rows(f"{prefix}.calibration.standard_gases.gases", values, arrays)
        traceable = _bool_text(values.get(f"{prefix}.calibration.standard_gases.wmo_traceable"))
        if len(cal) or gas_rows or traceable:
            # A co2_calibration that exists at all requires <standard_gases>; its
            # <gas> rows are optional and repeatable, and each populated row
            # requires manufacturer, concentration and uncertainty.
            gases = ET.SubElement(cal, _q("standard_gases"))
            for _position, _row, row in gas_rows:
                gas = ET.SubElement(gases, _q("gas"))
                _put_scalars(
                    gas,
                    {},
                    row,
                    STANDARD_GAS_SCALARS,
                    required=("manufacturer",),
                    decimals=_STANDARD_GAS_DECIMALS,
                )
            # <wmo_traceable> is a required boolean: an unanswered one is left
            # out rather than guessed, and the validator reports it.
            _put(gases, {}, "wmo_traceable", traceable)
    else:
        # crm_info requires <manufacturer> once the block exists; <batch_number>
        # stays optional.
        crm_required = ()
        if _has_any(values, [f"{prefix}.{key}" for key, _p in CALIBRATION_CRM_SCALARS]):
            crm_required = (CALIBRATION_CRM_SCALARS[0][0],)
        _put_relative(
            cal, cache, values, CALIBRATION_CRM_SCALARS, prefix=f"{prefix}.", required=crm_required
        )
        _put_bool(
            cal,
            cache,
            "reported_values_adjusted_to_crm",
            values.get(f"{prefix}.calibration.reported_values_adjusted_to_crm"),
        )

    return cal


def _write_instrument(
    parent: ET.Element,
    tag: str,
    values: dict,
    arrays: dict,
    prefix: str,
    kind: str,
    allocator: IdAllocator,
) -> None:
    """One inline instrument definition, in base_instrument order, with its
    `<calibration>`. The single helper every inline instrument goes through, so
    the analyzing instrument, the CO2 gas detector and the three
    pressure/temperature sensors all come out identically shaped.

    An instrument the editor holds nothing for is NOT invented: presence is
    decided from the stored instrument and calibration content first, and only
    then is the schema-required `<calibration>` kept even when it came out empty
    (basic_calibration_info's children are all optional, so `<calibration/>` is a
    legal standard/pH calibration; the gas detector's is optional entirely).

    A retained source `{prefix}.object_id` (the importer keeps an instrument's
    own @object_id; see import_service.INSTRUMENT_ELEMENTS) is the other
    evidence of presence: an imported instrument whose descriptive children are
    all empty still exists and is written, with its required wrapper. The
    exported id is still allocated here; the source id is never written back.

    `accuracy` and `precision` are dimensioned_quantity: xs:decimal with a
    `units` attribute the schema marks required. The unit comes from the editor's
    own value/unit pair and is never invented, so a value entered without one is
    written without the attribute.
    """
    el = ET.Element(_q(tag))
    cache: dict = {}
    _put_scalars(
        el, cache, values, INSTRUMENT_SCALARS, prefix=f"{prefix}.", decimals=_INSTRUMENT_DECIMALS
    )
    if kind == "co2":
        _put(el, cache, "measurement_frequency", values.get(f"{prefix}.measurement_frequency"))
    calibration = _build_calibration(values, arrays, prefix, kind)
    source_present = not _blank(values.get(f"{prefix}.object_id"))
    if not len(el) and not len(calibration) and not source_present:
        return
    _attach(el, calibration, required=kind in _CALIBRATION_REQUIRED_KINDS)
    el.set("object_class", "Instrument")
    el.set("object_id", _next_instrument_id(allocator))
    parent.append(el)


# ---------------------------------------------------------------------------
# Variables
# ---------------------------------------------------------------------------
# variable_uncertainty's <value> is dimensioned_quantity: xs:decimal with the
# unit the editor collects beside it.
_QUALITY_DECIMALS = ("overall_uncertainty.value",)

# Which concrete branch each editor type resolves to, and what that branch
# REQUIRES (variables.xsd). `analysis` is optional only on std_observed_variable;
# every other supported measured type declares it without a minOccurs.
_ANALYSIS_REQUIRED_TYPES = (
    "DIC",
    "TALK",
    "pH",
    "co2_discrete_variable",
    "co2_continuous_variable",
)


def _sampling_type(values: dict, xsi_type: str) -> str:
    """The `sampling/@type` this variable states. A CO2 type says it in its own
    name; every other type reads the editor's explicit field. Absent from both,
    the attribute is left off rather than guessed."""
    implied = _IMPLIED_SAMPLING.get(xsi_type)
    if implied:
        return implied
    return _text_of(values.get("discrete_or_continuous"))


_SAMPLE_STORAGE_METHOD = "measured.sampling.sample_storage.method_description"

# <equilibrator>'s three dimensioned children are all xs:decimal-based: volume is
# measured_value (the editor collects its unit), the two flow rates are flow_rate
# with `units` FIXED to "liters/minute".
_EQUILIBRATOR_DECIMALS = (
    "equilibrator.volume",
    "equilibrator.gas_flow_rate",
    "equilibrator.water_flow_rate",
)
_EQUILIBRATOR_ATTRS = {
    "equilibrator.gas_flow_rate": {"units": UNITS_LITERS_PER_MINUTE},
    "equilibrator.water_flow_rate": {"units": UNITS_LITERS_PER_MINUTE},
}


def _write_measured(el: ET.Element, values: dict, arrays: dict, xsi_type: str) -> None:
    """`<measured>` (measured_var_info): collection fields then `<sampling>`,
    whose content is the discrete pair or a continuous `<intake>`.

    `<measured>` itself is optional on every supported type, so whether it exists
    is decided from the stored collection/sampling values (and the sampling mode
    the variable states) BEFORE its required `<sampling>` is added _ otherwise the
    required child alone would make an untouched block look populated.
    """
    sampling_type = _sampling_type(values, xsi_type)
    measured_keys = [
        key
        for key, _path in (
            VARIABLE_MEASURED_SCALARS + VARIABLE_SAMPLING_SCALARS + VARIABLE_INTAKE_SCALARS
        )
    ]
    if not sampling_type and not _has_any(values, measured_keys):
        return

    measured = ET.SubElement(el, _q("measured"))
    cache: dict = {}
    _put_relative(measured, cache, values, VARIABLE_MEASURED_SCALARS)

    # <sampling> is REQUIRED inside an emitted <measured>, and its @type is a
    # required attribute the editor either states by variable type or asks for.
    sampling = ET.SubElement(measured, _q("sampling"))
    if sampling_type:
        sampling.set("type", sampling_type)

    intake_keys = [key for key, _path in VARIABLE_INTAKE_SCALARS]
    if _has_any(values, intake_keys):
        # continuous_var_sampling_info requires BOTH <location> and <depth>.
        # <location> is a string and is written empty when missing; <depth> is
        # depth_m (xs:decimal, units fixed to "meters"), so a missing depth is
        # left out rather than written as an empty number.
        intake = ET.SubElement(sampling, _q("intake"))
        _put(
            intake,
            {},
            "location",
            values.get("measured.sampling.intake.location"),
            required=True,
        )
        _put(
            intake,
            {},
            "depth",
            _decimal_text(values.get("measured.sampling.intake.depth")),
            {"units": UNITS_METERS},
        )
    else:
        # Discrete sampling: <sample_storage> then <field_replicate_info>. A
        # populated sample_storage requires <method_description>; container and
        # headspace volumes are plain strings in this schema, never decimals.
        sampling_cache: dict = {}
        has_storage = _has_any(
            values, [key for key, _path in VARIABLE_SAMPLING_SCALARS if ".sample_storage." in key]
        )
        for key, xml_path in VARIABLE_SAMPLING_SCALARS:
            _, _, relative = xml_path.partition("/")
            _, _, relative = relative.partition("/")
            _put(
                sampling,
                sampling_cache,
                relative,
                values.get(key),
                required=has_storage and key == _SAMPLE_STORAGE_METHOD,
            )


def _write_calculated(el: ET.Element, values: dict, xsi_type: str) -> None:
    """`<calculated>` (calculated_var_info): a `<sampling type="…"/>` marker then
    `<calculation>`.

    The marker carries the sampling type and NOTHING else: measured storage,
    intake and replicate content belong to `<measured>` and never appear here.
    `<calculation>` is optional, and exists only when the editor holds a
    calculation method for it.
    """
    calculated = ET.SubElement(el, _q("calculated"))
    sampling = ET.SubElement(calculated, _q("sampling"))
    sampling_type = _sampling_type(values, xsi_type)
    if sampling_type:
        sampling.set("type", sampling_type)
    cache: dict = {}
    for key, xml_path in VARIABLE_CALCULATED_SCALARS:
        _, _, relative = xml_path.partition("/")
        _put(calculated, cache, relative, values.get(key))


def _write_analysis(
    el: ET.Element,
    values: dict,
    arrays: dict,
    xsi_type: str,
    allocator: IdAllocator,
    *,
    required: bool = False,
) -> None:
    """`<analysis>`: the type's instrument, then analysis_common.

    `required` is the type's own contract (std_observed_variable's analysis is
    optional; DIC/TA/pH and both CO2 types require theirs). Once the element is
    emitted, `<analysis_method>` is required inside it _ and legally empty, since
    both of its children are optional _ while the instrument is only written when
    the editor actually holds one (content, or a retained imported identity): a
    nonexistent instrument is never invented to satisfy the structure, so a
    fresh required-analysis variable still surfaces its missing instrument to
    the validator. An optional analysis whose only content is that instrument
    survives, since `len(analysis)` already counts it.
    """
    kind = _CALIBRATION_KIND.get(xsi_type, "crm")
    analysis = ET.Element(_q("analysis"))
    if kind == "co2":
        _write_instrument(
            analysis, "gas_detector", values, arrays, "analysis.gas_detector", "co2", allocator
        )
    else:
        _write_instrument(
            analysis,
            "analyzing_instrument",
            values,
            arrays,
            "analysis.analyzing_instrument",
            kind,
            allocator,
        )
    cache: dict = {}
    if not required and not len(analysis) and not _has_any(
        values, [key for key, _path in ANALYSIS_TAIL_SCALARS]
    ):
        return
    # analysis_common's <analysis_method> is required and sits immediately after
    # the instrument, ahead of <deviations_from_method> and
    # <sensor_data_conversion>. Creating it here keeps that position whether or
    # not the editor has a method description to put in it.
    _branch(analysis, "analysis_method", cache)
    _put_relative(analysis, cache, values, ANALYSIS_TAIL_SCALARS)
    _attach(el, analysis, required=required)


def _write_sensor_measurement(
    el: ET.Element, values: dict, arrays: dict, block: str, allocator: IdAllocator
) -> None:
    """One `sensor_measurement` block (`<eq_pressure_measurement>` and friends):
    an optional `<method>`, then a required `<sensor>`, `<sensor_location>` and
    `<comments>`.

    The block itself is optional, so presence is decided from its stored values;
    once it exists, the two required strings are written even when empty, and the
    sensor is written only when the editor holds one.
    """
    container = ET.Element(_q(block))
    _write_instrument(container, "sensor", values, arrays, f"{block}.sensor", "crm", allocator)
    present = bool(len(container)) or _has_any(
        values, (f"{block}.sensor_location", f"{block}.comments")
    )
    if not present:
        return
    _put(container, {}, "sensor_location", values.get(f"{block}.sensor_location"), required=True)
    _put(container, {}, "comments", values.get(f"{block}.comments"), required=True)
    el.append(container)


def _write_co2_tail(el: ET.Element, values: dict, arrays: dict, allocator: IdAllocator) -> None:
    """co2_continuous_variable's tail: equilibrator, the three sensor blocks and
    `<atm_co2>`, in schema order."""
    # <equilibrator> in schema order, through the shared mapping table. `volume`
    # is measured_value (xs:decimal, unit collected by the editor); the two flow
    # rates are flow_rate, whose unit the schema FIXES to "liters/minute".
    equilibrator = ET.Element(_q("equilibrator"))
    eq_cache: dict = {}
    for key, xml_path in EQUILIBRATOR_SCALARS:
        _, _, relative = xml_path.partition("/")
        _put_mapped(
            equilibrator,
            eq_cache,
            values,
            key,
            key,
            relative,
            (),
            _EQUILIBRATOR_DECIMALS,
            _EQUILIBRATOR_ATTRS,
        )
        if key == "equilibrator.volume":
            # <vented> is a boolean ELEMENT between <volume> and the flow rates.
            _put_bool(equilibrator, eq_cache, "vented", values.get("equilibrator.vented"))
    _attach(el, equilibrator)

    _put(el, {}, "co2_drying_method", values.get("co2_drying_method"))

    for block in SENSOR_MEASUREMENT_BLOCKS:
        _write_sensor_measurement(el, values, arrays, block, allocator)

    # <atm_co2>: a required `measured` ATTRIBUTE, and one OPTIONAL sequence of
    # location / height / drying_method / measurement_interval. `measured="true"`
    # does not by itself make that sequence mandatory; but once any member of it
    # is populated, its required members are written (the two strings empty when
    # missing, `height` left out because altitude_m is xs:decimal).
    atm = ET.Element(_q("atm_co2"))
    atm_cache: dict = {}
    measured_attr = _bool_text(values.get("atm_co2.measured"))
    if measured_attr:
        atm.set("measured", measured_attr)
    sequence_keys = [key for key, _path in ATM_CO2_SCALARS]
    sequence_present = _has_any(values, sequence_keys)
    _put_relative(
        atm,
        atm_cache,
        values,
        ATM_CO2_SCALARS,
        required=("atm_co2.location", "atm_co2.drying_method") if sequence_present else (),
        decimals=("atm_co2.height",),
        # altitude_m pins units="meters".
        attrs={"atm_co2.height": {"units": UNITS_METERS}},
    )
    _attach(el, atm)

    _put(el, {}, "xco2_pco2_calculation_method", values.get("xco2_pco2_calculation_method"))
    _put(el, {}, "pco2_fco2_calculation_method", values.get("pco2_fco2_calculation_method"))


def _write_related_variables(el: ET.Element, values: dict, arrays: dict) -> None:
    """`<related_variables>`: one `<variable name="…">` per stored row, with an
    optional `<description>`.

    ONE writer for every supported type, since `related_variables` belongs to
    `common_var_additional_fields`, which all of them extend.

    `name` is a descriptive NAME on a `described_item`, not an `xs:IDREF`: it is
    never routed through id remapping and never has to resolve to a variable in
    this document. A row that carries only a name is real content, so it survives
    the shared blank-row filter and is written in full; the wrapper is omitted
    only when there are no real rows at all.
    """
    rows = _rows("related_variables", values, arrays)
    if not rows:
        return
    container = ET.SubElement(el, _q("related_variables"))
    for _position, _row, row in rows:
        name = _text_of(row.get("name"))
        item = ET.SubElement(container, _q("variable"), {"name": name} if name else {})
        _put(item, {}, "description", row.get("description"))


def _single_row_value(path: str, values: dict, arrays: dict, key: str) -> str:
    """The one meaningful value of a repeatable group the final schema allows
    once. The preflight refuses an export with more than one, so reaching here
    with several is a defect, not user input."""
    rows = _rows(path, values, arrays)
    if not rows:
        return ""
    if len(rows) > 1:
        raise ValueError(f"{path} holds {len(rows)} values but the schema permits one")
    return _text_of(rows[0][2].get(key))


def _write_variable(container: ET.Element, variable: dict, allocator: IdAllocator) -> None:
    values = variable.get("values") or {}
    arrays = variable.get("arrays") or {}
    editor_type = variable.get("xsi_type") or ""
    # ONE resolution of the concrete type and branch, from the registry's
    # `schema_types`; the preflight runs the same call, so a branch the editor
    # type cannot write is reported there and refused here, never guessed.
    resolved = resolve_variable_schema_type(editor_type, values)
    if resolved.conflict:
        raise ValueError("unrepresentable variable branch; export preflight should have blocked")
    schema_type = resolved.schema_type
    calculated = resolved.reporting_method == "calculated"

    el = ET.SubElement(
        container,
        _q("variable"),
        {
            f"{{{XSI_NS}}}type": schema_type,
            "object_class": "Variable",
            # Stable within one export: the app's own `instance_id` ("v3") is
            # never referenced from elsewhere in the document, so the examples'
            # object-id form is used for the serialized id, allocated through the
            # document's shared allocator so it cannot collide with a retained id.
            "object_id": allocator.allocate(VARIABLE_ID_PREFIX),
        },
    )
    cache: dict = {}

    # minimum_unitless_variable_fields: <standard_name> and
    # <dataset_variable_name> are REQUIRED of every supported type.
    # vocabulary_item_reference's own children are all optional, so the wrapper is
    # always created and each of <uri>, <term>, <description> is written only when
    # the editor holds it: a term with no URI, and a URI or description with no
    # term, all survive, and an untouched variable still writes the empty wrapper
    # rather than losing the element.
    standard_name = _branch(el, "standard_name", cache)
    _put_scalars(standard_name, {}, values, VOCABULARY_ITEM_FIELDS, prefix="standard_name.")
    _put(
        el,
        cache,
        "dataset_variable_name",
        _single_row_value("dataset_variable_names", values, arrays, "term"),
        required=True,
    )

    # units | ph_scale (a schema choice; a pH variable renders ph_scale instead).
    # ph_scale is a closed enumeration (total | seawater | NBS), so a blank one is
    # never written and ordinary <units> never stands in for it.
    _put(el, cache, "ph_scale", values.get("ph_scale"))
    if _blank(values.get("ph_scale")):
        _put_scalars(el, cache, values, VARIABLE_UNITS_SCALARS)

    # common_var_additional_fields opens with the optional <related_variables>,
    # ahead of <observation_type>.
    _write_related_variables(el, values, arrays)

    # common_var_additional_fields: <observation_type> is required in this group,
    # which every registered editor type carries.
    _put(
        el,
        cache,
        "observation_type",
        _single_row_value("observation_types", values, arrays, "term"),
        required=True,
    )
    _put_scalars(el, cache, values, VARIABLE_QUALITY_SCALARS, decimals=_QUALITY_DECIMALS)
    for role in VARIABLE_RESEARCHERS:
        object_id = _text_of(values.get(f"{role}.object_id"))
        if not object_id:
            continue
        _person_reference(
            el,
            role,
            object_id,
            _text_of(values.get(f"{role}.role")),
            _text_of(values.get(f"{role}.comment")),
        )

    if calculated:
        # The calculated branches (…_calculated / basic_calculated_observation_base)
        # require <calculated> and carry NO measured analysis at all; the common
        # fields above are all that remain.
        _write_calculated(el, values, editor_type)
        return

    _write_measured(el, values, arrays, editor_type)
    analysis_required = editor_type in _ANALYSIS_REQUIRED_TYPES

    if editor_type in ("co2_discrete_variable", "co2_continuous_variable"):
        # co2_measured_base puts three REQUIRED correction/report fields between
        # <measured> and its required <analysis>. All three are xs:string, so a
        # missing one is written empty rather than dropped out of the sequence.
        _put(
            el,
            cache,
            "water_vapor_correction_method",
            values.get("water_vapor_correction_method"),
            required=True,
        )
        _put(
            el,
            cache,
            "temperature_correction_method",
            values.get("temperature_correction_method"),
            required=True,
        )
        _put(
            el,
            cache,
            "co2_report_temperature",
            values.get("co2_report_temperature"),
            required=True,
        )
        _write_analysis(el, values, arrays, editor_type, allocator, required=analysis_required)
        if editor_type == "co2_continuous_variable":
            _write_co2_tail(el, values, arrays, allocator)
        else:
            # co2_discrete_variable's measurement_temperature is measured_value:
            # xs:decimal with the unit the editor collects (NOT degrees_c's fixed
            # unit). pH's below is plain xs:string.
            _put(
                el,
                cache,
                "measurement_temperature",
                _decimal_text(values.get("measurement_temperature")),
                _unit_attrs(values, "measurement_temperature"),
                required=bool(_unit_attrs(values, "measurement_temperature"))
                and _blank(values.get("measurement_temperature")),
            )
        return

    _write_analysis(el, values, arrays, editor_type, allocator, required=analysis_required)

    if editor_type == "pH":
        # pH_measured: optional measurement temperature and correction method,
        # then a REQUIRED <ph_report_temperature> (xs:string).
        _put(el, cache, "measurement_temperature", values.get("measurement_temperature"))
        _put(el, cache, "temperature_correction_method", values.get("temperature_correction_method"))
        _put(
            el,
            cache,
            "ph_report_temperature",
            values.get("ph_report_temperature"),
            required=True,
        )
        return

    if editor_type in ("DIC", "TALK"):
        # <sample_preservation> is optional, but a populated one requires
        # <preservative> and <correction_description>; <volume> is a plain string
        # in this schema and stays optional.
        preservation = ET.Element(_q("sample_preservation"))
        preserve_cache: dict = {}
        preservation_required = ()
        if _has_any(values, [key for key, _path in VARIABLE_PRESERVATION_SCALARS]):
            preservation_required = (
                "measured.sampling.sample_preservation.preservative",
                "measured.sampling.sample_preservation.correction_description",
            )
        for key, xml_path in VARIABLE_PRESERVATION_SCALARS:
            _, _, relative = xml_path.partition("/")
            _put(
                preservation,
                preserve_cache,
                relative,
                values.get(key),
                required=key in preservation_required,
            )
        _attach(el, preservation)
        _put(el, cache, "blank_correction", values.get("blank_correction"))
        if editor_type == "TALK":
            # TA_measured adds two REQUIRED strings after DIC_measured's content.
            _put(el, cache, "cell_type", values.get("cell_type"), required=True)
            _put(el, cache, "curve_fitting", values.get("curve_fitting"), required=True)


def _write_variables(root: ET.Element, variables: list, allocator: IdAllocator) -> None:
    """The `<variables>` collection, in the Variables tab's own order. Always
    emitted, since the collection is a required structural wrapper.

    Variable and inline-instrument ids come from the document's ONE shared
    allocator, in emission order, so they stay deterministic and can never
    collide with a retained id or with a generated organization id.
    """
    container = ET.SubElement(root, _q("variables"))
    for variable in variables:
        _write_variable(container, variable, allocator)


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------
def serialize_ocads_v49(document: dict, *, profile: str = PROFILE_SUBMISSION) -> bytes:
    """The canonical effective document as OCADS v4.9 XML bytes.

    `profile` is only a legacy name for the one policy (see EXPORT_PROFILES);
    what stands at the root event position is always the preserved
    `<archival_info>` plus `<archive_specific_content>` and the frozen source
    definitions an archival copy carries. Everything else _ citation,
    variables, specialized sections, people, organizations _ is written by the
    same code for both. Existing callers get `submission`.

    Deterministic: element and attribute order are fixed by the mapping tables
    and the traversal above, not by dict iteration of user data, and every
    generated organization/instrument id is a function of emission order. UTF-8
    with an XML declaration, the v4.9 default namespace, and the root attributes
    the finalized examples carry.

    No `xsi:schemaLocation`: the official schema URL is not confirmed. Validating
    these bytes is the caller's next step, not this function's.

    Raises `ValueError` on a condition the export preflight is supposed to have
    blocked already (an ambiguous single-valued field, an unmergeable
    organization). The caller runs `validation.export_preflight` first and reports
    those properly; this is the backstop that keeps a wrong document from being
    written silently.
    """
    document = document or {}
    ET.register_namespace("", NS)
    ET.register_namespace("xsi", XSI_NS)

    people = document.get("people") or []
    # ONE identity plan for the whole document, the same one the validator
    # derived: every retained, generated and frozen id is reserved in its
    # allocator before the writers below hand out the remaining VAR/INST ids,
    # so nothing generated can land on a definition this export emits. The
    # retained ids are checked for duplicates by the validator first.
    plan = prepare_export(document, profile=profile)
    allocator = plan["allocator"]
    organizations, org_references = plan["organizations"], plan["org_references"]
    if plan["org_conflicts"]:
        raise ValueError("organization identity conflict; export preflight should have blocked")
    if plan["problems"]:
        raise ValueError("unresolved archive history; export preflight should have blocked")

    resolution = resolve_specialized_section(document)
    if resolution.conflict:
        raise ValueError(
            "unresolved specialized dataset section; export preflight should have blocked"
        )

    root = ET.Element(
        _q("dataset_metadata"),
        {
            "metadata_standard": METADATA_STANDARD,
            "metadata_version": METADATA_VERSION,
        },
    )

    _write_head(root, document)
    _write_citation(root, document, plan)

    special = document.get("special") or {}
    _write_biological_subjects(root, special.get("values") or {}, special.get("arrays") or {})
    if resolution.section:
        _write_specialized(root, document, resolution.section)

    # dataset_collections, in the schema's own order. All four are structural
    # wrappers and are emitted even when empty; <instruments/> stays empty on
    # purpose, because every instrument definition is written inline.
    _write_variables(root, document.get("variables") or [], allocator)
    ET.SubElement(root, _q("instruments"))
    _write_people(root, people, org_references)
    _write_organizations(root, organizations)

    # The anchors the preserved fragments are inserted at are read from THIS
    # root's actual children, before serialization, so nothing searches the
    # generated bytes for a tag.
    fragments = _preserved_fragments(root, document.get("provenance"), plan)

    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    generated = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    if not fragments:
        # Nothing imported to carry: the generated document IS the export.
        return generated
    return provenance.assemble_document(generated, fragments)


def _local_tag(tag) -> str:
    """The local name of an ElementTree tag (a comment's tag is not a string)."""
    return tag.rpartition("}")[2] if isinstance(tag, str) else ""


def _last_present_anchor(present: set, ordered_tags) -> str:
    """The last of `ordered_tags` that `present` contains, else the first tag.

    `ordered_tags` is in SCHEMA order, so the result is the element a following
    fragment must be inserted after. With nothing present the first tag is
    returned: `assemble_document` then finds no such sibling and inserts at the
    start of the root, which is exactly where a fragment with nothing before it
    belongs.
    """
    tags = [tag for tag in ordered_tags if tag]
    for tag in reversed(tags):
        if tag in present:
            return tag
    return tags[0] if tags else provenance.DOCUMENT_METADATA


def _preserved_fragments(root: ET.Element, history: dict | None, plan: dict) -> list:
    """The preserved fragments to insert into the generated document, in order.

    - the imported ROOT ALTERNATIVE (`<archival_info>`, `<initial_submission>` or
      `<revision>`, whichever the source carried) takes the root event position:
      after `<doi>` when one was written, else directly after
      `<document_metadata>`. Its declared references (`submitted_by`, and
      `data_center` for history) are re-pointed through the plan's map; nothing
      else in it is touched _ attributes such as `primary="false"`, empty
      elements, comments and namespace bindings come through as captured.
    - `<archive_specific_content>` follows the LAST element present among
      `document_metadata`, `doi`, the preserved root alternative, `project_id` and
      `experiment_id`, which is its schema position; it is preserved even when the
      record has no root alternative at all. Copied OPAQUE: no reference inside it
      is rewritten (the project has no extension-reference mapping).
    - frozen definitions join the existing `<people>` / `<organizations>`
      collections, under their exported ids, after the live entries.

    Anchors come from `root`'s OWN children (plus the fragment this call is about
    to insert), never from a substring search of the serialized bytes. Nothing is
    indented or namespace-cleaned after insertion: preserved mixed content and
    bindings must not be altered, and the source document's `<document_metadata>`
    is NOT re-emitted _ it stays read-only context.
    """
    history = history or {}
    preserved = plan.get("preserved")
    fragments: list = []
    present = {_local_tag(child.tag) for child in root}

    if preserved is not None and preserved.root_xml is not None:
        anchor = _last_present_anchor(present, (provenance.DOCUMENT_METADATA, "doi"))
        fragments.append(
            (
                ("after", anchor),
                provenance.rewrite_references(
                    preserved.root_xml,
                    provenance.ROOT_REFERENCES.get(preserved.root_tag, {}),
                    plan["source_id_map"],
                ),
            )
        )
        # Inserted first, so it is available as the extension content's anchor.
        present.add(preserved.root_tag)

    extension = preserved.extension_xml if preserved is not None else None
    if extension is not None:
        anchor = _last_present_anchor(
            present,
            (
                provenance.DOCUMENT_METADATA,
                "doi",
                preserved.root_tag if preserved is not None else "",
                *(tag for _key, tag in ROOT_CONTEXT_ID_FIELDS),
            ),
        )
        fragments.append((("after", anchor), extension))

    for entry in plan.get("frozen") or []:
        collection = (
            provenance.PEOPLE
            if entry["object_class"] == reference_integrity.KIND_PERSON
            else provenance.ORGANIZATIONS
        )
        fragments.append((("into", collection), entry["xml"]))
    return fragments


def export_filename(document: dict, *, profile: str = PROFILE_SUBMISSION) -> str:
    """A safe, deterministic download filename.

    A short slug of the dataset title, then a constant fallback. There is one
    export, so there is one name: `profile` is accepted for callers that still
    pass a legacy name and changes nothing. The result is always a bare `.xml`
    basename: every path separator and unsafe character is stripped, and this
    value is NEVER used as a server-side path (the bytes go straight to the
    browser).
    """
    document = document or {}
    title = _slug(_text_of((document.get("citation") or {}).get("dataset_title")), limit=60)
    if title:
        return f"ocads_{title}.xml"
    return DEFAULT_FILENAME


def _slug(text: str, limit: int = 40) -> str:
    """Lowercase, `-`-separated, alphanumerics only, length-capped. Strips every
    path separator and shell-significant character by construction."""
    slug = _SLUG_RE.sub("-", (text or "").lower()).strip("-")
    if len(slug) > limit:
        slug = slug[:limit].rstrip("-")
    return slug

"""The canonical metadata document: every editor store, resolved draft-over-committed.

One place where "what the record currently says" is decided, so Validate, Download
XML and any future Preview or backend endpoint all see the SAME snapshot instead of
each re-implementing the committed/draft rules per tab.

Pure: no `dash` import, no I/O, no module-level mutable state. Nothing here mutates
a store, saves, commits, or clears a draft; every value is copied out. The result is
a plain dict, so it can be handed to `shared/xml_serializer.py`, to
`shared/validation.validate_document`, or eventually posted to a real backend.

Draft resolution is DELEGATED to each tab's existing pure model rather than
re-derived, so the `None`-means-no-draft / `{}`-means-explicitly-blank contract is
applied exactly once, in the module that owns it:

  people              investigators.model.registry + per-person draft override
  cited authors       investigators.model.effective_cited (+ sanitize_authors)
  dataset information citation.model.logical_values / logical_arrays
  variables           variables.model.resolve_values / resolve_arrays
  special sections    extensions.model.logical_values / logical_arrays

UI-only state (active selection, attempted-validation markers, reorder nonces) is
never read. `next_seq` counters are read by nobody here either: they belong to id
minting, not to the document.
"""

from __future__ import annotations

import copy

from backend_dash.descriptors.variable_types import variable_type
from backend_dash.models import citation as citation_model
from backend_dash.models import extensions as extensions_model
from backend_dash.models import investigators as investigators_model
from backend_dash.models import variables as variables_model

# `row_ids_for` now lives in the dependency-free row module, so the draft
# comparison in shared/form_state.py can read effective rows without importing
# this module (which pulls in every section model). Re-exported here, unchanged,
# under the name the validator and the serializer already import.
from backend_dash.domain.row_structure import row_ids_for as row_ids_for


def effective_people(people_data: dict | None, person_drafts: dict | None) -> list:
    """The People registry as it currently reads: committed membership and order,
    with each person's DRAFT record standing in when they have one.

    Membership and order come only from the committed registry (a draft never adds
    or removes a person), and the draft is tested by key/None, never truthiness, so
    a deliberately cleared person still shows as cleared.
    """
    committed = investigators_model.registry(people_data)["people"]
    drafts = person_drafts or {}
    out = []
    for person in committed:
        draft = drafts.get(person.get("object_id"))
        out.append(copy.deepcopy(draft if draft is not None else person))
    return out


def effective_cited_authors(cited, cited_draft, people: list) -> list:
    """The ordered cited-author references in force, with references to people who
    are no longer registered dropped.

    Order comes ONLY from the citation stores; the People list's order is never
    consulted. The validator reports a dangling reference separately (see
    `validation.validate_document`), which is why this is the sanitized view: the
    serializer must never emit an `<author>` pointing at nobody.
    """
    refs = investigators_model.effective_cited(cited, cited_draft)
    return copy.deepcopy(investigators_model.sanitize_authors(refs, people))


def raw_cited_authors(cited, cited_draft) -> list:
    """The cited-author references in force WITHOUT dropping unresolvable ids, so
    the validator can report a dangling or duplicated reference instead of silently
    losing it."""
    return copy.deepcopy(investigators_model.effective_cited(cited, cited_draft))


def effective_variables(
    variables_data: dict | None,
    variable_values: dict | None,
    variable_drafts: dict | None,
    variable_arrays: dict | None,
    variable_array_drafts: dict | None,
) -> list:
    """Every added variable, in the Variables tab's order, each resolved to its own
    flat `{dotted_path: value}` document and repeatable-row structure.

    Values layer exactly as the editor renders them (type defaults, then committed,
    then draft), and the row structure is that variable's draft entry when it has
    one. Both are keyed by the stable `instance_id`, so nothing can cross between
    two variables of the same type.
    """
    store = variables_data or {"variables": []}
    out = []
    for entry in store.get("variables") or []:
        instance_id = entry.get("instance_id")
        xsi_type = entry.get("xsi_type")
        registered = variable_type(xsi_type) or {}
        values = variables_model.resolve_values(
            registered.get("defaults") or {},
            (variable_values or {}).get(instance_id),
            (variable_drafts or {}).get(instance_id),
        )
        out.append(
            {
                "instance_id": instance_id,
                "xsi_type": xsi_type,
                "values": values,
                "arrays": variables_model.resolve_arrays(
                    variable_array_drafts, variable_arrays, instance_id
                ),
            }
        )
    return out


def assemble_effective_document(
    *,
    people_data=None,
    person_drafts=None,
    cited=None,
    cited_draft=None,
    citation_values=None,
    citation_draft=None,
    citation_arrays=None,
    citation_arrays_draft=None,
    variables_data=None,
    variable_values=None,
    variable_drafts=None,
    variable_arrays=None,
    variable_array_drafts=None,
    special_values=None,
    special_draft=None,
    special_arrays=None,
    special_arrays_draft=None,
    document_date=None,
    provenance=None,
) -> dict:
    """The complete current metadata state, as one plain dict.

    Keyword-only, one parameter per store, so a caller can never transpose two
    same-shaped stores by accident. `document_date` is passed in rather than read
    from the clock, which keeps this function pure and deterministic; the Dash
    callback supplies today's date.

    The returned shape:

        {
          "document_date": str | None,
          "people":          [<person>, ...],            # effective, registry order
          "cited_authors":   [{"object_id", "role", "comment"}, ...],  # citation order
          "cited_authors_raw": [...],                    # before dangling refs drop
          "citation":        {dotted_path: value},
          "citation_arrays": {array_path: {"row_ids": [...], "next_seq": int}},
          "variables":       [{"instance_id", "xsi_type", "values", "arrays"}, ...],
          "special":         {"values": {...}, "arrays": {...}},
          "provenance":      {...} | None,   # imported archive history, verbatim
        }

    `provenance` (shared/provenance.py) is carried through as a detached copy and
    nothing else: it has no draft layer, it never changes which current event is
    selected, who holds the Data Submitter role, or any field value, and only
    the archival-copy export profile reads it.
    """
    people = effective_people(people_data, person_drafts)
    return {
        "document_date": document_date,
        "people": people,
        "cited_authors": effective_cited_authors(cited, cited_draft, people),
        "cited_authors_raw": raw_cited_authors(cited, cited_draft),
        "citation": citation_model.logical_values(citation_draft, citation_values),
        "citation_arrays": citation_model.logical_arrays(citation_arrays_draft, citation_arrays),
        "variables": effective_variables(
            variables_data,
            variable_values,
            variable_drafts,
            variable_arrays,
            variable_array_drafts,
        ),
        "special": {
            "values": extensions_model.logical_values(special_draft, special_values),
            "arrays": extensions_model.logical_arrays(special_arrays_draft, special_arrays),
        },
        "provenance": copy.deepcopy(provenance),
    }


# ---------------------------------------------------------------------------
# Repeatable rows: shared by the validator and the serializer so both walk a
# group's rows in exactly the same order, and neither invents a row the other
# doesn't see. `row_ids_for` itself is re-exported from shared/row_structure.py
# above (see the import) and is unchanged.
# ---------------------------------------------------------------------------
def row_values(path: str, row: int, values: dict) -> dict:
    """`{child_path: value}` for one row of the group at `path` (child paths are
    relative to the row, e.g. `funding_agency.name`)."""
    prefix = f"{path}.{row}."
    return {k[len(prefix) :]: v for k, v in (values or {}).items() if k.startswith(prefix)}


def is_blank(value) -> bool:
    """True for a value the user has not supplied: None, a whitespace-only string,
    or an empty list. `False` and `0` are REAL answers and are never blank."""
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple)):
        return len(value) == 0
    return False


def row_is_blank(path: str, row: int, values: dict) -> bool:
    """True when every leaf of this row is empty: the placeholder row the form
    engine renders for an untouched group. Neither the validator nor the
    serializer should treat one as user data."""
    return all(is_blank(v) for v in row_values(path, row, values).values())

"""Keeping person references consistent when an investigator is deleted.

The Investigators tab is the single registry of people; every other editor
references a person by `object_id` through a descriptor `personSelect` leaf.
Deleting an investigator therefore has to clear that id out of the documents
that point at them, or the reference outlives the person and survives Save,
Discard, navigation and form reconstruction.

Which leaves count as person references is DISCOVERED from the descriptors
(`shared/descriptor_index.person_paths`); there is no hand-maintained path
list, and matching is by canonical dotted path only, so an ordinary text field
whose text happens to equal an object_id is never touched, and nothing is
substring-matched.

Pure module: no `dash` imports, no components, no side effects, no module-level
mutable state, no dependence on whether a tab has rendered. Nothing mutates its
inputs; a document with nothing to change is returned as the SAME object, so a
caller's equality guard turns it into `no_update`.

Draft semantics are the established ones: `None` means "no draft exists" and is
returned unchanged (a deletion never manufactures a draft), while a dict,
including `{}`, is a real draft and is sanitized.
"""

from backend_dash.domain.descriptor_index import normalize_path, person_paths

__all__ = [
    "person_paths",
    "sanitize_values",
    "sanitize_draft",
    "sanitize_by_record",
    "KIND_PERSON",
    "KIND_ORGANIZATION",
    "KIND_VARIABLE",
    "KIND_INSTRUMENT",
    "index_definitions",
    "resolve_reference",
]

# ---------------------------------------------------------------------------
# The document's id space: definitions, and references into them
#
# Every `object_id` in an exported record is either a DEFINITION (a <person>, an
# <organization>, a <variable>, an inline instrument: the element that IS the
# object) or a REFERENCE to one. Which it is comes from the element's schema
# role, never from the presence of an `object_id` attribute _ a reference carries
# one too _ and the class a reference may point at comes from the FIELD's own
# contract (a `personSelect` leaf names a person), never from an imported
# `object_class` attribute, which a source document could get wrong.
#
# One index, built once per validation pass, so a reference is resolved by
# lookup rather than by scanning every definition.
# ---------------------------------------------------------------------------
KIND_PERSON = "Person"
KIND_ORGANIZATION = "Organization"
KIND_VARIABLE = "Variable"
KIND_INSTRUMENT = "Instrument"

# What `resolve_reference` can say about one reference.
RESOLVED = "resolved"
EMPTY = "empty"
MISSING = "missing"
AMBIGUOUS = "ambiguous"
WRONG_CLASS = "wrong_class"


def index_definitions(definitions) -> dict:
    """`{object_id: (kind, ...)}` for the document's actual definitions.

    `definitions` is an iterable of `(object_id, kind)` pairs. Duplicates are
    KEPT, not overwritten: two definitions sharing one id make every reference to
    it ambiguous, and that has to stay visible rather than being decided by which
    one happened to be indexed last.
    """
    index: dict = {}
    for object_id, kind in definitions or ():
        key = object_id.strip() if isinstance(object_id, str) else ""
        if not key:
            continue
        index[key] = index.get(key, ()) + (kind,)
    return index


def resolve_reference(index: dict, object_id, expected_kind: str) -> str:
    """How one reference resolves against `index`.

    Returns EMPTY (nothing referenced _ optional and left alone), RESOLVED,
    MISSING, AMBIGUOUS (several definitions share the id), or WRONG_CLASS (the
    one definition is not the kind this field may point at). Nothing is repaired
    or removed here; the caller reports what it gets.
    """
    key = object_id.strip() if isinstance(object_id, str) else ""
    if not key:
        return EMPTY
    kinds = (index or {}).get(key, ())
    if not kinds:
        return MISSING
    if len(kinds) > 1:
        return AMBIGUOUS
    return RESOLVED if kinds[0] == expected_kind else WRONG_CLASS


def duplicate_definition_ids(index: dict) -> list:
    """Ids that name more than one definition, in index order."""
    return [object_id for object_id, kinds in (index or {}).items() if len(kinds) > 1]

# What a cleared `personSelect` holds: the leaf is a clearable dmc.Select, whose
# empty value is None (see form_engine._leaf_widget).
EMPTY_PERSON_VALUE = None


def _clean_value(value, deleted_id):
    """One person-reference value with `deleted_id` removed.

    A list of ids keeps every surviving id in order; a scalar id is replaced by
    the control's canonical empty value on an EXACT match. Anything else, be it a
    different id, an empty value or another type, comes back untouched.
    Returns `(new_value, changed)`.
    """
    if isinstance(value, list):
        kept = [v for v in value if v != deleted_id]
        return (kept, True) if len(kept) != len(value) else (value, False)
    if value == deleted_id and isinstance(value, str):
        return EMPTY_PERSON_VALUE, True
    return value, False


def sanitize_values(values, templates, deleted_id):
    """`values` with `deleted_id` removed from every descriptor-confirmed person
    reference. Every other leaf, falsy values included, is preserved exactly,
    as is the document's key set: a reference is cleared, never dropped.

    Returns the original object when nothing matched.
    """
    if not values or not templates or not deleted_id:
        return values
    wanted = set(templates)
    updated = None
    for key, value in values.items():
        if normalize_path(key) not in wanted:
            continue
        new_value, changed = _clean_value(value, deleted_id)
        if changed:
            if updated is None:
                updated = dict(values)
            updated[key] = new_value
    return values if updated is None else updated


def sanitize_draft(draft, templates, deleted_id):
    """Same as `sanitize_values`, but honouring the draft contract: `None` (no
    draft) stays `None` and is never turned into a dict."""
    if draft is None:
        return None
    return sanitize_values(draft, templates, deleted_id)


def sanitize_by_record(store, templates_for, deleted_id):
    """A per-record store `{record_id: {dotted_path: value}}`, the shape the
    Variables tab uses for both its committed values and its drafts, sanitized
    one record at a time.

    `templates_for(record_id)` supplies that record's own person-reference
    templates (each variable has its own descriptor). Record ids, their order,
    and every untouched record object are preserved; the store is returned
    unchanged when no record changed.
    """
    if not store or not deleted_id:
        return store
    updated = None
    for record_id, values in store.items():
        cleaned = sanitize_values(values, templates_for(record_id), deleted_id)
        if cleaned is not values:
            if updated is None:
                updated = dict(store)
            updated[record_id] = cleaned
    return store if updated is None else updated

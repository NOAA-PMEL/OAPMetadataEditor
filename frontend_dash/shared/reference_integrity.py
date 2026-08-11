"""Keeping person references consistent when an investigator is deleted.

The Investigators tab is the single registry of people; every other editor
references a person by `object_id` through a descriptor `personSelect` leaf.
Deleting an investigator therefore has to clear that id out of the documents
that point at them, or the reference outlives the person and survives Save,
Discard, navigation and form reconstruction.

Which leaves count as person references is DISCOVERED from the descriptors
(`shared/descriptor_index.person_paths`) — there is no hand-maintained path
list — and matching is by canonical dotted path only: an ordinary text field
whose text happens to equal an object_id is never touched, and nothing is
substring-matched.

Pure module: no `dash` imports, no components, no side effects, no module-level
mutable state, no dependence on whether a tab has rendered. Nothing mutates its
inputs; a document with nothing to change is returned as the SAME object, so a
caller's equality guard turns it into `no_update`.

Draft semantics are the established ones: `None` means "no draft exists" and is
returned unchanged (a deletion never manufactures a draft), while a dict —
including `{}` — is a real draft and is sanitized.
"""

from shared.descriptor_index import normalize_path, person_paths

__all__ = ["person_paths", "sanitize_values", "sanitize_draft", "sanitize_by_record"]

# What a cleared `personSelect` holds: the leaf is a clearable dmc.Select, whose
# empty value is None (see form_engine._leaf_widget).
EMPTY_PERSON_VALUE = None


def _clean_value(value, deleted_id):
    """One person-reference value with `deleted_id` removed.

    A list of ids keeps every surviving id in order; a scalar id is replaced by
    the control's canonical empty value on an EXACT match. Anything else — a
    different id, an empty value, any other type — comes back untouched.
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
    reference. Every other leaf — falsy values included — is preserved exactly,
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
    """A per-record store — `{record_id: {dotted_path: value}}`, the shape the
    Variables tab uses for both its committed values and its drafts — sanitized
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

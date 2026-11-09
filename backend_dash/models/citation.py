"""Pure state arithmetic for the Dataset Information tab (internally "citation").

Operates on two flat `{dotted_path: value}` maps, the COMMITTED document
(citation-store) and the UNCOMMITTED working draft (citation-draft-store), plus
the repeatable-row STRUCTURE for each (`{"<array_path>": {"row_ids": [int, ...],
"next_seq": int}}`, the same contract Special Sections uses).

No `dash` imports, no side effects, no module-level mutable state. Nothing here
mutates its inputs: every helper returns a new object, or the original untouched
when there is nothing to do, so the caller's equality guard can turn that into
`no_update`.

`None` vs `{}`: for BOTH draft stores, None means "no draft exists" and a dict,
including the empty one, means a real working draft. Never test them for
truthiness, or a draft the user deliberately emptied stops winning over the
committed values.
Helpers this tab shares VERBATIM with Special Sections live in `shared/` and are
RE-EXPORTED below, so `model.logical_values`, `model.logical_arrays`,
`model.rows_from_snapshot`, `model.set_rows` and `model.drop_row_arrays` remain
this module's public interface and every caller keeps going through it unchanged.
`merge_rows` and `next_row_id` stay here: this tab deliberately does NOT carry
`next_seq` forward and allocates a new row's id from the DOM.

`logical_values` is also this tab's ONE effective-values boundary: the shared
draft-over-committed rule plus the `reference_or_description` compatibility
normalizer (see `logical_values` below). Rendering, capture, Save and the
document assembler all read the values through it, so there is no second
migration path in the UI or at export.
"""

# Deliberate public re-exports (the `x as x` form says so): see the note above.
# One shared rule serves both the values and the row structure; `logical_values`
# wraps it rather than re-exporting it (see below).
from backend_dash.domain import reference_fields
from backend_dash.domain import submission
from backend_dash.domain.form_state import logical_mapping, logical_mapping as logical_arrays
from backend_dash.domain.row_structure import (
    drop_row_arrays as drop_row_arrays,
    rows_from_snapshot as rows_from_snapshot,
    set_rows as set_rows,
)

# The repeatable `reference_or_description` field this tab owns. Its rows are
# normalized on the way out of the stores, in one place.
PUBLICATIONS = "publications"


def logical_values(draft, committed) -> dict:
    """The values in force: the draft when one exists (even `{}`), otherwise the
    committed document _ with old `publications` rows normalized.

    The draft rule itself is the shared `logical_mapping`; nothing about `None`
    vs `{}` changes here. On top of it, a publication row stored before the
    format select existed (one bare `publications.N.description`) is read as the
    structured citation it used to export as, by
    `reference_fields.migrate_legacy_rows`: idempotent, additive, and applied
    HERE so the form, the capture that follows it, Save and the assembled
    document can never disagree about what a stored row means. A row the user
    deleted is not in the mapping and so is never revived.

    Then `submission.without_editable_event_fields` drops the keys the removed
    Submission details card owned (`submission.kind`, `initial_submission.*`,
    `revision.*`): the ARCHIVE owns submission information, so a value an older
    session left behind is neither rendered, nor committed onward, nor exported,
    nor able to raise an export blocker. Every other value is carried through
    untouched, and neither step mutates the stores.
    """
    values = reference_fields.migrate_legacy_rows(
        logical_mapping(draft, committed), PUBLICATIONS
    )
    return submission.without_editable_event_fields(values)


def values_from_snapshot(
    field_vals, field_ids, check_vals, check_ids, branch_vals=None, branch_ids=None
) -> dict | None:
    """The `{dotted_path: value}` currently on screen.

    Takes the pattern-matching State pairs this tab mounts: ordinary leaves
    (`value`), checkboxes (`checked`, which need their own id type; see
    ids.check_id) and the branch selects that drive conditional visibility
    (`value` under their own id type; see ids.branch_id _ the submission type and
    each publication's format and component types). Falsy entries are kept
    verbatim: "", False, 0 and a cleared Select (None) are all real user input and
    must overwrite what was there. The branch pair is optional so a caller that
    predates the branch controls keeps working unchanged.

    Returns None (not `{}`) when nothing is mounted at all. The tab isn't on
    screen, so there was nothing to capture and the caller must leave the
    existing draft alone.
    """
    out: dict = {}
    found = False
    for vals, id_list in (
        (field_vals, field_ids),
        (check_vals, check_ids),
        (branch_vals, branch_ids),
    ):
        for value, cid in zip(vals or [], id_list or []):
            if not isinstance(cid, dict) or "path" not in cid:
                continue
            found = True
            out[cid["path"]] = value
    return out if found else None


def capture(base: dict, mounted: dict | None) -> dict:
    """`base` (the values in force) with the mounted fields laid over it.

    A merge, not a replacement: a field that isn't mounted right now, whether
    conditionally hidden or belonging to a card the renderer didn't build, keeps
    its stored value instead of being erased just for being absent from this
    callback's State. Anything the user CAN see wins, including when they
    cleared it.
    """
    if mounted is None:
        return base
    return {**base, **mounted}


def merge_rows(base: dict, captured: dict) -> dict:
    """`base` structure updated with every path present in `captured`.

    Paths absent from `captured` keep their `base` entry: an array whose rows
    aren't mounted must not silently lose its recorded structure, and an array
    the user emptied keeps its explicit `{"row_ids": []}` entry (which is what
    stops the renderer falling back to deriving rows from leftover values).
    """
    if not captured:
        return dict(base or {})
    return {**(base or {}), **captured}


def prepare_values(
    draft, committed, arrays_draft, arrays, mounted=None, mounted_rows=None
) -> tuple[dict, dict]:
    """The complete working document: `(values, structure)`.

    The ONE place this tab's capture arithmetic lives. The values in force (draft
    over committed) with the `mounted` fields laid over them, plus the row
    structure in force with `mounted_rows` merged in. Both mounted arguments are
    optional, so a caller with no editor on screen (the dataset-switch autosave)
    prepares an already-captured draft through exactly the same rules the Save
    callbacks use.

    This tab commits exactly what it prepares: unlike Special Sections there is
    no commit-time prune, because a removed row's values are already dropped when
    the row is removed.
    """
    values = capture(logical_values(draft, committed), mounted)
    structure = merge_rows(
        logical_arrays(arrays_draft, arrays),
        mounted_rows if mounted_rows is not None else {},
    )
    return values, structure


def next_row_id(mounted_rows: list) -> int:
    """The id a newly added row gets: one past the highest row currently mounted.

    Derived from the DOM, NOT from a stored `next_seq`, because two separate
    callbacks react to the same "add row" click, one patching the rows into the
    page and the other recording the structure, and they must agree on the id
    without talking to each other. Reusing the id of a row that was removed is
    safe here: the removal deleted that row's values from the draft.
    """
    return max(mounted_rows) + 1 if mounted_rows else 0


def drop_row_values(values: dict, path: str, row: int) -> dict:
    """`values` without every leaf belonging to row `row` of the array at `path`.

    Removing a row must take its values with it, so a later Save cannot re-commit
    them and re-adding a row never inherits the deleted one's content.
    """
    prefix = f"{path}.{row}."
    return {k: v for k, v in values.items() if not k.startswith(prefix)}

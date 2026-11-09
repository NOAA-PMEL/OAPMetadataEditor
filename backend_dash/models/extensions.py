"""Pure state arithmetic for the Special Sections tab (module name "extensions").

Operates on two flat `{dotted_path: value}` maps, the COMMITTED document
(special-values-store) and the UNCOMMITTED working draft (special-draft-store),
plus the repeatable-row STRUCTURE for each (`{"<array_path>": {"row_ids":
[int, ...], "next_seq": int}}`).

No `dash` imports, no side effects, no module-level mutable state. Nothing here
mutates its inputs: every helper returns a new object, or the original untouched
when there is nothing to do, so the caller's equality guard can turn that into
`no_update`.

`None` vs `{}`: for BOTH draft stores, None means "no draft exists" and a dict,
including the empty one, means a real working draft. Never test them for
truthiness, or a draft the user deliberately emptied stops winning over the
committed values.

Row ids are MONOTONIC and never reused: `next_seq` is the source of a new row's
id (floored above anything currently mounted) and never rewinds when a row is
removed, so a retired id cannot come back carrying another row's meaning.

Helpers this tab shares VERBATIM with the Variables tab and with Dataset
Information live in `shared/` and are RE-EXPORTED below, so
`model.logical_values`, `model.logical_arrays`, `model.rows_from_snapshot`,
`model.set_rows`, `model.merge_rows`, `model.drop_row_values` and
`model.prune_values` remain this module's public interface and every caller keeps
going through it unchanged. `entry_for` and `next_row_id` stay here, because this
tab's row allocation and entry normalization are its own.
"""

# Deliberate public re-exports (the `x as x` form says so): see the note above.
# One shared draft rule serves both the values and the row structure.
from backend_dash.domain.form_state import (
    logical_mapping as logical_arrays,
    logical_mapping as logical_values,
)
from backend_dash.domain.row_structure import (
    drop_row_values as drop_row_values,
    merge_rows as merge_rows,
    prune_values as prune_values,
    rows_from_snapshot as rows_from_snapshot,
    set_rows as set_rows,
)


# ---------------------------------------------------------------------------
# The live form -> values
# ---------------------------------------------------------------------------
def values_from_snapshot(
    field_vals, field_ids, check_vals, check_ids, branch_vals=None, branch_ids=None
) -> dict | None:
    """The `{dotted_path: value}` currently on screen.

    Takes the pattern-matching State pairs this tab mounts: ordinary leaves
    (`value`), checkboxes (`checked`, which need their own id type; see
    ids.check_id), and the specialized-dataset-type branch select (`value`,
    same pairing the Variables tab uses for its own branch controls). Falsy
    entries are kept verbatim: "", False, 0, [] and a cleared Select (None) are
    all real user input and must overwrite what was there. The branch pair is
    optional (defaults to empty) so existing call sites that predate the
    specialized-type selector keep working unchanged.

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
        return dict(base or {})
    return {**(base or {}), **mounted}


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

    Deliberately kept local to this tab rather than shared with Dataset
    Information: this tab's `merge_rows` carries `next_seq` forward, so the two
    row-merge policies are not interchangeable.

    No prune here: dropping a removed row's stale values is a COMMIT-time step
    (see `prepare_commit`), so a draft can still carry them and Discard can put
    the row back.
    """
    values = capture(logical_values(draft, committed), mounted)
    structure = merge_rows(
        logical_arrays(arrays_draft, arrays),
        mounted_rows if mounted_rows is not None else {},
    )
    return values, structure


def prepare_commit(values: dict, structure: dict) -> tuple[dict, dict]:
    """`prepare_values`' result as Save would COMMIT it: the prune of rows absent
    from an EXPLICIT entry, so their stale committed values go with them.

    Commit-only on purpose. Ordinary draft capture (leaving the tab, opening
    Import) must never prune.
    """
    return prune_values(values, structure), structure


# ---------------------------------------------------------------------------
# The live form -> row structure
# (`rows_from_snapshot` is re-exported from shared/row_structure.py above; this
# tab's `merge_rows` then keeps whichever recorded `next_seq` is higher, so it
# can only move forward.)
# ---------------------------------------------------------------------------
def entry_for(arrays: dict | None, path: str) -> dict:
    """The recorded entry for `path`, normalized. Malformed or missing entries
    become `{"row_ids": [], "next_seq": 0}` rather than raising, and an entry with
    no usable `next_seq` resumes past the highest id it still lists so the
    monotonic guarantee holds."""
    entry = (arrays or {}).get(path)
    if not isinstance(entry, dict):
        return {"row_ids": [], "next_seq": 0}
    row_ids = [rid for rid in entry.get("row_ids", []) if isinstance(rid, int)]
    next_seq = entry.get("next_seq")
    if not isinstance(next_seq, int):
        next_seq = (max(row_ids) + 1) if row_ids else 0
    return {"row_ids": row_ids, "next_seq": next_seq}


def next_row_id(entry: dict | None, mounted_rows=None) -> int:
    """The id a newly added row gets: the recorded `next_seq`, floored above
    every row currently mounted.

    Derived from the STORED sequence rather than from the DOM, so a removed id is
    retired for the life of the store; the floor only covers an array that has no
    recorded entry yet (its rows came from the form engine's value-derived
    fallback). Two separate callbacks react to the same "add row" click, one
    patching the row into the page and the other recording the structure, and
    both call this function on the same pre-click state, so they agree on the id
    without communicating.
    """
    entry = entry if isinstance(entry, dict) else {}
    next_seq = entry.get("next_seq")
    next_seq = next_seq if isinstance(next_seq, int) else 0
    floor = max(mounted_rows) + 1 if mounted_rows else 0
    return max(next_seq, floor)


def blocked_type_change(current: str, new_value: str, populated, exclusive) -> str:
    """The exclusive section a specialized-type change must be REJECTED for, or "".

    The whole decision behind the tab's switching guard, as one pure function so
    it is testable without Dash and identical for all four exclusive sections: a
    change is refused only when the user is leaving a section that is itself
    exclusive AND currently holds data. `populated` is
    `xml_serializer.specialized_sections`'s report, so the guard and the export
    preflight can never disagree about what counts as populated. Nothing here
    clears, hides or transfers a value; the caller restores the selector to the
    returned section.
    """
    current = current or ""
    new_value = new_value or ""
    if new_value == current or current not in exclusive:
        return ""
    return current if current in populated else ""

"""Pure state arithmetic for the Special Sections tab (module name "extensions").

Two flat `{dotted_path: value}` maps — the COMMITTED document
(special-values-store) and the UNCOMMITTED working draft (special-draft-store) —
plus the repeatable-row STRUCTURE for each of them (`{"<array_path>":
{"row_ids": [int, ...], "next_seq": int}}`).

No `dash` imports, no side effects, no module-level mutable state: callbacks in
`extensions.py` dispatch to these functions so all dict/list arithmetic for the
tab can be reasoned about independently of the Dash wiring. Nothing here mutates
its inputs — every helper returns a new object, or the original untouched when
there is nothing to do (so the caller's equality guard can turn that into
`no_update`).

`None` vs `{}`: for BOTH draft stores, None means "no draft exists" and a dict —
including the empty one — means a real working draft. Never test them for
truthiness: a draft the user deliberately emptied must still win over the
committed values.

Row ids are MONOTONIC and never reused: `next_seq` is the source of a new row's
id (floored above anything currently mounted) and never rewinds when a row is
removed, so a retired id can't come back carrying another row's meaning.
"""


# ---------------------------------------------------------------------------
# Draft vs committed
# ---------------------------------------------------------------------------
def logical_values(draft, committed) -> dict:
    """The values currently in force: the draft when one exists (even `{}`),
    otherwise the committed document."""
    return dict(draft) if draft is not None else dict(committed or {})


def logical_arrays(draft, committed) -> dict:
    """The row structure currently in force, same rule as `logical_values`."""
    return dict(draft) if draft is not None else dict(committed or {})


# ---------------------------------------------------------------------------
# The live form -> values
# ---------------------------------------------------------------------------
def values_from_snapshot(field_vals, field_ids, check_vals, check_ids) -> dict | None:
    """The `{dotted_path: value}` currently on screen.

    Takes the two pattern-matching State pairs this tab mounts: ordinary leaves
    (`value`) and checkboxes (`checked`, which need their own id type — see
    ids.check_id). Falsy entries are kept verbatim: "", False, 0, [] and a
    cleared Select (None) are all real user input and must overwrite what was
    there.

    Returns None (not `{}`) when nothing is mounted at all — the tab isn't on
    screen, so there was nothing to capture and the caller must leave the
    existing draft alone.
    """
    out: dict = {}
    found = False
    for vals, id_list in ((field_vals, field_ids), (check_vals, check_ids)):
        for value, cid in zip(vals or [], id_list or []):
            if not isinstance(cid, dict) or "path" not in cid:
                continue
            found = True
            out[cid["path"]] = value
    return out if found else None


def capture(base: dict, mounted: dict | None) -> dict:
    """`base` (the values in force) with the mounted fields laid over it.

    A merge, not a replacement: a field that isn't mounted right now — a
    conditionally hidden one, or one belonging to a card the renderer didn't
    build — keeps its stored value instead of being erased just for being absent
    from this callback's State. Anything the user CAN see wins, including when
    they cleared it.
    """
    if mounted is None:
        return dict(base or {})
    return {**(base or {}), **mounted}


# ---------------------------------------------------------------------------
# The live form -> row structure
# ---------------------------------------------------------------------------
def rows_from_snapshot(remove_ids) -> dict:
    """The row structure currently on screen, read off the mounted remove-buttons
    (one per row, each carrying its array `path` and its row id), in DOM order.

    `next_seq` is one past the highest id seen here; `merge_rows` then keeps
    whichever recorded value is higher, so it can only move forward.
    """
    out: dict = {}
    for rid in remove_ids or []:
        if not isinstance(rid, dict) or "path" not in rid or "row" not in rid:
            continue
        entry = out.setdefault(rid["path"], {"row_ids": [], "next_seq": 0})
        entry["row_ids"].append(rid["row"])
        entry["next_seq"] = max(entry["next_seq"], rid["row"] + 1)
    return out


def merge_rows(base: dict | None, captured: dict | None) -> dict:
    """`base` structure updated with every path present in `captured`.

    Paths absent from `captured` keep their `base` entry: an array whose rows
    aren't mounted must not silently lose its recorded structure, and an array
    the user emptied keeps its explicit `{"row_ids": []}` entry (which is what
    stops the renderer falling back to deriving rows from leftover values).
    `next_seq` is carried forward at its highest recorded value, so removing the
    highest row never makes its id available again.
    """
    merged = dict(base or {})
    for path, entry in (captured or {}).items():
        prior = merged.get(path)
        next_seq = entry["next_seq"]
        if isinstance(prior, dict) and isinstance(prior.get("next_seq"), int):
            next_seq = max(next_seq, prior["next_seq"])
        merged[path] = {"row_ids": list(entry["row_ids"]), "next_seq": next_seq}
    return merged


def entry_for(arrays: dict | None, path: str) -> dict:
    """The recorded entry for `path`, normalized — malformed or missing entries
    become `{"row_ids": [], "next_seq": 0}` rather than raising, and a legacy
    entry with no usable `next_seq` resumes past the highest id it still lists so
    the monotonic guarantee holds."""
    entry = (arrays or {}).get(path)
    if not isinstance(entry, dict):
        return {"row_ids": [], "next_seq": 0}
    row_ids = [rid for rid in entry.get("row_ids", []) if isinstance(rid, int)]
    next_seq = entry.get("next_seq")
    if not isinstance(next_seq, int):
        next_seq = (max(row_ids) + 1) if row_ids else 0
    return {"row_ids": row_ids, "next_seq": next_seq}


def set_rows(arrays: dict | None, path: str, row_ids: list, next_seq: int) -> dict:
    """`arrays` with one path's structure replaced."""
    return {**(arrays or {}), path: {"row_ids": list(row_ids), "next_seq": next_seq}}


def next_row_id(entry: dict | None, mounted_rows=None) -> int:
    """The id a newly added row gets: the recorded `next_seq`, floored above
    every row currently mounted.

    Derived from the STORED sequence rather than from the DOM, so a removed id is
    retired for the life of the store; the floor only covers an array that has no
    recorded entry yet (its rows came from the form engine's value-derived
    fallback). Two separate callbacks react to the same "add row" click — one
    patches the row into the page, the other records the structure — and both
    call this function on the same pre-click state, so they agree on the id
    without communicating.
    """
    entry = entry if isinstance(entry, dict) else {}
    next_seq = entry.get("next_seq")
    next_seq = next_seq if isinstance(next_seq, int) else 0
    floor = max(mounted_rows) + 1 if mounted_rows else 0
    return max(next_seq, floor)


def drop_row_values(values: dict | None, path: str, row: int) -> dict:
    """`values` without every leaf belonging to row `row` of the array at `path`.

    Removing a row must take its values with it, so a later Save can't re-commit
    them — and so a newly added row never inherits the deleted one's content.
    """
    prefix = f"{path}.{row}."
    return {k: v for k, v in (values or {}).items() if not k.startswith(prefix)}


def prune_values(values: dict | None, arrays: dict | None) -> dict:
    """`values` without leaves whose row is absent from an EXPLICIT array entry.

    Only paths that `arrays` actually carries are policed: an array with no
    recorded structure keeps every value it has (which is what lets imported row
    indices survive until the user touches them). This is what makes Save clear
    the stale committed values of a row that was removed before saving.
    """
    values = dict(values or {})
    if not arrays:
        return values
    out: dict = {}
    for key, value in values.items():
        drop = False
        for path, entry in arrays.items():
            prefix = f"{path}."
            if not key.startswith(prefix):
                continue
            head = key[len(prefix):].split(".", 1)[0]
            if head.isdigit() and int(head) not in set(entry.get("row_ids") or []):
                drop = True
                break
        if not drop:
            out[key] = value
    return out

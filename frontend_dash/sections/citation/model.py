"""Pure state arithmetic for the Dataset Information tab (internally "citation").

Two flat `{dotted_path: value}` maps — the COMMITTED document (citation-store)
and the UNCOMMITTED working draft (citation-draft-store) — plus the repeatable-row
STRUCTURE for each of them (`{"<array_path>": {"row_ids": [int, ...],
"next_seq": int}}`, the same contract Special Sections uses).

No `dash` imports, no side effects, no module-level mutable state: callbacks in
`citation.py` dispatch to these functions so all dict/list arithmetic for the tab
can be reasoned about independently of the Dash wiring. Nothing here mutates its
inputs — every helper returns a new object, or the original untouched when there
is nothing to do (so the caller's equality guard can turn that into `no_update`).

`None` vs `{}`: for BOTH draft stores, None means "no draft exists" and a dict —
including the empty one — means a real working draft. Never test them for
truthiness: a draft the user deliberately emptied must still win over the
committed values.
"""


def logical_values(draft, committed) -> dict:
    """The values currently in force: the draft when one exists (even `{}`),
    otherwise the committed document."""
    return dict(draft) if draft is not None else dict(committed or {})


def logical_arrays(draft, committed) -> dict:
    """The row structure currently in force, same rule as `logical_values`."""
    return dict(draft) if draft is not None else dict(committed or {})


def values_from_snapshot(field_vals, field_ids, check_vals, check_ids) -> dict | None:
    """The `{dotted_path: value}` currently on screen.

    Takes the two pattern-matching State pairs this tab mounts: ordinary leaves
    (`value`) and checkboxes (`checked`, which need their own id type — see
    ids.check_id). Falsy entries are kept verbatim: "", False, 0 and a cleared
    Select (None) are all real user input and must overwrite what was there.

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
        return base
    return {**base, **mounted}


def rows_from_snapshot(remove_ids) -> dict:
    """The row structure currently on screen, read off the mounted remove-buttons
    (one per row, each carrying its array `path` and its row id), in DOM order.

    `next_seq` is one past the highest id ever seen for that path, so a new row
    never reuses an id that is still mounted.
    """
    out: dict = {}
    for rid in remove_ids or []:
        if not isinstance(rid, dict) or "path" not in rid or "row" not in rid:
            continue
        entry = out.setdefault(rid["path"], {"row_ids": [], "next_seq": 0})
        entry["row_ids"].append(rid["row"])
        entry["next_seq"] = max(entry["next_seq"], rid["row"] + 1)
    return out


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


def set_rows(arrays: dict | None, path: str, row_ids: list, next_seq: int) -> dict:
    """`arrays` with one path's structure replaced."""
    return {**(arrays or {}), path: {"row_ids": list(row_ids), "next_seq": next_seq}}


def next_row_id(mounted_rows: list) -> int:
    """The id a newly added row gets: one past the highest row currently mounted.

    Derived from the DOM, NOT from a stored `next_seq`, because two separate
    callbacks react to the same "add row" click — one patches the rows into the
    page, the other records the structure — and they must agree on the id without
    talking to each other. Reusing the id of a row that was removed is safe: the
    removal deleted that row's values from the draft.
    """
    return max(mounted_rows) + 1 if mounted_rows else 0


def drop_row_values(values: dict, path: str, row: int) -> dict:
    """`values` without every leaf belonging to row `row` of the array at `path`.

    Removing a row must take its values with it, so a later Save can't re-commit
    them — and so re-adding a row never inherits the deleted one's content.
    """
    prefix = f"{path}.{row}."
    return {k: v for k, v in values.items() if not k.startswith(prefix)}

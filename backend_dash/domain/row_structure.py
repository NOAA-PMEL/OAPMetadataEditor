"""Pure repeatable-row arithmetic shared by the editor sections.

The repeatable-row STRUCTURE every descriptor-driven editor records alongside its
values:

    {"<array_path>": {"row_ids": [int, ...], "next_seq": int}}

Each helper here was written out identically in two or more section models, so it
is authored once here and re-exported from each of them. Callers keep going
through their own section model (`model.set_rows(...)`,
`model.prune_values(...)`); this module is not imported directly by callbacks or
by the dataset finalizers.

Who re-exports what:

    merge_rows, drop_row_values, prune_values  Variables, Special Sections
    set_rows                                   Variables, Special Sections,
                                               Dataset Information
    rows_from_snapshot                         Special Sections,
                                               Dataset Information
    row_ids_for                                re-exported by
                                               shared/document_assembler.py, its
                                               original home; it moved here so
                                               shared/form_state.py can read
                                               effective rows without importing
                                               the assembler (which imports every
                                               section model, and so every model
                                               that imports this file)
    drop_row_arrays                            Dataset Information (the only tab
                                               with an array inside an array row)

Deliberately NOT here, because the tabs genuinely differ: Variables'
`rows_from_snapshot` (it filters by `instance_id`), `next_row_id` and `entry_for`
(different allocation and normalization rules), and everything to do with draft
resolution or snapshot capture. Dataset Information also keeps its own
`merge_rows`, which deliberately does not carry `next_seq` forward, and its own
`next_row_id`, which allocates from the DOM.

No imports at all: no `dash`, no section model, no descriptor, no dataset state,
and nothing outside the language. No module-level mutable state, and nothing here
mutates its inputs: every helper returns a new object, or the original untouched
when there is nothing to do, so the caller's equality guard can turn that into
`no_update`.
"""


def rows_from_snapshot(remove_ids) -> dict:
    """The row structure currently on screen, read off the mounted remove-buttons
    (one per row, each carrying its array `path` and its row id), in DOM order.

    Ids that are not a dict, or that lack `path` or `row`, are skipped rather
    than raising. `next_seq` is one past the highest id seen HERE; what a caller
    then does with it is that tab's own merge policy, and the two tabs differ.
    """
    out: dict = {}
    for rid in remove_ids or []:
        if not isinstance(rid, dict) or "path" not in rid or "row" not in rid:
            continue
        entry = out.setdefault(rid["path"], {"row_ids": [], "next_seq": 0})
        entry["row_ids"].append(rid["row"])
        entry["next_seq"] = max(entry["next_seq"], rid["row"] + 1)
    return out


def row_ids_for(path: str, values: dict | None, arrays: dict | None) -> list:
    """The EFFECTIVE row ids of the repeatable group at `path`, IN ORDER.

    An explicit structure entry wins verbatim, including `{"row_ids": []}` for a
    group the user emptied. With no entry, the rows are derived from the values'
    own numeric segments (sorted), which is how a freshly imported record renders
    before anything is captured _ which is exactly why an implicit and an explicit
    structure over the same rows describe the SAME form.

    Authored here, and re-exported by `shared/document_assembler.py` under the
    name the validator and the serializer already import.
    """
    entry = (arrays or {}).get(path)
    if isinstance(entry, dict) and isinstance(entry.get("row_ids"), list):
        return [rid for rid in entry["row_ids"] if isinstance(rid, int)]
    prefix = f"{path}."
    found = set()
    for key in values or {}:
        if not key.startswith(prefix):
            continue
        head = key[len(prefix) :].split(".", 1)[0]
        if head.isdigit():
            found.add(int(head))
    return sorted(found)


def array_paths(values: dict | None, arrays: dict | None = None) -> set:
    """Every repeatable-array path this state mentions, nested arrays included.

    A path is recorded either because the structure names it or because some
    value key carries a numeric segment after it, so
    `publications.0.reference.parts.1.value` contributes BOTH `publications` and
    `publications.0.reference.parts`. A leading numeric segment names no array.

    Used to decide which groups two states have to be compared row-by-row, so a
    reorder or a deletion is never missed because only one side recorded the
    group.
    """
    paths = set(arrays or {})
    for key in values or {}:
        segments = key.split(".")
        for index, segment in enumerate(segments):
            if index and segment.isdigit():
                paths.add(".".join(segments[:index]))
    return paths


def merge_rows(base: dict | None, captured: dict | None) -> dict:
    """`base` structure updated with every path present in `captured`.

    Paths absent from `captured` keep their `base` entry: an array whose rows
    aren't mounted right now (a conditionally hidden card) must not silently lose
    its recorded structure, and an array the user emptied keeps its explicit
    `{"row_ids": []}` entry (which is what stops the renderer falling back to
    deriving rows from leftover values). `next_seq` is carried forward at its
    highest recorded value, so removing the highest row never makes its id
    available again.
    """
    merged = dict(base or {})
    for path, entry in (captured or {}).items():
        prior = merged.get(path)
        next_seq = entry["next_seq"]
        if isinstance(prior, dict) and isinstance(prior.get("next_seq"), int):
            next_seq = max(next_seq, prior["next_seq"])
        merged[path] = {"row_ids": list(entry["row_ids"]), "next_seq": next_seq}
    return merged


def set_rows(arrays: dict | None, path: str, row_ids: list, next_seq: int) -> dict:
    """`arrays` with one path's structure replaced. Every other path's entry is
    carried through untouched, and `row_ids` is copied rather than aliased."""
    return {**(arrays or {}), path: {"row_ids": list(row_ids), "next_seq": next_seq}}


def drop_row_values(values: dict | None, path: str, row: int) -> dict:
    """`values` without every leaf belonging to row `row` of the array at `path`.

    Removing a row must take its values with it, so a later Save cannot re-commit
    them and a newly added row can never inherit the deleted one's content. The
    prefix carries its own trailing dot (`"{path}.{row}."`), so dropping row 1
    leaves row 10 alone.
    """
    prefix = f"{path}.{row}."
    return {k: v for k, v in (values or {}).items() if not k.startswith(prefix)}


def drop_row_arrays(arrays: dict | None, path: str, row: int) -> dict:
    """`arrays` without the recorded structure of every array NESTED INSIDE row
    `row` of the array at `path`.

    The twin of `drop_row_values` for the row STRUCTURE: a removed row takes its
    descendants' row lists with it, so a re-added row can never inherit the
    deleted one's nested rows and a later Save cannot re-commit them. The prefix
    carries its own trailing dot (`"{path}.{row}."`), so dropping row 1 leaves
    row 10's nested arrays alone, and `arrays` is returned untouched when the row
    had no nested structure recorded.
    """
    prefix = f"{path}.{row}."
    out = {key: entry for key, entry in (arrays or {}).items() if not key.startswith(prefix)}
    return out if len(out) != len(arrays or {}) else (arrays or {})


def prune_values(values: dict | None, arrays: dict | None) -> dict:
    """`values` without leaves whose row is absent from an EXPLICIT array entry.

    Only paths that `arrays` actually carries are policed: an array with no
    recorded structure keeps every value it has (that is what lets imported row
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
            head = key[len(prefix) :].split(".", 1)[0]
            if head.isdigit() and int(head) not in set(entry.get("row_ids") or []):
                drop = True
                break
        if not drop:
            out[key] = value
    return out

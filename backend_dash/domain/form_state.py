"""Pure state helpers for whole-document form drafts.

The tab-wide draft contract the descriptor-driven document editors (Dataset
Information and Special Sections) share: a COMMITTED mapping plus an
UNCOMMITTED working draft, where `None` means "no draft exists" and a dict,
INCLUDING the empty one, is a real working draft that wins over the committed
values. Never test either for truthiness.

Deliberately NOT here: the Variables tab's `resolve_values`, which layers
descriptor defaults, committed values and a draft as a PARTIAL per-field overlay
rather than resolving one whole document against another.

`equivalent_editor_state` below is the ONE policy that answers "did the user
actually change anything?" for all three descriptor-driven sections, so the
dataset-switch autosave can commit prepared state (captured row structure,
allocation counters and normalizations included) WITHOUT reporting a metadata
edit that never happened.

Imports only `shared/row_structure.py`, which itself imports nothing: no `dash`,
no section model, no descriptor, no document assembler. No module-level mutable
state, and nothing here mutates its inputs.
"""

from backend_dash.domain import row_structure


def logical_mapping(draft, committed) -> dict:
    """The mapping currently in force: the draft when one exists (even `{}`),
    otherwise the committed document.

    Re-exported by each section model under the name that tab uses for it
    (`logical_values` for the flat dotted-path values, `logical_arrays` for the
    repeatable-row structure); the rule is identical for both.
    """
    return dict(draft) if draft is not None else dict(committed or {})


# ---------------------------------------------------------------------------
# Meaningful change vs. representation change
# ---------------------------------------------------------------------------
def _is_blank(value) -> bool:
    """True for a value the user has not supplied: None, a whitespace-only
    string, or an empty list/tuple.

    `False` and `0` are REAL answers and are never blank, which is the whole
    point: a three-state boolean that the user set to No must not compare equal
    to one they never touched. Mirrors `document_assembler.is_blank`; duplicated
    as a private predicate rather than imported, because that module pulls in
    every section model and this one must stay a leaf.
    """
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple)):
        return len(value) == 0
    return False


def _same_value(left, right) -> bool:
    """Whether two stored leaf values say the same thing.

    Two BLANK values are the same answer however they are spelled: a control the
    renderer mounted and the user never touched arrives as `""` or `None` where
    the committed document simply had no key, and that is a representation
    change, not an edit.

    Everything else is compared strictly, with one guard: Python would treat
    `False == 0` and `True == 1` as equal, so a bool is only ever equal to a
    bool. Text is compared verbatim _ case, internal whitespace and outer
    whitespace all count _ and presence markers (`imported=True`) are ordinary
    non-blank values, so they can never be lost or ignored here.
    """
    if _is_blank(left) and _is_blank(right):
        return True
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    return left == right


def _meaningful_rows(path: str, values: dict, arrays: dict, other: dict) -> list:
    """`path`'s effective row ids with the rows that are blank on BOTH sides
    dropped, order preserved.

    The filter is what separates the two cases that look identical in the
    structure alone: an untouched placeholder row the form engine rendered (blank
    here and absent there, so it is dropped from both sequences) and a row the
    user deleted or moved (populated on at least one side, so it stays and the
    sequences differ). Because a row survives when EITHER side has content for
    it, an explicitly emptied `{"row_ids": []}` over populated rows is still a
    change, and so is a reorder.
    """
    kept = []
    for row in row_structure.row_ids_for(path, values, arrays):
        prefix = f"{path}.{row}."
        here = [v for k, v in values.items() if k.startswith(prefix)]
        there = [v for k, v in other.items() if k.startswith(prefix)]
        if any(not _is_blank(v) for v in here + there):
            kept.append(row)
    return kept


def equivalent_editor_state(
    *,
    committed_values,
    committed_arrays,
    working_values,
    working_arrays,
) -> bool:
    """True when a prepared working state says the same thing as the committed
    one, so committing it is not a metadata edit worth reporting.

    Both sides must already have been read through their own section's effective
    -values boundary (Dataset Information's `logical_values`, Special Sections'
    commit-time prune, a variable's `resolve_values`/prune), so this compares
    MEANING, never two spellings of the same rule.

    Equivalent _ a representation change the capture boundary always makes:

    - row structure that was only ever INFERRED from imported value indices,
      materialized explicitly by a capture (`{}` vs `{"row_ids": [0, 1, 2, 3]}`
      over those same rows);
    - `next_seq`, which is allocation bookkeeping and is deliberately not
      compared at all;
    - untouched placeholder controls and blank rows the renderer added;
    - a blank value respelled (`None` vs `""`).

    NOT equivalent _ everything the user can actually do:

    - any leaf whose value differs, anywhere in the flat map, including retained
      inactive-branch content, imported empty publication arms and components,
      their presence markers, and fields no descriptor leaf names;
    - `False` vs a missing value, `False` vs `0`, `True` vs `1`;
    - a reordered, added or deleted row, at any nesting depth, and a row list the
      user emptied on purpose.

    Nothing is filtered down to "currently visible" or "currently serializable"
    fields, and no XML is produced: an editor can be dirty with data that would
    not export at all.
    """
    committed_values = committed_values or {}
    working_values = working_values or {}
    committed_arrays = committed_arrays or {}
    working_arrays = working_arrays or {}

    for key in set(committed_values) | set(working_values):
        if not _same_value(committed_values.get(key), working_values.get(key)):
            return False

    paths = row_structure.array_paths(
        committed_values, committed_arrays
    ) | row_structure.array_paths(working_values, working_arrays)
    for path in paths:
        if _meaningful_rows(
            path, committed_values, committed_arrays, working_values
        ) != _meaningful_rows(path, working_values, working_arrays, committed_values):
            return False
    return True

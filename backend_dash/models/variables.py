"""Pure operations on the `variables-store` payload shape:
`{"variables": [{"instance_id": str, "xsi_type": str}], "next_seq": int}`.

No `dash` imports, no side effects, no module-level mutable state: this module
must be importable with nothing beyond the stdlib, `shared/row_structure.py` and
`shared/scalar_formats.py` (both of which import nothing at all), which is also
what lets `shared/import_service.py` reuse it without a cycle. All list and dict arithmetic
for the Variables tab lives here, independent of the Dash wiring.

Four repeatable-row helpers were written out identically here and in Special
Sections, so they now live in `shared/row_structure.py` and are RE-EXPORTED
below: `model.set_rows`, `model.merge_rows`, `model.drop_row_values` and
`model.prune_values` remain this module's public interface and every caller keeps
going through it unchanged.
"""

# Deliberate public re-exports (the `x as x` form says so): see the note above.
from backend_dash.domain.scalar_formats import parse_optional_bool
from backend_dash.domain.row_structure import (
    drop_row_values as drop_row_values,
    merge_rows as merge_rows,
    prune_values as prune_values,
    set_rows as set_rows,
)


def ordinal_suffixes(variables: list[dict]) -> list[str]:
    """Per-variable ` #n` suffix, one entry per `variables` in order.

    Counts how many of that `xsi_type` have appeared so far (1-indexed). A
    variable gets a suffix only if its type's TOTAL count in the list is >1;
    otherwise it gets "".
    """
    counts: dict[str, int] = {}
    ordinals = []
    for v in variables:
        counts[v["xsi_type"]] = counts.get(v["xsi_type"], 0) + 1
        ordinals.append(counts[v["xsi_type"]])
    totals = dict(counts)
    return [
        f" #{o}" if totals.get(v["xsi_type"], 0) > 1 else "" for v, o in zip(variables, ordinals)
    ]


def find(variables: list[dict], instance_id) -> dict | None:
    """The variable with that instance_id, or None."""
    return next((x for x in variables if x["instance_id"] == instance_id), None)


def add_types(data: dict, xsi_types: list[str]) -> tuple[dict, str | None]:
    """Append one `{"instance_id": f"v{seq}", "xsi_type": t}` per type in
    `xsi_types`, in order, incrementing `seq` starting from
    `data.get("next_seq", len(variables) + 1)`.

    Returns `(new_data, first_new_instance_id_or_None)`. If `xsi_types` is
    empty/falsy, returns `(data, None)` unchanged.
    """
    if not xsi_types:
        return data, None
    data = data or {"variables": [], "next_seq": 1}
    variables = list(data.get("variables", []))
    seq = data.get("next_seq", len(variables) + 1)
    first_new = None
    for xsi_type in xsi_types:
        inst = f"v{seq}"
        if first_new is None:
            first_new = inst
        variables.append({"instance_id": inst, "xsi_type": xsi_type})
        seq += 1
    return {"variables": variables, "next_seq": seq}, first_new


def remove(data: dict, instance_id, active) -> tuple[dict, str | None]:
    """Filter out `instance_id`; `next_seq` is unchanged (never rolls back).

    Returns `(new_data, new_active)` where `new_active` is None if
    `active == instance_id`, else `active` unchanged.
    """
    data = data or {"variables": [], "next_seq": 1}
    variables = [v for v in data.get("variables", []) if v["instance_id"] != instance_id]
    new_active = None if active == instance_id else active
    return {"variables": variables, "next_seq": data.get("next_seq", 1)}, new_active


def apply_order(data: dict, order: list[str]) -> dict:
    """Reorder `variables` to match `order` (a list of instance_ids); any
    variable whose instance_id isn't in `order` is appended (not dropped),
    preserving its original relative order. `next_seq` is unchanged.
    """
    data = data or {"variables": [], "next_seq": 1}
    variables = data.get("variables", [])
    by_id = {v["instance_id"]: v for v in variables}
    ordered = [by_id[iid] for iid in order if iid in by_id]
    leftover = [v for v in variables if v["instance_id"] not in order]
    return {"variables": ordered + leftover, "next_seq": data.get("next_seq", 1)}


# ---------------------------------------------------------------------------
# Committed values + drafts, both keyed by the SAME stable instance_id:
#   {"<instance_id>": {"<dotted_field_path>": value}}
# Nothing below mutates its inputs: every helper returns a new dict, or the
# original object unchanged when there is nothing to do, so the caller's
# equality guard can turn that into `no_update`.
# ---------------------------------------------------------------------------
def values_from_snapshot(
    field_vals,
    field_ids,
    check_vals,
    check_ids,
    branch_vals,
    branch_ids,
    instance_id,
    boolean_paths=frozenset(),
) -> dict | None:
    """The `{dotted_path: value}` currently on screen for `instance_id`.

    Takes the three pattern-matching State pairs the Variables editor mounts,
    ordinary leaves (`value`), checkboxes (`checked`) and branch selects
    (`value`), and keeps only the entries whose id carries this instance_id, so a
    snapshot can never land on a different variable.

    `boolean_paths` names the three-state boolean selects (ordinary `value`
    controls holding "true"/"false"/None). Their captured value is normalized to
    the store's canonical True / False / "" through the same parser the importer
    uses, so an imported bool keeps its type across Save, and "Not supplied" is
    recorded as an EXPLICIT "" (never omitted: the commit overlay would otherwise
    keep an older committed answer). Everything else is captured verbatim.

    Returns None (not `{}`) when the editor isn't mounted at all, i.e. there was
    nothing to capture: that is what lets a caller leave an existing draft alone
    instead of overwriting it with an empty one.
    """
    if instance_id is None:
        return None
    out: dict = {}
    found = False
    for vals, id_list in (
        (field_vals, field_ids),
        (check_vals, check_ids),
        (branch_vals, branch_ids),
    ):
        for value, cid in zip(vals or [], id_list or []):
            if not isinstance(cid, dict) or cid.get("instance_id") != instance_id:
                continue
            found = True
            path = cid["path"]
            if path in boolean_paths:
                parsed = parse_optional_bool(value)
                value = "" if parsed is None else parsed
            out[path] = value
    return out if found else None


def resolve_values(defaults: dict, committed: dict | None, draft: dict | None) -> dict:
    """The flat values one variable renders from: descriptor defaults, then its
    COMMITTED values, then its DRAFT, each layer overriding the one before it per
    field. A draft that exists but is empty therefore renders exactly like the
    committed record, differing from having no draft only in that the caller
    keeps it around; a draft holding "" for a path genuinely blanks that field,
    since the user cleared it, instead of falling back."""
    return {**(defaults or {}), **(committed or {}), **(draft or {})}


def cleared_values(
    pristine: dict, defaults: dict | None, committed: dict | None, draft: dict | None
) -> dict:
    """The explicit blank draft Clear writes for one variable.

    The descriptor's `pristine` leaves and the type's `defaults` are what a new
    variable starts from, but a record can also carry keys no descriptor leaf
    names (an imported instrument's retained `object_id`, for one). Clear's
    draft is a sparse overlay on the committed values, so every key the
    committed record or the current draft holds is blanked EXPLICITLY here;
    dropping it from the draft alone would let the committed value show through
    `resolve_values` and come back on Save. Pristine and defaults are laid over
    those blanks so a leaf keeps its own pristine value (a three-state boolean
    select's is "", unset, never False) and `reporting_method` its default.
    """
    extra = set(committed or {}) | set(draft or {})
    return {**dict.fromkeys(extra, ""), **(pristine or {}), **(defaults or {})}


def display_name(values: dict | None) -> str:
    """The variable's own name for the list card: its "Full variable name"
    (`standard_name.term`, the same field the Identity card renders; see
    descriptors/*.py's `standard_name` group).

    `values` is the LOGICAL document for one variable (see `resolve_values`), so
    a draft that explicitly cleared the name yields "" here and the caller keeps
    its generic type label. Returns "" when there is no name.
    """
    text = (values or {}).get("standard_name.term")
    return text.strip() if isinstance(text, str) else ""


def set_entry(store: dict | None, instance_id, entry: dict | None) -> dict:
    """`store` with `instance_id` mapped to a copy of `entry`. No-op (returns the
    original object) when there is no instance or nothing to store."""
    if instance_id is None or entry is None:
        return store or {}
    return {**(store or {}), instance_id: dict(entry)}


def drop_entry(store: dict | None, instance_id) -> dict:
    """`store` without `instance_id` (unchanged object when it isn't there)."""
    store = store or {}
    if instance_id is None or instance_id not in store:
        return store
    return {k: v for k, v in store.items() if k != instance_id}


def seed_entries(store: dict | None, instance_ids: list[str]) -> dict:
    """`store` with an empty entry for each id that has none yet: the draft state
    of a freshly added variable. Existing entries are left exactly as they are."""
    store = store or {}
    missing = [iid for iid in instance_ids if iid not in store]
    if not missing:
        return store
    return {**store, **{iid: {} for iid in missing}}


# ---------------------------------------------------------------------------
# Repeatable-row STRUCTURE, per variable and per array path:
#   {"<instance_id>": {"<array_path>": {"row_ids": [int, ...], "next_seq": int}}}
# Same per-instance_id ownership as the value stores above, so no row id, row
# count or value can cross between two variables of the same type. Nothing here
# mutates its inputs.
# ---------------------------------------------------------------------------
def resolve_arrays(draft_store: dict | None, committed_store: dict | None, instance_id) -> dict:
    """The row structure in force for ONE variable: its draft entry when it has
    one (even `{}`, the user's working structure), otherwise its committed entry,
    otherwise `{}`.

    `{}`, and a path with no entry inside it, means "no explicit structure",
    which is what makes the form engine fall back to deriving rows from the
    values' own indices, exactly how a new or freshly imported variable renders.
    """
    if instance_id is None:
        return {}
    draft = (draft_store or {}).get(instance_id)
    if draft is not None:
        return dict(draft)
    return dict((committed_store or {}).get(instance_id) or {})


def rows_from_snapshot(remove_ids: list[dict] | None, instance_id) -> dict:
    """The row structure currently ON SCREEN for `instance_id`, read off the
    mounted remove-buttons (one per row, each carrying its array `path`, its row
    id and its owning `instance_id`), in DOM order.

    Ids belonging to any other variable are ignored, so a capture can never
    describe a variable that isn't the active one. `next_seq` is one past the
    highest id seen here; callers merge it with the recorded one so it can only
    move forward.
    """
    out: dict = {}
    if instance_id is None:
        return out
    for rid in remove_ids or []:
        if not isinstance(rid, dict) or rid.get("instance_id") != instance_id:
            continue
        if "path" not in rid or "row" not in rid:
            continue
        entry = out.setdefault(rid["path"], {"row_ids": [], "next_seq": 0})
        entry["row_ids"].append(rid["row"])
        entry["next_seq"] = max(entry["next_seq"], rid["row"] + 1)
    return out


def next_row_id(mounted_rows: list, entry: dict | None = None) -> int:
    """The id a newly added row gets for one array path.

    The recorded `next_seq` wins whenever it is ahead of the rows on screen (so a
    removed id is never handed out again); with no recorded entry it falls back to
    one past the highest mounted row. Two separate callbacks react to the same
    "add row" click, one patching the row into the page and the other recording
    the structure, and both call THIS function on the same pre-click state, so
    they agree on the new id without communicating.
    """
    highest = max(mounted_rows) + 1 if mounted_rows else 0
    if isinstance(entry, dict) and isinstance(entry.get("next_seq"), int):
        return max(entry["next_seq"], highest)
    return highest


def drop_row(children: list, remove_ids: list[dict], row: int) -> list:
    """Drop the child whose paired id dict has `row == row`, keeping the rest."""
    return [c for c, rid in zip(children, remove_ids) if rid["row"] != row]


# ---------------------------------------------------------------------------
# Committing ONE variable
# ---------------------------------------------------------------------------
def prepare_commit(
    iid, values, drafts, arrays, array_drafts, mounted=None, mounted_rows=None
) -> tuple[dict, dict]:
    """The `(committed_values, structure)` ONE variable would get from Save.

    Its logical values (committed, then draft) with the `mounted` fields laid
    over them, pruned to the row structure in force with `mounted_rows` merged
    in. Both mounted arguments are optional: they are supplied only for the
    variable currently open, the only one with anything on screen, so a caller
    with no editor mounted (the header's Save & continue for every OTHER dirty
    variable, and the dataset-switch autosave) commits the already-captured
    draft through exactly the same arithmetic.

    A PARTIAL overlay, unlike Dataset Information's whole-document draft: a
    variable's draft holds only the fields that were touched, so the committed
    values stay underneath it.
    """
    base = resolve_values({}, (values or {}).get(iid), (drafts or {}).get(iid))
    captured = {**base, **(mounted or {})}
    structure = merge_rows(resolve_arrays(array_drafts, arrays, iid), mounted_rows or {})
    return prune_values(captured, structure), structure

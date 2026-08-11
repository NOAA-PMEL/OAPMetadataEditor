"""Pure operations on the `variables-store` payload shape:
`{"variables": [{"instance_id": str, "xsi_type": str}], "next_seq": int}`.

No `dash` imports, no side effects, no module-level mutable state — this module
must be importable with zero dependencies beyond stdlib. Callbacks in
`variables.py` dispatch to these functions; all list/dict arithmetic for the
Variables tab lives here so it can be reasoned about (and, eventually, tested)
independent of Dash wiring.
"""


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
    return [f" #{o}" if totals.get(v["xsi_type"], 0) > 1 else ""
            for v, o in zip(variables, ordinals)]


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
# Nothing below mutates its inputs — every helper returns a new dict (or the
# original object unchanged when there is nothing to do, so the caller's
# equality guard can turn that into `no_update`).
# ---------------------------------------------------------------------------
def values_from_snapshot(field_vals, field_ids, check_vals, check_ids,
                         branch_vals, branch_ids, instance_id) -> dict | None:
    """The `{dotted_path: value}` currently on screen for `instance_id`.

    Takes the three pattern-matching State pairs the Variables editor mounts —
    ordinary leaves (`value`), checkboxes (`checked`) and branch selects
    (`value`) — and keeps only the entries whose id carries this instance_id, so
    a snapshot can never land on a different variable.

    Returns None (not `{}`) when the editor isn't mounted at all, i.e. there was
    nothing to capture: that is what lets a caller leave an existing draft alone
    instead of overwriting it with an empty one.
    """
    if instance_id is None:
        return None
    out: dict = {}
    found = False
    for vals, id_list in ((field_vals, field_ids), (check_vals, check_ids),
                          (branch_vals, branch_ids)):
        for value, cid in zip(vals or [], id_list or []):
            if not isinstance(cid, dict) or cid.get("instance_id") != instance_id:
                continue
            found = True
            out[cid["path"]] = value
    return out if found else None


def resolve_values(defaults: dict, committed: dict | None, draft: dict | None) -> dict:
    """The flat values one variable renders from: descriptor defaults, then its
    COMMITTED values, then its DRAFT — each layer overriding the one before it,
    per field. A draft that exists but is empty therefore renders exactly like the
    committed record, which is different from having no draft only in that the
    caller keeps it around; a draft holding "" for a path genuinely blanks that
    field (the user cleared it) instead of falling back."""
    return {**(defaults or {}), **(committed or {}), **(draft or {})}


def display_name(values: dict | None) -> str:
    """The variable's own name for the list card: its "Full variable name"
    (`standard_name.term`, the same field the Identity card renders — see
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
    """`store` with an empty entry for each id that has none yet — the draft state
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
def resolve_arrays(draft_store: dict | None, committed_store: dict | None,
                   instance_id) -> dict:
    """The row structure in force for ONE variable: its draft entry when it has
    one (even `{}` — the user's working structure), otherwise its committed
    entry, otherwise `{}`.

    `{}` (and a path with no entry inside it) means "no explicit structure",
    which is what makes the form engine fall back to deriving rows from the
    values' own indices — exactly how a new or freshly imported variable renders.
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


def merge_rows(base: dict | None, captured: dict | None) -> dict:
    """`base` structure updated with every path present in `captured`.

    Paths absent from `captured` keep their `base` entry: an array that isn't
    mounted right now (a conditionally hidden card) must not lose its recorded
    structure, and an array the user emptied keeps its explicit `{"row_ids": []}`
    (which is what stops the renderer inferring a starter row back). `next_seq`
    only ever moves forward, so a removal can't hand a retired id out again.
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
    """One variable's structure with a single array path replaced."""
    return {**(arrays or {}), path: {"row_ids": list(row_ids), "next_seq": next_seq}}


def next_row_id(mounted_rows: list, entry: dict | None = None) -> int:
    """The id a newly added row gets for one array path.

    The recorded `next_seq` wins whenever it is ahead of the rows on screen (so a
    removed id is never handed out again); with no recorded entry it falls back to
    one past the highest mounted row. Two separate callbacks react to the same
    "add row" click — one patches the row into the page, the other records the
    structure — and both call THIS function on the same pre-click state, so they
    agree on the new id without communicating.
    """
    highest = max(mounted_rows) + 1 if mounted_rows else 0
    if isinstance(entry, dict) and isinstance(entry.get("next_seq"), int):
        return max(entry["next_seq"], highest)
    return highest


def drop_row_values(values: dict | None, path: str, row: int) -> dict:
    """`values` without every leaf belonging to row `row` of the array at `path`.

    Removing a row must take its values with it, so a later Save can't re-commit
    them and a newly added row can never inherit the deleted one's content.
    """
    prefix = f"{path}.{row}."
    return {k: v for k, v in (values or {}).items() if not k.startswith(prefix)}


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
            head = key[len(prefix):].split(".", 1)[0]
            if head.isdigit() and int(head) not in set(entry.get("row_ids") or []):
                drop = True
                break
        if not drop:
            out[key] = value
    return out


def drop_row(children: list, remove_ids: list[dict], row: int) -> list:
    """Drop the child whose paired id dict has `row == row`, keeping the rest."""
    return [c for c, rid in zip(children, remove_ids) if rid["row"] != row]

"""Pure operations on the Investigators tab's state.

Two payload shapes live here:

- `people-store` — the COMMITTED registry (last explicitly saved investigators,
  in their saved order): `{"people": [<person>, ...], "next_seq": int}`.
- `person-drafts-store` — UNCOMMITTED editor state keyed by the same stable
  `object_id`: `{"<object_id>": <person>, ...}`.

No `dash` imports, no side effects, no module-level mutable state (same rule as
sections/variables/model.py). Every function takes ordinary Python values and
returns new values; inputs are never mutated. Callbacks in `investigators.py`
dispatch to these functions, so the add/remove/reorder/draft/save/clear
arithmetic can be reasoned about independently of the Dash wiring.

Functions that "change" a store return the ORIGINAL value when nothing actually
changed, so callers can compare and `no_update` instead of triggering a repaint.
"""

import copy

from shared.mock_data import ROLE_AUTHOR, empty_person, format_object_id, merge_roles

EMPTY_AFFILIATION = {"name": "", "ror_uri": ""}
EMPTY_RESEARCHER_ID = {"type": "", "value": ""}


# ---------------------------------------------------------------------------
# Committed registry
# ---------------------------------------------------------------------------
def registry(data: dict | None) -> dict:
    """Normalize the committed store payload into `{"people", "next_seq"}`."""
    data = data or {}
    people = list(data.get("people") or [])
    return {"people": people, "next_seq": data.get("next_seq", len(people) + 1)}


def find(people: list, object_id) -> dict | None:
    """The person with that object_id, or None."""
    return next((p for p in people if p.get("object_id") == object_id), None)


def add_person(data: dict | None) -> tuple[dict, str]:
    """Append a blank person under the next `ID00n`.

    Returns `(new_data, new_object_id)`. `next_seq` only ever moves forward, so
    an object_id is never reused after a delete.
    """
    reg = registry(data)
    seq = reg["next_seq"]
    object_id = format_object_id(seq)
    return {"people": reg["people"] + [empty_person(object_id)], "next_seq": seq + 1}, object_id


def remove_person(data: dict | None, object_id, active_id) -> tuple[dict, str | None]:
    """Drop `object_id` from the registry (order otherwise preserved).

    Returns `(new_data, new_active)`: the selection is kept unless it was the
    removed person, in which case it falls back to the first remaining person
    (or nobody).
    """
    reg = registry(data)
    people = [p for p in reg["people"] if p.get("object_id") != object_id]
    if active_id == object_id:
        new_active = people[0]["object_id"] if people else None
    else:
        new_active = active_id
    return {"people": people, "next_seq": reg["next_seq"]}, new_active


def apply_order(data: dict | None, order: list) -> dict:
    """Reorder `people` to match `order` (a list of object_ids); anything the
    reported order didn't include is appended rather than silently dropped.
    `next_seq` is unchanged."""
    reg = registry(data)
    by_id = {p["object_id"]: p for p in reg["people"]}
    ordered = [by_id[oid] for oid in order if oid in by_id]
    leftover = [p for p in reg["people"] if p["object_id"] not in order]
    return {"people": ordered + leftover, "next_seq": reg["next_seq"]}


def commit_person(data: dict | None, person: dict) -> dict:
    """Write `person` over the committed entry with the same object_id.

    Every other investigator and the registry order are left exactly as they
    were; `next_seq` is untouched. Returns the payload unchanged when the
    object_id isn't in the registry (a stale/deleted selection).
    """
    reg = registry(data)
    object_id = person.get("object_id")
    if find(reg["people"], object_id) is None:
        return reg
    return {
        "people": [person if p.get("object_id") == object_id else p for p in reg["people"]],
        "next_seq": reg["next_seq"],
    }


# ---------------------------------------------------------------------------
# Drafts
# ---------------------------------------------------------------------------
def draft_for(drafts: dict | None, data: dict | None, object_id) -> dict | None:
    """The editable record for `object_id`.

    Its draft when one exists, otherwise a fresh copy of the committed record.
    None when the id is missing, unknown, or already deleted — the editor then
    shows its empty state and every editing callback no-ops.
    """
    if object_id is None:
        return None
    committed = find(registry(data)["people"], object_id)
    if committed is None:
        return None
    draft = (drafts or {}).get(object_id)
    return copy.deepcopy(draft if draft is not None else committed)


def set_draft(drafts: dict | None, object_id, person: dict | None) -> dict:
    """`drafts` with `object_id`'s draft set to `person` (all other drafts
    untouched). Returns the original mapping when the draft is already
    identical."""
    drafts = drafts or {}
    if object_id is None or person is None or drafts.get(object_id) == person:
        return drafts
    updated = dict(drafts)
    updated[object_id] = person
    return updated


def blank_draft(drafts: dict | None, object_id) -> dict:
    """`drafts` with `object_id`'s draft replaced by pristine empty-person defaults.

    What the Clear button does: the person stays in the registry and stays
    selected, but everything editable — names, contact, roles, ORCID-populated
    values — goes back to `empty_person`, including its structurally required
    single blank affiliation and researcher-ID rows. The draft is REPLACED rather
    than dropped, so leaving the tab and coming back keeps the cleared state
    instead of rebuilding it from the committed record. All other drafts and the
    committed registry are untouched.
    """
    if object_id is None:
        return drafts or {}
    return set_draft(drafts, object_id, empty_person(object_id))


def drop_draft(drafts: dict | None, object_id) -> dict:
    """`drafts` without `object_id`'s draft (original mapping if it had none)."""
    drafts = drafts or {}
    if object_id not in drafts:
        return drafts
    updated = dict(drafts)
    updated.pop(object_id)
    return updated


# ---------------------------------------------------------------------------
# Validation state (object_ids whose Save has been attempted)
# ---------------------------------------------------------------------------
def mark_attempted(validated: list | None, object_id) -> list:
    """Record that Save was attempted for `object_id` (this is what turns on the
    red required-field cues for that person)."""
    validated = list(validated or [])
    if object_id is None or object_id in validated:
        return validated
    return validated + [object_id]


def clear_attempted(validated: list | None, object_id) -> list:
    """Forget the Save attempt for `object_id` — used by Clear and by delete, so
    no entry is left pointing at an investigator that no longer exists."""
    validated = list(validated or [])
    if object_id is None or object_id not in validated:
        return validated
    return [oid for oid in validated if oid != object_id]


# ---------------------------------------------------------------------------
# The live editor -> a person record
# ---------------------------------------------------------------------------
def snapshot_is_empty(snapshot: tuple) -> bool:
    """True when no person editor is on screen (every pattern-matching State
    resolved to an empty list) — nothing to capture."""
    (_pf_vals, pf_ids, _af_vals, af_ids, _rt_vals, rt_ids, _rv_vals, rv_ids,
     roles_vals) = snapshot
    return not (pf_ids or af_ids or rt_ids or rv_ids or roles_vals)


def person_from_snapshot(base: dict | None, snapshot: tuple) -> dict:
    """Rebuild the edited person from the live editor inputs.

    `snapshot` is the editor's pattern-matching State bundle, in id-registry
    order: person-field values/ids, aff-field values/ids, rid-type values/ids,
    rid-value values/ids, and the roles ChipGroup value(s).

    Starts from a copy of `base` (the draft, or the committed record when no
    draft exists yet) and overwrites only what's actually on screen, so anything
    the editor isn't currently rendering is preserved rather than blanked.
    """
    (pf_vals, pf_ids, af_vals, af_ids, rt_vals, rt_ids, rv_vals, rv_ids,
     roles_vals) = snapshot
    person = copy.deepcopy(base) if base else {}
    for fid, val in zip(pf_ids, pf_vals):
        person[fid["field"]] = (val or "")
    # Affiliations: rebuild from the rows on screen, seeding each from the stored
    # row by index so a subfield that isn't rendered survives.
    existing_affs = (base or {}).get("affiliations") or []
    affs: dict[int, dict] = {}
    for fid, val in zip(af_ids, af_vals):
        idx = fid["idx"]
        row = affs.setdefault(
            idx,
            dict(existing_affs[idx]) if idx < len(existing_affs) else dict(EMPTY_AFFILIATION),
        )
        row[fid["field"]] = (val or "")
    if affs:
        person["affiliations"] = [affs[k] for k in sorted(affs)]
    person["affiliations"] = person.get("affiliations") or [dict(EMPTY_AFFILIATION)]
    # Researcher IDs (type + value from separate inputs, merged by row idx). Only
    # rebuilt when the card is on screen; otherwise the stored list is kept intact.
    if rt_ids or rv_ids:
        rids: dict[int, dict] = {}
        for fid, val in zip(rt_ids, rt_vals):
            rids.setdefault(fid["idx"], dict(EMPTY_RESEARCHER_ID))["type"] = (val or "")
        for fid, val in zip(rv_ids, rv_vals):
            rids.setdefault(fid["idx"], dict(EMPTY_RESEARCHER_ID))["value"] = (val or "")
        person["researcher_ids"] = ([rids[k] for k in sorted(rids)]
                                    or [dict(EMPTY_RESEARCHER_ID)])
    person["researcher_ids"] = person.get("researcher_ids") or [dict(EMPTY_RESEARCHER_ID)]
    # Roles come from a pattern-matched ChipGroup: absent means "not on screen"
    # (no person selected), so the stored roles are left alone. The group reports
    # them in click order; `merge_roles` puts them back into ROLE_OPTIONS order
    # and drops duplicates, so the same selection always stores identically.
    # Ordinary and contextual roles (Author / Data Submitter / Point of Contact)
    # live together in this one list — selecting one never clears another.
    if roles_vals:
        person["roles"] = merge_roles(roles_vals[0] or [])
    person["roles"] = merge_roles(person.get("roles"))
    return person


def cited_authors(people: list) -> list:
    """The dataset's cited authors, IN ORDER.

    Author order is the People-list order — there is no second ordering store,
    list, or control: walk the committed registry as the user arranged it and
    keep everyone carrying the `Author` role. An import never reorders the
    People list to match the source document's `cited_authors` sequence.
    """
    return [p for p in people or [] if ROLE_AUTHOR in (p.get("roles") or [])]


# ---------------------------------------------------------------------------
# Draft mutations (repeatable rows + ORCID merge)
# ---------------------------------------------------------------------------
def add_affiliation(person: dict) -> dict:
    updated = copy.deepcopy(person)
    updated["affiliations"] = (updated.get("affiliations") or []) + [dict(EMPTY_AFFILIATION)]
    return updated


def remove_affiliation(person: dict, idx: int) -> dict:
    updated = copy.deepcopy(person)
    rows = [a for i, a in enumerate(updated.get("affiliations") or []) if i != idx]
    updated["affiliations"] = rows or [dict(EMPTY_AFFILIATION)]
    return updated


def add_researcher_id(person: dict) -> dict:
    updated = copy.deepcopy(person)
    updated["researcher_ids"] = ((updated.get("researcher_ids") or [])
                                 + [dict(EMPTY_RESEARCHER_ID)])
    return updated


def remove_researcher_id(person: dict, idx: int) -> dict:
    updated = copy.deepcopy(person)
    rows = [r for i, r in enumerate(updated.get("researcher_ids") or []) if i != idx]
    updated["researcher_ids"] = rows or [dict(EMPTY_RESEARCHER_ID)]
    return updated


def researcher_id_value(person: dict, idx: int) -> str:
    """The ID value typed into researcher-ID row `idx` (the ORCID iD to look up)."""
    rows = person.get("researcher_ids") or []
    return rows[idx].get("value") or "" if 0 <= idx < len(rows) else ""


def apply_orcid(person: dict, record: dict | None) -> dict:
    """Merge an `orcid_service.lookup()` record into ONE person.

    Only non-empty fields from the record are applied; affiliations are replaced
    wholesale when the record carries any. `record=None` (bad iD / network
    failure) applies nothing.
    """
    if not record:
        return person
    updated = copy.deepcopy(person)
    for key in ("first_name", "last_name", "email", "phone"):
        if record.get(key):
            updated[key] = record[key]
    if record.get("affiliations"):
        updated["affiliations"] = [dict(a) for a in record["affiliations"]]
    return updated

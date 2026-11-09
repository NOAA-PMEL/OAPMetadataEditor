"""Pure operations on the Investigators tab's state.

Three payload shapes live here:

- `people-store`, the COMMITTED registry (the last explicitly saved
  investigators, in their saved order):
  `{"people": [<person>, ...], "next_seq": int}`.
- `person-drafts-store`, UNCOMMITTED editor state keyed by the same stable
  `object_id`: `{"<object_id>": <person>, ...}`.
- `cited-authors-store` / `cited-authors-draft-store`, the dataset's ordered
  citation relationship: `{"authors": [{"object_id", "role", "comment"}, ...]}`.
  List position is author rank and is INDEPENDENT of the registry order above.

No `dash` imports, no side effects, no module-level mutable state, the same rule
as sections/variables/model.py. Every function takes ordinary Python values and
returns new ones; inputs are never mutated. All add, remove, reorder, draft,
save and clear arithmetic lives here, independent of the Dash wiring.

Functions that "change" a store return the ORIGINAL value when nothing actually
changed, so callers can compare and `no_update` instead of triggering a repaint.
"""

import copy

from backend_dash.domain import organization_fields
from backend_dash.domain.mock_data import (
    ROLE_AUTHOR,
    empty_person,
    format_object_id,
    merge_roles,
    person_display_name,
)

# One affiliation row, in the shared canonical organization shape
# (shared/organization_fields.py). A row stored before pass 4A carried one
# ROR-only field; `normalize_organization_row` is the ONE adapter for it, applied
# wherever a stored row is read back here.
EMPTY_AFFILIATION = organization_fields.empty_row()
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


def commit_people(data: dict | None, replacements: dict) -> dict:
    """Write each `{object_id: person}` in `replacements` over the committed entry
    with that object_id, in ONE registry traversal.

    Every investigator without a replacement, the registry order and `next_seq`
    are left exactly as they were, and no object_id is re-sequenced. An id that
    isn't in the registry simply matches nothing; deciding WHICH drafts are
    eligible belongs to the caller (Save commits the selected person, Save &
    continue every drafted one, the dataset-switch autosave only the drafts that
    actually differ), so no commit policy is imposed here.
    """
    reg = registry(data)
    return {
        "people": [
            replacements.get(person.get("object_id"), person) for person in reg["people"]
        ],
        "next_seq": reg["next_seq"],
    }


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
    return commit_people(reg, {object_id: person})


# ---------------------------------------------------------------------------
# Drafts
# ---------------------------------------------------------------------------
def draft_for(drafts: dict | None, data: dict | None, object_id) -> dict | None:
    """The editable record for `object_id`.

    Its draft when one exists, otherwise a fresh copy of the committed record.
    None when the id is missing, unknown, or already deleted, in which case the
    editor shows its empty state and every editing callback no-ops.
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
    selected, but everything editable (names, contact, roles, ORCID-populated
    values) goes back to `empty_person`, including its structurally required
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
    """Forget the Save attempt for `object_id`. Used by Clear and by delete, so
    no entry is left pointing at an investigator who is no longer registered."""
    validated = list(validated or [])
    if object_id is None or object_id not in validated:
        return validated
    return [oid for oid in validated if oid != object_id]


# ---------------------------------------------------------------------------
# The live editor -> a person record
# ---------------------------------------------------------------------------
def snapshot_is_empty(snapshot: tuple) -> bool:
    """True when no person editor is on screen, meaning every pattern-matching
    State resolved to an empty list, so there is nothing to capture."""
    (_pf_vals, pf_ids, _af_vals, af_ids, _rt_vals, rt_ids, _rv_vals, rv_ids, roles_vals) = snapshot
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
    (pf_vals, pf_ids, af_vals, af_ids, rt_vals, rt_ids, rv_vals, rv_ids, roles_vals) = snapshot
    person = copy.deepcopy(base) if base else {}
    for fid, val in zip(pf_ids, pf_vals):
        person[fid["field"]] = val or ""
    # Affiliations: rebuild from the rows on screen, seeding each from the stored
    # row by index so a subfield that isn't rendered survives.
    existing_affs = (base or {}).get("affiliations") or []
    affs: dict[int, dict] = {}
    for fid, val in zip(af_ids, af_vals):
        idx = fid["idx"]
        # Seeded from the STORED row, normalized, so every field the editor is not
        # rendering right now (a description, the imported-organization marker)
        # survives the capture instead of being rebuilt away.
        row = affs.setdefault(
            idx,
            organization_fields.normalize_organization_row(existing_affs[idx])
            if idx < len(existing_affs)
            else organization_fields.empty_row(),
        )
        row[fid["field"]] = val if val is not None else ""
    if affs:
        person["affiliations"] = [affs[k] for k in sorted(affs)]
    person["affiliations"] = person.get("affiliations") or [dict(EMPTY_AFFILIATION)]
    # Researcher IDs (type + value from separate inputs, merged by row idx). Only
    # rebuilt when the card is on screen; otherwise the stored list is kept intact.
    if rt_ids or rv_ids:
        rids: dict[int, dict] = {}
        for fid, val in zip(rt_ids, rt_vals):
            rids.setdefault(fid["idx"], dict(EMPTY_RESEARCHER_ID))["type"] = val or ""
        for fid, val in zip(rv_ids, rv_vals):
            rids.setdefault(fid["idx"], dict(EMPTY_RESEARCHER_ID))["value"] = val or ""
        person["researcher_ids"] = [rids[k] for k in sorted(rids)] or [dict(EMPTY_RESEARCHER_ID)]
    person["researcher_ids"] = person.get("researcher_ids") or [dict(EMPTY_RESEARCHER_ID)]
    # Roles come from a pattern-matched ChipGroup: absent means "not on screen"
    # (no person selected), so the stored roles are left alone. The group reports
    # them in click order; `merge_roles` puts them back into ROLE_OPTIONS order
    # and drops duplicates, so the same selection always stores identically.
    # Ordinary and contextual roles (Author / Data Submitter / Point of Contact)
    # live together in this one list, and selecting one never clears another.
    if roles_vals:
        person["roles"] = merge_roles(roles_vals[0] or [])
    person["roles"] = merge_roles(person.get("roles"))
    return person


# ---------------------------------------------------------------------------
# Cited authors: an independently ordered list of REFERENCES to people
# ---------------------------------------------------------------------------
# `cited-authors-store` / `cited-authors-draft-store` payload:
#   {"authors": [{"object_id": str, "role": str, "comment": str}, ...]}
# List POSITION is author rank (index 0 is the first author). It is deliberately
# not derived from the People-list order or from anyone's `roles`: People owns
# person DETAILS, this owns the citation RELATIONSHIP, and no person data is ever
# copied in here. `role` and `comment` come from the source XML when a record was
# imported, and default to `Author` / "" for a relationship added by hand. Any
# other key an import preserved (e.g. the source `index` attribute) is carried
# through untouched and given no meaning.
def cited_registry(data: dict | None) -> list:
    """The ordered author references in a cited-author store payload.

    Accepts None (or a payload with no `authors`) as an empty list. Rows that
    aren't dicts, or that carry no `object_id`, are dropped: a reference that
    can't name a person is not a citation entry.
    """
    rows = (data or {}).get("authors") or []
    return [r for r in rows if isinstance(r, dict) and (r.get("object_id") or "")]


def cited_payload(refs: list) -> dict:
    """`refs` wrapped in the store payload shape."""
    return {"authors": list(refs or [])}


def effective_cited(data: dict | None, draft: dict | None) -> list:
    """The cited-author list currently IN FORCE: the draft when one exists, else
    the committed list.

    Tested with `is not None`, never truthiness, so an explicitly emptied draft
    (`{"authors": []}`) correctly wins over a non-empty committed list instead of
    falling back to it.
    """
    return cited_registry(draft if draft is not None else data)


def author_ids(refs: list) -> list:
    """The referenced object_ids, in citation order."""
    return [r["object_id"] for r in cited_registry({"authors": refs})]


def is_cited_author(refs: list, object_id) -> bool:
    return object_id is not None and object_id in author_ids(refs)


def add_author(refs: list, object_id) -> list:
    """`refs` with `object_id` APPENDED as the last author (a new relationship
    defaults to `Author` with no comment). Already-cited authors keep their rank;
    the original list is returned when nothing changes."""
    refs = list(refs or [])
    if object_id is None or is_cited_author(refs, object_id):
        return refs
    return refs + [{"object_id": object_id, "role": ROLE_AUTHOR, "comment": ""}]


def remove_author(refs: list, object_id) -> list:
    """`refs` without `object_id`. Every other author's RELATIVE order is
    preserved, so dropping one never re-ranks the rest."""
    refs = list(refs or [])
    if not is_cited_author(refs, object_id):
        return refs
    return [r for r in refs if r.get("object_id") != object_id]


def person_has_author_role(person: dict) -> bool:
    """True when the person's UI role projection carries `Author`.

    The chip is the projection, not the source of truth: this only reports what
    the editor currently shows, so `sync_author_role` can bring the canonical
    cited-author list into line with it.
    """
    return ROLE_AUTHOR in ((person or {}).get("roles") or [])


def sync_author_role(refs: list, object_id, is_author: bool) -> list:
    """Make `object_id`'s cited-author membership match the Author role chip.

    Selecting Author appends them last; deselecting it removes them. This is the
    ONE direction the projection is written in: the chip edits membership here,
    and this list stays canonical for both membership and order.
    """
    return add_author(refs, object_id) if is_author else remove_author(refs, object_id)


def apply_author_order(refs: list, order: list) -> list:
    """Reorder `refs` to match `order` (a list of object_ids), defensively.

    Ids in `order` that aren't cited authors are IGNORED (a stale drag event
    cannot invent an author), a repeated id is honoured once, and any current
    author the reported order left out is APPENDED rather than silently dropped,
    the same rule `apply_order` uses for the People list.
    """
    refs = cited_registry({"authors": refs})
    by_id = {r["object_id"]: r for r in refs}
    seen: list = []
    for oid in order or []:
        if oid in by_id and oid not in seen:
            seen.append(oid)
    ordered = [by_id[oid] for oid in seen]
    leftover = [r for r in refs if r["object_id"] not in seen]
    return ordered + leftover


def sanitize_authors(refs: list, people: list) -> list:
    """`refs` with every reference to a person who is no longer registered
    dropped, and any duplicate id collapsed to its first (highest-ranked)
    occurrence. Order is otherwise untouched, so this can never leave a dangling
    author id behind or re-rank the survivors."""
    known = {p.get("object_id") for p in people or []}
    kept: list = []
    seen: set = set()
    for ref in cited_registry({"authors": refs}):
        oid = ref["object_id"]
        if oid not in known or oid in seen:
            continue
        seen.add(oid)
        kept.append(ref)
    return kept


def effective_authors(cited: dict | None, cited_draft: dict | None, data: dict | None) -> list:
    """The cited-author list IN FORCE (draft over committed), with references to
    people who are no longer registered dropped.

    Never manufactures a draft: this only reads. The ONE place that resolution
    lives, so the Author-chip sync, Save, Save & continue and the dataset-switch
    autosave cannot disagree about which authors a commit would write. Each
    caller still decides WHEN to resolve and which people registry to resolve
    against.
    """
    return sanitize_authors(effective_cited(cited, cited_draft), registry(data)["people"])


def resolve_authors(refs: list, data: dict | None, drafts: dict | None) -> list:
    """The cited authors as DISPLAY rows, in citation order.

    Each row is `{"object_id", "name", "affiliation"}`, resolved live against the
    People registry with that person's draft winning when they have one (tested
    by key/None, never truthiness), so a renamed-but-unsaved investigator shows
    their working name. References to people who no longer exist are skipped, so
    the modal can never list a deleted investigator.
    """
    people = registry(data)["people"]
    drafts = drafts or {}
    rows: list = []
    for object_id in author_ids(refs):
        committed = find(people, object_id)
        if committed is None:
            continue
        draft = drafts.get(object_id)
        person = draft if draft is not None else committed
        affiliations = person.get("affiliations") or []
        affiliation = next((a.get("name", "").strip() for a in affiliations if a.get("name")), "")
        rows.append(
            {
                "object_id": object_id,
                "name": person_display_name(person),
                "affiliation": affiliation,
            }
        )
    return rows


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
    updated["researcher_ids"] = (updated.get("researcher_ids") or []) + [dict(EMPTY_RESEARCHER_ID)]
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

    Only non-empty fields from the record are applied; affiliations are ENRICHED,
    never replaced. `record=None` (bad iD / network failure) applies nothing.

    ORCID rows arrive in the legacy `{name, ror_uri}` shape and carry no
    description, role or comment, so a wholesale replacement would erase the
    reference annotations and imported presence metadata the editor already
    holds. `organization_fields.merge_affiliations` is the one policy: it matches
    on the organization's name and typed identifier, overwrites only the fields
    ORCID actually supplied, keeps existing rows the response does not mention,
    and appends unmatched or ambiguous ones instead of choosing a row.
    """
    if not record:
        return person
    updated = copy.deepcopy(person)
    for key in ("first_name", "last_name", "email", "phone"):
        if record.get(key):
            updated[key] = record[key]
    if record.get("affiliations"):
        updated["affiliations"] = organization_fields.merge_affiliations(
            updated.get("affiliations") or [], record["affiliations"]
        )
    return updated

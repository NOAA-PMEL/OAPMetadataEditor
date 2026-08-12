"""Investigator identity normalization + reference remapping for imported records.

Every dataset-loading path (XML upload, DOI autofill, NCEI-accession autofill)
funnels through here before anything reaches a live store, so there is ONE
identity-repair implementation rather than one per entry point.

Pure functions only: ordinary dicts in, new dicts out. No Dash, no network, no
I/O: `shared/import_service.py` does the parsing and fetching, then calls
`normalize_document` on the parsed payload.

Policy (deliberately conservative):

- An imported `object_id` is KEPT when it is a usable token and identifies
  exactly one imported investigator, so the identities the source document's own
  references use (`DS001`, `INV001`, …) survive the import.
- A new id is generated ONLY for a record whose imported id is missing,
  malformed, or shared with another imported record. Everyone else keeps theirs,
  one bad record never re-sequences the rest.
- Generated ids use the app's own generator (`mock_data.format_object_id`), and
  `next_seq` is pushed past every `ID###` in the final registry so a later manual
  "Add person" can't collide with an imported record.
- Two <person> records are treated as ONE investigator only when they carry the
  same non-empty authoritative source-person URL (`consolidate_by_source_url`).
  Identity is never derived from name, email, phone, ORCID, researcher id,
  affiliation, list position, or display order.

Reference resolution is all-or-nothing: an old id that pointed at two records
(ambiguous) or at no record (unknown) is reported as an `ImportProblem` and the
caller abandons the whole replacement. Nothing is guessed, redirected, or
silently dropped.
"""

from __future__ import annotations

import copy
import re
from typing import NamedTuple

from shared.mock_data import format_object_id, merge_roles

# Parse-time-only key: the record's authoritative source-person URL, set by
# `import_service._map_person`. Two <person> elements carrying the SAME non-empty
# URL are the same real investigator (the source system's own identity), so they
# are consolidated before ids are normalized. Stripped from every record before
# it leaves this module; it is never an Investigator field.
SOURCE_URL_KEY = "_source_url"

# Repeatable child arrays merged as an ordered union when records consolidate;
# every other key is a scalar and must agree (see consolidate_by_source_url).
_LIST_FIELDS = ("affiliations", "researcher_ids", "roles")
# Not compared when consolidating: the ids being consolidated, the arrays merged
# separately, and the URL that matched.
_UNCOMPARED_FIELDS = ("object_id", SOURCE_URL_KEY) + _LIST_FIELDS

# The ids this app generates: ID001, ID002, …
_GENERATED_RE = re.compile(r"^ID(\d+)$")
# What counts as a usable object_id: a single XML-attribute-safe token. This is
# the smallest rule that covers every id the app already generates and every id
# the sample records already carry, not a new identity format.
_VALID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")


class ImportProblem(NamedTuple):
    """One reason an imported dataset can't be applied.

    `path` is the metadata location of the offending reference (e.g.
    "cited_authors.author[1]"), `old_id` the imported value that couldn't be
    resolved. Kept internal: callers surface the failure through the existing
    import/autofill status area.
    """

    path: str
    old_id: str
    reason: str

    def describe(self) -> str:
        target = f' "{self.old_id}"' if self.old_id else ""
        return f"{self.path}: {self.reason}{target}"


class IdentityMap(NamedTuple):
    """What normalization did to the imported investigator ids.

    unique      old_id -> final_id, for old ids carried by EXACTLY ONE imported
                investigator (kept as-is, or uniquely remapped when malformed).
                These are the only ids a reference can safely resolve through.
    ambiguous   old_id -> the several final ids it turned into. Recorded per
                source-record occurrence and never collapsed: references to such
                an id are unresolvable by definition.
    generated   final ids given to investigators whose imported id was missing,
                no old id can target them.
    assignments (old_id_or_"", final_id) per imported investigator, in import
                order, so occurrence-level detail is never lost.
    """

    unique: dict
    ambiguous: dict
    generated: tuple
    assignments: tuple

    def resolve(self, old_id):
        """Resolve one imported reference.

        Returns `(status, final_id)` with status in:
          "empty"     no reference was given (optional or blank; leave it alone)
          "resolved"  final_id is the investigator it refers to
          "ambiguous" the old id identified more than one imported record
          "unknown"   the old id identified no imported record
        """
        key = (old_id or "").strip()
        if not key:
            return "empty", ""
        if key in self.unique:
            return "resolved", self.unique[key]
        if key in self.ambiguous:
            return "ambiguous", ""
        return "unknown", ""


class NormalizedImport(NamedTuple):
    """The pipeline's result: a ready-to-apply payload, or the reasons it isn't.

    `document` is None whenever `problems` is non-empty; there is no partial
    success, so a caller either applies the whole normalized document or leaves
    the current dataset untouched.
    """

    document: dict | None
    problems: tuple
    identity: IdentityMap | None = None

    @property
    def ok(self) -> bool:
        return self.document is not None and not self.problems

    def summary(self) -> str:
        """One-line internal detail for diagnostics (never rendered as UI)."""
        return "; ".join(p.describe() for p in self.problems)


def is_valid_object_id(value) -> bool:
    """True when `value` is usable as an investigator object_id."""
    return isinstance(value, str) and bool(_VALID_RE.match(value.strip()))


def _sequence_of(object_id: str) -> int:
    match = _GENERATED_RE.match(object_id or "")
    return int(match.group(1)) if match else 0


def next_sequence(object_ids) -> int:
    """The first `ID###` sequence number free given `object_ids`."""
    highest = max((_sequence_of(oid) for oid in object_ids), default=0)
    return highest + 1


def _normalize_source_url(value) -> str:
    """The only URL normalization applied: surrounding whitespace is trimmed.

    Nothing else: no host or scheme rewriting, no path-only comparison, no network
    lookups. Two URLs are the same identity only when they are the same string.
    """
    return value.strip() if isinstance(value, str) else ""


def _merge_rows(base_rows, extra_rows, keys: tuple) -> list:
    """Ordered union of two repeatable child arrays.

    First-seen order is preserved, exact duplicates (compared on `keys`, each
    stripped) are dropped, and the canonical all-empty placeholder row is not
    carried into a list that has real content.
    """
    merged: list = []
    seen: set = set()
    for row in list(base_rows or []) + list(extra_rows or []):
        if not isinstance(row, dict):
            continue
        signature = tuple((row.get(k) or "").strip() for k in keys)
        if not any(signature) or signature in seen:
            continue
        seen.add(signature)
        merged.append(row)
    return merged


def _merge_person(base: dict, other: dict, url: str) -> tuple[dict, list]:
    """Consolidate `other` into `base` (both proven to be the same investigator).

    Repeatable arrays become an ordered union; an empty scalar is filled from the
    other record's non-empty value. Two non-empty scalars that genuinely differ
    are NOT silently resolved; the conflict is reported and the import fails.
    """
    merged = copy.deepcopy(base)
    problems: list = []

    for key, value in (other or {}).items():
        if key in _UNCOMPARED_FIELDS:
            continue
        current = merged.get(key)
        if isinstance(current, str) and isinstance(value, str):
            if not current.strip():
                merged[key] = value
            elif value.strip() and current.strip() != value.strip():
                problems.append(
                    ImportProblem(
                        f"people[url={url}].{key}",
                        other.get("object_id") or "",
                        f"two source records for the same person disagree on this "
                        f"field ({current.strip()!r} vs {value.strip()!r}), imported as",
                    )
                )
        elif not current and value:
            merged[key] = value

    affiliations = _merge_rows(
        base.get("affiliations"), (other or {}).get("affiliations"), ("name", "ror_uri")
    )
    merged["affiliations"] = affiliations or [{"name": "", "ror_uri": ""}]
    researcher_ids = _merge_rows(
        base.get("researcher_ids"), (other or {}).get("researcher_ids"), ("type", "value")
    )
    merged["researcher_ids"] = researcher_ids or [{"type": "", "value": ""}]
    # Roles are an ordered union, not a scalar to agree on: two source records for
    # the same investigator may each carry a different role, and the consolidated
    # person keeps both (in ROLE_OPTIONS order, without duplicates).
    merged["roles"] = merge_roles(base.get("roles"), (other or {}).get("roles"))
    return merged, problems


def consolidate_by_source_url(people: list) -> tuple[list, list, list]:
    """Fold separate <person> records that share one authoritative source URL.

    A record's identity here comes ONLY from that URL, never from a name, email,
    phone, ORCID, researcher id, or affiliation. Records with no URL, or with a
    URL nobody else carries, are left completely alone.

    Returns `(people, alias_pairs, problems)`:
      people       one record per real investigator, in first-occurrence order,
                   each keeping the FIRST record's object_id (the identity layer
                   below decides whether that id survives).
      alias_pairs  (dropped_record_object_id, surviving_record_position) for every
                   consolidated record, so every original source id can still be
                   resolved to the final canonical investigator.
      problems     conflicting scalars; consolidation is abandoned, not guessed.
    """
    consolidated: list = []
    position_by_url: dict = {}
    alias_pairs: list = []
    problems: list = []

    for person in people or []:
        url = _normalize_source_url((person or {}).get(SOURCE_URL_KEY))
        position = position_by_url.get(url) if url else None
        if position is None:
            if url:
                position_by_url[url] = len(consolidated)
            consolidated.append(copy.deepcopy(person or {}))
            continue
        merged, conflicts = _merge_person(consolidated[position], person, url)
        problems.extend(conflicts)
        consolidated[position] = merged
        alias_id = str((person or {}).get("object_id") or "").strip()
        if alias_id:
            alias_pairs.append((alias_id, position))

    return consolidated, alias_pairs, problems


def attach_aliases(identity: IdentityMap, alias_pairs: list) -> IdentityMap:
    """Extend `identity` so every consolidated source id resolves to its final id.

    Many aliases may point at one canonical investigator. An alias that would
    have to mean two different investigators (it also belongs to a surviving
    record, or two consolidations claim it) is recorded as AMBIGUOUS rather than
    resolved, which makes any reference through it fail the import.
    """
    unique = dict(identity.unique)
    ambiguous = {k: tuple(v) for k, v in identity.ambiguous.items()}

    for alias_id, position in alias_pairs or []:
        if position >= len(identity.assignments):
            continue
        final_id = identity.assignments[position][1]
        if alias_id in ambiguous:
            if final_id not in ambiguous[alias_id]:
                ambiguous[alias_id] = ambiguous[alias_id] + (final_id,)
            continue
        existing = unique.get(alias_id)
        if existing is None:
            unique[alias_id] = final_id
        elif existing != final_id:
            unique.pop(alias_id, None)
            ambiguous[alias_id] = (existing, final_id)

    return IdentityMap(
        unique=unique,
        ambiguous=ambiguous,
        generated=identity.generated,
        assignments=identity.assignments,
    )


def normalize_people(people: list) -> tuple[list, IdentityMap, int]:
    """Repair only the invalid imported identities.

    Returns `(people, identity_map, next_seq)`. Import ORDER is preserved
    exactly; id assignment is independent of it.
    """
    raw_ids = [str((p or {}).get("object_id") or "").strip() for p in people]

    counts: dict[str, int] = {}
    for raw in raw_ids:
        if raw:
            counts[raw] = counts.get(raw, 0) + 1

    # Ids that survive untouched: usable, and carried by exactly one record.
    kept = {raw for raw in raw_ids if raw and counts[raw] == 1 and is_valid_object_id(raw)}
    taken = set(kept)
    seq = next_sequence(taken)

    def _mint() -> str:
        nonlocal seq
        candidate = format_object_id(seq)
        while candidate in taken:
            seq += 1
            candidate = format_object_id(seq)
        taken.add(candidate)
        seq += 1
        return candidate

    normalized: list = []
    assignments: list = []
    unique: dict = {}
    ambiguous: dict = {}
    generated: list = []

    for person, raw in zip(people, raw_ids):
        final_id = raw if raw in kept else _mint()
        record = dict(person or {})
        # Parse-time identity data, never an Investigator field.
        record.pop(SOURCE_URL_KEY, None)
        record["object_id"] = final_id
        normalized.append(record)
        assignments.append((raw, final_id))
        if not raw:
            # Missing id: the record gets an identity, but nothing can point at it.
            generated.append(final_id)
        elif counts[raw] == 1:
            # Kept as-is, or uniquely remapped because it was malformed; either
            # way the old value identifies exactly this one record.
            unique[raw] = final_id
        else:
            # Duplicated in the source: every occurrence gets its own new id and
            # the old value is unusable for resolving references.
            ambiguous.setdefault(raw, []).append(final_id)

    identity = IdentityMap(
        unique=unique,
        ambiguous={k: tuple(v) for k, v in ambiguous.items()},
        generated=tuple(generated),
        assignments=tuple(assignments),
    )
    # Keep the registry's own counter past every generated-format id in it, so a
    # later manual "Add person" can never re-mint an imported id.
    return normalized, identity, next_sequence(p["object_id"] for p in normalized)


def apply_reference(document: dict, target: dict, final_id: str) -> None:
    """Write a normalized investigator id into the payload field it belongs to.

    `target` is the precise destination the parser recorded for this reference,
    never a search, never a recursive string replacement, so only fields
    confirmed to BE investigator references are ever rewritten. A target with no
    recognized `kind` writes nothing.

    `person_role` is the document-level case (data_submitter / cited_authors /
    dataset_contact): instead of rewriting a value it ADDS the relationship's
    contextual role to the canonical person the reference resolved to. Because
    `final_id` is the post-normalization, post-consolidation id, the role always
    lands on the single surviving record, so several source ids folded into one
    investigator contribute their roles to that one person, and a person named in
    several relationships accumulates all of them. `merge_roles` keeps the result
    duplicate-free and in ROLE_OPTIONS order, and never drops the person's own
    role, so contextual and ordinary roles coexist.
    """
    kind = (target or {}).get("kind")
    if kind == "variable_value":
        values = (document.get("variables") or {}).get("values") or {}
        record = values.get(target.get("instance_id"))
        if record is not None:
            record[target["key"]] = final_id
    elif kind == "special_value":
        values = (document.get("special_sections") or {}).get("values")
        if values is not None:
            values[target["key"]] = final_id
    elif kind == "person_role":
        role = target.get("role")
        if not role:
            return
        for person in document.get("people") or []:
            if person.get("object_id") == final_id:
                # Rebound, never mutated in place: `normalize_people` shallow-copies
                # each record, so its `roles` list can still be shared with the
                # caller's input.
                person["roles"] = merge_roles(person.get("roles"), [role])
                break


def remap_references(references, identity: IdentityMap) -> tuple[list, list]:
    """Point every imported investigator reference at its final id.

    `references` is a list of `{"path": str, "object_id": str}` produced by the
    parser for the document's confirmed person references. Returns
    `(remapped, problems)`; a blank reference keeps its blank value.
    """
    remapped: list = []
    problems: list = []
    for reference in references or []:
        path = reference.get("path", "")
        old_id = reference.get("object_id") or ""
        status, final_id = identity.resolve(old_id)
        if status == "empty":
            remapped.append({**reference, "object_id": ""})
        elif status == "resolved":
            remapped.append({**reference, "object_id": final_id})
        elif status == "ambiguous":
            problems.append(
                ImportProblem(
                    path,
                    old_id,
                    "the record uses this investigator id more than once, so this "
                    "reference can't identify one person:",
                )
            )
        else:
            problems.append(
                ImportProblem(
                    path,
                    old_id,
                    "no imported investigator has the id",
                )
            )
    return remapped, problems


def normalize_document(document: dict | None) -> NormalizedImport:
    """Normalize a parsed dataset payload's investigator identities + references.

    On success the returned document is the caller's payload with `people`
    (normalized ids, original order), `people_references` (remapped), and
    `next_seq` replaced, AND every reference applied: a value reference (a
    Variables `personSelect`, a Special Sections person field) rewritten to the
    final id, and a document-level relationship reference (data_submitter /
    cited_authors / dataset_contact) folded into its canonical person's roles.
    People order is never changed to match a relationship section's order. On any
    unresolvable reference the document is None and the caller must leave the
    current dataset in place.
    """
    if not document:
        return NormalizedImport(
            None,
            (ImportProblem("document", "", "the file isn't a readable OCADS metadata record"),),
        )

    # 1. Separate <person> records that share one authoritative source URL are the
    #    same investigator, so fold them together BEFORE any id is assigned and
    #    consolidated record gets a single final id and every source id it
    #    absorbed can still resolve to it.
    consolidated, alias_pairs, conflicts = consolidate_by_source_url(document.get("people") or [])
    if conflicts:
        return NormalizedImport(None, tuple(conflicts))

    # 2. Normalize the surviving records' ids, then teach the map every alias.
    people, identity, next_seq = normalize_people(consolidated)
    identity = attach_aliases(identity, alias_pairs)

    references, problems = remap_references(document.get("people_references"), identity)
    if problems:
        return NormalizedImport(None, tuple(problems), identity)

    normalized = copy.deepcopy(document)
    normalized["people"] = people
    normalized["people_references"] = references
    normalized["next_seq"] = next_seq
    # Apply each reference for real, not just in the sidecar: final ids into the
    # payload fields, contextual roles onto the canonical people.
    for reference in references:
        target = reference.get("target")
        object_id = reference.get("object_id") or ""
        if target and object_id:
            apply_reference(normalized, target, object_id)
    return NormalizedImport(normalized, (), identity)


def reconcile_active(active_id, people: list):
    """The investigator to select after a dataset replacement.

    The current selection is kept only when that id exists in the NEW registry;
    otherwise the existing convention applies: the first imported investigator,
    or nobody when none were imported.
    """
    ids = [p.get("object_id") for p in people or []]
    if active_id in ids:
        return active_id
    return ids[0] if ids else None

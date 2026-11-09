"""Browser-side dataset snapshots and the dataset registry.

Pure helpers only: no Dash imports, no callbacks, no mutable module-level state.
Everything here is plain JSON-serializable data, because every value ends up in a
`dcc.Store` with `storage_type="session"`.

The multi-dataset model is deliberately lopsided:

    ACTIVE dataset   -> the existing live committed/draft stores (authoritative)
    INACTIVE datasets -> snapshots parked in `ids.STORE_DATASETS`

Nothing outside this module, the import callbacks and the dataset transitions
(`shared/dataset_persistence.py`, app.py) knows about dataset ids. Discard, Clear,
Overview, validation and export all keep operating on the live stores exactly as
before; the registry only records the most recent BOUNDARY snapshot of each
dataset: the moment an import pushed it aside, the moment the user switched away
from it, or the moment the header Save committed it. An entry may also carry its
DATABASE binding (`persistence`), see `persistence_of`.

"Snapshot" here means browser-side Dash state ONLY. It is not an XML document,
not the normalized import document, and it never touches parsing, serialization,
element ordering or identity repair.
"""

import copy
from uuid import uuid4

# Each editable section's PURE state model, so the autosave-on-switch pass
# below reuses that section's own Save arithmetic instead of re-deriving it.
# None of them import Dash or anything under `shared/`, so this closes no
# import cycle.
from backend_dash.domain import form_state
from backend_dash.models import citation as citation_model
from backend_dash.models import extensions as extensions_model
from backend_dash.models import investigators as investigators_model
from backend_dash.models import variables as variables_model

# The store-id registry, so the snapshot order below can name the actual stores
# instead of a second list having to be kept in step with them. `ids` imports
# nothing at all (not Dash, not this module), so this closes no cycle and keeps
# this module Dash-free.
#
# `form_state` carries the ONE meaningful-change policy the three
# descriptor-driven finalizers below share (it imports only
# `shared/row_structure.py`, so it closes no cycle either): COMMITTING prepared
# state and REPORTING a metadata edit are separate decisions, and a capture that
# merely materializes inferred row structure, records untouched placeholders or
# respells a blank value is not an edit.
from frontend_dash.shared import ids

# `reconcile_active` is the same selection rule an import applies after replacing
# a dataset, reused to choose what a re-opened stored dataset selects. Pure, and
# it imports no Dash.
from backend_dash.services.import_identity import reconcile_active
from backend_dash.models.dataset import DatasetValidationError

# Mirrors layout.DEFAULT_DATASET_LABEL. Duplicated rather than imported because
# layout.py imports sections.upload.upload, which imports this module; importing
# layout back here would close that cycle.
DEFAULT_DATASET_LABEL = "Untitled dataset"

# ---------------------------------------------------------------------------
# The canonical snapshot shape
# ---------------------------------------------------------------------------
# THE order for this module, and the ONE place the dataset's live stores are
# listed. Each entry pairs a canonical snapshot key with the store that holds it,
# so the snapshot order and the callbacks' Output/State order are the same
# declaration rather than three hand-aligned lists: the coordinated import
# callbacks in sections/upload/upload.py and the atomic dataset switch in app.py
# build their live Outputs and States from this tuple (see
# shared/dataset_callback_io.py), and `snapshot_to_outputs` returns values in
# exactly the order those Outputs were declared in.
#
# The order is load bearing. Adding a store means adding ONE row here, plus its
# SNAPSHOT_TYPES entry (and its REPLACEMENT_KEYS entry when the import path
# produces it); the checks below refuse a mismatch at import time.
#
# Deliberately EXCLUDED, because they are app/session state rather than dataset
# state: the active section, modal state, import/upload-incoming/parse-timer
# state, notifications, and the browser-written reorder stores.
LIVE_STORE_BINDINGS = (
    ("people", ids.STORE_PEOPLE),
    ("active_person", ids.STORE_ACTIVE_PERSON),
    ("citation", ids.STORE_CITATION),
    ("citation_draft", ids.STORE_CITATION_DRAFT),
    ("citation_arrays", ids.STORE_CITATION_ARRAYS),
    ("citation_arrays_draft", ids.STORE_CITATION_ARRAYS_DRAFT),
    ("person_drafts", ids.STORE_PERSON_DRAFTS),
    ("validated_people", ids.STORE_VALIDATED_PEOPLE),
    ("variables", ids.STORE_VARIABLES),
    ("variable_values", ids.STORE_VARIABLE_VALUES),
    ("variable_drafts", ids.STORE_VARIABLE_DRAFTS),
    ("active_variable", ids.STORE_ACTIVE_VARIABLE),
    ("special_values", ids.STORE_SPECIAL_VALUES),
    ("extensions_arrays", ids.STORE_EXTENSIONS_ARRAYS),
    ("variable_arrays", ids.STORE_VARIABLE_ARRAYS),
    ("variable_array_drafts", ids.STORE_VARIABLE_ARRAY_DRAFTS),
    ("special_draft", ids.STORE_SPECIAL_DRAFT),
    ("extensions_arrays_draft", ids.STORE_EXTENSIONS_ARRAYS_DRAFT),
    ("cited_authors", ids.STORE_CITED_AUTHORS),
    ("cited_authors_draft", ids.STORE_CITED_AUTHORS_DRAFT),
    ("dataset_file", ids.STORE_DATASET_FILE),
    ("provenance", ids.STORE_PROVENANCE),
)

# Derived, never hand-written: the snapshot keys in live-store order.
SNAPSHOT_KEYS = tuple(key for key, _store_id in LIVE_STORE_BINDINGS)

# How many live stores one dataset occupies. Callbacks that splice the live block
# into a longer Output list size their `no_update` placeholder tuples from this
# plus their own callback-specific outputs, so adding a store cannot leave a
# return tuple one value short.
SNAPSHOT_SIZE = len(SNAPSHOT_KEYS)

# The order `upload._dataset_replacement()` returns its 21 values in, taken from
# that function's own per-value comments. It differs from SNAPSHOT_KEYS above
# (the Special Sections and Variables draft/array groups are interleaved
# differently), which is exactly why the mapping is spelled out here once instead
# of being re-derived at each call site.
REPLACEMENT_KEYS = (
    "people",
    "active_person",
    "citation",
    "citation_draft",
    "citation_arrays",
    "citation_arrays_draft",
    "person_drafts",
    "validated_people",
    "variables",
    "variable_values",
    "variable_drafts",
    "active_variable",
    "special_values",
    "extensions_arrays",
    "special_draft",
    "extensions_arrays_draft",
    "variable_arrays",
    "variable_array_drafts",
    "cited_authors",
    "cited_authors_draft",
    "provenance",
)

# Membership only: the import path produces every snapshot key except the
# filename fallback, which `snapshot_from_replacement` supplies separately. This
# deliberately says nothing about ORDER, because the two orders genuinely differ.
if set(REPLACEMENT_KEYS) != set(SNAPSHOT_KEYS) - {"dataset_file"}:
    raise ValueError("Import replacement keys do not match snapshot keys")


def _clone(value):
    """A detached copy, so a snapshot can never alias a live store's payload."""
    return copy.deepcopy(value)


def snapshot_from_live(values) -> dict:
    """A snapshot built from the live stores, `values` being their current data
    in SNAPSHOT_KEYS order (see `upload.LIVE_STATES`, which declares them in that
    same order).

    Values are copied verbatim: `None` and `{}` are DIFFERENT draft states and
    both survive this untouched. Nothing here tests a draft for truthiness.
    """
    values = tuple(values)
    if len(values) != len(SNAPSHOT_KEYS):
        raise ValueError(
            f"snapshot_from_live expects {len(SNAPSHOT_KEYS)} values, got {len(values)}"
        )
    return {key: _clone(value) for key, value in zip(SNAPSHOT_KEYS, values)}


def snapshot_from_replacement(replacement, dataset_file=None) -> dict:
    """The same canonical snapshot, built from what `_dataset_replacement()`
    produced for a freshly imported document, plus that import's filename
    fallback (`dataset_file`: the uploaded file's name for an XML import, `None`
    for a DOI or accession import).

    `replacement` is consumed positionally against REPLACEMENT_KEYS, so this
    module never re-derives, reorders or reinterprets the imported values: the
    import path keeps producing exactly what it produces today (imported
    committed data populated, person drafts `{}`, citation draft `None`, variable
    drafts `{}`, Special Sections draft `None`, repeatable-row draft structures
    cleared, validated people cleared, active person and active variable
    reconciled, cited authors in source order).

    No XML parsing, normalization or identity repair happens here.
    """
    replacement = tuple(replacement)
    if len(replacement) != len(REPLACEMENT_KEYS):
        raise ValueError(
            f"snapshot_from_replacement expects {len(REPLACEMENT_KEYS)} values, "
            f"got {len(replacement)}"
        )
    snapshot = {key: _clone(value) for key, value in zip(REPLACEMENT_KEYS, replacement)}
    snapshot["dataset_file"] = dataset_file
    return snapshot


def snapshot_to_outputs(snapshot) -> tuple:
    """`snapshot`'s values in SNAPSHOT_KEYS order, ready to be spliced into a
    coordinated callback return so one dataset lands in the live stores in a
    single invocation.

    The callers' Output lists are declared in this same order; keeping the tuple
    construction here is what stops a value from being shifted onto the wrong
    store when an output is added.
    """
    snapshot = snapshot or {}
    return tuple(_clone(snapshot.get(key)) for key in SNAPSHOT_KEYS)


# The top-level type each snapshot key is allowed to carry. This guards the state
# CONTAINER, not OCADS metadata validity: it is what stops a missing or corrupted
# registry entry from being restored over a perfectly good live dataset. Keys
# whose live store legitimately holds None (the tab-wide drafts, the two active
# selections and the filename fallback) accept it; the rest must be the container
# they are always written as.
_NONE = type(None)
SNAPSHOT_TYPES = {
    "people": (dict,),
    "active_person": (str, _NONE),
    "citation": (dict,),
    "citation_draft": (dict, _NONE),
    "citation_arrays": (dict,),
    "citation_arrays_draft": (dict, _NONE),
    "person_drafts": (dict,),
    "validated_people": (list,),
    "variables": (dict,),
    "variable_values": (dict,),
    "variable_drafts": (dict,),
    "active_variable": (str, _NONE),
    "special_values": (dict,),
    "extensions_arrays": (dict,),
    "variable_arrays": (dict,),
    "variable_array_drafts": (dict,),
    "special_draft": (dict, _NONE),
    "extensions_arrays_draft": (dict, _NONE),
    "cited_authors": (dict,),
    "cited_authors_draft": (dict, _NONE),
    "dataset_file": (str, _NONE),
    # Imported archive history, or None. Only the container type is checked
    # here; `shared/provenance.py` reads the payload defensively.
    "provenance": (dict, _NONE),
}

# Every snapshot key must declare an allowed type, and no type may be declared
# for a key that is not one. Nothing is generated or defaulted here: a new store
# has to state what it is allowed to hold, or `is_valid_snapshot` would wave it
# through unchecked.
if set(SNAPSHOT_TYPES) != set(SNAPSHOT_KEYS):
    raise ValueError("Snapshot type definitions do not match snapshot keys")


def upgrade_snapshot(snapshot):
    """A snapshot parked before the provenance store existed, brought up to the
    current key set _ and nothing more.

    Only the ONE key this compatibility rule is about is supplied, as None ("no
    imported history"), and only when it is absent; a present value, malformed
    or not, is left for `is_valid_snapshot` to judge, and no other missing key
    is repaired. A non-dict is returned as it is, for the same strict check to
    refuse. The input is never mutated. Such a snapshot cannot recover history
    the earlier importer discarded: the original XML has to be imported again.
    """
    if not isinstance(snapshot, dict):
        return snapshot
    upgraded = _clone(snapshot)
    upgraded.setdefault("provenance", None)
    return upgraded


def is_valid_snapshot(snapshot) -> bool:
    """True when `snapshot` is a restorable state container.

    A snapshot is rejected when it is missing, is not a dict, omits a canonical
    key, or carries an unusable top-level type for one. Nothing about the
    metadata itself is checked here. A caller that gets False must leave the live
    stores, the active dataset id and the registry completely alone: restoring a
    partly-usable snapshot, or patching one up with empty defaults, would destroy
    the dataset the user is actually looking at.
    """
    if not isinstance(snapshot, dict):
        return False
    for key, allowed in SNAPSHOT_TYPES.items():
        if key not in snapshot:
            return False
        if not isinstance(snapshot[key], allowed):
            return False
    return True


# ---------------------------------------------------------------------------
# Autosaving the OUTGOING dataset
# ---------------------------------------------------------------------------
# Switching datasets (and an import that displaces the active dataset) is an
# autosave BOUNDARY: whatever the outgoing dataset still holds as a draft is
# committed through that section's OWN Save arithmetic, its draft is cleared to
# that section's clean representation, and only then is the dataset parked in the
# registry. Returning to it therefore finds committed values, never the same
# edits offered back as "unsaved" a second time.
#
# The Save arithmetic is NOT re-implemented here: each section's pure model
# module is called, the same functions its Save callback calls. Those modules
# import no Dash and nothing under `shared/`, so importing them from here closes
# no cycle, and keeping the whole transaction in one place is what stops app.py
# and the import callbacks from growing two copies of the same merge rules.
#
# A draft that merely REPRODUCES the committed record (which is what an ordinary
# capture boundary leaves behind) is not a change: it is committed and cleared,
# and its section is not reported. The presence or truthiness of a draft never
# decides anything.
#
# Committing and reporting are therefore two decisions, not one. The prepared
# state is always written _ a capture legitimately materializes row structure that
# was until then inferred from imported value indices, records untouched
# placeholder controls and advances allocation counters, and discarding that would
# make the next render derive it all over again. Whether the section is REPORTED
# is decided by `form_state.equivalent_editor_state`, which compares the two
# states' meaning: values leaf by leaf (`False`, `0` and presence markers all
# real, a blank respelling not), and effective row membership AND order per array
# path, nested arrays included, with `next_seq` ignored.

# The section ids reported in `autosaved_sections`, matching state.py's ids so no
# second vocabulary exists for the same four editable tabs.
SECTION_INVESTIGATORS = "investigators"
SECTION_CITATION = "citation"
SECTION_VARIABLES = "variables"
SECTION_EXTENSIONS = "extensions"

# The "no editor is mounted" State bundle `person_from_snapshot` accepts. Feeding
# it a committed record overwrites not one field and applies only that function's
# own structural defaults (a person always carries an affiliations list, a
# researcher-ids list and roles in canonical order), which is exactly the
# canonicalization a real capture performs on the way in. Comparing against THAT
# is what stops an imported record, stored without those keys, from reading as
# edited the first time its editor is merely opened and left.
_UNMOUNTED_PERSON = ((), (), (), (), (), (), (), (), ())


def _canonical_person(person):
    """`person` under the Investigators editor's own structural defaults."""
    return investigators_model.person_from_snapshot(person, _UNMOUNTED_PERSON)


def _finalize_investigators(snapshot) -> bool:
    """Commit the outgoing dataset's investigator drafts and its working cited-
    author list in place, exactly as that tab's Save does. True when either held
    a real change."""
    changed = False
    reg = investigators_model.registry(snapshot.get("people"))
    people = reg["people"]
    committed_by_id = {
        person.get("object_id"): person for person in people if isinstance(person, dict)
    }
    drafts = snapshot.get("person_drafts") or {}
    # Only drafts naming a still-registered person are candidates, the same
    # filter Save applies; a draft for a deleted person is left untouched rather
    # than resurrected or silently dropped.
    processed = [oid for oid in drafts if oid in committed_by_id]
    to_commit = {
        oid: drafts[oid]
        for oid in processed
        if drafts[oid] != _canonical_person(committed_by_id[oid])
    }
    if to_commit:
        # Committed in place through that tab's own batch arithmetic: every other
        # investigator, the registry order and `next_seq` are untouched and no
        # object_id is re-sequenced.
        snapshot["people"] = investigators_model.commit_people(reg, to_commit)
        changed = True
    if processed:
        snapshot["person_drafts"] = {
            oid: person for oid, person in drafts.items() if oid not in processed
        }
    # The citation RELATIONSHIP is committed by the same Save click, through the
    # same sanitize-then-wrap arithmetic, and its draft cleared to None.
    cited_draft = snapshot.get("cited_authors_draft")
    if cited_draft is not None:
        # Resolved against the UPDATED registry (`snapshot["people"]` may have
        # just been rewritten above), so an author reference can never survive a
        # commit that dropped the person it names.
        refs = investigators_model.effective_authors(
            snapshot.get("cited_authors"), cited_draft, snapshot.get("people")
        )
        if refs != investigators_model.cited_registry(snapshot.get("cited_authors")):
            snapshot["cited_authors"] = investigators_model.cited_payload(refs)
            changed = True
        snapshot["cited_authors_draft"] = None
    return changed


def _finalize_citation(snapshot) -> bool:
    """Commit the outgoing dataset's Dataset Information draft in place, exactly
    as that tab's Save does with nothing mounted.

    The prepared state is ALWAYS committed, whether or not it means anything new:
    an ordinary capture materializes the row structure that was until then only
    inferred from imported value indices, and allocates `next_seq` counters, and
    throwing that away would make the next render re-derive it. What is reported
    is a separate question, answered by the shared comparison against the
    committed document read through this tab's OWN effective-values boundary
    (`logical_values` owns the legacy-publication normalization and the
    obsolete-submission-key filter, so neither reads as a user edit).
    """
    draft = snapshot.get("citation_draft")
    arrays_draft = snapshot.get("citation_arrays_draft")
    # `is None` on both, never truthiness: `{}` is an explicit blank draft and
    # must still be committed and cleared.
    if draft is None and arrays_draft is None:
        return False
    committed = snapshot.get("citation") or {}
    arrays = snapshot.get("citation_arrays") or {}
    values, structure = citation_model.prepare_values(draft, committed, arrays_draft, arrays)
    meaningful = not form_state.equivalent_editor_state(
        committed_values=citation_model.logical_values(None, committed),
        committed_arrays=arrays,
        working_values=values,
        working_arrays=structure,
    )
    snapshot["citation"] = values
    snapshot["citation_arrays"] = structure
    snapshot["citation_draft"] = None
    snapshot["citation_arrays_draft"] = None
    return meaningful


def _finalize_extensions(snapshot) -> bool:
    """Commit the outgoing dataset's Special Sections draft in place, exactly as
    that tab's Save does, including its prune of removed rows' values.

    Same separation as `_finalize_citation`: the pruned result is always
    committed, and the report comes from the shared comparison with BOTH sides put
    through this tab's own commit rules, so its prune is never mistaken for an
    edit.
    """
    draft = snapshot.get("special_draft")
    arrays_draft = snapshot.get("extensions_arrays_draft")
    if draft is None and arrays_draft is None:
        return False
    committed = snapshot.get("special_values") or {}
    arrays = snapshot.get("extensions_arrays") or {}
    values, structure = extensions_model.prepare_values(draft, committed, arrays_draft, arrays)
    values, structure = extensions_model.prepare_commit(values, structure)
    base_values, base_structure = extensions_model.prepare_commit(
        extensions_model.logical_values(None, committed),
        extensions_model.logical_arrays(None, arrays),
    )
    meaningful = not form_state.equivalent_editor_state(
        committed_values=base_values,
        committed_arrays=base_structure,
        working_values=values,
        working_arrays=structure,
    )
    snapshot["special_values"] = values
    snapshot["extensions_arrays"] = structure
    snapshot["special_draft"] = None
    snapshot["extensions_arrays_draft"] = None
    return meaningful


def _finalize_variables(snapshot) -> bool:
    """Commit every drafted variable in the outgoing dataset in place, one
    variable at a time, exactly as that tab's Save does with nothing mounted.

    Same separation as the two document tabs, applied PER VARIABLE: each
    prepared record and its captured structure are committed, and the shared
    comparison then decides whether any of them actually said something new. Both
    sides go through that tab's prune, so a variable whose only difference is a
    materialized row list is not reported.
    """
    values = snapshot.get("variable_values") or {}
    drafts = snapshot.get("variable_drafts") or {}
    arrays = snapshot.get("variable_arrays") or {}
    array_drafts = snapshot.get("variable_array_drafts") or {}
    # Walked in registry order, so the pass is deterministic; a draft keyed by an
    # instance_id that no longer exists is left alone, like a stale person draft.
    processed = [
        variable.get("instance_id")
        for variable in ((snapshot.get("variables") or {}).get("variables") or [])
        if isinstance(variable, dict)
        and (variable.get("instance_id") in drafts or variable.get("instance_id") in array_drafts)
    ]
    if not processed:
        return False
    new_values = dict(values)
    new_arrays = dict(arrays)
    changed = False
    for iid in processed:
        prepared, structure = variables_model.prepare_commit(
            iid, values, drafts, arrays, array_drafts
        )
        base_values = values.get(iid) or {}
        base_structure = arrays.get(iid) or {}
        if not form_state.equivalent_editor_state(
            committed_values=variables_model.prune_values(base_values, base_structure),
            committed_arrays=base_structure,
            working_values=prepared,
            working_arrays=structure,
        ):
            changed = True
        new_values[iid] = prepared
        # An unrecorded structure stays unrecorded: an empty entry is what lets
        # the form engine keep deriving rows from imported value indices.
        if structure:
            new_arrays[iid] = structure
    snapshot["variable_values"] = new_values
    snapshot["variable_arrays"] = new_arrays
    snapshot["variable_drafts"] = {
        iid: entry for iid, entry in drafts.items() if iid not in processed
    }
    snapshot["variable_array_drafts"] = {
        iid: entry for iid, entry in array_drafts.items() if iid not in processed
    }
    return changed


def finalize_snapshot_for_switch(snapshot):
    """`(finalized_snapshot, autosaved_sections)` for the dataset being parked.

    The ONE whole-dataset finalizer: the header Save, the dataset-switch and
    import autosave boundaries, and the read-only Download XML preparation all
    call it (the name is historical). Persisting the result, if anything does, is
    `shared/dataset_persistence.py`'s job; this only commits drafts on a copy.

    Works on a COPY, so the caller's live-store payloads are never mutated. EVERY
    editable section is finalized, not only the one that happened to be on
    screen: drafts captured during earlier tab navigation are committed by the
    same pass. Transient UI state (the active person and variable, the filename
    fallback, attempted-validation marks) is carried through untouched and is
    never consulted to decide whether metadata changed.

    `autosaved_sections` lists the sections that held a REAL change, in section
    order, and is empty when nothing did, which is exactly when the switch should
    be silent.
    """
    finalized = _clone(snapshot or {})
    autosaved = []
    if _finalize_investigators(finalized):
        autosaved.append(SECTION_INVESTIGATORS)
    if _finalize_citation(finalized):
        autosaved.append(SECTION_CITATION)
    if _finalize_variables(finalized):
        autosaved.append(SECTION_VARIABLES)
    if _finalize_extensions(finalized):
        autosaved.append(SECTION_EXTENSIONS)
    return finalized, autosaved


def changed_outputs(before, after, unchanged) -> tuple:
    """`snapshot_to_outputs(after)`, with `unchanged` (the caller's `no_update`)
    in place of every store whose value did not change from `before`.

    One coordinated callback return that writes only what a commit really
    changed, so an untouched store re-fires none of the callbacks that read it.
    """
    return tuple(
        unchanged if old == new else new
        for old, new in zip(snapshot_to_outputs(before), snapshot_to_outputs(after))
    )


# The ten COMMITTED stores a stored dataset carries. Mirrors
# `backend_dash.domain.dataset_codec.COMMITTED_KEYS` (a test keeps the two equal);
# listed here so this module stays free of the database dependencies.
COMMITTED_SNAPSHOT_KEYS = (
    "people",
    "cited_authors",
    "citation",
    "citation_arrays",
    "variables",
    "variable_values",
    "variable_arrays",
    "special_values",
    "extensions_arrays",
    "provenance",
)


def snapshot_from_committed(committed, dataset_file=None) -> dict:
    """A full editor snapshot from a stored dataset's ten committed stores.

    The committed payloads are deep-copied untouched. Every other store starts in
    its clean state: no drafts (`None` for the tab-wide ones, `{}` for the
    per-record ones), no attempted validation, and a valid selection, the first
    person and the first variable, or None when there are none. `dataset_file` is
    the header's filename fallback, only meaningful for an XML-sourced dataset.
    Raises `ValueError` when a committed store is missing; restoring a
    half-built snapshot would destroy the dataset the user is looking at.
    """
    if not isinstance(committed, dict):
        raise ValueError("committed stores must be a mapping")
    missing = [key for key in COMMITTED_SNAPSHOT_KEYS if key not in committed]
    if missing:
        raise ValueError(f"committed stores are missing: {', '.join(missing)}")
    snapshot = {key: _clone(committed[key]) for key in COMMITTED_SNAPSHOT_KEYS}
    people = (snapshot["people"] or {}).get("people") or []
    variables = (snapshot["variables"] or {}).get("variables") or []
    snapshot.update(
        {
            "person_drafts": {},
            "validated_people": [],
            "citation_draft": None,
            "citation_arrays_draft": None,
            "variable_drafts": {},
            "variable_array_drafts": {},
            "special_draft": None,
            "extensions_arrays_draft": None,
            "cited_authors_draft": None,
            "active_person": reconcile_active(None, people),
            "active_variable": reconcile_active(
                None, [{"object_id": v.get("instance_id")} for v in variables if isinstance(v, dict)]
            ),
            "dataset_file": dataset_file,
        }
    )
    return snapshot


def committed_part(snapshot) -> dict:
    """A detached copy of `snapshot`'s ten committed stores (the stored content).

    The comparison baseline for a database-bound dataset: no drafts, selections
    or other transient UI state, so none of them can make a record read as dirty.
    """
    snapshot = snapshot or {}
    return {key: _clone(snapshot.get(key)) for key in COMMITTED_SNAPSHOT_KEYS}


def _people_view(people):
    reg = investigators_model.registry(people)
    return (
        [_canonical_person(p) if isinstance(p, dict) else p for p in reg["people"]],
        reg.get("next_seq"),
    )


def _variables_view(variables):
    variables = variables or {}
    return list(variables.get("variables") or []), variables.get("next_seq")


def _committed_equivalent(baseline, snapshot) -> bool:
    if _people_view(baseline.get("people")) != _people_view(snapshot.get("people")):
        return False
    if investigators_model.cited_registry(
        baseline.get("cited_authors")
    ) != investigators_model.cited_registry(snapshot.get("cited_authors")):
        return False
    if baseline.get("provenance") != snapshot.get("provenance"):
        return False
    base_registry = _variables_view(baseline.get("variables"))
    if base_registry != _variables_view(snapshot.get("variables")):
        return False
    # Dataset Information, read through its own effective-values boundary on both
    # sides (the same rule `_finalize_citation` reports with).
    if not form_state.equivalent_editor_state(
        committed_values=citation_model.logical_values(None, baseline.get("citation") or {}),
        committed_arrays=baseline.get("citation_arrays") or {},
        working_values=citation_model.logical_values(None, snapshot.get("citation") or {}),
        working_arrays=snapshot.get("citation_arrays") or {},
    ):
        return False
    # Special Sections, both sides through its commit-time prune.
    sides = []
    for side in (baseline, snapshot):
        sides.append(
            extensions_model.prepare_commit(
                extensions_model.logical_values(None, side.get("special_values") or {}),
                extensions_model.logical_arrays(None, side.get("extensions_arrays") or {}),
            )
        )
    if not form_state.equivalent_editor_state(
        committed_values=sides[0][0],
        committed_arrays=sides[0][1],
        working_values=sides[1][0],
        working_arrays=sides[1][1],
    ):
        return False
    # Every registered variable, both sides through that tab's prune. The two
    # registries are already known to be equal, in order.
    base_values = baseline.get("variable_values") or {}
    base_arrays = baseline.get("variable_arrays") or {}
    values = snapshot.get("variable_values") or {}
    arrays = snapshot.get("variable_arrays") or {}
    for variable in base_registry[0]:
        iid = variable.get("instance_id") if isinstance(variable, dict) else None
        b_arr = base_arrays.get(iid) or {}
        w_arr = arrays.get(iid) or {}
        if not form_state.equivalent_editor_state(
            committed_values=variables_model.prune_values(base_values.get(iid) or {}, b_arr),
            committed_arrays=b_arr,
            working_values=variables_model.prune_values(values.get(iid) or {}, w_arr),
            working_arrays=w_arr,
        ):
            return False
    return True


def committed_equivalent(baseline, snapshot) -> bool:
    """True when `snapshot`'s committed metadata says the same thing as the
    confirmed `baseline` (a `committed_part`), so rewriting it would store nothing
    new.

    The same meaningful-change policy the finalizers report with
    (`form_state.equivalent_editor_state` for the three descriptor-driven
    sections, so materialized row structure, untouched placeholders and blank
    respellings are not edits), plus exact comparison of what bypasses drafts:
    the people and variable registries (order, ids and allocation counters), the
    cited-author order, and provenance. A row added, deleted or reordered, a
    falsy value set, or an explicitly emptied row group is a difference.

    Conservative: any malformed side reads as different, so the caller writes.
    """
    if not isinstance(baseline, dict) or not isinstance(snapshot, dict):
        return False
    try:
        return _committed_equivalent(baseline, snapshot)
    except (TypeError, ValueError, KeyError, AttributeError):
        return False


def has_unsaved_changes(snapshot) -> bool:
    """True when `snapshot` holds a REAL unsaved edit in any editable section.

    The same question the switch autosave answers when it decides whether to
    report "Changes saved", asked without committing anything: the finalizer works
    on a copy, and only its report is read. A draft that merely reproduces the
    committed record is therefore not a change here either.
    """
    _finalized, changed = finalize_snapshot_for_switch(snapshot)
    return bool(changed)


# ---------------------------------------------------------------------------
# Reading a snapshot as a document
# ---------------------------------------------------------------------------
def document_inputs(snapshot) -> dict:
    """`snapshot` as `document_assembler.assemble_effective_document`'s keyword
    arguments (all but `document_date`), drafts included.

    The ONE mapping from snapshot keys onto the assembler's parameters, so the
    Overview review, its validation and Download XML all assemble the dataset
    from the same live stores the same way. Values are passed as they are; the
    assembler copies what it returns.
    """
    snapshot = snapshot or {}
    return {
        "people_data": snapshot.get("people"),
        "person_drafts": snapshot.get("person_drafts"),
        "cited": snapshot.get("cited_authors"),
        "cited_draft": snapshot.get("cited_authors_draft"),
        "citation_values": snapshot.get("citation"),
        "citation_draft": snapshot.get("citation_draft"),
        "citation_arrays": snapshot.get("citation_arrays"),
        "citation_arrays_draft": snapshot.get("citation_arrays_draft"),
        "variables_data": snapshot.get("variables"),
        "variable_values": snapshot.get("variable_values"),
        "variable_drafts": snapshot.get("variable_drafts"),
        "variable_arrays": snapshot.get("variable_arrays"),
        "variable_array_drafts": snapshot.get("variable_array_drafts"),
        "special_values": snapshot.get("special_values"),
        "special_draft": snapshot.get("special_draft"),
        "special_arrays": snapshot.get("extensions_arrays"),
        "special_arrays_draft": snapshot.get("extensions_arrays_draft"),
        "provenance": snapshot.get("provenance"),
    }


# ---------------------------------------------------------------------------
# Browser-only work (the leave-page warning)
# ---------------------------------------------------------------------------
# Every dataset lives only in this browser tab's session storage, so closing or
# reloading the tab can lose it whether or not it was Saved. This is therefore a
# different question from "unsaved changes": a dataset holds work when it was
# imported, or when what it currently says (committed or draft) differs from a
# blank dataset under the same meaningful-change policy the switch autosave uses.
# The untouched initial placeholder holds none.
#
# The snapshot keys the predicate reads, so a caller that feeds it live stores
# can declare exactly these as its Inputs instead of the whole dataset.
WORK_KEYS = (
    "people",
    "citation",
    "citation_draft",
    "citation_arrays",
    "citation_arrays_draft",
    "variables",
    "special_values",
    "special_draft",
    "extensions_arrays",
    "extensions_arrays_draft",
    "provenance",
)
if not set(WORK_KEYS) <= set(SNAPSHOT_KEYS):
    raise ValueError("Browser-work keys must be snapshot keys")


def holds_browser_work(snapshot, source=None) -> bool:
    """True when the dataset in `snapshot` (registry `source` metadata optional)
    would be lost work if this browser tab closed."""
    if ((source or {}).get("type") or "manual") != "manual":
        return True
    snapshot = snapshot or {}
    if snapshot.get("provenance") is not None:
        return True
    # Adding a person or a variable is work in itself, filled in or not.
    if investigators_model.registry(snapshot.get("people"))["people"]:
        return True
    if (snapshot.get("variables") or {}).get("variables"):
        return True
    citation_values = citation_model.logical_values(
        snapshot.get("citation_draft"), snapshot.get("citation") or {}
    )
    citation_arrays = citation_model.logical_arrays(
        snapshot.get("citation_arrays_draft"), snapshot.get("citation_arrays") or {}
    )
    if not form_state.equivalent_editor_state(
        committed_values={},
        committed_arrays={},
        working_values=citation_values,
        working_arrays=citation_arrays,
    ):
        return True
    special_values, special_arrays = extensions_model.prepare_commit(
        extensions_model.logical_values(
            snapshot.get("special_draft"), snapshot.get("special_values") or {}
        ),
        extensions_model.logical_arrays(
            snapshot.get("extensions_arrays_draft"), snapshot.get("extensions_arrays") or {}
        ),
    )
    return not form_state.equivalent_editor_state(
        committed_values={},
        committed_arrays={},
        working_values=special_values,
        working_arrays=special_arrays,
    )


def registry_work_summary(registry, active_dataset_id) -> dict:
    """`{"inactive": bool, "active_source": dict | None}` for the leave-page warning.

    `inactive` says whether any PARKED dataset holds work; the active dataset is
    skipped because its parked snapshot (if any) is stale and its truth is the
    live stores. `active_source` is the active entry's source metadata, so the
    live-store side can tell an imported dataset from the manual placeholder
    without receiving the registry.
    """
    items = (registry or {}).get("items") or {}
    inactive = False
    for dataset_id, entry in items.items():
        if dataset_id == active_dataset_id or not isinstance(entry, dict):
            continue
        if holds_browser_work(upgrade_snapshot(entry.get("snapshot")), entry.get("source")):
            inactive = True
            break
    active = items.get(active_dataset_id)
    return {
        "inactive": inactive,
        "active_source": dict(active.get("source") or {}) if isinstance(active, dict) else None,
    }


def label_from_snapshot(snapshot) -> str:
    """The dataset's display label: the LOGICAL Dataset Information title (the
    working draft when one exists, INCLUDING an explicitly blank one, else the
    committed document), then the filename of the last successful manual XML
    import, then the default label.

    The draft is tested with `is not None`, never for truthiness, so a cleared
    title genuinely reads as blank instead of falling back to the committed one.
    This is the same resolution order app.py's header callback uses.
    """
    snapshot = snapshot or {}
    draft = snapshot.get("citation_draft")
    logical = draft if draft is not None else (snapshot.get("citation") or {})
    title = ((logical or {}).get("dataset_title") or "").strip()
    return title or (snapshot.get("dataset_file") or "").strip() or DEFAULT_DATASET_LABEL


# ---------------------------------------------------------------------------
# The registry: {"order": [dataset_id, ...], "next_seq": int, "items": {id: entry}}
# ---------------------------------------------------------------------------
# `order` is display order, `items` holds the entries, and `next_seq` only ever
# moves forward, so a dataset id is monotonic ("dataset-1", "dataset-2", ...) and
# never reused. An entry is:
#   {"dataset_id", "label", "source": {"type", "value"}, "snapshot": dict|None}
# plus, once the dataset has been stored in the database, its binding:
#   "persistence": {"dataset_id": "<24-hex database id>", "revision": int}
# Absent means an unsaved local dataset. The browser id above stays the stable
# registry key; the database id is only ever read from this binding.
# A `None` snapshot means "this dataset's state is in the live stores", which is
# true of the initial entry until the first import parks it here.


def dataset_id_for(seq: int) -> str:
    """The stable id for registry sequence `seq`."""
    return f"dataset-{seq}"


def _copy_registry(registry) -> dict:
    """A detached registry, so no helper mutates its caller's store payload.

    An entry's optional `persistence` binding (see `persistence_of`) is copied
    too, so no helper can share it with the store it came from.
    """
    registry = registry or {}
    items = {}
    for key, value in (registry.get("items") or {}).items():
        entry = dict(value)
        if isinstance(entry.get(PERSISTENCE_KEY), dict):
            entry[PERSISTENCE_KEY] = dict(entry[PERSISTENCE_KEY])
        if isinstance(entry.get(CREATION_ATTEMPTS_KEY), list):
            entry[CREATION_ATTEMPTS_KEY] = list(entry[CREATION_ATTEMPTS_KEY])
        items[key] = entry
    return {
        "order": list(registry.get("order") or []),
        "next_seq": registry.get("next_seq") or 1,
        "items": items,
    }


# The database binding's key on a registry entry, and its allowed shape.
PERSISTENCE_KEY = "persistence"
# An UNBOUND local entry's first-create identity. `creation_key` is a random
# 32-hex key minted once per local dataset (every import gets its own) and sent
# with its first Create, so a retried Create resolves the record an earlier,
# unconfirmed attempt stored instead of inserting a second one.
# `creation_attempts` lists the content fingerprints of the Creates dispatched
# under that key, oldest (the original attempt) first; both are published to
# the session registry BEFORE the write is dispatched. A binding clears the
# attempts; the key itself is kept, harmlessly, for the entry's lifetime.
CREATION_KEY = "creation_key"
CREATION_ATTEMPTS_KEY = "creation_attempts"
MAX_CREATION_ATTEMPTS = 20
_BINDING_KEYS = frozenset({"dataset_id", "revision"})
_HEX = frozenset("0123456789abcdefABCDEF")
_LOWER_HEX = frozenset("0123456789abcdef")


def _checked_binding(binding) -> dict:
    """`binding` as a detached `{"dataset_id", "revision"}`, or a safe error.

    A malformed binding must never read as "unsaved": the caller would Create a
    second database record for a dataset that already has one.
    """
    if (
        not isinstance(binding, dict)
        or set(binding) != _BINDING_KEYS
        or not isinstance(binding["dataset_id"], str)
        or len(binding["dataset_id"]) != 24
        or not set(binding["dataset_id"]) <= _HEX
        or not isinstance(binding["revision"], int)
        or isinstance(binding["revision"], bool)
        or binding["revision"] < 1
    ):
        raise DatasetValidationError(
            PERSISTENCE_KEY, "must hold a 24-character dataset_id and a positive revision"
        )
    return {"dataset_id": binding["dataset_id"], "revision": binding["revision"]}


def persistence_of(entry):
    """The validated database binding of a registry `entry`, or None when the
    entry has none (an unsaved local dataset).

    Raises `DatasetValidationError` for a binding that is present but malformed.
    """
    if not isinstance(entry, dict) or PERSISTENCE_KEY not in entry:
        return None
    return _checked_binding(entry[PERSISTENCE_KEY])


def set_persistence(registry, dataset_id, binding) -> dict:
    """`registry` with `dataset_id`'s database binding set (or replaced).

    A `dataset_id` that is not in the registry leaves it unchanged, like
    `update_current_dataset`.
    """
    updated = _copy_registry(registry)
    entry = updated["items"].get(dataset_id)
    if entry is not None:
        entry[PERSISTENCE_KEY] = _checked_binding(binding)
        # Bound: the first-create attempts no longer mean anything.
        entry.pop(CREATION_ATTEMPTS_KEY, None)
    return updated


def new_creation_key() -> str:
    """A fresh random first-create key (32 lowercase hex characters)."""
    return uuid4().hex


def creation_key_of(entry):
    """`entry`'s first-create key, or None when it has none (or a malformed one)."""
    key = entry.get(CREATION_KEY) if isinstance(entry, dict) else None
    if isinstance(key, str) and len(key) == 32 and set(key) <= _LOWER_HEX:
        return key
    return None


def creation_attempts_of(entry) -> list:
    attempts = entry.get(CREATION_ATTEMPTS_KEY) if isinstance(entry, dict) else None
    return [a for a in attempts if isinstance(a, str)] if isinstance(attempts, list) else []


def with_creation_attempt(registry, dataset_id, fingerprint=None) -> dict:
    """`registry` with `dataset_id`'s creation key ensured (an older entry gets
    one now) and `fingerprint`, when given, recorded as a dispatched Create.

    The ORIGINAL attempt's fingerprint is never replaced: new ones are appended
    (without duplicates) and, past MAX_CREATION_ATTEMPTS, the oldest after the
    original are dropped. A bound entry or a missing id is left unchanged.
    """
    updated = _copy_registry(registry)
    entry = updated["items"].get(dataset_id)
    if entry is None or PERSISTENCE_KEY in entry:
        return updated
    if creation_key_of(entry) is None:
        entry[CREATION_KEY] = new_creation_key()
    attempts = creation_attempts_of(entry)
    if fingerprint and fingerprint not in attempts:
        attempts.append(fingerprint)
        if len(attempts) > MAX_CREATION_ATTEMPTS:
            attempts = attempts[:1] + attempts[-(MAX_CREATION_ATTEMPTS - 1):]
    entry[CREATION_ATTEMPTS_KEY] = attempts
    return updated


def registry_id_for_database_id(registry, database_id):
    """The registry id of the local entry bound to `database_id`, or None.

    Entries are walked in registry order; one with a malformed binding is
    skipped here (it is reported where it is saved, not while searching).
    """
    items = (registry or {}).get("items") or {}
    for dataset_id in (registry or {}).get("order") or []:
        try:
            binding = persistence_of(items.get(dataset_id))
        except DatasetValidationError:
            continue
        if binding is not None and binding["dataset_id"] == database_id:
            return dataset_id
    return None


def update_current_dataset(registry, dataset_id, snapshot) -> dict:
    """`registry` with `dataset_id`'s snapshot and label replaced.

    Its position in `order`, its id and its source metadata are untouched: this
    records what the dataset looks like right now, it does not re-create it. A
    `dataset_id` that is not in the registry leaves the registry unchanged rather
    than inventing an entry, so a stale id can never silently add a dataset.
    """
    updated = _copy_registry(registry)
    entry = updated["items"].get(dataset_id)
    if entry is None:
        return updated
    entry = dict(entry)
    entry["snapshot"] = _clone(snapshot)
    entry["label"] = label_from_snapshot(snapshot)
    updated["items"][dataset_id] = entry
    return updated


def append_dataset(registry, snapshot, source=None, persistence=None):
    """`(registry, dataset_id)` with `snapshot` appended as a NEW entry.

    Takes the next monotonic id from `next_seq`, appends it to `order`, stores
    the snapshot with its derived label and its `source` metadata, and advances
    `next_seq`. Never reuses or overwrites an existing id. `persistence`, when
    given, is the entry's database binding (a re-opened stored dataset).
    """
    updated = _copy_registry(registry)
    seq = updated["next_seq"]
    dataset_id = dataset_id_for(seq)
    # Defensive only: `next_seq` should already be past every existing id.
    while dataset_id in updated["items"]:
        seq += 1
        dataset_id = dataset_id_for(seq)
    updated["items"][dataset_id] = {
        "dataset_id": dataset_id,
        "label": label_from_snapshot(snapshot),
        "source": dict(source) if source else {"type": "manual", "value": None},
        "snapshot": _clone(snapshot),
    }
    if persistence is not None:
        updated["items"][dataset_id][PERSISTENCE_KEY] = _checked_binding(persistence)
    else:
        # A new LOCAL dataset (an import, a reopened copy never counts): its own
        # first-create key, so two imports of one source save independently.
        updated["items"][dataset_id][CREATION_KEY] = new_creation_key()
    updated["order"].append(dataset_id)
    updated["next_seq"] = seq + 1
    return updated, dataset_id


# The longest label the dataset selector shows, and what a shortened one ends
# with. Three literal periods, not "…", because the selector renders a plain
# option string and the wrapper's hover title carries the untruncated label.
MAX_DISPLAY_LABEL = 48
TRUNCATION_SUFFIX = "..."


def truncate_label(label, limit: int = MAX_DISPLAY_LABEL, keep: str = "") -> str:
    """`label + keep`, shortened to at most `limit` visible characters.

    `keep` is a duplicate-disambiguation suffix such as " (2)": its room is
    reserved BEFORE the base label is cut, so the suffix that distinguishes two
    identically-titled datasets can never be the part that disappears. A label
    that already fits comes back untouched.
    """
    label = label or ""
    keep = keep or ""
    room = max(limit - len(keep), 1)
    if len(label) > room:
        label = label[: max(room - len(TRUNCATION_SUFFIX), 1)].rstrip() + TRUNCATION_SUFFIX
    return label + keep


def _base_and_suffix(registry, overrides=None) -> dict:
    """{dataset_id: (base label, duplicate suffix)} for every entry, in registry
    order. THE label pipeline: `display_options` below is built from this, so
    duplicate numbering and truncation can never be computed two different ways.

    Two datasets can legitimately carry the same title, so a label shared by more
    than one entry gets " (1)", " (2)", ... in registry order and every member of
    the duplicate group is numbered, not just the later ones. Datasets with a
    unique title get an empty suffix.

    The suffixes are DISPLAY ONLY: the stored registry label stays the real base
    label, and identity still comes from the dataset id, never from a label.
    `overrides` supplies a live label for entries whose stored label is stale,
    which is how the ACTIVE dataset takes part in duplicate numbering using its
    current live title rather than the one parked with its snapshot.
    """
    registry = registry or {}
    items = registry.get("items") or {}
    order = list(registry.get("order") or [])
    overrides = overrides or {}
    base = {}
    for dataset_id in order:
        if dataset_id in overrides:
            label = overrides[dataset_id]
        else:
            label = (items.get(dataset_id) or {}).get("label")
        # Blank falls back BEFORE numbering, so several untitled datasets are
        # numbered against each other rather than all reading the same.
        base[dataset_id] = (label or "").strip() or DEFAULT_DATASET_LABEL
    totals = {}
    for dataset_id in order:
        totals[base[dataset_id]] = totals.get(base[dataset_id], 0) + 1
    seen = {}
    result = {}
    for dataset_id in order:
        label = base[dataset_id]
        if totals[label] > 1:
            seen[label] = seen.get(label, 0) + 1
            result[dataset_id] = (label, f" ({seen[label]})")
        else:
            result[dataset_id] = (label, "")
    return result


def display_options(registry, overrides=None) -> list:
    """[{"value": dataset_id, "label": <shortened>, "title": <full>}] in registry
    order: the selector's options, straight from the one label pipeline above.

    `label` is the visible one-line string (at most MAX_DISPLAY_LABEL characters,
    with any duplicate suffix preserved); `title` is the untruncated label for
    the hover tooltip. `value` is always the stable dataset id.
    """
    return [
        {
            "value": dataset_id,
            "label": truncate_label(base, keep=suffix),
            "title": base + suffix,
        }
        for dataset_id, (base, suffix) in _base_and_suffix(registry, overrides).items()
    ]


def remove_dataset(registry, dataset_id, active_dataset_id=None):
    """`registry` without `dataset_id`, or `None` when the removal is REFUSED.

    Refused for a missing or malformed entry, for a non-XML-imported one (the
    initial manual dataset, DOI and accession imports are not listed as uploaded
    files and are not removable there), and for the ACTIVE dataset, whose state
    lives in the live stores and would leave them orphaned.

    Removal is registry-only: the id leaves `items` and `order`, `next_seq` is
    deliberately left where it is so a deleted id is never reused, and no live
    store, draft or other dataset's snapshot is touched.
    """
    registry = registry or {}
    entry = (registry.get("items") or {}).get(dataset_id)
    if not isinstance(entry, dict) or not dataset_id or dataset_id == active_dataset_id:
        return None
    if ((entry.get("source") or {}).get("type")) != "xml":
        return None
    updated = _copy_registry(registry)
    updated["items"].pop(dataset_id, None)
    updated["order"] = [d for d in updated["order"] if d != dataset_id]
    return updated


def xml_datasets(registry) -> list:
    """Every XML-IMPORTED registry entry, in registry order.

    The initial manually created dataset and DOI/accession imports are excluded:
    the Import modal's uploaded-file list shows source files, and only these
    entries have one.
    """
    registry = registry or {}
    items = registry.get("items") or {}
    entries = []
    for dataset_id in registry.get("order") or []:
        entry = items.get(dataset_id)
        if isinstance(entry, dict) and ((entry.get("source") or {}).get("type")) == "xml":
            entries.append(entry)
    return entries

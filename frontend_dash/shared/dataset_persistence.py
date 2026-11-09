"""The editor's only bridge to stored datasets.

Everything that persists, reopens, lists or deletes a dataset goes through this
module; no section, callback or view talks to `DatasetService` (or MongoDB)
directly, and none creates a client. The service itself is the one started with
the local application (`backend_dash.runtime.start_backend`), found through the
Flask server's `extensions` mapping:

    server.extensions["sdis_backend"]              the BackendRuntime
    server.extensions["sdis_development_owner_id"] the explicit local-development
                                                   identity (NOT authentication)

`resolve_backend()` is the one thin Flask lookup. It fails safely, with no
fallback owner and no second client, when either is missing; everything else
here takes the backend as an injectable zero-argument callable, so the whole
orchestration is exercised offline with a fake service.

One coordinator serves every persistence boundary (app.py's
`advance_transition` and `complete_dataset_transition`), and one implementation
does the work:

    header Save          `run_transition(kind="save")`   commit + persist the active
                                                         dataset, no navigation
    dataset switch       `run_transition(kind="switch")` persist the OUTGOING
                                                         dataset, then restore the target
    open saved dataset   `run_transition(kind="open")`   same, target staged from storage
                                                         (or an existing browser entry)
    import               `run_transition(kind="import")` same, target staged by the
                                                         Import modal's parse/lookup

all through `commit_dataset`, which finalizes drafts with
`dataset_state.finalize_snapshot_for_switch` on a COPY and then creates or saves
(or, for an unchanged bound dataset at a boundary, skips the write).
Browser state is only changed AFTER storage confirms: a failure raises (or
settles) with the live stores, drafts, baseline and recorded revision untouched.

Every request runs STAGE -> CAPTURE -> PERSIST -> APPLY under one token
(`new_request`); `accepts_stage_result` and `capture_verdict` are the two
acceptance checks the coordinator applies against the CURRENT pending request.

Nothing here retries, falls back to Create after a conflict, trusts a browser
store for the owner, or puts an ObjectId or datetime into a `dcc.Store` (the
binding is a plain `{"dataset_id": "<24 hex>", "revision": int}` per registry
entry).
"""

from __future__ import annotations

import hashlib
import json
from typing import NamedTuple
from uuid import uuid4

from backend_dash.domain import dataset_codec

from backend_dash.errors import (
    DatasetError,
    DatasetNotFoundError,
    DatasetRevisionConflictError,
    DatasetStorageError,
)
from backend_dash.models import investigators as investigators_model
from backend_dash.models.dataset import DatasetValidationError
from frontend_dash.shared import dataset_compare, dataset_state

BACKEND_EXTENSION = "sdis_backend"
OWNER_EXTENSION = "sdis_development_owner_id"
# The fixed local-development identity app.py's `main()` configures. It is
# configuration, not a user: nothing derives it from a request or a store.
DEVELOPMENT_OWNER_ID = "local-development"

# Every failure a persistence step can raise on purpose; programming errors are
# deliberately not in this tuple.
PERSISTENCE_ERRORS = (DatasetError, DatasetValidationError)

# How many saved datasets the explicit list asks for (the service allows 100).
SAVED_LIST_LIMIT = 100

# The section ids whose mounted editor must be captured into drafts before a
# transition may read the live stores. Overview has no mounted editor and
# therefore never waits for an acknowledgement it cannot produce.
EDITABLE_SECTIONS = ("investigators", "citation", "variables", "extensions")

KIND_SWITCH = "switch"
KIND_SAVE = "save"
KIND_OPEN = "open"
KIND_IMPORT = "import"
# Revision-conflict recovery (sections/conflict_recovery.py): COMPARE reads the
# latest stored version beside the captured local copy and writes nothing;
# REVIEWED_SAVE writes the exact reviewed local version at the reviewed revision.
KIND_COMPARE = "compare"
KIND_REVIEWED_SAVE = "reviewed_save"
KINDS = (KIND_SAVE, KIND_SWITCH, KIND_OPEN, KIND_IMPORT, KIND_COMPARE, KIND_REVIEWED_SAVE)
# The kinds whose persistence step may Create a record (and so must publish a
# creation key and attempt fingerprint before dispatching the write).
CREATING_KINDS = (KIND_SAVE, KIND_SWITCH, KIND_OPEN, KIND_IMPORT)
# The kinds whose destination comes only from the accepted staged result.
STAGED_KINDS = (KIND_OPEN, KIND_IMPORT, KIND_COMPARE, KIND_REVIEWED_SAVE)

# A pending request's phases. STAGING: the destination is being resolved and
# validated (nothing captured, nothing written; an import can still be
# cancelled). CAPTURING: the destination is ready and the outgoing editor is being
# captured. COMMITTING: the capture was accepted and the one persistence step is
# running; nothing may cancel or replace it until it settles.
PHASE_STAGING = "staging"
PHASE_CAPTURING = "capturing"
PHASE_COMMITTING = "committing"

CREATE_UNCONFIRMED = "could not confirm the dataset was stored"


# ---------------------------------------------------------------------------
# Backend lookup (the only Flask touch)
# ---------------------------------------------------------------------------
def resolve_backend(extensions=None):
    """`(service, owner_id)` from the running application, or a safe error.

    `extensions` is the Flask `server.extensions` mapping; by default the current
    app's. Raises `DatasetStorageError` when the runtime or the explicit
    development identity is missing, so nothing silently saves under a default.
    """
    if extensions is None:
        from flask import current_app, has_app_context

        if not has_app_context():
            raise DatasetStorageError("the dataset database is not available")
        extensions = current_app.extensions
    runtime = extensions.get(BACKEND_EXTENSION)
    service = getattr(runtime, "dataset_service", None)
    owner_id = extensions.get(OWNER_EXTENSION)
    if service is None or not isinstance(owner_id, str) or not owner_id.strip():
        raise DatasetStorageError("the dataset database is not available")
    return service, owner_id


# ---------------------------------------------------------------------------
# Import-source vocabulary: the frontend says "ncei", the stored schema says
# "accession". Translated here and nowhere else; unknown types are an error,
# never silently "manual".
# ---------------------------------------------------------------------------
_TO_BACKEND_TYPE = {"manual": "manual", "xml": "xml", "doi": "doi", "ncei": "accession"}
_FROM_BACKEND_TYPE = {backend: frontend for frontend, backend in _TO_BACKEND_TYPE.items()}


def _translate_source(source, table, path):
    if source is None:
        source = {"type": "manual", "value": None}
    if not isinstance(source, dict):
        raise DatasetValidationError(path, "must be an object")
    kind = source.get("type")
    if kind not in table:
        raise DatasetValidationError(f"{path}.type", "unsupported import source type")
    value = source.get("value")
    if value is not None and not isinstance(value, str):
        raise DatasetValidationError(f"{path}.value", "must be a string or null")
    return {"type": table[kind], "value": value}


def to_backend_source(source) -> dict:
    """A registry entry's `{"type", "value"}` as the stored `import_source`."""
    return _translate_source(source, _TO_BACKEND_TYPE, "source")


def from_backend_source(source) -> dict:
    """A stored `import_source` as a registry entry's `source`."""
    return _translate_source(source, _FROM_BACKEND_TYPE, "import_source")


# ---------------------------------------------------------------------------
# Confirmed baselines: what the database last accepted for a bound entry
# ---------------------------------------------------------------------------
def make_baseline(binding, snapshot) -> dict:
    """`{"dataset_id", "revision", "content"}`: `snapshot`'s committed stores as
    the database confirmed them at `binding`'s revision."""
    binding = dataset_state._checked_binding(binding)
    return {**binding, "content": dataset_state.committed_part(snapshot)}


def baseline_for(baselines, dataset_id, binding):
    """The usable confirmed baseline of `dataset_id`, or None.

    Usable means it was recorded for exactly this database record AND revision;
    anything else (an older session's entry, a stale revision, a malformed value)
    is missing, which keeps the conservative write.
    """
    baseline = baselines.get(dataset_id) if isinstance(baselines, dict) else None
    if (
        binding is None
        or not isinstance(baseline, dict)
        or baseline.get("dataset_id") != binding["dataset_id"]
        or baseline.get("revision") != binding["revision"]
        or not isinstance(baseline.get("content"), dict)
    ):
        return None
    return baseline


def baselines_with(baselines, registry, updates=None) -> dict:
    """`baselines` restricted to entries still in `registry`, plus `updates`."""
    items = (registry or {}).get("items") or {}
    current = baselines if isinstance(baselines, dict) else {}
    kept = {key: value for key, value in current.items() if key in items}
    kept.update(updates or {})
    return kept


# ---------------------------------------------------------------------------
# First-create safety: a key and attempt fingerprints published before the write
# ---------------------------------------------------------------------------
class RecordConflictError(DatasetRevisionConflictError):
    """A revision conflict on a KNOWN database record, which may not be (or not
    yet be) the local entry's binding: a recovered first Create whose stored
    content cannot be safely adopted, or a reviewed Save the server overtook."""

    def __init__(self, database_id, expected_revision=None):
        super().__init__("the dataset was changed by another save")
        self.database_id = database_id
        self.expected_revision = expected_revision


def content_fingerprint(snapshot):
    """A stable fingerprint of `snapshot`'s committed content AS STORED (the
    codec's encoding), or None when it cannot be encoded.

    It recognizes, on a retried Create, a record an earlier attempt of this same
    local dataset stored: the stored content decodes and re-encodes to the same
    form. Field and row-group order follow the codec; mapping keys are sorted.
    """
    try:
        content = dataset_codec.encode_committed(dataset_state.committed_part(snapshot))
    except (DatasetValidationError, TypeError, ValueError, KeyError, AttributeError):
        return None
    text = json.dumps(content, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def prepare_creation(request, registry, active_id, live):
    """The registry to publish BEFORE this request's persistence step, or None
    when nothing needs publishing.

    When the outgoing entry is unbound and this step would Create it (an explicit
    Save, or an autosave of a dataset holding work), the entry gets its creation
    key (an older entry receives one now) and the fingerprint of the content
    about to be sent. Both must be in the session registry before the Create is
    dispatched, or a lost response could not be recognized on retry.
    """
    if not isinstance(request, dict) or request.get("kind") not in CREATING_KINDS:
        return None
    entry = ((registry or {}).get("items") or {}).get(active_id)
    try:
        if not isinstance(entry, dict) or dataset_state.persistence_of(entry) is not None:
            return None
    except DatasetValidationError:
        return None
    try:
        finalized, _ = dataset_state.finalize_snapshot_for_switch(
            dataset_state.snapshot_from_live(live)
        )
    except ValueError:
        return None
    if request.get("kind") != KIND_SAVE and not dataset_state.holds_browser_work(
        finalized, entry.get("source")
    ):
        return None
    updated = dataset_state.with_creation_attempt(
        registry, active_id, content_fingerprint(finalized)
    )
    return None if updated == registry else updated


def _reconcile_recovered(service, owner_id, saved, finalized, entry) -> dict:
    """The confirmed save result for a Create that found an earlier attempt's
    record under the same creation key, or `RecordConflictError`.

    - It already holds exactly this content (pass 1's comparison rules): adopt it.
    - It is still at revision 1 and is one of THIS dataset's dispatched attempts:
      it is a safe baseline, so the newer edits go through the ordinary
      revision-checked update at expected revision 1.
    - Anything else (a later revision, unrecognized content) is a conflict on that
      record: its latest revision is never permission to overwrite it.
    """
    stored = saved.get("snapshot")
    database_id = saved.get("dataset_id")
    if isinstance(stored, dict) and dataset_state.committed_equivalent(
        dataset_state.committed_part(stored), finalized
    ):
        return saved
    if (
        saved.get("revision") == 1
        and isinstance(stored, dict)
        and content_fingerprint(stored) in dataset_state.creation_attempts_of(entry)
    ):
        try:
            return service.save(
                owner_id=owner_id,
                dataset_id=database_id,
                expected_revision=1,
                snapshot=finalized,
            )
        except DatasetRevisionConflictError:
            raise RecordConflictError(database_id, 1) from None
    raise RecordConflictError(database_id, saved.get("revision"))


# ---------------------------------------------------------------------------
# Unsaved work: ONE definition for the autosave skip, the badge and the guard
# ---------------------------------------------------------------------------
def unsaved_against(binding, source, baseline, finalized) -> bool:
    """Whether FINALIZED working metadata holds work the database does not have.

    - Never stored (`binding` None): it holds browser work
      (`dataset_state.holds_browser_work`): an import does, the untouched
      initial blank does not.
    - Stored, with a confirmed `baseline` for exactly this record and revision
      (`baseline_for`): it differs from it under pass 1's comparison
      (`dataset_state.committed_equivalent`), which counts roster changes,
      reorders, row structure, falsy values, explicit clears and provenance, and
      ignores UI state and representation-only differences.
    - Stored but with no usable baseline (an older session): conservatively yes.

    `commit_dataset` skips a boundary autosave exactly when this is False, and
    the Overview badge and the leave-page warning ask the same question, so the
    three can never disagree.
    """
    if binding is None:
        return dataset_state.holds_browser_work(finalized, source)
    if baseline is None:
        return True
    return not dataset_state.committed_equivalent(baseline["content"], finalized)


def has_unsaved_work(entry, working_snapshot, baselines=None, dataset_id=None) -> bool:
    """`unsaved_against` for a registry `entry` and its WORKING snapshot (drafts
    included; finalized here on a copy). A malformed binding or snapshot reads as
    unsaved, never as safe."""
    if not isinstance(entry, dict) or not isinstance(working_snapshot, dict):
        return False
    try:
        binding = dataset_state.persistence_of(entry)
        finalized, _ = dataset_state.finalize_snapshot_for_switch(working_snapshot)
    except (DatasetValidationError, ValueError, TypeError, KeyError, AttributeError):
        return True
    key = dataset_id if dataset_id is not None else entry.get("dataset_id")
    return unsaved_against(
        binding, entry.get("source"), baseline_for(baselines, key, binding), finalized
    )


def work_summary(registry, active_id, baselines) -> dict:
    """The small registry-side summary the leave-page warning and the Overview
    badge read: whether any PARKED dataset holds unsaved work, and the active
    entry's source, binding and confirmed baseline (its live stores supply the
    working snapshot). The active entry's parked snapshot is stale and skipped."""
    items = (registry or {}).get("items") or {}
    inactive = False
    for dataset_id, entry in items.items():
        if dataset_id == active_id or not isinstance(entry, dict):
            continue
        snapshot = dataset_state.upgrade_snapshot(entry.get("snapshot"))
        if snapshot is None:
            continue
        if has_unsaved_work(entry, snapshot, baselines, dataset_id):
            inactive = True
            break
    active = items.get(active_id)
    summary = {"inactive": inactive, "active_id": active_id, "active": None, "baseline": None}
    if isinstance(active, dict):
        summary["active"] = {
            "dataset_id": active_id,
            "source": dict(active.get("source") or {}),
        }
        if dataset_state.PERSISTENCE_KEY in active:
            summary["active"][dataset_state.PERSISTENCE_KEY] = active[dataset_state.PERSISTENCE_KEY]
            try:
                binding = dataset_state.persistence_of(active)
            except DatasetValidationError:
                binding = None
            summary["baseline"] = baseline_for(baselines, active_id, binding)
    return summary


def active_has_unsaved_work(summary, working_snapshot) -> bool:
    """`has_unsaved_work` for the ACTIVE dataset from a `work_summary`."""
    summary = summary if isinstance(summary, dict) else {}
    entry = summary.get("active")
    if not isinstance(entry, dict):
        return False
    baselines = {entry["dataset_id"]: summary.get("baseline")} if summary.get("baseline") else None
    return has_unsaved_work(entry, working_snapshot, baselines, entry["dataset_id"])


# ---------------------------------------------------------------------------
# Commit: finalize on a copy, then create or save
# ---------------------------------------------------------------------------
class CommitResult(NamedTuple):
    finalized: dict  # the detached, drafts-committed snapshot
    autosaved: list  # sections that held a real change (dataset_state's report)
    registry: dict  # with the finalized snapshot parked and the binding updated
    persisted: bool  # a create/save really happened
    created: bool  # ... and it was the first one
    baseline: dict | None = None  # the new confirmed baseline, when persisted
    unchanged: bool = False  # a bound dataset's write was skipped: nothing new


def commit_dataset(
    registry, dataset_id, current, *, force, backend=None, baseline=None
) -> CommitResult:
    """Finalize `current` (the live snapshot of `dataset_id`) and persist it.

    `force=True` is an explicit Save: it always writes, even a blank dataset.
    `force=False` is a boundary autosave (a switch, an open or an import
    displacing the dataset):

    - an unsaved dataset is created only when it holds work
      (`dataset_state.holds_browser_work`), so an untouched placeholder never
      creates an empty record;
    - a bound dataset is saved unless its finalized committed metadata is
      equivalent to `baseline`, the content the database confirmed at the
      binding's revision (see `baseline_for`). Without a usable baseline it is
      always saved, the conservative older behaviour, until a write establishes
      one.

    Raises one of `PERSISTENCE_ERRORS` and returns nothing on failure, leaving
    every caller-owned structure as it was (the work is on copies). The first
    save is a Create; every later one is a Save at the recorded revision, with no
    retry and no fallback to Create.
    """
    items = (registry or {}).get("items") or {}
    entry = items.get(dataset_id)
    if not isinstance(entry, dict):
        raise DatasetValidationError("registry", "the active dataset is not registered")
    binding = dataset_state.persistence_of(entry)

    finalized, autosaved = dataset_state.finalize_snapshot_for_switch(current)
    source = entry.get("source")
    if not force:
        confirmed = baseline_for({dataset_id: baseline}, dataset_id, binding)
        skip = not unsaved_against(binding, source, confirmed, finalized)
        if skip:
            parked = dataset_state.update_current_dataset(registry, dataset_id, finalized)
            return CommitResult(
                finalized, autosaved, parked, False, False, None, binding is not None
            )

    if binding is None:
        # The key was published with the registry before this write was
        # dispatched (`prepare_creation`); never mint one here, where a lost
        # response would lose it too.
        creation_key = dataset_state.creation_key_of(entry)
        if creation_key is None:
            raise DatasetValidationError(
                dataset_state.CREATION_KEY, "the dataset has no creation key yet"
            )
    service, owner_id = (backend or resolve_backend)()
    if binding is None:
        import_source = to_backend_source(source)
        try:
            saved = service.create(
                owner_id=owner_id,
                snapshot=finalized,
                import_source=import_source,
                creation_key=creation_key,
            )
        except DatasetStorageError:
            # The outcome of a lost response is unknown: say so rather than
            # implying nothing was written. A retry carries the same key.
            raise DatasetStorageError(CREATE_UNCONFIRMED) from None
        if saved.get("recovered"):
            saved = _reconcile_recovered(service, owner_id, saved, finalized, entry)
    else:
        saved = service.save(
            owner_id=owner_id,
            dataset_id=binding["dataset_id"],
            expected_revision=binding["revision"],
            snapshot=finalized,
        )
    new_binding = {"dataset_id": saved["dataset_id"], "revision": saved["revision"]}
    updated = dataset_state.update_current_dataset(registry, dataset_id, finalized)
    updated = dataset_state.set_persistence(updated, dataset_id, new_binding)
    # The acknowledged content when the service returns it, else what was sent.
    acknowledged = saved.get("snapshot")
    if not isinstance(acknowledged, dict):
        acknowledged = finalized
    return CommitResult(
        finalized,
        autosaved,
        updated,
        True,
        binding is None,
        make_baseline(new_binding, acknowledged),
    )


# ---------------------------------------------------------------------------
# Requests and their two acceptance checks
# ---------------------------------------------------------------------------
IGNORE = "ignore"
READY = "ready"
FAILED = "failed"


def new_request(kind, outgoing_id, section, target=None, **extra) -> dict:
    """A fresh pending request in its STAGING phase, with a browser-safe token."""
    return {
        "token": uuid4().hex,
        "kind": kind,
        "outgoing_id": outgoing_id,
        "section": section,
        "target": target,
        "phase": PHASE_STAGING,
        **extra,
    }


def staged_base(request) -> dict:
    """The identity every staged result carries back."""
    request = request or {}
    return {
        "token": request.get("token"),
        "outgoing_id": request.get("outgoing_id"),
        "kind": request.get("kind"),
    }


def accepts_stage_result(pending, result, active_id) -> bool:
    """Whether a staged `result` belongs to the CURRENT pending request.

    Checked by the coordinator when the result arrives, against the pending
    request as it is then: a cancelled, superseded or settled request (or a
    changed active dataset) rejects it, so a late result writes nothing.
    """
    return (
        isinstance(pending, dict)
        and isinstance(result, dict)
        and pending.get("phase") == PHASE_STAGING
        and pending.get("token") is not None
        and pending.get("token") == result.get("token")
        and pending.get("outgoing_id") == result.get("outgoing_id") == active_id
    )


def capture_verdict(pending, ack, active_id, active_section) -> str:
    """What one capture acknowledgement means for the current request.

    `IGNORE`: not this request's capture (no request in its capture phase, or a
    stale or foreign token), so it changes nothing. `FAILED`: this request's
    capture, but the context changed (another dataset or tab is active) or the
    form could not be read: settle with an error and keep the edits. `READY`: the
    outgoing editor of this request, on its own tab, is captured.
    """
    if not isinstance(pending, dict) or pending.get("phase") != PHASE_CAPTURING:
        return IGNORE
    if not isinstance(ack, dict) or ack.get("token") != pending.get("token"):
        return IGNORE
    if (
        ack.get("outgoing_id") != pending.get("outgoing_id")
        or pending.get("outgoing_id") != active_id
        or ack.get("section") != pending.get("section")
        or ack.get("section") != active_section
    ):
        return FAILED
    if ack.get("captured") is False:
        return FAILED
    return READY


# ---------------------------------------------------------------------------
# Failure wording (fixed text; never a value, query or driver message)
# ---------------------------------------------------------------------------
# What each kind of operation tells the user about the state it left behind.
_TITLE = {
    KIND_SAVE: "Save failed",
    KIND_SWITCH: "Could not switch datasets",
    KIND_OPEN: "Could not open dataset",
    KIND_IMPORT: "Import cancelled",
    KIND_COMPARE: "Could not compare versions",
    KIND_REVIEWED_SAVE: "Save failed",
    "delete": "Delete failed",
    "list": "Could not load saved datasets",
}
_AFTERMATH = {
    KIND_SAVE: "Your edits are still in the editor.",
    KIND_SWITCH: "The switch was cancelled and your edits are still in the editor.",
    KIND_OPEN: "Your current dataset was left unchanged.",
    KIND_IMPORT: "Nothing was imported and your current dataset is unchanged.",
    KIND_COMPARE: "Your edits are still in the editor.",
    KIND_REVIEWED_SAVE: "Your edits are still in the editor.",
    "delete": "The dataset was not deleted and is still listed.",
    "list": "",
}


def failure_notice(exc, action=KIND_SAVE) -> tuple:
    """`(title, message, color)` for a persistence failure of `action` (a
    transition kind, "delete" or "list").

    The wording is fixed per exception class and action; it never carries a
    value, a query or a driver message (a storage error's own text is one of the
    backend's fixed phrases, and a validation error's `path` names a location,
    not content). A revision conflict never suggests reopening the dataset: an
    ordinary Open would show the local copy, not the newer stored one.
    """
    title = _TITLE.get(action, _TITLE[KIND_SAVE])
    aftermath = _AFTERMATH.get(action, _AFTERMATH[KIND_SAVE])
    if isinstance(exc, DatasetRevisionConflictError):
        title = "Dataset was changed elsewhere"
        core = (
            "This dataset was changed elsewhere after you last saved it."
            if action == "delete"
            else "A newer version of this dataset was saved elsewhere after this "
            "copy was last saved, so nothing was overwritten. Use Compare with latest "
            "to review both versions."
        )
    elif isinstance(exc, DatasetNotFoundError):
        title = "Dataset not found"
        core = "That dataset is no longer available in the database."
    elif isinstance(exc, DatasetStorageError):
        if exc.args and exc.args[0] == CREATE_UNCONFIRMED:
            title = "Save could not be confirmed"
            core = (
                "The database did not confirm that this new dataset was stored; it may "
                "or may not have been. Open Saved datasets and refresh before saving "
                "again, to avoid a duplicate."
            )
        else:
            core = f"The dataset database could not complete the operation ({exc})."
    elif isinstance(exc, DatasetValidationError):
        core = f"Part of the dataset has a structure that cannot be stored ({exc.path})."
    else:
        core = "The operation failed."
    return (title, f"{core} {aftermath}".strip(), "red")


# ---------------------------------------------------------------------------
# Staging: resolve and validate the destination before anything is captured
# or written
# ---------------------------------------------------------------------------
def _restore_failed_notice(kind) -> tuple:
    if kind == KIND_OPEN:
        return (
            "Could not open dataset",
            "The saved dataset could not be restored. Your current dataset was "
            "left unchanged.",
            "red",
        )
    return (
        "Could not switch datasets",
        "The selected dataset could not be restored. Your current dataset was "
        "left unchanged.",
        "red",
    )


def _parked_snapshot(registry, dataset_id):
    entry = ((registry or {}).get("items") or {}).get(dataset_id)
    if not isinstance(entry, dict):
        return None
    snapshot = dataset_state.upgrade_snapshot(entry.get("snapshot"))
    return snapshot if dataset_state.is_valid_snapshot(snapshot) else None


def stage_local(request, registry) -> dict:
    """The staged result of a switch (or an open reusing a browser entry): the
    parked target snapshot is validated now, before anything is captured."""
    base = staged_base(request)
    target_id = request.get("target_id") or request.get("target")
    if _parked_snapshot(registry, target_id) is None:
        return {**base, "ok": False, "notice": _restore_failed_notice(request.get("kind"))}
    return {**base, "ok": True, "target_id": target_id}


def stage_open(request, backend=None) -> dict:
    """The staged result of opening a stored dataset that has no browser entry:
    the record is read and rebuilt as a clean snapshot. Never raises for a
    persistence failure; the result carries a safe notice instead."""
    base = staged_base(request)
    try:
        service, owner_id = (backend or resolve_backend)()
        opened = service.open(owner_id=owner_id, dataset_id=request.get("target"))
        source = from_backend_source(opened["import_source"])
        dataset_file = source["value"] if source["type"] == "xml" else None
        binding = dataset_state._checked_binding(
            {"dataset_id": opened["dataset_id"], "revision": opened["revision"]}
        )
    except PERSISTENCE_ERRORS as exc:
        return {**base, "ok": False, "notice": failure_notice(exc, KIND_OPEN)}
    except Exception:
        # Staging must always answer, or the request would stay blocked.
        return {**base, "ok": False, "notice": _restore_failed_notice(KIND_OPEN)}
    try:
        incoming = dataset_state.snapshot_from_committed(opened["snapshot"], dataset_file)
    except Exception:
        incoming = None
    if not dataset_state.is_valid_snapshot(incoming):
        return {**base, "ok": False, "notice": _restore_failed_notice(KIND_OPEN)}
    return {**base, "ok": True, "snapshot": incoming, "source": source, "binding": binding}


# ---------------------------------------------------------------------------
# Transitions
# ---------------------------------------------------------------------------
class TransitionResult(NamedTuple):
    """What a settled transition changes. None means "leave it as it is"."""

    live: tuple | None  # the live-store outputs, `unchanged` where untouched
    active_id: str | None
    registry: dict | None
    notice: tuple | None  # (title, message, color)
    section: str | None = None  # the tab to open afterwards (an import)
    baselines: dict | None = None  # the confirmed-baseline store, when it changed
    outcome: dict | None = None  # machine-readable result (see `run_transition`)
    comparison: dict | None = None  # a staged Compare with latest (KIND_COMPARE)


def _label(snapshot) -> str:
    return dataset_state.label_from_snapshot(snapshot)


def _with_people_attempted(snapshot) -> dict:
    """`snapshot` with every registered person marked as having had a Save attempt.

    The Investigators tab shows its red required-field cues only for people whose
    Save has been attempted. The per-tab Save that used to mark them is gone, so
    an explicit header Save does it for the whole registry (browser-only state,
    never persisted; a boundary autosave does not). The cues stay advisory: an
    incomplete person was saved in full.
    """
    attempted = list(snapshot.get("validated_people") or [])
    for person in investigators_model.registry(snapshot.get("people"))["people"]:
        oid = person.get("object_id") if isinstance(person, dict) else None
        if oid and oid not in attempted:
            attempted.append(oid)
    return {**snapshot, "validated_people": attempted}


def settled_result(request, notice, status="failed", **extra) -> TransitionResult:
    """A transition that changes no store, with its notice and outcome."""
    request = request or {}
    return TransitionResult(
        None,
        None,
        None,
        notice,
        outcome={
            "status": status,
            "kind": request.get("kind"),
            "token": request.get("token"),
            "outgoing_id": request.get("outgoing_id"),
            **extra,
        },
    )


def _transition_note(commit: CommitResult):
    if commit.unchanged:
        return None
    if commit.persisted and (commit.autosaved or commit.created):
        return (
            "Changes saved",
            f"“{_label(commit.finalized)}” was saved to the database before the "
            "dataset changed.",
            "blue",
        )
    if commit.autosaved:
        return (
            "Changes saved for this session",
            "Unsaved changes were saved in this browser session before switching datasets.",
            "blue",
        )
    return None


def _run(
    request, *, staged, registry, active_id, live, baselines, unchanged, backend
) -> TransitionResult:
    kind = request.get("kind")
    items = (registry or {}).get("items") or {}
    current = dataset_state.snapshot_from_live(live)

    if request.get("outgoing_id") != active_id or active_id not in items:
        # The request named the dataset that was active when it was made;
        # persisting or replacing a different one would act on what was never asked.
        return settled_result(
            request,
            (
                "Nothing was changed",
                "The active dataset changed before the operation could run. Please try again.",
                "red",
            ),
        )
    outgoing_binding = dataset_state.persistence_of(items[active_id])
    outgoing_baseline = baseline_for(baselines, active_id, outgoing_binding)

    if kind == KIND_SAVE:
        commit = commit_dataset(registry, active_id, current, force=True, backend=backend)
        binding = dataset_state.persistence_of(commit.registry["items"][active_id])
        saved = _with_people_attempted(commit.finalized)
        registry_out = dataset_state.update_current_dataset(commit.registry, active_id, saved)
        return TransitionResult(
            dataset_state.changed_outputs(current, saved, unchanged),
            None,
            registry_out,
            (
                "Dataset saved",
                f"“{_label(saved)}” was saved (revision {binding['revision']}).",
                "green",
            ),
            baselines=baselines_with(baselines, registry_out, {active_id: commit.baseline}),
            outcome={
                "status": "ok",
                "kind": kind,
                "token": request.get("token"),
                "outgoing_id": active_id,
                "persisted": True,
                "revision": binding["revision"],
            },
        )

    staged = staged if isinstance(staged, dict) else {}
    if kind == KIND_COMPARE:
        return _run_compare(request, staged, active_id, current)
    if kind == KIND_REVIEWED_SAVE:
        return _run_reviewed_save(
            request, staged, registry, active_id, current, baselines, unchanged, backend
        )

    # switch / open / import: the destination was staged and VALIDATED before the
    # capture; here it is only taken from what staging produced.
    new_binding = None
    new_source = None
    target_id = None
    section = None
    if kind == KIND_IMPORT or (kind == KIND_OPEN and "snapshot" in staged):
        incoming = dataset_state.upgrade_snapshot(staged.get("snapshot"))
        new_source = staged.get("source")
        if kind == KIND_IMPORT:
            # An import hands off to Investigators, as it always has.
            section = "investigators"
        else:
            new_binding = staged.get("binding")
            # Defensive: a browser entry for this record appeared meanwhile; reuse
            # it (with its local drafts) instead of loading a second copy.
            target_id = dataset_state.registry_id_for_database_id(registry, request.get("target"))
            if target_id is not None:
                incoming = _parked_snapshot(registry, target_id)
                new_binding = None
                new_source = None
    else:
        target_id = staged.get("target_id") or request.get("target")
        incoming = _parked_snapshot(registry, target_id)
    if target_id is not None and target_id == active_id:
        return settled_result(
            request, ("Already open", "That dataset is the one on screen.", "blue"), "noop"
        )
    if not dataset_state.is_valid_snapshot(incoming):
        return settled_result(request, _restore_failed_notice(kind))

    commit = commit_dataset(
        registry, active_id, current, force=False, backend=backend, baseline=outgoing_baseline
    )
    updated = commit.registry
    updates = {active_id: commit.baseline} if commit.baseline is not None else {}
    if target_id is None:
        updated, target_id = dataset_state.append_dataset(
            updated, incoming, new_source, persistence=new_binding
        )
        if new_binding is not None:
            # A fresh Open establishes the confirmed baseline from the stored content.
            updates[target_id] = make_baseline(new_binding, incoming)
    return TransitionResult(
        dataset_state.snapshot_to_outputs(incoming),
        target_id,
        updated,
        _transition_note(commit),
        section=section,
        baselines=baselines_with(baselines, updated, updates),
        outcome={
            "status": "ok",
            "kind": kind,
            "token": request.get("token"),
            "outgoing_id": active_id,
            "active_id": target_id,
            "persisted": commit.persisted,
            "unchanged": commit.unchanged,
        },
    )


def _run_compare(request, staged, active_id, current) -> TransitionResult:
    """Stage both versions for review: the captured local working copy,
    finalized on a COPY, and the latest stored record read by `stage_open`.
    Nothing is written, and the live editor and its binding are untouched."""
    latest = staged.get("snapshot")
    binding = staged.get("binding")
    if (
        not dataset_state.is_valid_snapshot(latest)
        or not isinstance(binding, dict)
        or binding.get("dataset_id") != request.get("target")
    ):
        return settled_result(request, _restore_failed_notice(KIND_OPEN))
    finalized, _ = dataset_state.finalize_snapshot_for_switch(current)
    local = dataset_state.committed_part(finalized)
    latest_content = dataset_state.committed_part(latest)
    try:
        sections = dataset_compare.compare_snapshots(local, latest_content)
    except Exception:
        sections = []
    comparison = {
        "token": request.get("token"),
        "outgoing_id": active_id,
        "database_id": binding["dataset_id"],
        "reviewed_revision": binding["revision"],
        "local": local,
        "latest": latest_content,
        "sections": sections,
    }
    return TransitionResult(
        None,
        None,
        None,
        None,
        comparison=comparison,
        outcome={
            "status": "compared",
            "kind": KIND_COMPARE,
            "token": request.get("token"),
            "outgoing_id": active_id,
            "database_id": binding["dataset_id"],
            "reviewed_revision": binding["revision"],
        },
    )


def _run_reviewed_save(
    request, staged, registry, active_id, current, baselines, unchanged, backend
) -> TransitionResult:
    """Write the EXACT reviewed local version over the stored record at the
    revision the comparison showed, through the ordinary revision-checked Save.

    Refused (nothing written) when the editor no longer says what was reviewed;
    a server that advanced again is a new conflict on that record.
    """
    comparison = staged.get("comparison")
    if (
        not isinstance(comparison, dict)
        or comparison.get("outgoing_id") != active_id
        or comparison.get("database_id") != request.get("target")
        or not isinstance(comparison.get("local"), dict)
    ):
        return settled_result(request, capture_failed_notice())
    finalized, _ = dataset_state.finalize_snapshot_for_switch(current)
    if not dataset_state.committed_equivalent(comparison["local"], finalized):
        return settled_result(
            request,
            (
                "Compare again",
                "The editor changed after the comparison was made, so nothing was "
                "saved. Compare with latest again to review the current version.",
                "orange",
            ),
            "stale_review",
        )
    database_id = comparison["database_id"]
    expected = comparison.get("reviewed_revision")
    service, owner_id = (backend or resolve_backend)()
    try:
        saved = service.save(
            owner_id=owner_id,
            dataset_id=database_id,
            expected_revision=expected,
            snapshot=comparison["local"],
        )
    except DatasetRevisionConflictError:
        raise RecordConflictError(database_id, expected) from None
    new_binding = {"dataset_id": saved["dataset_id"], "revision": saved["revision"]}
    result = _with_people_attempted(finalized)
    updated = dataset_state.update_current_dataset(registry, active_id, result)
    updated = dataset_state.set_persistence(updated, active_id, new_binding)
    acknowledged = saved.get("snapshot")
    if not isinstance(acknowledged, dict):
        acknowledged = result
    return TransitionResult(
        dataset_state.changed_outputs(current, result, unchanged),
        None,
        updated,
        (
            "Dataset saved",
            f"“{_label(result)}” replaced the saved version "
            f"(revision {new_binding['revision']}).",
            "green",
        ),
        baselines=baselines_with(
            baselines, updated, {active_id: make_baseline(new_binding, acknowledged)}
        ),
        outcome={
            "status": "ok",
            "kind": KIND_REVIEWED_SAVE,
            "token": request.get("token"),
            "outgoing_id": active_id,
            "persisted": True,
            "revision": new_binding["revision"],
        },
    )


def run_transition(
    request,
    *,
    registry,
    active_id,
    live,
    unchanged,
    staged=None,
    baselines=None,
    backend=None,
):
    """Run an accepted, captured transition and report what it changes.

    Never raises for a persistence failure: that settles as a `TransitionResult`
    with only a red notice, so the caller closes the dialog and leaves every
    store, draft, binding and the active dataset exactly as they were. A stale
    revision settles with the DISTINCT outcome
    `{"status": "conflict", "outgoing_id", "database_id", "expected_revision", ...}`
    so a later recovery flow can act on it; other failures are
    `{"status": "failed", ...}` and a success is `{"status": "ok", ...}`. A
    programming error still propagates.
    """
    kind = request.get("kind")
    action = kind if kind in KINDS else KIND_SWITCH
    try:
        return _run(
            request,
            staged=staged,
            registry=registry,
            active_id=active_id,
            live=live,
            baselines=baselines,
            unchanged=unchanged,
            backend=backend,
        )
    except DatasetRevisionConflictError as exc:
        if isinstance(exc, RecordConflictError):
            # A known record that is not (or not yet) this entry's binding.
            database_id, expected = exc.database_id, exc.expected_revision
        else:
            try:
                binding = dataset_state.persistence_of(
                    ((registry or {}).get("items") or {}).get(active_id)
                )
            except DatasetValidationError:
                binding = None
            database_id = (binding or {}).get("dataset_id")
            expected = (binding or {}).get("revision")
        return settled_result(
            request,
            failure_notice(exc, action),
            "conflict",
            database_id=database_id,
            expected_revision=expected,
        )
    except PERSISTENCE_ERRORS as exc:
        return settled_result(request, failure_notice(exc, action))


def capture_failed_notice() -> tuple:
    return (
        "Nothing was changed",
        "The open form could not be read safely, so nothing was saved or switched. "
        "Your edits are still on screen. Please try again.",
        "red",
    )


# ---------------------------------------------------------------------------
# Listing and deleting stored datasets
# ---------------------------------------------------------------------------
def list_saved(backend=None, limit=SAVED_LIST_LIMIT) -> list:
    """The configured owner's stored dataset summaries, newest first, at most
    `limit`. Raises one of `PERSISTENCE_ERRORS`."""
    service, owner_id = (backend or resolve_backend)()
    return service.list_mine(owner_id=owner_id, limit=limit)


def delete_persisted(registry, dataset_id, backend=None) -> None:
    """Delete `dataset_id`'s stored record, if it has one, at its recorded
    revision. Raises on any failure; the caller removes the local entry only after
    this returns. An unbound (never stored) entry is a no-op."""
    entry = ((registry or {}).get("items") or {}).get(dataset_id)
    binding = dataset_state.persistence_of(entry)
    if binding is None:
        return
    service, owner_id = (backend or resolve_backend)()
    service.delete(
        owner_id=owner_id,
        dataset_id=binding["dataset_id"],
        expected_revision=binding["revision"],
    )

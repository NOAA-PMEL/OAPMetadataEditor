"""Central registry of component ids.

Plain strings for singletons; small factory functions for pattern-matching ids
(lists of people, affiliations, nav links). Keeping them here avoids typos and
makes the callback wiring in each section easy to read.
"""

# ---- Stores (dcc.Store) ----------------------------------------------------
# See state.py for each store's committed/draft contract; the notes here cover
# only what is specific to the id itself.
STORE_ACTIVE_SECTION = "active-section-store"
# ---- The dataset registry (multi-dataset support) --------------------------
# STORE_DATASETS holds the ORDERED dataset metadata and their snapshots:
#   {"order": [dataset_id, ...], "next_seq": int, "items": {dataset_id: entry}}
# where each entry is {"dataset_id", "label", "source": {"type", "value"},
# "snapshot": dict|None}. A snapshot is the browser-side Dash state of one
# dataset in shared/dataset_state.py's canonical shape; it is NOT XML and has
# nothing to do with parsing, serialization or the normalized import document.
#
# STORE_ACTIVE_DATASET_ID names the registry entry the EXISTING live
# committed/draft stores currently represent. Those live stores stay
# authoritative for the active dataset; the registry only carries the most recent
# boundary snapshot of it, and the full state of every inactive dataset. Nothing
# else in the app is dataset-aware: Save, Discard, Clear,
# Overview, validation and export all keep working on the live stores alone.
#
# The active entry's snapshot may be None, which means "its state is in the live
# stores and has not been parked here yet" (true of the initial dataset until the
# first import or switch parks it).
STORE_DATASETS = "datasets-store"
STORE_ACTIVE_DATASET_ID = "active-dataset-id-store"
# ---- Dataset switching -----------------------------------------------------
# The in-flight transition. `None` means no transition; a non-empty
# `{"token": <hex>, "kind": "save" | "switch" | "open" | "import",
#   "outgoing_id": <browser dataset id>, "section": <active section>,
#   "target": <browser id | database id | None>, "phase": "staging" |
#   "capturing" | "committing"}` IS the busy state, so there is no separate busy
# store. The token makes every request distinct, which is what lets staged
# results and ready signals be matched to the request that produced them and
# stops a stale or cancelled result from completing a newer one. Built by
# `dataset_persistence.new_request`; advanced only by app.py's
# `advance_transition` and settled by `complete_dataset_transition`.
STORE_PENDING_DATASET_SWITCH = "pending-dataset-switch-store"
# One "the mounted editor has been captured into its drafts, you may switch now"
# signal per editable section, carrying the SAME {"target", "token"} payload back.
# The atomic switch callback in app.py refuses to act until the active section's
# own signal echoes the pending request. Overview has no mounted editable form,
# so it has no capture callback and no signal: the switch proceeds on the timer
# tick alone.
#
# These are separate stores, one writer each: merging them would cluster four
# independent duplicate-output groups into one. A Save request, a dataset switch
# and an "open saved dataset" request all use them (see the `kind` of the pending
# request); a payload may also carry `captured: False` when an expected form
# could not be read, so the transition settles with an error instead of
# persisting stale drafts.
STORE_INVESTIGATORS_SWITCH_READY = "investigators-switch-ready-store"
STORE_CITATION_SWITCH_READY = "citation-switch-ready-store"
STORE_VARIABLES_SWITCH_READY = "variables-switch-ready-store"
STORE_EXTENSIONS_SWITCH_READY = "extensions-switch-ready-store"
# Overview has no mounted form; app.py's `overview_capture_ack` answers the
# capture tick for it (and for any non-editable section) so every transition is
# accepted through the same acknowledgement path.
STORE_OVERVIEW_SWITCH_READY = "overview-switch-ready-store"
# The transition coordinator's memory stores (app.py). STAGE_REQUEST asks a
# staging callback for slow destination work (reading a saved dataset, an
# accession lookup); STAGED carries its large result (or a request's own,
# synchronously staged result) tagged with the request token and outgoing id;
# COMMIT is the single trigger of the persistence step ({"token"}); OUTCOME is
# the last settled transition's machine-readable result (`ok`, `conflict`,
# `failed`, with the outgoing identity and expected revision on a conflict).
STORE_TRANSITION_STAGE_REQUEST = "transition-stage-request-store"
# The same, for opening a stored dataset. A separate store because Dash derives a
# duplicate output's id from the callback's Inputs only: two stagers writing
# STORE_TRANSITION_STAGED from one Input would collide.
STORE_OPEN_STAGE_REQUEST = "open-stage-request-store"
STORE_TRANSITION_STAGED = "transition-staged-store"
# The staged result advance_transition ACCEPTED, copied so a late result from a
# superseded request landing in STAGED can never replace what the commit reads.
STORE_TRANSITION_ACCEPTED = "transition-accepted-store"
STORE_TRANSITION_COMMIT = "transition-commit-store"
# Written by app.py's `prepare_dataset_write` once the registry carrying a new
# dataset's creation key and attempt fingerprint has been published: the ONE
# trigger of the persistence step ({"token"}).
STORE_TRANSITION_PERSIST = "transition-persist-store"
# Revision-conflict recovery (sections/conflict_recovery.py). STORE_CONFLICT is
# the active editor's last conflict ({"outgoing_id", "database_id",
# "expected_revision", "kind"}); STORE_COMPARISON the staged Compare with latest
# ({"token", "outgoing_id", "database_id", "reviewed_revision", "local",
# "latest", "sections"}); STORE_COMPARE_CHOICE the action awaiting confirmation.
STORE_CONFLICT = "conflict-store"
STORE_COMPARISON = "comparison-store"
STORE_COMPARE_CHOICE = "compare-choice-store"
CONFLICT_MODAL = "conflict-modal"
CONFLICT_COMPARE_BTN = "conflict-compare-btn"
CONFLICT_DISMISS_BTN = "conflict-dismiss-btn"
COMPARE_MODAL = "compare-modal"
COMPARE_BODY = "compare-body"
COMPARE_ACTIONS = "compare-actions"
COMPARE_KEEP_BTN = "compare-keep-btn"
COMPARE_USE_LATEST_BTN = "compare-use-latest-btn"
COMPARE_SAVE_LOCAL_BTN = "compare-save-local-btn"
COMPARE_CONFIRM_PANEL = "compare-confirm-panel"
COMPARE_CONFIRM_TEXT = "compare-confirm-text"
COMPARE_CONFIRM_BTN = "compare-confirm-btn"
COMPARE_BACK_BTN = "compare-back-btn"
STORE_TRANSITION_OUTCOME = "transition-outcome-store"
# The last database content each BOUND registry entry was confirmed at:
# {browser_dataset_id: {"dataset_id": <24 hex>, "revision": n, "content": {...the
# ten committed stores...}}}. Session storage, like the registry it describes.
# A boundary autosave compares the finalized committed metadata against it to
# skip an unchanged write; an entry without one keeps the conservative write.
STORE_CONFIRMED_BASELINES = "confirmed-baselines-store"
# The blocking progress dialog shown for the duration of a switch (a ring loader
# and "Switching datasets..."), the short interval that gives the browser a frame
# to paint it before the capture and the atomic replacement run, and this
# feature's own toast sink. The timer tick is ALSO the capture trigger: Dash
# forbids dependency cycles across callbacks, and the switch callback clears
# STORE_PENDING_DATASET_SWITCH, so the capture callbacks read that store as State
# and take their Input from this timer instead.
DATASET_SWITCH_MODAL = "dataset-switch-modal"
DATASET_SWITCH_TIMER = "dataset-switch-timer"
# Bounds the capture phase: armed with the capture tick, it settles a request
# whose acknowledgement never arrived. It never interrupts the commit phase.
# Both intervals are armed by raising `max_intervals` to `n_intervals + 1`, never
# by rewriting `n_intervals`, which the capture callbacks read as their Input.
DATASET_TRANSITION_WATCHDOG = "dataset-transition-watchdog"
# The dialog's one line of text ("Switching datasets...", "Saving dataset...", ...),
# written only by app.py's `render_operation_text` from the pending request's kind.
DATASET_OPERATION_TEXT = "dataset-operation-text"
DATASET_NOTIFICATIONS = "dataset-notifications"
# The leave-page warning (app.py). STORE_DATASET_WORK is a small memory-store
# summary of the REGISTRY side ({"inactive": bool, "active_source": dict}), and
# UNLOAD_GUARD is an empty root element whose `is-armed` class
# assets/unload_guard.js reads when the page is about to unload.
STORE_DATASET_WORK = "dataset-work-store"
UNLOAD_GUARD = "unload-guard"
# The COMMITTED people registry: the last explicitly saved investigators, in
# their saved order. Only Save, Add, Delete, Reorder and an import write it.
STORE_PEOPLE = "people-store"
# UNCOMMITTED editor state, keyed by the same stable object_id: {oid: person}.
# Every edit (fields, affiliations, researcher IDs, ORCID results) lands here
# first; Save copies one draft into STORE_PEOPLE.
STORE_PERSON_DRAFTS = "person-drafts-store"
STORE_ACTIVE_PERSON = "active-person-store"
# object_ids of people who have attempted Save. Only these show red
# required-field errors, so a fresh person stays clean until they submit.
STORE_VALIDATED_PEOPLE = "validated-people-store"
# Written from the browser by assets/reorder.js via `set_props` after a
# drag-and-drop reorder of the people list; a callback applies it to STORE_PEOPLE.
STORE_PEOPLE_REORDER = "people-reorder-store"
# The dataset's CITED AUTHORS: an independently ordered list of REFERENCES to
# people, `{"authors": [{"object_id", "role", "comment"}, ...]}`. List position
# IS author rank (first entry = first author), and it is deliberately NOT derived
# from STORE_PEOPLE's order or from any person's `roles`: People is the canonical
# registry of person DETAILS, this is the canonical citation RELATIONSHIP. No
# person data is duplicated here; every `object_id` resolves against STORE_PEOPLE.
# COMMITTED (last Save or import) first, then its UNCOMMITTED working list, where
# None means "no citation draft" and a dict, INCLUDING {"authors": []}, is a real
# draft that wins over the committed list. Never test the draft for truthiness.
STORE_CITED_AUTHORS = "cited-authors-store"
STORE_CITED_AUTHORS_DRAFT = "cited-authors-draft-store"
# Same browser-written mechanism as STORE_PEOPLE_REORDER, for the Cited Authors
# modal's drag reorder. Its callback applies the reported order to the cited-author
# DRAFT only; reordering in the modal never commits.
STORE_CITED_AUTHORS_REORDER = "cited-authors-reorder-store"
# Same browser-written mechanism, for the Variables list's drag reorder.
STORE_VARIABLES_REORDER = "variables-reorder-store"
STORE_VARIABLES = "variables-store"
# Per-variable COMMITTED leaf VALUES: {instance_id: {dotted_path: value}}, the
# same flat dotted-path contract as STORE_CITATION, scoped by the owning
# variable's instance_id. Written by Save and by an import, never by ordinary
# editing, which goes to STORE_VARIABLE_DRAFTS below.
STORE_VARIABLE_VALUES = "variable-values-store"
# The UNCOMMITTED per-variable leaf values, same shape. Every event that unmounts
# or replaces the editor snapshots the mounted fields here first.
STORE_VARIABLE_DRAFTS = "variable-drafts-store"
# Per-variable repeatable-row STRUCTURE, the analog of the two stores above but
# carrying which rows exist rather than what they hold:
#   {"<instance_id>": {"<array_path>": {"row_ids": [int, ...], "next_seq": int}}}
# COMMITTED structure, then its UNCOMMITTED working structure. A variable with no
# entry falls back to the committed entry, and with neither to the form engine's
# value-derived rows, which is how a new or freshly imported variable renders.
STORE_VARIABLE_ARRAYS = "variable-arrays-store"
STORE_VARIABLE_ARRAY_DRAFTS = "variable-array-drafts-store"
STORE_ACTIVE_VARIABLE = "active-variable-store"
# Dataset Information tab (internally "citation"): the COMMITTED flat
# {dotted_path: value} document, then its UNCOMMITTED working values. On the
# draft, None means "no draft" and a dict, including {}, is a real draft that
# WINS over the committed values, so an intentionally cleared field never falls
# back. Never test it for truthiness.
STORE_CITATION = "citation-store"
STORE_CITATION_DRAFT = "citation-draft-store"
# Dataset Information repeatable-row STRUCTURE, same shape as
# STORE_EXTENSIONS_ARRAYS: {"<array_path>": {"row_ids": [int, ...], "next_seq": int}}.
# COMMITTED structure, reset by an import so rendering falls back to the imported
# values' own row indices, then the UNCOMMITTED working structure.
STORE_CITATION_ARRAYS = "citation-arrays-store"
STORE_CITATION_ARRAYS_DRAFT = "citation-arrays-draft-store"
# Import modal: the selected metadata file and parse status (the source of
# truth), plus the transient store the browser writes the picked file's metadata
# into. Raw bytes never reach Python.
STORE_IMPORT = "import-store"
STORE_UPLOAD_INCOMING = "upload-incoming-store"
# Special Sections repeatable-array STRUCTURE only, not its leaf values, which
# live in STORE_SPECIAL_VALUES below. Shape:
# {"<array_path>": {"row_ids": [int, ...], "next_seq": int}}. COMMITTED
# structure, then the UNCOMMITTED working structure. Row ids are monotonic and
# never reused, so `next_seq` only moves forward.
STORE_EXTENSIONS_ARRAYS = "extensions-arrays-store"
STORE_EXTENSIONS_ARRAYS_DRAFT = "extensions-arrays-draft-store"

# ---- Shell -----------------------------------------------------------------
SECTION_CONTENT = "section-content"
# Sink for transient toasts: a callback writes a dmc.Notification into this
# container's `children` and dmc.NotificationProvider (mounted alongside it in
# layout.py) displays it bottom-left. The container itself renders nothing.
NOTIFICATIONS = "app-notifications"
# The ONE manual "Save", pinned to the right of the section tab bar
# (layout._tabs) and visible on every tab, Overview included. It saves the whole
# active dataset and never navigates; only app.py's `request_save` takes it as an
# Input, and its label/disabled state follow the in-flight transition.
HEADER_SAVE_BTN = "header-save-btn"
HEADER_SAVE_LABEL = "header-save-label"
# The header's "Saved datasets" button (sections/saved_datasets.py), beside Import.
HEADER_SAVED_BTN = "header-saved-btn"
# The header's dataset selector: one option per registry entry, valued by stable
# dataset id, and the labelled wrapper that owns it. Choosing another option only
# REQUESTS a switch (app.py's `request_dataset_switch`); the active dataset id
# changes solely in the atomic switch callback.
#
# The wrapper carries an id because app.py re-renders the whole control rather
# than patching the selector's `value`: that prop is the Input that requests a
# switch, so no callback downstream of it may write it back without creating a
# cross-callback dependency cycle, which Dash rejects. Re-rendering settles the
# visible selection on the active dataset after every completed or rejected
# transition, and carries the full active label as the wrapper's hover title.
HEADER_DATASET_CONTROL = "header-dataset-control"
HEADER_DATASET_SELECT = "header-dataset-select"
# Filename of the most recent SUCCESSFUL manual XML upload, the header's fallback
# label when the record has no committed title yet. Written only by the Import
# modal's callbacks: set on a successful upload, cleared to None by a successful
# DOI or accession import so a previous dataset's filename cannot linger. A
# failed or unsupported import leaves it alone.
STORE_DATASET_FILE = "dataset-file-store"
# Imported archive history for the active dataset (shared/provenance.py): the
# source record's <archival_info>, <archive_specific_content>,
# <document_metadata> and frozen source definitions as XML snapshots, or None
# when the dataset was not imported from a record carrying them. Written ONLY by
# a successful import and the atomic dataset switch; no section's Save, Clear,
# Discard or reference cleanup touches it, and it is read by Overview alone.
STORE_PROVENANCE = "provenance-store"

# The header's compact outlined "Import" button, sitting between the dataset
# control and the account avatar. It opens IMPORT_MODAL below and is visible from
# every section, since importing is no longer a tab of its own.
HEADER_IMPORT_BTN = "header-import-btn"

# ---- Saved datasets (sections/saved_datasets.py) ---------------------------
# The header "Saved datasets" modal: an explicit, bounded list of the configured
# development owner's stored datasets, each with an Open button. Mounted once at
# the app root like the Import modal. SAVED_OPEN_TYPE is the pattern-matching
# type of those Open buttons, keyed by the dataset's DATABASE id (not the
# browser's `dataset-N` id).
SAVED_MODAL = "saved-datasets-modal"
SAVED_LIST = "saved-datasets-list"
SAVED_REFRESH_BTN = "saved-datasets-refresh-btn"
SAVED_CLOSE_BTN = "saved-datasets-close-btn"
SAVED_OPEN_TYPE = "saved-dataset-open"


def saved_dataset_open(database_id: str) -> dict:
    """One saved dataset's Open button, keyed by its database id."""
    return {"type": SAVED_OPEN_TYPE, "dataset": database_id}


def section_tab(section_id: str) -> dict:
    """A top section tab."""
    return {"type": "section-tab", "section": section_id}


# ---- Form engine (namespaced) ----------------------------------------------
# render_editor_body (shared/form_engine.py) builds pattern-matching ids from a
# namespace so two descriptor-driven tabs (e.g. Variables + Citation) never share
# an id space and cross-fire each other's callbacks.
def field_id(ns: str, path: str, instance_id=None) -> dict:
    """A leaf input in a descriptor editor (path == dotted JSON path).

    `instance_id`, when given, scopes the id to one owning record (e.g. a
    Variables-tab variable's `instance_id`) so Dash's `persistence` prop, which
    caches a component's value keyed by its `id`, cannot leak a typed value
    between two records that render the same `path`. Omitted (None) for
    namespaces with no such owning record.
    """
    d = {"type": f"{ns}-field", "path": path}
    if instance_id is not None:
        d["instance_id"] = instance_id
    return d


def check_id(ns: str, path: str, instance_id=None) -> dict:
    """A checkbox leaf, whose state lives on `checked` rather than `value`.

    Only used by callers that opt out of leaf persistence (the Variables tab,
    which snapshots its mounted fields into a draft store): a snapshot reads one
    prop per pattern-matching State, so checkboxes need an id type of their own
    to be read as `checked` without also reading `checked` off text inputs.
    Persisting callers keep the plain `field_id` above, unchanged.
    """
    d = {"type": f"{ns}-check", "path": path}
    if instance_id is not None:
        d["instance_id"] = instance_id
    return d


def branch_id(ns: str, path: str, instance_id=None) -> dict:
    """A branch-control select that drives conditional visibility."""
    d = {"type": f"{ns}-branch", "path": path}
    if instance_id is not None:
        d["instance_id"] = instance_id
    return d


def cond_id(ns: str, key: str, instance_id=None) -> dict:
    """A `when`-gated wrapper whose visibility a branch toggles."""
    d = {"type": f"{ns}-cond", "key": key}
    if instance_id is not None:
        d["instance_id"] = instance_id
    return d


def stepcard_id(ns: str, anchor: str, instance_id=None) -> dict:
    """A left step-card nav button (scroll target = anchor)."""
    d = {"type": f"{ns}-stepcard", "anchor": anchor}
    if instance_id is not None:
        d["instance_id"] = instance_id
    return d


def array_rows_id(ns: str, path: str, instance_id=None) -> dict:
    """The rows container of a repeatable array at `path`."""
    d = {"type": f"{ns}-array-rows", "path": path}
    if instance_id is not None:
        d["instance_id"] = instance_id
    return d


def array_add_id(ns: str, path: str, instance_id=None) -> dict:
    """Add-row button for the array at `path`."""
    d = {"type": f"{ns}-array-add", "path": path}
    if instance_id is not None:
        d["instance_id"] = instance_id
    return d


def array_remove_id(ns: str, path: str, row: int, instance_id=None) -> dict:
    """Remove-row button for row `row` of the array at `path`."""
    d = {"type": f"{ns}-array-remove", "path": path, "row": row}
    if instance_id is not None:
        d["instance_id"] = instance_id
    return d


# ---- Variables -------------------------------------------------------------
VARIABLES_CONTENT = "variables-content"
# The static skeleton built once by layout() gives these three elements (the
# workspace grid, the left rail and the editor-scroll pane) a stable id each, so
# two separate callbacks can target their `children` and `className`
# independently instead of one callback rebuilding the whole
# #variables-content subtree. These ids must stay on exactly those elements and
# no wrapper may be inserted; see variables.layout() for the grid constraint.
VARIABLES_WORKSPACE = "variables-workspace"
VARIABLES_RAIL = "variables-rail"
VARIABLES_EDITOR = "variables-editor"
ADD_VARIABLE_BTN = "add-variable-btn"
# The variable editor's action footer, the same two-action shape every other
# editable section mounts: Discard reverts it to its last committed state, and
# Clear resets its working form to the pristine state of a newly added variable
# of its type. Saving is the header's HEADER_SAVE_BTN.
DISCARD_VARIABLE_BTN = "discard-variable-btn"
CLEAR_VARIABLE_BTN = "clear-variable-btn"
# The "Add variable(s)" modal: a checkbox per type, plus Cancel and Add actions.
VARIABLE_TYPE_MODAL = "variable-type-modal"
VARIABLE_TYPE_CHECKS = "variable-type-checks"
VARIABLE_TYPE_CONFIRM_BTN = "variable-type-confirm-btn"
VARIABLE_TYPE_CANCEL_BTN = "variable-type-cancel-btn"


def variable_card(instance_id: str) -> dict:
    """A clickable variable card in the list."""
    return {"type": "variable-card", "id": instance_id}


def variable_remove(instance_id: str) -> dict:
    """Remove-button for a variable card."""
    return {"type": "variable-remove", "id": instance_id}


# ---- Dataset Information (internally "citation") ---------------------------
CITATION_CONTENT = "citation-content"
# A dedicated, Dataset-Information-local toast sink. It reuses the same
# dmc.Notification and app-root dmc.NotificationProvider portal every other toast
# uses, but deliberately does NOT share the global `NOTIFICATIONS` id, so no
# module's toasts can recreate cross-module duplicate-output clustering. It has no writer
# since the per-tab Save and Save & continue were replaced by the header Save; its
# single html.Div stays mounted in layout.app_layout(), NOT in citation.layout(),
# so the id remains stable and the shell owns it whatever section is routed in.
CITATION_NOTIFICATIONS = "citation-notifications"
# The tab's action footer: Discard reverts to the last committed document, and
# Clear replaces the working draft with an explicit blank form state.
DISCARD_CITATION_BTN = "discard-citation-btn"
CLEAR_CITATION_BTN = "clear-citation-btn"


# ---- Special Sections ------------------------------------------------------
# The tab's `.workspace-split` grid itself, NOT an extra wrapper around it: a
# wrapper would break the .shell-main__inner -> .workspace-split height chain and
# stop .editor-scroll being a scroll box (see extensions.layout()). `layout()`
# mounts it empty and a render callback supplies its rail and pane children. Its
# `id` prop doubles as that callback's mount trigger, firing once when the tab is
# mounted and never again, which lets the callback read the array stores as State
# rather than Input, so adding or removing a row never rebuilds the whole form.
SPECIAL_CONTENT = "special-content"
# A dedicated, Special-Sections-local toast sink, the same reasoning as
# CITATION_NOTIFICATIONS: it reuses the shared dmc.Notification /
# dmc.NotificationProvider portal but keeps its own id so this tab's toasts never
# collide with another tab's writer. Written by the specialized-dataset-type
# selector guard (reject a type change while the current section still holds
# data) and by the imported-legacy-conflict notice.
SPECIAL_NOTIFICATIONS = "special-notifications"
# The left rail's Sections nav wrapper (the same `.left-rail__nav` <aside> the
# Investigators rail mounts). `_form()` fills it, and the specialized-type
# selector's own nav callback rewrites its `children` so the visible entries and
# their contiguous numbering follow the current selection. It wraps the nav card
# rather than being the card, so that callback replaces children rather than
# racing anything that owns the rail itself.
SPECIAL_NAV = "special-nav"
# The tab's action footer, the same Discard / Clear shape Dataset Information
# mounts.
DISCARD_SPECIAL_BTN = "discard-special-btn"
CLEAR_SPECIAL_BTN = "clear-special-btn"
# Special Sections leaf VALUES: a flat {dotted_path: value} map, the same
# contract as STORE_CITATION. The COMMITTED document, written only by this tab's
# Save and by an import, then its UNCOMMITTED working values: None means "no
# draft", a dict including {} means a real working draft that WINS over the
# committed values, so an intentionally cleared field never falls back. Never
# test either for truthiness.
STORE_SPECIAL_VALUES = "special-values-store"
STORE_SPECIAL_DRAFT = "special-draft-store"


# ---- Overview --------------------------------------------------------------
# The tab's `.workspace-split` grid, mounted empty and filled by ONE render
# callback whose trigger is this `id` prop, the same mount-trigger pattern
# SPECIAL_CONTENT uses. That callback is where the dataset-wide validation runs:
# arriving on the tab mounts the grid, which runs assembly + validation exactly
# once and builds the attention card, the review-by-section nav and the review
# cards from that single result.
OVERVIEW_CONTENT = "overview-content"
# The dataset-wide review actions. "Preview XML" stays INERT (XSLT preview is
# deferred). There is no Validate button: editor validation is automatic on tab
# entry, and "Download XML" re-checks the record on every click, XSD-validates
# the bytes it just serialized and starts the download, writing no store and
# nothing to the database (saving is the header Save). Only blocking
# findings stop it _ an incomplete or schema-invalid record still exports, with
# its diagnostics reported and appended to the file.
OVERVIEW_PREVIEW_BTN = "header-preview-btn"
OVERVIEW_DOWNLOAD_BTN = "overview-download-btn"
# The "Includes unsaved changes" slot beside those actions, and Download XML's
# own toast sink (mounted inside the Overview layout with the button itself).
OVERVIEW_CHANGES_INDICATOR = "overview-changes-indicator"
OVERVIEW_NOTIFICATIONS = "overview-notifications"
# "Download archival copy": the same download path with the archival-copy export
# profile (current editor content plus preserved archive history, no current
# submission/revision event). Disabled unless the active dataset imported an
# <archival_info> block.
# "View validation details": shown only when more than two issues exist, since at
# most two are previewed inline. It only opens the result modal, whose body the
# render callback already filled with the COMPLETE list, so no issue store is
# needed and the modal can never disagree with the card.
OVERVIEW_DETAILS_BTN = "overview-details-btn"
# Pattern-matching id types for the review shell. `overview-edit` is an
# "Edit section" control in a review card's header; app.py's `navigate` (the sole
# writer of STORE_ACTIVE_SECTION) reads it exactly like a top tab click, so no
# second navigation store exists. `overview-step` is a left-rail nav button;
# it scrolls to its review card through assets/scrollspy.js's `data-target`,
# with no callback at all.
OVERVIEW_EDIT_TYPE = "overview-edit"
OVERVIEW_STEP_TYPE = "overview-step"
# The dcc.Download sink. It carries the generated XML straight to the browser;
# nothing is written to disk and no generated XML is ever kept in a dcc.Store,
# which would let a stale export outlive the edits it came from.
OVERVIEW_DOWNLOAD = "overview-download"
# The shared validation-result modal. The render callback fills it with the
# editor's complete issue list (or the "editor validation passed" note), and a
# Download XML click replaces the body with that export's own outcome: the XSD
# report for the file just produced, or the blocking findings that stopped it.
OVERVIEW_RESULT_MODAL = "overview-result-modal"
OVERVIEW_RESULT_BODY = "overview-result-body"


def overview_edit(section: str) -> dict:
    """The "Edit section" control in a review card's header, addressed by the
    top-level section id it navigates to."""
    return {"type": OVERVIEW_EDIT_TYPE, "section": section}


def overview_step(section: str) -> dict:
    """One "Review by section" nav button, keyed by the section it reviews."""
    return {"type": OVERVIEW_STEP_TYPE, "section": section}


# ---- Investigators ---------------------------------------------------------
INVESTIGATORS_WORKSPACE = "investigators-workspace"
# The person editor's action footer (shared_form_engine.form_action_footer):
# Discard drops their draft and repaints from that committed record; Clear
# replaces their draft with pristine empty_person defaults (see model.py).
DISCARD_PERSON_BTN = "discard-person-btn"
CLEAR_PERSON_BTN = "clear-person-btn"
ADD_AFF_BTN = "add-aff-btn"
ADD_RID_BTN = "add-rid-btn"  # "Add another ID" in the Researcher IDs card
# Inline ORCID-failure feedback, mounted once per person editor at the foot of the
# Researcher IDs card. A singleton (like the buttons above) rather than a
# per-row pattern id: only one person's editor is ever mounted, one lookup runs at
# a time, and the message belongs to the card, not to a row. It ships hidden and
# empty, and `render_editor` recreates it that way on every rebuild, so it clears
# itself when the editor switches investigator without a second callback writer.
RID_ORCID_STATUS = "rid-orcid-status"
PEOPLE_NAV = "people-nav"
PEOPLE_LIST = "people-list"
PERSON_EDITOR = "person-editor"
# "View Cited Authors (N)", right-aligned on the Investigators heading row, and
# the compact read-only modal it opens. The modal lists the cited authors in
# citation order with a drag handle each; it never edits a person and never
# commits. Its X / Escape / backdrop close only set `opened` to False.
CITED_AUTHORS_BTN = "cited-authors-btn"
CITED_AUTHORS_MODAL = "cited-authors-modal"
CITED_AUTHORS_LIST = "cited-authors-list"


def add_person_btn(source: str) -> dict:
    """An "Add person" button. `source` is "head" (the People list header) or
    "empty" (inside the no-person-selected editor state).

    Pattern-matching rather than two fixed ids so ONE callback can own both: the
    "empty" button only exists while nobody is selected, and a fixed-id Input
    that's absent from the DOM disables the whole callback it sits in.
    """
    return {"type": "add-person", "source": source}


def roles_group(scope: str = "editor") -> dict:
    """The Roles ChipGroup in the person editor.

    Pattern-matching for the same reason as `add_person_btn`: the group only
    exists while a person is selected, and matching it with ALL lets the editor
    callbacks keep firing when nobody is (they simply leave the stored roles
    alone when the group isn't on screen).
    """
    return {"type": "person-roles", "scope": scope}


def person_card(object_id: str) -> dict:
    """A clickable person card in the left people list."""
    return {"type": "person-card", "id": object_id}


def person_remove(object_id: str) -> dict:
    """The trash button inside a person card (removes that person)."""
    return {"type": "person-remove", "id": object_id}


def person_stepcard(anchor: str) -> dict:
    """A left step-card nav button in the person editor (scroll target = anchor)."""
    return {"type": "person-stepcard", "anchor": anchor}


def person_card_dom_id(anchor: str) -> str:
    """DOM id of a person-editor content card (scroll target), namespaced so it
    never collides with the variables editor's `card-<anchor>`."""
    return f"person-{anchor}"


def person_field(field: str) -> dict:
    """A single identity field in the person editor (field == JSON key)."""
    return {"type": "person-field", "field": field}


def aff_field(idx: int, field: str) -> dict:
    """One field of affiliation row `idx`."""
    return {"type": "aff-field", "idx": idx, "field": field}


def aff_remove(idx: int) -> dict:
    """Remove-button for affiliation row `idx`."""
    return {"type": "aff-remove", "idx": idx}


# ---- Researcher IDs (repeatable {type, value}) ------------------------------
# Every researcher-ID control is scoped by the OWNING investigator's stable
# object_id, the same convention `field_id`'s `instance_id` uses above. Without
# it, two different people's row 0 share one component id, so switching person
# only patches the existing Select's props, and a Select whose new value is empty
# keeps displaying the previous person's selection. With the object_id in the id,
# a new person's row is a genuinely new component that starts from its own draft.
def rid_type(idx: int, object_id) -> dict:
    """The ID-type Select of researcher-ID row `idx` of person `object_id`.

    Carries its own id type, separate from the value input, so only type changes
    trigger the re-render that toggles the ORCID button, not every keystroke in
    the value field.
    """
    return {"type": "rid-type", "oid": object_id, "idx": idx}


def rid_value(idx: int, object_id) -> dict:
    """The ID-value input of researcher-ID row `idx` of person `object_id`."""
    return {"type": "rid-value", "oid": object_id, "idx": idx}


def rid_remove(idx: int, object_id) -> dict:
    """Remove-button for researcher-ID row `idx` of person `object_id`."""
    return {"type": "rid-remove", "oid": object_id, "idx": idx}


def rid_import(idx: int, object_id) -> dict:
    """The per-row 'Import from ORCID' button of person `object_id`.

    Mounted on EVERY researcher-ID row, with only its visibility following the
    row's ID type (see view._researcher_id_row): injecting the button into an
    already-rendered row leaves Dash without a click binding for it. Scoped by
    object_id like the rest of the row, so the button and the ID-type Select it
    follows always belong to the same person and row.
    """
    return {"type": "rid-import", "oid": object_id, "idx": idx}


# ---- Import dataset modal ---------------------------------------------------
# The modal itself, mounted ONCE at the app root (layout.app_layout) rather than
# inside SECTION_CONTENT, which is destroyed and rebuilt on every navigation.
# IMPORT_SOURCE picks which of the three source panels is visible ("file",
# "doi", "ncei"); all three stay MOUNTED and only their `style` changes, so no
# callback ever loses an Input to an unmounted control.
IMPORT_MODAL = "import-dataset-modal"
IMPORT_SOURCE = "import-source"
IMPORT_CANCEL_BTN = "import-cancel-btn"
IMPORT_FILE_PANEL = "import-file-panel"
IMPORT_DOI_PANEL = "import-doi-panel"
IMPORT_ACCN_PANEL = "import-accn-panel"

# The drag-and-drop zone is driven by assets/upload.js, which handles both the
# drop and the "Choose files" button (`.upload-choose`). For this zone it also
# reads the picked file's TEXT (XML only, size-capped) via the File API alongside
# its name, size and type; raw bytes are never read. Parsing that text into a
# document happens in shared/import_service.py.
# IMPORT_SELECTED is the panel below the dropzone, filled by a render callback,
# showing the picked file and its parse status. IMPORT_TIMER stands in for the
# parse round trip's visible delay before the modal hands off to Investigators.
IMPORT_DROPZONE = "upload-dropzone"  # class .upload-dropzone drives upload.js
IMPORT_SELECTED = "import-selected"
IMPORT_TIMER = "import-parse-timer"
IMPORT_REMOVE = "import-remove"  # trash button on the picked-file card

# The PERSISTENT list of XML-imported datasets, below the transient
# IMPORT_SELECTED card. Deliberately a second container rather than more children
# in that one: IMPORT_SELECTED shows the file being picked and parsed RIGHT NOW
# (transient import state), while this list is rendered from the dataset registry
# and therefore survives the modal closing, reopening and being reset. Each row's
# trash control is pattern-matched by dataset id, so one delete callback serves
# every row.
IMPORT_DATASET_LIST = "import-dataset-list"
IMPORT_DATASET_DELETE_TYPE = "import-dataset-delete"


def import_dataset_delete(dataset_id: str) -> dict:
    """The trash control on one uploaded-dataset row."""
    return {"type": IMPORT_DATASET_DELETE_TYPE, "dataset": dataset_id}


# The delete confirmation for one uploaded dataset. The trash control only
# REQUESTS a delete: the requested dataset id is held in the memory store until
# the dialog is confirmed (the delete runs once, against THAT id) or dismissed.
STORE_PENDING_DATASET_DELETE = "pending-dataset-delete-store"
DATASET_DELETE_MODAL = "dataset-delete-modal"
DATASET_DELETE_TEXT = "dataset-delete-text"
DATASET_DELETE_CONFIRM_BTN = "dataset-delete-confirm-btn"
DATASET_DELETE_CANCEL_BTN = "dataset-delete-cancel-btn"


# DOI / NCEI-accession lookup, the modal's other two sources. The AUTOFILL_ names
# are historical (this used to be the Autofill tab) and are deliberately kept:
# renaming them would churn every callback that references them. Both funnel into
# the same import-store shape as the upload path (see shared/import_service.py).
AUTOFILL_DOI_INPUT = "autofill-doi-input"
AUTOFILL_DOI_BTN = "autofill-doi-btn"
AUTOFILL_ACCN_INPUT = "autofill-accn-input"
AUTOFILL_ACCN_BTN = "autofill-accn-btn"
AUTOFILL_LOOKUP_STATUS = "autofill-lookup-status"

"""Central registry of component ids.

Plain strings for singletons; small factory functions for pattern-matching ids
(lists of people, affiliations, nav links). Keeping them here avoids typos and
makes the callback wiring in each section easy to read.
"""

# ---- Stores (dcc.Store) ----------------------------------------------------
STORE_ACTIVE_SECTION = "active-section-store"
# One dedicated "commit succeeded, navigate to <section>" signal store PER
# editable section, written ONLY by that section's own header `save_and_continue`
# callback (see sections/*/*.py) — never `allow_duplicate=True`, since each has
# exactly one writer. app.py's `navigate` is the SOLE writer of
# STORE_ACTIVE_SECTION and reacts to these as additional Inputs.
#
# Why not just have every section write STORE_ACTIVE_SECTION directly (with
# allow_duplicate=True)? Each section's `save_and_continue` already shares
# several OTHER outputs (its own committed/draft stores) with that section's
# plain Save button via allow_duplicate=True — a legitimate, previously-working
# pattern. But STORE_ACTIVE_SECTION would then be the ONE output every editable
# section's `save_and_continue` has in common, which merges what were four
# independent per-section "duplicate-output groups" into one — Dash's
# client-side dependency validator can't resolve that merged group (raises
# "Duplicate callback outputs" for active-section-store.data at load, breaking
# the whole app). Routing the navigation signal through a single-writer store
# per section, with ONE single-writer callback (app.py's `navigate`) doing the
# actual STORE_ACTIVE_SECTION write, avoids ever letting it become a
# multi-writer output.
STORE_INVESTIGATORS_CONTINUE = "investigators-continue-store"
STORE_CITATION_CONTINUE = "citation-continue-store"
STORE_VARIABLES_CONTINUE = "variables-continue-store"
STORE_EXTENSIONS_CONTINUE = "extensions-continue-store"
# Autofill's own continue signal — it has no editable form to commit, so its
# writer (sections/upload/upload.py's `continue_from_import`) only navigates,
# never commits anything. Same single-writer, `{"target", "token"}`-payload
# contract as the four editable-section stores above; see state.continue_payload.
STORE_IMPORT_CONTINUE = "import-continue-store"
# The COMMITTED people registry — the last explicitly saved investigators, in
# their saved order. Only Save / Add / Delete / Reorder / import-autofill write it.
STORE_PEOPLE = "people-store"
# UNCOMMITTED editor state, keyed by the same stable object_id: {oid: person}.
# Every keystroke-bearing edit (fields, affiliations, researcher IDs, ORCID
# results) lands here first; Save copies one draft into STORE_PEOPLE.
STORE_PERSON_DRAFTS = "person-drafts-store"
STORE_ACTIVE_PERSON = "active-person-store"
# object_ids of people who have attempted Save — only these show red required-field
# errors (a fresh person stays clean until they try to submit).
STORE_VALIDATED_PEOPLE = "validated-people-store"
# The browser (assets/reorder.js) writes the new object_id order here after a
# drag-and-drop reorder of the people list; a callback applies it to STORE_PEOPLE.
STORE_PEOPLE_REORDER = "people-reorder-store"
# Same mechanism as STORE_PEOPLE_REORDER, but for the Variables list's drag reorder.
STORE_VARIABLES_REORDER = "variables-reorder-store"
STORE_VARIABLES = "variables-store"
# Per-variable COMMITTED leaf VALUES: {instance_id: {dotted_path: value}}. Same
# flat dotted-path contract as STORE_CITATION, scoped by the owning variable's
# instance_id. Written by an import (whole-dataset replacement) and by the
# Variables editor's Save — never by ordinary editing, which goes to
# STORE_VARIABLE_DRAFTS below.
STORE_VARIABLE_VALUES = "variable-values-store"
# UNCOMMITTED per-variable leaf values, same {instance_id: {dotted_path: value}}
# shape. Every event that unmounts/replaces the Variables editor (selecting
# another variable, adding one, leaving the tab) snapshots the mounted fields
# here first, so nothing typed is lost and an ordinary edit never rewrites the
# committed values. Save commits one variable's draft; Clear drops it.
STORE_VARIABLE_DRAFTS = "variable-drafts-store"
# Per-variable repeatable-row STRUCTURE, the exact analog of the two stores above
# but carrying which rows exist rather than what they hold:
#   {"<instance_id>": {"<array_path>": {"row_ids": [int, ...], "next_seq": int}}}
# COMMITTED structure (written only by the Variables editor's Save and by an
# import, which resets it) and its UNCOMMITTED working structure (every add /
# remove / capture writes this one). A variable with no entry falls back to the
# committed entry, and with neither to the form engine's value-derived rows —
# which is exactly how a freshly added or imported variable renders today.
STORE_VARIABLE_ARRAYS = "variable-arrays-store"
STORE_VARIABLE_ARRAY_DRAFTS = "variable-array-drafts-store"
STORE_ACTIVE_VARIABLE = "active-variable-store"
# Dataset Information tab (internally "citation"): the COMMITTED flat
# {dotted_path: value} document, written only by its Save and by an import.
STORE_CITATION = "citation-store"
# Its UNCOMMITTED working values, same flat shape. None means "no draft"; a dict
# (including {}) means a real working draft that WINS over the committed values —
# so an intentionally cleared field never falls back. Never test it for truthiness.
STORE_CITATION_DRAFT = "citation-draft-store"
# Dataset Information repeatable-row STRUCTURE, same shape as
# STORE_EXTENSIONS_ARRAYS: {"<array_path>": {"row_ids": [int, ...], "next_seq": int}}.
# COMMITTED structure (written by Save; reset by an import, after which rendering
# falls back to the imported values' own row indices) and the UNCOMMITTED working
# structure (None = none, mirroring the draft store above).
STORE_CITATION_ARRAYS = "citation-arrays-store"
STORE_CITATION_ARRAYS_DRAFT = "citation-arrays-draft-store"
# Import tab: the selected metadata file + parse status (source of truth) + a
# transient store the browser writes file metadata (name/size/type) into. Bytes
# never reach Python — the file itself goes to the backend parse endpoint.
STORE_IMPORT = "import-store"
STORE_UPLOAD_INCOMING = "upload-incoming-store"
# Special Sections tab: the STRUCTURE of its repeatable arrays only (which rows
# exist, in what order, under which never-reused row id) — NOT the leaf values,
# which stay on DMC session persistence like every other descriptor-driven tab.
# Shape: {"<array_path>": {"row_ids": [int, ...], "next_seq": int}}. See
# sections/extensions/extensions.py for the ownership rules.
# COMMITTED structure (written only by that tab's Save and by an import) plus its
# UNCOMMITTED working structure — None = no draft, a dict (including {}) = a real
# working structure that WINS over the committed one. Row ids stay monotonic and
# are never reused, so `next_seq` only moves forward.
STORE_EXTENSIONS_ARRAYS = "extensions-arrays-store"
STORE_EXTENSIONS_ARRAYS_DRAFT = "extensions-arrays-draft-store"

# ---- Shell -----------------------------------------------------------------
SECTION_CONTENT = "section-content"
# Sink for transient toasts: a callback writes a dmc.Notification into this
# container's `children` and dmc.NotificationProvider (mounted alongside it in
# layout.py) displays it bottom-left. The container itself renders nothing.
NOTIFICATIONS = "app-notifications"
# "Save & continue" now lives in the header actions (no sticky footer).
HEADER_CONTINUE_BTN = "header-continue-btn"
HEADER_CONTINUE_LABEL = "header-continue-label"
# The header's dataset display. Its option text + hover title follow the current
# dataset: the COMMITTED Dataset Information title, else the filename of the last
# successful manual XML upload, else the default label.
HEADER_DATASET_SELECT = "header-dataset-select"
# Filename of the most recent SUCCESSFUL manual XML upload — the header's
# fallback label when the record has no committed title yet. Written only by the
# Autofill tab: set on a successful upload, cleared (None) by a successful
# DOI/accession import so a previous dataset's filename can't linger. A failed or
# unsupported import leaves it alone.
STORE_DATASET_FILE = "dataset-file-store"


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
    Variables-tab variable's `instance_id`) so Dash's `persistence` prop —
    which caches a component's value keyed by its `id` — can't leak a typed
    value between two records that render the same `path`. Omitted (None)
    for namespaces with no such owning record, which keeps their ids
    byte-identical to before.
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
# Step 5 split (see variables.py's layout() docstring): the static skeleton
# built once by layout() gives these three EXISTING elements (the left rail,
# the editor-scroll pane, and the workspace grid itself) a stable id each, so
# two separate callbacks can target their `children`/`className` independently
# instead of one callback rebuilding the whole #variables-content subtree.
VARIABLES_WORKSPACE = "variables-workspace"
VARIABLES_RAIL = "variables-rail"
VARIABLES_EDITOR = "variables-editor"
ADD_VARIABLE_BTN = "add-variable-btn"
# The variable editor's action footer (shared_form_engine.form_action_footer,
# same three-action shape as every other editable section): Save commits the
# mounted fields to the active variable's committed values; Discard reverts it
# to its last committed state; Clear resets its working form to the pristine
# state of a newly added variable of its type (see variables.py's docstrings).
SAVE_VARIABLE_BTN = "save-variable-btn"
DISCARD_VARIABLE_BTN = "discard-variable-btn"
CLEAR_VARIABLE_BTN = "clear-variable-btn"
# The "Add variable(s)" modal: a checkbox per type + Cancel/Add actions.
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


# ---- Citation & Funding ----------------------------------------------------
CITATION_CONTENT = "citation-content"
# A DEDICATED (Citation-local, single-writer-cluster) toast sink — reuses the
# exact same dmc.Notification + the app-root dmc.NotificationProvider portal
# every other toast in the app already uses, but deliberately does NOT share
# the global `NOTIFICATIONS` id: that store already has two writers inside
# investigators.py, and adding a third from a different module reproduces the
# same cross-module duplicate-output clustering that previously broke
# STORE_ACTIVE_SECTION (see STORE_INVESTIGATORS_CONTINUE above). Written only
# by citation.py's own save_citation / save_and_continue.
CITATION_NOTIFICATIONS = "citation-notifications"
# The tab's action footer (shared_form_engine.form_action_footer): Save commits
# the mounted form; Discard reverts to the last committed document; Clear
# replaces the working draft with an explicit blank/pristine form state.
SAVE_CITATION_BTN = "save-citation-btn"
DISCARD_CITATION_BTN = "discard-citation-btn"
CLEAR_CITATION_BTN = "clear-citation-btn"


# ---- Special Sections ------------------------------------------------------
# The tab's `.workspace-split` grid itself (NOT an extra wrapper around it —
# that would break the .shell-main__inner → .workspace-split height chain and
# stop .editor-scroll being a scroll box; see extensions.layout()). `layout()`
# mounts it empty and a render callback supplies its rail + pane children. Its
# `id` prop doubles as that callback's mount trigger (fires once when the tab is
# mounted, never again), which lets it read STORE_EXTENSIONS_ARRAYS as State
# instead of Input — so adding/removing a row never rebuilds the whole form.
SPECIAL_CONTENT = "special-content"
# The tab's action footer (shared_form_engine.form_action_footer), the same
# Save / Discard / Clear shape Dataset Information mounts.
SAVE_SPECIAL_BTN = "save-special-btn"
DISCARD_SPECIAL_BTN = "discard-special-btn"
CLEAR_SPECIAL_BTN = "clear-special-btn"
# Special Sections leaf VALUES: a flat {dotted_path: value} map, same contract as
# STORE_CITATION — the COMMITTED document, written only by this tab's Save and by
# an import. Its UNCOMMITTED working values live in the draft store below: None
# means "no draft", a dict (including {}) means a real working draft that WINS
# over the committed values, so an intentionally cleared field never falls back.
# Never test either for truthiness.
STORE_SPECIAL_VALUES = "special-values-store"
STORE_SPECIAL_DRAFT = "special-draft-store"


# ---- Investigators ---------------------------------------------------------
INVESTIGATORS_WORKSPACE = "investigators-workspace"
# The person editor's action footer (shared_form_engine.form_action_footer):
# Save commits the mounted editor to the selected person's committed record;
# Discard drops their draft and repaints from that committed record; Clear
# replaces their draft with pristine empty_person defaults (see model.py).
SAVE_PERSON_BTN = "save-person-btn"
DISCARD_PERSON_BTN = "discard-person-btn"
CLEAR_PERSON_BTN = "clear-person-btn"
ADD_AFF_BTN = "add-aff-btn"
ADD_RID_BTN = "add-rid-btn"        # "Add another ID" in the Researcher IDs card
# Inline ORCID-failure feedback, mounted once per person editor at the foot of the
# Researcher IDs card. A singleton (like the buttons above) rather than a
# per-row pattern id: only one person's editor is ever mounted, one lookup runs at
# a time, and the message belongs to the card, not to a row. It ships hidden and
# empty, and `render_editor` recreates it that way on every rebuild — so it clears
# itself when the editor switches investigator without a second callback writer.
RID_ORCID_STATUS = "rid-orcid-status"
PEOPLE_NAV = "people-nav"
PEOPLE_LIST = "people-list"
PERSON_EDITOR = "person-editor"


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


# ---- Researcher IDs (repeatable {type, value}, ported from legacy TypedString) --
# Every researcher-ID control is scoped by the OWNING investigator's stable
# object_id, the same convention `field_id`'s `instance_id` uses above. Without it
# two different people's row 0 share one component id, so switching person only
# patches the existing Select's props — and a Select whose new value is empty then
# keeps displaying the previous person's selection. With the object_id in the id,
# a new person's row is a genuinely new component that starts from its own draft.
def rid_type(idx: int, object_id) -> dict:
    """The ID-type Select of researcher-ID row `idx` of person `object_id`
    (ORCID / Researcher ID / …).

    Its own id-type (separate from the value input) so only type changes — not
    every value keystroke — trigger the re-render that toggles the ORCID button.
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

    Mounted on EVERY researcher-ID row; only its visibility follows the row's ID
    type (see view._researcher_id_row) — injecting the button into an
    already-rendered row left Dash without a click binding for it. Scoped by
    object_id like the rest of the row, so the button and the ID-type Select it
    follows always belong to the same person and row.
    """
    return {"type": "rid-import", "oid": object_id, "idx": idx}


# ---- Import (Autofill tab) --------------------------------------------------
# The Autofill tab lets a user pre-populate the record three ways: a DOI, an NCEI
# accession number, or dropping an existing OADS metadata file (XML/Excel/CSV).
# The custom drag-and-drop zone reuses the browser script (assets/upload.js),
# which handles both the drop and the "Choose files" button (`.upload-choose`).
# For the import zone specifically it also reads the picked file's TEXT (XML only,
# size-capped) via the File API alongside its name/size/type — other upload zones
# stay metadata-only since files there can be large; see assets/upload.js. Parsing
# that text into a document (people/citation/variables) happens server-side in
# shared/import_service.py — an in-process stand-in for Patrick's future backend
# endpoint (same seam pattern as orcid_service.lookup).
# IMPORT_SELECTED is the lower-half panel (filled by a render callback) that shows
# the picked file + its parse status. IMPORT_TIMER simulates the backend parse
# delay so the tab hands off to Investigators once the record is autofilled.
IMPORT_DROPZONE = "upload-dropzone"        # class .upload-dropzone drives upload.js
IMPORT_SELECTED = "import-selected"
IMPORT_TIMER = "import-parse-timer"
IMPORT_REMOVE = "import-remove"            # trash button on the picked-file card

# DOI / NCEI-accession lookup (above the dropzone). Both funnel into the same
# import-store shape as the upload path (see shared/import_service.py).
AUTOFILL_DOI_INPUT = "autofill-doi-input"
AUTOFILL_DOI_BTN = "autofill-doi-btn"
AUTOFILL_ACCN_INPUT = "autofill-accn-input"
AUTOFILL_ACCN_BTN = "autofill-accn-btn"
AUTOFILL_LOOKUP_STATUS = "autofill-lookup-status"

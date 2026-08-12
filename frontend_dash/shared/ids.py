"""Central registry of component ids.

Plain strings for singletons; small factory functions for pattern-matching ids
(lists of people, affiliations, nav links). Keeping them here avoids typos and
makes the callback wiring in each section easy to read.
"""

# ---- Stores (dcc.Store) ----------------------------------------------------
# See state.py for each store's committed/draft contract; the notes here cover
# only what is specific to the id itself.
STORE_ACTIVE_SECTION = "active-section-store"
# One dedicated "commit succeeded, navigate to <section>" signal store per
# section with a "Save & continue", each written by exactly one callback, so none
# needs `allow_duplicate=True`. app.py's `navigate` is the SOLE writer of
# STORE_ACTIVE_SECTION and reacts to these as additional Inputs.
#
# The indirection is required, not stylistic. Each section's `save_and_continue`
# already shares other outputs (its own committed and draft stores) with that
# section's plain Save via allow_duplicate=True. If they all also wrote
# STORE_ACTIVE_SECTION, that one shared output would merge four independent
# duplicate-output groups into one, which Dash's client-side dependency validator
# rejects at load ("Duplicate callback outputs" for active-section-store.data),
# breaking the whole app. Keeping STORE_ACTIVE_SECTION single-writer avoids it.
STORE_INVESTIGATORS_CONTINUE = "investigators-continue-store"
STORE_CITATION_CONTINUE = "citation-continue-store"
STORE_VARIABLES_CONTINUE = "variables-continue-store"
STORE_EXTENSIONS_CONTINUE = "extensions-continue-store"
# Autofill's own continue signal. It has no editable form, so its writer only
# navigates and commits nothing; the payload contract is the same
# `{"target", "token"}` shape (see state.continue_payload).
STORE_IMPORT_CONTINUE = "import-continue-store"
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
# Autofill tab: the selected metadata file and parse status (the source of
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
# "Save & continue", pinned to the right of the section tab bar (layout._tabs).
# One shared button: every section's own continue callback takes it as an Input
# and guards on STORE_ACTIVE_SECTION.
HEADER_CONTINUE_BTN = "header-continue-btn"
HEADER_CONTINUE_LABEL = "header-continue-label"
# The header's dataset display. Its option text and hover title follow the
# current dataset: the Dataset Information title, else the filename of the last
# successful manual XML upload, else the default label.
HEADER_DATASET_SELECT = "header-dataset-select"
# Filename of the most recent SUCCESSFUL manual XML upload, the header's fallback
# label when the record has no committed title yet. Written only by the Autofill
# tab: set on a successful upload, cleared to None by a successful DOI or
# accession import so a previous dataset's filename cannot linger. A failed or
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
# The variable editor's action footer, the same three-action shape every other
# editable section mounts: Save commits the mounted fields to the active
# variable's committed values, Discard reverts it to its last committed state,
# and Clear resets its working form to the pristine state of a newly added
# variable of its type.
SAVE_VARIABLE_BTN = "save-variable-btn"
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
# uses, but deliberately does NOT share the global `NOTIFICATIONS` id: that one
# already has two writers inside investigators.py, and a third from another
# module would recreate the cross-module duplicate-output clustering described at
# STORE_INVESTIGATORS_CONTINUE above. Written only by this tab's own Save and
# Save & continue.
CITATION_NOTIFICATIONS = "citation-notifications"
# The tab's action footer: Save commits the mounted form, Discard reverts to the
# last committed document, and Clear replaces the working draft with an explicit
# blank form state.
SAVE_CITATION_BTN = "save-citation-btn"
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
# The tab's action footer, the same Save / Discard / Clear shape Dataset
# Information mounts.
SAVE_SPECIAL_BTN = "save-special-btn"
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


# ---- Import (Autofill tab) --------------------------------------------------
# The drag-and-drop zone is driven by assets/upload.js, which handles both the
# drop and the "Choose files" button (`.upload-choose`). For this zone it also
# reads the picked file's TEXT (XML only, size-capped) via the File API alongside
# its name, size and type; raw bytes are never read. Parsing that text into a
# document happens in shared/import_service.py.
# IMPORT_SELECTED is the lower-half panel, filled by a render callback, showing
# the picked file and its parse status. IMPORT_TIMER stands in for the parse
# round trip's visible delay before the tab hands off to Investigators.
IMPORT_DROPZONE = "upload-dropzone"  # class .upload-dropzone drives upload.js
IMPORT_SELECTED = "import-selected"
IMPORT_TIMER = "import-parse-timer"
IMPORT_REMOVE = "import-remove"  # trash button on the picked-file card

# DOI / NCEI-accession lookup (above the dropzone). Both funnel into the same
# import-store shape as the upload path (see shared/import_service.py).
AUTOFILL_DOI_INPUT = "autofill-doi-input"
AUTOFILL_DOI_BTN = "autofill-doi-btn"
AUTOFILL_ACCN_INPUT = "autofill-accn-input"
AUTOFILL_ACCN_BTN = "autofill-accn-btn"
AUTOFILL_LOOKUP_STATUS = "autofill-lookup-status"

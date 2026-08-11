"""App-level configuration + client-side stores.

SECTIONS is the single source of truth for the top-level tabs (top navbar +
content routing). The Store components hold all editor state on the client
(dcc.Store), the Dash analog of the React Zustand stores. No server-side state.

Per the team decision there is NO completion tracking (no donut / percentage /
"X of N" / green tab checks): you can't know how many variables/people a user
will add, so there are no completion stores here.
"""

from dash import dcc

from shared import ids
from shared.mock_data import INITIAL_PEOPLE, INITIAL_NEXT_SEQ

# The top-level editor sections, in tab order. `icon` is a Tabler/Iconify name.
# Autofill is first + the default landing tab: a user autofills the record from a
# DOI, NCEI accession, or an existing metadata file before filling anything in by
# hand. (The section `id` stays "import" — it's used by SECTION_MODULES/routing —
# only the tab label/subtitle changed.)
SECTIONS = [
    {"id": "import", "label": "Autofill", "icon": "tabler:file-import",
     "subtitle": "Autofill the record from a DOI, NCEI accession, or an existing metadata file."},
    {"id": "investigators", "label": "Investigators", "icon": "tabler:users",
     "subtitle": "Add the people who contributed to this dataset."},
    {"id": "citation", "label": "Dataset Information", "icon": "tabler:quote",
     "subtitle": "Title, abstract, funding, license, time & location, and platforms for the dataset."},
    {"id": "variables", "label": "Variables", "icon": "tabler:variable",
     "subtitle": "Add each measured or calculated variable in the dataset."},
    {"id": "extensions", "label": "Special Sections", "icon": "tabler:puzzle",
     "subtitle": "Optional metadata for biological observations, physiological "
                 "response studies, mCDR field trials, and model output."},
    {"id": "overview", "label": "Overview", "icon": "tabler:list-check",
     "subtitle": "Review what needs attention, then submit to NCEI."},
]

DEFAULT_SECTION = "import"

SECTION_BY_ID = {s["id"]: s for s in SECTIONS}
SECTION_ORDER = [s["id"] for s in SECTIONS]


def adjacent_sections(section_id: str):
    """The ids immediately before/after `section_id` (for the footer nav)."""
    if section_id not in SECTION_ORDER:
        return None, None
    i = SECTION_ORDER.index(section_id)
    prev = SECTION_ORDER[i - 1] if i > 0 else None
    nxt = SECTION_ORDER[i + 1] if i < len(SECTION_ORDER) - 1 else None
    return prev, nxt


def continue_payload(next_section, token):
    """The tokenized `{"target": ..., "token": ...}` payload a section's header
    "Save & continue" signal store carries (see ids.py's STORE_*_CONTINUE
    stores). `token` — the triggering click's `n_clicks` — guarantees the
    store's value actually CHANGES on every emission, even a repeat navigation
    to the same target, so app.py's central `navigate` callback (the stores'
    sole reader) reliably re-fires.

    Returns None when there is no next section, so the caller can emit no
    signal (`no_update`) instead of writing a payload with a blank target.
    """
    return {"target": next_section, "token": token} if next_section else None


def stores() -> list:
    """The dcc.Store components mounted once at the app root."""
    return [
        dcc.Store(id=ids.STORE_ACTIVE_SECTION, data=DEFAULT_SECTION),
        # Single-writer "commit succeeded, navigate to <section>" signal stores,
        # one per editable section — see ids.py for why these exist instead of
        # every section's `save_and_continue` writing STORE_ACTIVE_SECTION
        # directly with allow_duplicate=True.
        dcc.Store(id=ids.STORE_INVESTIGATORS_CONTINUE),
        dcc.Store(id=ids.STORE_CITATION_CONTINUE),
        dcc.Store(id=ids.STORE_VARIABLES_CONTINUE),
        dcc.Store(id=ids.STORE_EXTENSIONS_CONTINUE),
        dcc.Store(id=ids.STORE_IMPORT_CONTINUE),
        # The COMMITTED people registry, owned by Investigators. Written ONLY by
        # its `registry_action` (add / delete / reorder) and `save_person`
        # callbacks, plus the Autofill tab's import — ordinary editing goes to
        # STORE_PERSON_DRAFTS below and never rewrites this. The Variables tab also reads this, but
        # only as read-only State in `render_editor` and `array_edit`
        # (sections/variables/variables.py) — for `personSelect` option lists —
        # and deliberately NOT in `render_rail`: proven unnecessary in the Step 5
        # rail/editor split, since `render_rail` only needs the `steps` half of
        # `render_editor_body`'s return, and `steps` never depends on `people`
        # (only the discarded `cards` half does).
        dcc.Store(
            id=ids.STORE_PEOPLE,
            storage_type="session",
            data={"people": INITIAL_PEOPLE, "next_seq": INITIAL_NEXT_SEQ},
        ),
        # Investigators drafts: {object_id: person} — the UNCOMMITTED editor state
        # for each investigator, so switching people (or leaving the tab and
        # coming back) never loses what was typed, and an ordinary edit never
        # rewrites STORE_PEOPLE.
        # Ownership (sections/investigators/investigators.py, register_callbacks):
        # - Written by `registry_action` (captures the outgoing editor, drops a
        #   deleted person's draft), `edit_draft`, `import_from_orcid`,
        #   `save_person`, `cancel_person` and `capture_on_leave` — every one of
        #   them captures the on-screen editor into the ACTIVE person's draft only.
        # - Read by `render_editor` (Input) and by every writer above (State).
        # - Reset to {} by the Autofill tab, which replaces the whole registry.
        dcc.Store(id=ids.STORE_PERSON_DRAFTS, storage_type="session", data={}),
        dcc.Store(
            id=ids.STORE_ACTIVE_PERSON,
            storage_type="session",
            data=INITIAL_PEOPLE[0]["object_id"] if INITIAL_PEOPLE else None,
        ),
        # object_ids of people whose Save has been attempted — gates red
        # required-field errors so a freshly-added person isn't shown errors
        # before they submit. Keyed by object_id (never by list position);
        # entries are dropped when a person is deleted or cancelled, and the
        # whole list is reset by the Autofill tab's registry replacement.
        dcc.Store(id=ids.STORE_VALIDATED_PEOPLE, storage_type="session", data=[]),
        dcc.Store(id=ids.STORE_PEOPLE_REORDER),
        # Variables tab: the list of added variables + which one is open.
        # Ownership (sections/variables/variables.py, all in register_callbacks):
        # - Written by `confirm_add` (adds new variables), `mutate` (its remove
        #   branch — select does NOT write this store), and `reorder_variables`.
        # - Read by `render_rail` (Input — the list pane + nav card), `render_editor`
        #   (State, to look up the active variable's fields), and `toggle_visibility`
        #   / `array_edit` (both State-only, to resolve the active variable's
        #   `xsi_type` for a `descriptor_index` lookup).
        dcc.Store(
            id=ids.STORE_VARIABLES,
            storage_type="session",
            data={"variables": [], "next_seq": 1},
        ),
        # Ownership (sections/variables/variables.py, all in register_callbacks):
        # - Written by `confirm_add` (selects the first newly-added variable) and
        #   `mutate` (both its select and remove branches).
        # - Read by `render_rail` and `render_editor` (both Input — this is what
        #   makes them re-fire on selection change) and by `toggle_visibility` /
        #   `array_edit` (both State-only).
        # Per-variable COMMITTED leaf values: {instance_id: {dotted_path: value}},
        # the same flat contract as STORE_CITATION but scoped by instance_id.
        # Ownership: written by the Autofill tab's dataset replacement
        # (sections/upload/upload.py), by `save_variable` (one instance_id at a
        # time) and by `mutate`'s remove branch (drops a deleted variable's
        # entry); read as State by `render_rail`, `render_editor`,
        # `save_variable` and `clear_variable` (sections/variables/variables.py),
        # which merge it over the variable type's `defaults` and under the
        # variable's draft before rendering.
        dcc.Store(id=ids.STORE_VARIABLE_VALUES, storage_type="session", data={}),
        # Variables drafts: {instance_id: {dotted_path: value}} — the UNCOMMITTED
        # editor state per variable, the exact analog of STORE_PERSON_DRAFTS. The
        # Variables leaf inputs are not callbacks of their own (typing triggers
        # nothing), so every callback that re-renders or unmounts the editor
        # snapshots the mounted fields into the ACTIVE variable's draft first.
        # Ownership (sections/variables/variables.py, register_callbacks):
        # - Written by `confirm_add` (captures the outgoing editor, seeds an empty
        #   draft per newly-added variable), `mutate` (captures on select, drops a
        #   deleted variable's draft), `save_variable` (drops the committed
        #   variable's draft), `clear_variable` (drops the active draft — this is
        #   what Clear/revert means) and `capture_on_leave` (tab switch).
        # - Read as State by every one of those plus `render_rail` /
        #   `render_editor`, never as an Input: a draft write must not itself
        #   rebuild the open form.
        # - Reset to {} by the Autofill tab, which replaces the whole dataset.
        dcc.Store(id=ids.STORE_VARIABLE_DRAFTS, storage_type="session", data={}),
        # Per-variable repeatable-row STRUCTURE — which rows exist, in what order,
        # under which never-reused row id — keyed by the same stable instance_id
        # as the two value stores above:
        #   {instance_id: {array_path: {"row_ids": [int, ...], "next_seq": int}}}
        # Row VALUES stay in the value stores, keyed by that row id (never by list
        # position), so removing a middle row can't shift another row's values onto
        # it and a removed row can't reappear from a leftover value index.
        # Ownership (sections/variables/variables.py, register_callbacks):
        # - STORE_VARIABLE_ARRAYS (COMMITTED) is written ONLY by `save_variable`
        #   (one instance_id), by `mutate`'s remove branch (drops a deleted
        #   variable's entry) and by the Autofill tab's dataset replacement (resets
        #   it to {}); read as State by `render_editor`, `clear_variable`,
        #   `array_edit`, `capture_array_edit` and every capture path.
        # - STORE_VARIABLE_ARRAY_DRAFTS (UNCOMMITTED) is written by
        #   `capture_array_edit` (add/remove a row), `confirm_add`, `mutate`,
        #   `save_variable` (drops the committed variable's entry),
        #   `clear_variable` (drops the active entry — this is what Discard means)
        #   and `capture_on_leave`; read as State only, never as an Input, so a
        #   structure capture never itself rebuilds the open form.
        # No entry for an instance_id = no explicit structure: rendering falls back
        # to the committed entry and then to the form engine's value-derived rows.
        # An explicit {"row_ids": []} means the user removed every row and is
        # honoured verbatim (no starter row is inferred back).
        dcc.Store(id=ids.STORE_VARIABLE_ARRAYS, storage_type="session", data={}),
        dcc.Store(id=ids.STORE_VARIABLE_ARRAY_DRAFTS, storage_type="session", data={}),
        dcc.Store(id=ids.STORE_ACTIVE_VARIABLE, storage_type="session", data=None),
        # The browser (assets/reorder.js) writes the new instance_id order here after
        # a drag-and-drop reorder of the variables list; a callback applies it to
        # STORE_VARIABLES.
        # Ownership: written ONLY by assets/reorder.js in the browser (no Python
        # callback ever has this as an Output) and read ONLY by
        # `reorder_variables` (sections/variables/variables.py), as its sole Input.
        dcc.Store(id=ids.STORE_VARIABLES_REORDER),
        # Dataset Information tab (module/ids still named "citation"): a flat
        # {dotted_path: value} document model — the COMMITTED values.
        # Ownership (sections/citation/citation.py, in register_callbacks):
        # - Written by `save_citation` and by the Autofill tab's dataset
        #   replacement (sections/upload/upload.py); ordinary editing never
        #   touches it — that goes to the draft store below.
        # - Read by `render_content` (Input — an import must repaint the form)
        #   and as State by `save_citation` / `discard_citation` / `array_edit` /
        #   `capture_on_leave`.
        dcc.Store(id=ids.STORE_CITATION, storage_type="session", data={}),
        # Its UNCOMMITTED working values. `None` = no draft, a dict (including
        # {}) = a real draft that wins over the committed values field by field.
        # The tab's leaf inputs are not callbacks of their own (typing triggers
        # nothing), so every structural or lifecycle event — adding/removing a
        # repeatable row, leaving the tab, Save — snapshots the mounted fields
        # into this store first. Read as State only: a draft write must never
        # rebuild the open form.
        # Written by `array_edit`, `save_citation` (clears it), `discard_citation`
        # (clears it) and `capture_on_leave`; reset by the Autofill tab's import.
        dcc.Store(id=ids.STORE_CITATION_DRAFT, storage_type="session", data=None),
        # Repeatable-row STRUCTURE for this tab, same contract as
        # STORE_EXTENSIONS_ARRAYS: {"<array_path>": {"row_ids": [int, ...],
        # "next_seq": int}} — which rows exist, in what order, under which
        # never-reused-while-mounted row id. Row VALUES live in the two stores
        # above, keyed by that row id (never by list position), so removing a
        # middle row can't shift another row's values onto it.
        # COMMITTED structure (written by Save; an import resets it to {}, after
        # which the form engine derives the rows from the imported values' own
        # indices — which preserves every imported entry and its order) and the
        # UNCOMMITTED working structure (`None` = none, like the draft above).
        dcc.Store(id=ids.STORE_CITATION_ARRAYS, storage_type="session", data={}),
        dcc.Store(id=ids.STORE_CITATION_ARRAYS_DRAFT, storage_type="session", data=None),
        # Import tab: the selected metadata file + its parse status. The browser
        # (assets/upload.js) writes the picked file's metadata (name/size/type
        # only — bytes never leave JS) into upload-incoming-store; a callback moves
        # it into import-store, where the backend parse result will also land.
        dcc.Store(id=ids.STORE_IMPORT, data={"file": None, "status": "idle"}),
        dcc.Store(id=ids.STORE_UPLOAD_INCOMING),
        # Filename of the last successful manual XML upload — the header dataset
        # label's fallback while the record has no committed title. See ids.py for
        # the ownership rules (Autofill tab only).
        dcc.Store(id=ids.STORE_DATASET_FILE, storage_type="session", data=None),
        # Special Sections tab: repeatable-array STRUCTURE — which rows exist, in
        # what order, under which never-reused integer row id.
        # Shape: {"<array_path>": {"row_ids": [int, ...], "next_seq": int}}.
        # COMMITTED structure (written ONLY by `save_special` and by the Autofill
        # tab's dataset replacement) and its UNCOMMITTED working structure (None =
        # no draft, a dict — including {} — = a real working structure that wins).
        # Ownership (sections/extensions/extensions.py, in register_callbacks):
        # - The draft is written by `capture_array_edit` (add/remove a row),
        #   `save_special` / `discard_special` (both clear it to None) and
        #   `capture_on_leave`; reset by the Autofill tab's import.
        # - Both are read ONLY as State — never as an Input, so an add/remove or a
        #   capture never rebuilds the whole Special Sections form.
        # An array with no entry renders through the form engine's value-derived
        # fallback (one starter row when it has no values); an explicit
        # {"row_ids": []} means the user removed every row and is honoured verbatim.
        # `next_seq` only ever moves forward, so a removed row id is retired.
        dcc.Store(id=ids.STORE_EXTENSIONS_ARRAYS, storage_type="session", data={}),
        dcc.Store(id=ids.STORE_EXTENSIONS_ARRAYS_DRAFT, storage_type="session", data=None),
        # Special Sections leaf values: flat {dotted_path: value}, same contract
        # as STORE_CITATION — the COMMITTED document, written ONLY by
        # `save_special` and by the Autofill tab's dataset replacement, plus its
        # UNCOMMITTED working draft (None = none). Ordinary editing never touches
        # the committed store; the leaves are rendered with persist=False, so no
        # browser-cached value competes with a saved, discarded or imported one.
        dcc.Store(id=ids.STORE_SPECIAL_VALUES, storage_type="session", data={}),
        dcc.Store(id=ids.STORE_SPECIAL_DRAFT, storage_type="session", data=None),
    ]

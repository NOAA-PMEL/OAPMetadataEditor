"""App-level configuration and the client-side stores.

SECTIONS is the single source of truth for the top-level tabs, driving both the
tab bar and content routing. `stores()` returns every `dcc.Store` mounted at the
app root; all editor state lives on the client and there is no server-side state.

Store conventions used throughout:

- COMMITTED stores hold what Save (or an import) wrote. DRAFT stores hold the
  uncommitted working state, and ordinary editing only ever touches a draft.
- For every draft store, `None` means "no draft" while a dict, INCLUDING `{}`,
  is a real draft that wins over the committed values field by field. Never test
  a draft for truthiness.
- Records are keyed by a stable id (`object_id` for people, `instance_id` for
  variables), never by list position, so reordering or deleting one record can
  never move another's values.
- There is no completion tracking, so no completion stores.
"""

from dash import dcc

from frontend_dash.shared import ids
from backend_dash.domain.mock_data import INITIAL_NEXT_SEQ, INITIAL_PEOPLE

# The top-level editor sections, in tab order. `icon` is a Tabler/Iconify name.
# Investigators is first and is the default landing tab. Importing an existing
# record is NOT a tab: it lives in the header's "Import" button and its modal
# (sections/upload/upload.py), so it is reachable from every section.
SECTIONS = [
    {
        "id": "investigators",
        "label": "Investigators",
        "icon": "tabler:users",
        "subtitle": "Add the people who contributed to this dataset.",
    },
    {
        "id": "citation",
        "label": "Dataset Information",
        "icon": "tabler:quote",
        "subtitle": "Title, abstract, funding, license, time & location, and platforms for the dataset.",
    },
    {
        "id": "variables",
        "label": "Variables",
        "icon": "tabler:variable",
        "subtitle": "Add each measured or calculated variable in the dataset.",
    },
    {
        "id": "extensions",
        "label": "Special Sections",
        "icon": "tabler:puzzle",
        "subtitle": "Optional metadata for biological observations, physiological "
        "response studies, mCDR field trials, and model output.",
    },
    {
        "id": "overview",
        "label": "Overview",
        "icon": "tabler:list-check",
        "subtitle": "Review what needs attention, then submit to NCEI.",
    },
]

DEFAULT_SECTION = "investigators"

SECTION_BY_ID = {s["id"]: s for s in SECTIONS}
SECTION_ORDER = [s["id"] for s in SECTIONS]


def stores() -> list:
    """The dcc.Store components mounted once at the app root."""
    return [
        dcc.Store(id=ids.STORE_ACTIVE_SECTION, data=DEFAULT_SECTION),
        # The dataset REGISTRY and the id of the entry the live stores below
        # currently represent (see ids.py for the entry shape). The first entry's
        # snapshot is deliberately None: the live stores ALREADY hold dataset-1,
        # so there is nothing to park here yet and no live default is duplicated
        # into this literal. It is captured into the registry the first time an
        # import or a dataset switch parks it. Only the import and switch paths
        # write these two stores; every existing editor callback stays unaware of
        # dataset ids and keeps working on the live stores alone.
        dcc.Store(
            id=ids.STORE_DATASETS,
            storage_type="session",
            data={
                "order": ["dataset-1"],
                "next_seq": 2,
                "items": {
                    "dataset-1": {
                        "dataset_id": "dataset-1",
                        "label": "Untitled dataset",
                        "source": {
                            "type": "manual",
                            "value": None,
                        },
                        "snapshot": None,
                    }
                },
            },
        ),
        dcc.Store(
            id=ids.STORE_ACTIVE_DATASET_ID,
            storage_type="session",
            data="dataset-1",
        ),
        # The in-flight dataset transition (a header Save, a dataset switch or
        # opening a saved dataset) and the per-section "captured, ready"
        # signals. Deliberately MEMORY stores, not session stores: a
        # half-finished transition must not survive a refresh, or the app would
        # come back blocked behind a switching modal with nothing to complete it.
        dcc.Store(id=ids.STORE_PENDING_DATASET_SWITCH),
        # Derived summary for the leave-page warning (see app.py); recomputed from
        # the registry on every load, so it is a memory store.
        dcc.Store(id=ids.STORE_DATASET_WORK),
        dcc.Store(id=ids.STORE_INVESTIGATORS_SWITCH_READY),
        dcc.Store(id=ids.STORE_CITATION_SWITCH_READY),
        dcc.Store(id=ids.STORE_VARIABLES_SWITCH_READY),
        dcc.Store(id=ids.STORE_EXTENSIONS_SWITCH_READY),
        dcc.Store(id=ids.STORE_OVERVIEW_SWITCH_READY),
        # The transition coordinator's memory stores (see ids.py and app.py).
        dcc.Store(id=ids.STORE_TRANSITION_STAGE_REQUEST),
        dcc.Store(id=ids.STORE_OPEN_STAGE_REQUEST),
        dcc.Store(id=ids.STORE_TRANSITION_STAGED),
        dcc.Store(id=ids.STORE_TRANSITION_ACCEPTED),
        dcc.Store(id=ids.STORE_TRANSITION_COMMIT),
        dcc.Store(id=ids.STORE_TRANSITION_PERSIST),
        # Conflict recovery (memory: a comparison never outlives the page).
        dcc.Store(id=ids.STORE_CONFLICT),
        dcc.Store(id=ids.STORE_COMPARISON),
        dcc.Store(id=ids.STORE_COMPARE_CHOICE),
        dcc.Store(id=ids.STORE_TRANSITION_OUTCOME),
        # Last database-confirmed content per bound dataset (session, like the
        # registry), so an unchanged dataset is not rewritten at a boundary.
        dcc.Store(id=ids.STORE_CONFIRMED_BASELINES, storage_type="session", data={}),
        # The COMMITTED people registry, owned by Investigators: written only by
        # its add/delete/reorder and Save callbacks, plus the Import modal's
        # import. Ordinary editing goes to STORE_PERSON_DRAFTS and never rewrites
        # this. Variables reads it as State only, for `personSelect` option lists.
        dcc.Store(
            id=ids.STORE_PEOPLE,
            storage_type="session",
            data={"people": INITIAL_PEOPLE, "next_seq": INITIAL_NEXT_SEQ},
        ),
        # Investigators drafts, {object_id: person}: the UNCOMMITTED editor state
        # per investigator, so switching people, or leaving the tab and coming
        # back, never loses what was typed. Every writer captures the on-screen
        # editor into the ACTIVE person's draft only. Reset to {} by an import.
        dcc.Store(id=ids.STORE_PERSON_DRAFTS, storage_type="session", data={}),
        dcc.Store(
            id=ids.STORE_ACTIVE_PERSON,
            storage_type="session",
            data=INITIAL_PEOPLE[0]["object_id"] if INITIAL_PEOPLE else None,
        ),
        # object_ids of people whose Save has been attempted, which gates the red
        # required-field errors so a freshly added person is not shown errors
        # before they submit. Keyed by object_id, never by list position; entries
        # are dropped when a person is deleted or cleared, and the whole list is
        # reset by an import.
        dcc.Store(id=ids.STORE_VALIDATED_PEOPLE, storage_type="session", data=[]),
        # Written ONLY by assets/reorder.js in the browser through `set_props`;
        # no Python callback has it as an Output. Read only by the People list's
        # reorder callback, which applies the new order to STORE_PEOPLE.
        dcc.Store(id=ids.STORE_PEOPLE_REORDER),
        # The dataset's CITED AUTHORS, an ordered list of REFERENCES to people:
        # {"authors": [{"object_id", "role", "comment"}, ...]}. List position is
        # author rank and is INDEPENDENT of the People-list order above; People
        # stays the only source of person details, so nothing but the reference
        # itself lives here. COMMITTED (last Save, or a successful import) first,
        # then its UNCOMMITTED working list: None means "no citation draft" and a
        # dict, INCLUDING {"authors": []}, is a real draft that wins over the
        # committed list. Written by the whole-dataset commit (header Save, dataset-switch autosave), by the
        # Author-role chip, by a person deletion, and replaced wholesale by an
        # import; the Cited Authors modal's drag writes the DRAFT only.
        dcc.Store(id=ids.STORE_CITED_AUTHORS, storage_type="session", data={"authors": []}),
        dcc.Store(id=ids.STORE_CITED_AUTHORS_DRAFT, storage_type="session", data=None),
        # Same browser-written mechanism as STORE_PEOPLE_REORDER: assets/reorder.js
        # writes the modal's new object_id order here through `set_props`, and
        # `reorder_cited_authors` applies it to the cited-author DRAFT.
        dcc.Store(id=ids.STORE_CITED_AUTHORS_REORDER),
        # Variables tab: the list of added variables. Membership and order live
        # here; every variable's values live in the stores below, keyed by its
        # stable instance_id, so reordering carries them along untouched.
        dcc.Store(
            id=ids.STORE_VARIABLES,
            storage_type="session",
            data={"variables": [], "next_seq": 1},
        ),
        # Per-variable COMMITTED leaf values, {instance_id: {dotted_path: value}},
        # the same flat contract as STORE_CITATION but scoped by instance_id.
        # Written by Save (one instance_id at a time), by a removal dropping the
        # deleted variable's entry, and by an import. Merged over the variable
        # type's `defaults` and under its draft before rendering.
        dcc.Store(id=ids.STORE_VARIABLE_VALUES, storage_type="session", data={}),
        # Variables drafts, {instance_id: {dotted_path: value}}: the UNCOMMITTED
        # editor state per variable, the exact analog of STORE_PERSON_DRAFTS. The
        # leaf inputs are not callbacks of their own, so every callback that
        # re-renders or unmounts the editor snapshots the mounted fields into the
        # ACTIVE variable's draft first. Read as State, never as an Input: a draft
        # write must not itself rebuild the open form. Reset to {} by an import.
        dcc.Store(id=ids.STORE_VARIABLE_DRAFTS, storage_type="session", data={}),
        # Per-variable repeatable-row STRUCTURE: which rows exist, in what order,
        # under which never-reused row id, keyed by the same stable instance_id as
        # the two value stores above:
        #   {instance_id: {array_path: {"row_ids": [int, ...], "next_seq": int}}}
        # Row VALUES stay in the value stores, keyed by that row id and never by
        # list position, so removing a middle row cannot shift another row's
        # values onto it and a removed row cannot reappear from a leftover index.
        # COMMITTED structure first, then its UNCOMMITTED working structure, which
        # like the draft above is read as State only.
        # No entry for an instance_id means no explicit structure: rendering falls
        # back to the committed entry and then to the form engine's value-derived
        # rows. An explicit {"row_ids": []} means the user removed every row and
        # is honoured verbatim, with no starter row inferred back.
        dcc.Store(id=ids.STORE_VARIABLE_ARRAYS, storage_type="session", data={}),
        dcc.Store(id=ids.STORE_VARIABLE_ARRAY_DRAFTS, storage_type="session", data={}),
        dcc.Store(id=ids.STORE_ACTIVE_VARIABLE, storage_type="session", data=None),
        # Same browser-written mechanism as STORE_PEOPLE_REORDER: assets/reorder.js
        # writes the new instance_id order here through `set_props`, and
        # `reorder_variables` applies it to STORE_VARIABLES.
        dcc.Store(id=ids.STORE_VARIABLES_REORDER),
        # Dataset Information tab (module and ids are internally named
        # "citation"): a flat {dotted_path: value} document, COMMITTED. Written
        # by Save and by an import; ordinary editing goes to the draft below.
        # Read as an Input by that tab's render callback, so an import repaints.
        dcc.Store(id=ids.STORE_CITATION, storage_type="session", data={}),
        # Its UNCOMMITTED working values. The tab's leaf inputs are not callbacks
        # of their own, so every structural or lifecycle event (adding or removing
        # a repeatable row, leaving the tab, Save) snapshots the mounted fields
        # here first. Read as State only: a draft write must never rebuild the
        # open form. Reset by an import.
        dcc.Store(id=ids.STORE_CITATION_DRAFT, storage_type="session", data=None),
        # Repeatable-row STRUCTURE for this tab, the same contract as
        # STORE_EXTENSIONS_ARRAYS: {"<array_path>": {"row_ids": [int, ...],
        # "next_seq": int}}, recording which rows exist, in what order, under
        # which never-reused row id. Row VALUES live in the two stores above,
        # keyed by that row id and never by list position, so removing a middle
        # row cannot shift another row's values onto it.
        # COMMITTED structure first, written by Save; an import resets it to {},
        # after which the form engine derives rows from the imported values' own
        # indices, preserving every imported entry and its order. Then the
        # UNCOMMITTED working structure.
        dcc.Store(id=ids.STORE_CITATION_ARRAYS, storage_type="session", data={}),
        dcc.Store(id=ids.STORE_CITATION_ARRAYS_DRAFT, storage_type="session", data=None),
        # Import modal: the selected metadata file and its parse status. The
        # browser (assets/upload.js) writes the picked file's name, size and type,
        # plus a small XML file's text, into upload-incoming-store through
        # `set_props`; a callback moves it into import-store, where the parse
        # result also lands. Raw file bytes never reach Python.
        dcc.Store(id=ids.STORE_IMPORT, data={"file": None, "status": "idle"}),
        dcc.Store(id=ids.STORE_UPLOAD_INCOMING),
        # Filename of the last successful manual XML upload: the header dataset
        # label's fallback while the record has no committed title. Written only
        # by the Import modal's callbacks; see ids.py for the exact rules.
        dcc.Store(id=ids.STORE_DATASET_FILE, storage_type="session", data=None),
        # Imported archive history (shared/provenance.py), dataset-scoped and
        # read-only for every editor: written by a successful import and the
        # dataset switch only. None when the source carried no history.
        dcc.Store(id=ids.STORE_PROVENANCE, storage_type="session", data=None),
        # Special Sections repeatable-array STRUCTURE, same shape and rules as
        # STORE_CITATION_ARRAYS above: COMMITTED structure written only by Save
        # and by an import, then the UNCOMMITTED working structure. Both are read
        # ONLY as State, never as an Input, so an add, a removal or a capture
        # never rebuilds the whole form. An array with no entry renders through
        # the form engine's value-derived fallback, giving one starter row when it
        # has no values; an explicit {"row_ids": []} means the user removed every
        # row and is honoured verbatim. `next_seq` only moves forward, so a
        # removed row id is retired.
        dcc.Store(id=ids.STORE_EXTENSIONS_ARRAYS, storage_type="session", data={}),
        dcc.Store(id=ids.STORE_EXTENSIONS_ARRAYS_DRAFT, storage_type="session", data=None),
        # Special Sections leaf values: flat {dotted_path: value}, the same
        # contract as STORE_CITATION. COMMITTED document written only by Save and
        # by an import, then its UNCOMMITTED working draft. The leaves render with
        # persist=False, so no browser-cached value competes with a saved,
        # discarded or imported one.
        dcc.Store(id=ids.STORE_SPECIAL_VALUES, storage_type="session", data={}),
        dcc.Store(id=ids.STORE_SPECIAL_DRAFT, storage_type="session", data=None),
    ]

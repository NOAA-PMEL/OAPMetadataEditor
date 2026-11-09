"""The Import dataset modal (opened from the header's "Import" button).

Importing is not a section: this module routes to no tab and exposes no
`layout()`. `import_modal()` is mounted ONCE at the app root by layout.py, so it
survives navigation, and app.py registers its callbacks once, separately from
the routed sections.

Pre-populates the record three ways: a DOI, an NCEI accession number, or an
existing OCADS metadata XML file dropped on the zone. The parsed contents fill in
the rest of the record so nothing has to be retyped. This imports metadata; it
does not store uploaded data files.

Flow:
  1. The user picks a source in the modal, then enters a DOI or NCEI accession
     and clicks "Look up", OR drops a file on the zone (or picks one with
     "Choose files"), which starts its import immediately.
  2. For the file path, the picked file appears in the panel below the zone with
     a "Reading..." status.
  3. Picking a file or clicking "Look up" records an IMPORT request in the
     shared pending-transition store (phase "staging"), tagged with a token and
     the dataset active at that moment. `shared/import_service.py` then parses
     the record (XML text for uploads, a locate-then-parse round trip for DOI or
     accession) and `stage_import_snapshot` builds the incoming snapshot; the
     result goes to app.py's coordinator, which accepts it only if that request
     is still the pending one. Cancel, X, Escape, the backdrop and removing the
     picked file all invalidate a request that is still staging, so a late
     result applies nothing and writes nothing. A failed import changes no
     dataset store and leaves the modal open with its message.
  4. An accepted import closes the modal and runs the same transition as a
     dataset switch: the OUTGOING editor is captured for this request, the
     outgoing dataset is persisted first when it must be (see
     `dataset_persistence.commit_dataset`), and only then is the imported
     dataset registered and the editor handed off to Investigators. If the
     outgoing write fails nothing is imported. The imported dataset itself is
     NOT written to the database here: it stays explicitly unsaved until its
     first header Save or until it is switched away from.

Backend seam: `shared/import_service.py` is an in-process stand-in for a future
backend endpoint, the same seam pattern as `orcid_service.lookup`. The browser
(assets/upload.js) captures the picked file's name, size and type via the File
API and, for this modal's dropzone only (`data-read-text="1"`), also its text
content when it is a small .xml file, pushing all of that into
`upload-incoming-store`. `IMPORT_TIMER` stands in for the parse round trip's
visible delay.
"""

import dash_mantine_components as dmc
from dash import ALL, Input, Output, State, ctx, dcc, html, no_update

from backend_dash.services import import_identity, import_service, xml_serializer
from frontend_dash.shared import dataset_persistence, dataset_state, ids
from frontend_dash.shared.components import icon, toast
from frontend_dash.shared.dataset_callback_io import live_states
from frontend_dash.state import DEFAULT_SECTION

# The live dataset stores in dataset_state.LIVE_STORE_BINDINGS order. The import
# callbacks no longer read or replace them: app.py's coordinated transition does,
# once an import is staged and accepted. Kept as the module's declared order for
# callers that still read it.
LIVE_STATES = live_states()

# Metadata files we accept for import (data-value string for the browser picker).
# Only .xml is advertised because only .xml is read and parsed: assets/upload.js
# reads text for XML alone, and import_service parses OCADS XML alone.
IMPORT_ACCEPT = ".xml"

# Mock parse duration (ms). Replace IMPORT_TIMER with the real backend parse
# callback when it lands; this only makes the "Importing" state visible.
PARSE_DELAY_MS = 1400


def human_size(num_bytes) -> str:
    """Bytes → a compact human string (e.g. '2.4 MB')."""
    try:
        size = float(num_bytes or 0)
    except (TypeError, ValueError):
        return ":"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(size)} {unit}"
            return f"{size:.1f} {unit}".replace(".0 ", " ")
        size /= 1024
    return f"{size:.1f} TB"


# ---------------------------------------------------------------------------
# Static layout
# ---------------------------------------------------------------------------
def _dropzone():
    """The drag-and-drop surface. assets/upload.js watches `.upload-dropzone`
    and `.upload-choose` and opens a programmatic file picker on click. It reads
    the picked file's name, size and type, plus, for this zone only, the text of
    a small .xml file; the raw bytes of a file are never read."""
    return html.Div(
        id=ids.IMPORT_DROPZONE,
        className="upload-dropzone import-dropzone import-dropzone--modal",
        # data-read-text="1": this zone also reads small .xml files' text, not
        # just name/size/type, so import_service can parse them (see
        # assets/upload.js). Must be on both this Div, for drag and drop, and the
        # "Choose files" button below, for click-to-pick.
        **{"data-read-text": "1"},
        children=[
            icon("tabler:file-import", 42, "#1a64b3"),
            dmc.Text("Drag and drop a metadata file here", fw=600, size="sm"),
            dmc.Text("or", c="dimmed", size="xs"),
            html.Button(
                "Choose files",
                type="button",
                className="upload-choose",
                # NOTE: multiple=false is enforced JS-side for import (single file).
                **{"data-accept": IMPORT_ACCEPT, "data-single": "1", "data-read-text": "1"},
            ),
            dmc.Text(
                "Accepted format: .xml",
                c="dimmed",
                size="xs",
                className="upload-formats",
            ),
        ],
    )


def _lookup_row(input_id, label, placeholder, btn_id, btn_text="Look up"):
    return html.Div(
        className="autofill-lookup__row",
        children=[
            dmc.TextInput(id=input_id, label=label, placeholder=placeholder),
            dmc.Button(btn_text, id=btn_id, variant="light"),
        ],
    )


def import_modal():
    """The Import dataset modal, mounted ONCE at the app root by layout.py.

    All three source panels stay MOUNTED at all times; `show_source` below only
    flips their `style`, so no callback ever loses an Input to a control that was
    removed from the tree. The modal itself must not live inside
    `ids.SECTION_CONTENT`, which is destroyed and rebuilt on every navigation.
    """
    return dmc.Modal(
        id=ids.IMPORT_MODAL,
        title="Import dataset",
        opened=False,
        centered=True,
        size="lg",
        className="import-modal",
        children=[
            dmc.Text(
                "Import metadata from an XML file, DOI, or NCEI accession number.",
                className="import-modal__subtitle",
                size="sm",
                c="dimmed",
            ),
            dmc.SegmentedControl(
                id=ids.IMPORT_SOURCE,
                value="file",
                fullWidth=True,
                className="import-modal__source",
                data=[
                    {"label": "File upload", "value": "file"},
                    {"label": "DOI", "value": "doi"},
                    {"label": "NCEI accession", "value": "ncei"},
                ],
            ),
            # Source 1: a metadata file. Picking one starts the import straight
            # away (receive_import -> IMPORT_TIMER -> stage_upload); there is no
            # separate submit for this path.
            html.Div(
                id=ids.IMPORT_FILE_PANEL,
                className="import-panel",
                children=[
                    _dropzone(),
                    # TRANSIENT: the file being picked/parsed right now.
                    html.Div(id=ids.IMPORT_SELECTED, className="import-selected"),
                    # PERSISTENT: every XML dataset imported this session,
                    # rendered from the dataset registry (see
                    # `render_uploaded_datasets`), so it survives this modal
                    # closing, reopening and having its transient state reset.
                    html.Div(id=ids.IMPORT_DATASET_LIST, className="import-datasets"),
                    # Stands in for the backend parse round-trip; armed on file pick.
                    dcc.Interval(
                        id=ids.IMPORT_TIMER,
                        interval=PARSE_DELAY_MS,
                        max_intervals=1,
                        disabled=True,
                    ),
                ],
            ),
            # Sources 2 and 3: DOI and NCEI accession, each keeping its existing
            # lookup button and unchanged lookup behaviour.
            html.Div(
                id=ids.IMPORT_DOI_PANEL,
                className="import-panel",
                style={"display": "none"},
                children=[
                    _lookup_row(
                        ids.AUTOFILL_DOI_INPUT,
                        "DOI",
                        "10.25921/8bs1-0q97",
                        ids.AUTOFILL_DOI_BTN,
                    ),
                ],
            ),
            html.Div(
                id=ids.IMPORT_ACCN_PANEL,
                className="import-panel",
                style={"display": "none"},
                children=[
                    _lookup_row(
                        ids.AUTOFILL_ACCN_INPUT,
                        "NCEI accession number",
                        "0242068",
                        ids.AUTOFILL_ACCN_BTN,
                    ),
                ],
            ),
            # Shared status line for both lookups, mounted outside the panels so a
            # DOI or accession error stays visible whichever source is showing.
            html.Div(id=ids.AUTOFILL_LOOKUP_STATUS, className="import-modal__status"),
            dmc.Group(
                justify="flex-end",
                mt="md",
                className="import-modal__footer",
                children=[
                    dmc.Button(
                        "Cancel", id=ids.IMPORT_CANCEL_BTN, n_clicks=0, variant="default"
                    ),
                ],
            ),
        ],
    )


def delete_confirm_modal():
    """The "Delete dataset?" confirmation, mounted ONCE at the app root by
    layout.py beside the Import modal, which it opens on top of (hence the higher
    z-index). Same Cancel / action footer as the Add variable(s) modal.

    It holds the REQUESTED dataset id in its own memory store, so confirming acts
    on the dataset whose trash control was clicked, never on whatever happens to
    be active or listed by then.
    """
    return dmc.Modal(
        id=ids.DATASET_DELETE_MODAL,
        title="Delete dataset?",
        opened=False,
        centered=True,
        zIndex=400,
        children=[
            dcc.Store(id=ids.STORE_PENDING_DATASET_DELETE),
            dmc.Text(id=ids.DATASET_DELETE_TEXT, size="sm"),
            dmc.Group(
                justify="flex-end",
                mt="md",
                children=[
                    dmc.Button(
                        "Cancel", id=ids.DATASET_DELETE_CANCEL_BTN, n_clicks=0, variant="default"
                    ),
                    dmc.Button(
                        "Delete", id=ids.DATASET_DELETE_CONFIRM_BTN, n_clicks=0, color="red"
                    ),
                ],
            ),
        ],
    )


def _delete_prompt(label: str, filename: str, stored: bool = False) -> str:
    source = f" (imported from {filename})" if filename else ""
    if stored:
        return (
            f"Delete “{label}”{source}? It was saved to the database, so its stored "
            "copy will be permanently deleted too, along with any edits made to it in "
            "this browser session. This cannot be undone."
        )
    return (
        f"Delete “{label}”{source} from this session? Its metadata and any edits "
        "made to it in this browser session will be removed. This cannot be undone."
    )


# ---------------------------------------------------------------------------
# Selected-file panel (rendered from import-store)
# ---------------------------------------------------------------------------
def _selected_body(store: dict):
    store = store or {}
    f = store.get("file")
    if not f:
        return None  # nothing picked yet, so the dropzone owns the screen
    status = store.get("status", "idle")
    if status == "done":
        # No success note: a successful import closes the modal and hands off to
        # Investigators, which IS the confirmation. Nothing here announces it
        # again, and no success toast is raised anywhere. Failure states below
        # keep their messages, since the modal stays open for those.
        note = None
    elif status == "error":
        note = dmc.Group(
            gap="xs",
            children=[
                icon("tabler:alert-circle-filled", 18, "#e03131"),
                dmc.Text(
                    "Couldn't read this file as an OCADS metadata record.", size="xs", c="red"
                ),
            ],
        )
    elif status == "unsupported":
        note = dmc.Group(
            gap="xs",
            children=[
                icon("tabler:info-circle-filled", 18, "#8a93a1"),
                dmc.Text(
                    "This file type isn't autofilled automatically yet: only "
                    ".xml metadata records are parsed right now.",
                    size="xs",
                    c="dimmed",
                ),
            ],
        )
    else:
        note = dmc.Group(
            gap="xs",
            children=[
                dmc.Loader(size="xs"),
                dmc.Text("Reading the record and autofilling…", size="xs", c="dimmed"),
            ],
        )
    return html.Div(
        className="import-file",
        children=[
            html.Div(
                className="import-file__main",
                children=[
                    icon("tabler:file-description", 26, "#4b5563"),
                    html.Div(
                        className="import-file__info",
                        children=[
                            dmc.Text(f.get("name") or "file", fw=600, size="sm"),
                            dmc.Text(human_size(f.get("size")), c="dimmed", size="xs"),
                        ],
                    ),
                    dmc.Tooltip(
                        label="Remove file",
                        children=dmc.ActionIcon(
                            icon("tabler:trash", 16),
                            id=ids.IMPORT_REMOVE,
                            n_clicks=0,
                            variant="subtle",
                            color="red",
                        ),
                    ),
                ],
            ),
            html.Div(note, className="import-file__status") if note is not None else None,
        ],
    )


def _uploaded_dataset_row(entry, label, is_active):
    """One row of the persistent uploaded-dataset list.

    THE row builder: the render callback below maps this over the registry's XML
    entries, so the markup exists once. Reuses the `.import-file` surface the
    picked-file card above uses, so the two read as the same component family.

    The trash control is pattern-matched by dataset id (`ids.import_dataset_delete`)
    and is DISABLED for the active dataset: its state lives in the live stores,
    so removing its registry entry would orphan them. The icon stays visible and
    says why through its tooltip rather than disappearing.
    """
    dataset_id = entry.get("dataset_id")
    filename = (entry.get("source") or {}).get("value") or ":"
    delete = dmc.ActionIcon(
        icon("tabler:trash", 16),
        id=ids.import_dataset_delete(dataset_id),
        n_clicks=0,
        variant="subtle",
        color="red",
        disabled=is_active,
    )
    return html.Div(
        className="import-file import-dataset" + (" is-active" if is_active else ""),
        children=html.Div(
            className="import-file__main",
            children=[
                icon("tabler:file-description", 22, "#4b5563"),
                # The hover titles carry the untruncated label and filename; the
                # rendered lines themselves are ellipsised by .import-file__info.
                html.Div(
                    className="import-file__info",
                    children=[
                        html.Div(dmc.Text(label, fw=600, size="sm"), title=label),
                        html.Div(dmc.Text(filename, c="dimmed", size="xs"), title=filename),
                    ],
                ),
                dmc.Badge("Active", color="blue", variant="light", size="sm")
                if is_active
                else None,
                dmc.Tooltip(
                    label=(
                        "Switch to another dataset before deleting"
                        if is_active
                        else "Remove from this session"
                    ),
                    children=html.Span(delete, className="import-dataset__delete"),
                ),
            ],
        ),
    )


def _people_store(doc: dict) -> dict:
    """Build the STORE_PEOPLE shape investigators.py reads and writes, from a
    normalized import document."""
    return {"people": doc["people"], "next_seq": doc["next_seq"]}


# The canonical empty state of each imported section, used when a valid record
# omits that section, so nothing from the previous dataset survives.
EMPTY_VARIABLES = {"variables": [], "next_seq": 1}


def _with_specialized_type(special_values: dict, special_arrays: dict) -> dict:
    """`special_values` plus the Special Sections tab's own specialized-dataset-
    type SELECTOR fields, derived from the imported document rather than by
    reparsing XML: `xml_serializer.specialized_sections` (the SAME function the
    export preflight and the tab's own exclusivity guard use) says which of the
    four mutually-exclusive sections the imported data actually populated.

    - Exactly one populated -> that section is selected.
    - None populated -> "" (None selected), same as a fresh dataset.
    - More than one populated (a legacy conflict) -> nothing is selected FOR the
      user (never guessed, never the first one), and `specialized_conflict` is
      set so every exclusive section's card stays reachable for review instead
      of being hidden by a discriminator that can't pick a winner. The export
      preflight already blocks Download/Validate while this is true.

    Both keys live in the ordinary flat `{dotted_path: value}` values dict, like
    any other field; the serializer never reads them by name, so they can never
    appear in the exported XML.
    """
    populated = xml_serializer.specialized_sections(
        {"special": {"values": special_values, "arrays": special_arrays}}
    )
    return {
        **special_values,
        "specialized_type": populated[0] if len(populated) == 1 else "",
        "specialized_conflict": len(populated) > 1,
    }


def _dataset_replacement(doc: dict, active_person, active_variable) -> tuple:
    """The complete, coordinated store payload for one imported dataset.

    Returned as a single tuple so Citation, Investigators, Variables and Special
    Sections are applied in ONE callback invocation: no section is ever left
    holding the previous dataset's values, and nothing depends on callback
    ordering. This replaces the LIVE stores only; the dataset it displaces is
    parked in the dataset registry first (see app.py's transition) and can
    be switched back to from the header selector. Investigator and Variable drafts and validation state are cleared
    here too, because a new dataset is a new boundary and a reused id must never
    inherit the previous dataset's editing state.
    """
    variables = doc.get("variables") or {}
    variables_store = variables.get("store") or EMPTY_VARIABLES
    variable_values = variables.get("values") or {}
    special = doc.get("special_sections") or {}
    special_values = _with_specialized_type(special.get("values") or {}, special.get("arrays") or {})
    people = doc["people"]
    return (
        _people_store(doc),  # STORE_PEOPLE
        import_identity.reconcile_active(active_person, people),  # STORE_ACTIVE_PERSON
        doc.get("citation") or {},  # STORE_CITATION
        # The imported record REPLACES Dataset Information, so its working draft
        # and working row structure belong to the previous dataset and go with it.
        # The committed row structure is reset to {} rather than computed here:
        # with no entry for a path the form engine derives that array's rows from
        # the imported values' own indices, which preserves every imported entry
        # and its order (and matches how this tab rendered imports before).
        None,  # STORE_CITATION_DRAFT
        {},  # STORE_CITATION_ARRAYS
        None,  # STORE_CITATION_ARRAYS_DRAFT
        {},  # STORE_PERSON_DRAFTS
        [],  # STORE_VALIDATED_PEOPLE
        variables_store,  # STORE_VARIABLES
        variable_values,  # STORE_VARIABLE_VALUES
        # Every Variables draft belongs to the PREVIOUS dataset and is cleared
        # with it, exactly like the investigator drafts above, so an imported
        # value can never lose to a stale unsaved edit under a reused instance_id.
        {},  # STORE_VARIABLE_DRAFTS
        # Same "keep it only if it still exists" convention as the active person.
        import_identity.reconcile_active(
            active_variable, [{"object_id": v["instance_id"]} for v in variables_store["variables"]]
        ),
        special_values,  # STORE_SPECIAL_VALUES
        special.get("arrays") or {},  # STORE_EXTENSIONS_ARRAYS
        # The imported record REPLACES Special Sections too, so its working draft
        # and working row structure belong to the previous dataset and go with it.
        # A record that omits Special Sections commits the empty {} above, so
        # nothing from the previous dataset can survive either layer.
        None,  # STORE_SPECIAL_DRAFT
        None,  # STORE_EXTENSIONS_ARRAYS_DRAFT
        # Variables repeatable-row STRUCTURE belongs to the dataset it was
        # captured in, so both layers are reset: the imported values' own dotted
        # row indices then drive the form engine's fallback until the user
        # captures or saves an explicit structure. That preserves every imported
        # row and its order, and means a reused instance_id can never inherit the
        # previous dataset's row count or row ids.
        {},  # STORE_VARIABLE_ARRAYS
        {},  # STORE_VARIABLE_ARRAY_DRAFTS
        # The dataset's cited authors, in the source document's own order (already
        # remapped onto the canonical person ids by import_identity). This is the
        # COMMITTED citation relationship, so the previous dataset's working
        # citation draft goes with it, exactly like the person drafts above.
        {"authors": doc.get("cited_authors") or []},  # STORE_CITED_AUTHORS
        None,  # STORE_CITED_AUTHORS_DRAFT
        # The imported record's OWN archive history, always: a record without
        # any lands None here, so the displaced dataset's history can never be
        # inherited by the one replacing it.
        doc.get("provenance"),  # STORE_PROVENANCE
    )


def stage_import_snapshot(document, active_person, active_variable, dataset_file=None):
    """The incoming dataset snapshot for one parsed, normalized import document.

    STAGING only: nothing is persisted, parked or applied here. The coordinator
    (app.py) captures and, when it must, persists the OUTGOING dataset first, and
    only then registers this snapshot as a NEW entry (`dataset_persistence`'s
    import transition); the imported dataset itself stays unsaved until its first
    header Save or until it is switched away from.

    `active_person` / `active_variable` are the outgoing selections, reconciled
    against the imported record exactly as before; `dataset_file` is the header's
    filename fallback (the uploaded file's name for XML, None for DOI/accession).
    The imported values come from the unchanged `_dataset_replacement()`.
    """
    return dataset_state.snapshot_from_replacement(
        _dataset_replacement(document, active_person, active_variable),
        dataset_file=dataset_file,
    )


def _staging_import(pending) -> bool:
    """True while `pending` is an import that has not been accepted yet."""
    return (
        isinstance(pending, dict)
        and pending.get("kind") == dataset_persistence.KIND_IMPORT
        and pending.get("phase") == dataset_persistence.PHASE_STAGING
    )


def _may_stage_import(pending) -> bool:
    """A new import may start when nothing is pending, or supersede an import
    that is still staging (its result will then no longer match)."""
    return pending is None or _staging_import(pending)


def delete_dataset_entry(registry, target, active_dataset_id, backend=None):
    """`(registry_without_target, None)` when the entry was removed, otherwise
    `(None, notification_or_None)` with the registry left exactly as it is.

    The existing restrictions are checked FIRST (`dataset_state.remove_dataset`
    refuses a missing, non-XML or ACTIVE entry; no notice, the dialog just
    closes). An entry saved to the database is then deleted from storage at its
    recorded revision BEFORE it leaves the registry, so a failure or conflict
    keeps the entry and says why. An unsaved entry is removed locally only.
    """
    updated = dataset_state.remove_dataset(registry, target, active_dataset_id)
    if updated is None:
        return None, None
    try:
        dataset_persistence.delete_persisted(registry, target, backend)
    except dataset_persistence.PERSISTENCE_ERRORS as exc:
        return None, toast("dataset-delete", *dataset_persistence.failure_notice(exc, "delete"))
    return updated, None


# ---------------------------------------------------------------------------
# Callbacks
# ---------------------------------------------------------------------------
def register_callbacks(app):
    # Render the picked file + status whenever import-store changes.
    @app.callback(
        Output(ids.IMPORT_SELECTED, "children"),
        Input(ids.STORE_IMPORT, "data"),
    )
    def render_selected(store):
        return _selected_body(store)

    # The persistent uploaded-dataset list, rendered from the REGISTRY (never
    # from the transient import store), which is what makes it survive the modal
    # closing and reopening, its transient state being reset, a dataset switch
    # and further imports. Only XML-imported entries appear: the initial manual
    # dataset and DOI/accession imports have no uploaded file, and a failed
    # import never reached the registry at all. With none of them present the
    # container renders nothing, so no empty-state card takes up modal height.
    @app.callback(
        Output(ids.IMPORT_DATASET_LIST, "children"),
        Input(ids.STORE_DATASETS, "data"),
        Input(ids.STORE_ACTIVE_DATASET_ID, "data"),
    )
    def render_uploaded_datasets(registry, active_dataset_id):
        entries = dataset_state.xml_datasets(registry)
        if not entries:
            return None
        # Same duplicate-aware, truncated labels the header selector shows, from
        # the one label pipeline in dataset_state.
        labels = {
            option["value"]: option["label"]
            for option in dataset_state.display_options(registry)
        }
        return [
            _uploaded_dataset_row(
                entry,
                labels.get(entry.get("dataset_id")) or entry.get("label"),
                entry.get("dataset_id") == active_dataset_id,
            )
            for entry in entries
        ]

    # Delete one uploaded dataset, in two steps. A row's trash control (ONE
    # pattern-matching callback for every row) only REQUESTS the delete: it
    # records the requested id and opens the confirmation, and deletes nothing.
    # A request the helper would refuse anyway (missing, malformed, non-XML or
    # ACTIVE; see dataset_state.remove_dataset) opens no dialog at all.
    @app.callback(
        Output(ids.STORE_PENDING_DATASET_DELETE, "data"),
        Output(ids.DATASET_DELETE_MODAL, "opened"),
        Output(ids.DATASET_DELETE_TEXT, "children"),
        Input({"type": ids.IMPORT_DATASET_DELETE_TYPE, "dataset": ALL}, "n_clicks"),
        State(ids.STORE_DATASETS, "data"),
        State(ids.STORE_ACTIVE_DATASET_ID, "data"),
        prevent_initial_call=True,
    )
    def request_dataset_delete(_clicks, registry, active_dataset_id):
        idle = (no_update,) * 3
        trig = ctx.triggered_id
        # Guards the synthetic n_clicks=0 firing freshly mounted rows produce.
        if not isinstance(trig, dict) or not ctx.triggered[0].get("value"):
            return idle
        target = trig.get("dataset")
        if dataset_state.remove_dataset(registry, target, active_dataset_id) is None:
            return idle
        entry = ((registry or {}).get("items") or {}).get(target) or {}
        labels = {
            option["value"]: option["title"]
            for option in dataset_state.display_options(registry)
        }
        filename = (entry.get("source") or {}).get("value") or ""
        try:
            stored = dataset_state.persistence_of(entry) is not None
        except dataset_persistence.PERSISTENCE_ERRORS:
            stored = True  # a malformed binding is refused when the delete runs
        return (
            target,
            True,
            _delete_prompt(labels.get(target) or entry.get("label") or "", filename, stored),
        )

    # Resolve the request. Confirm deletes the RECORDED id exactly once. The
    # existing restrictions are checked FIRST (`remove_dataset` refuses a missing,
    # non-XML or ACTIVE entry). An entry that was saved to the database is then
    # deleted from storage at its recorded revision BEFORE it leaves the
    # registry; if that fails or conflicts the entry stays and a notice says why.
    # An unsaved entry is removed locally as before. The active dataset id, every
    # live store and every other dataset's snapshot and drafts are untouched, and
    # `next_seq` never moves back. A target that no longer exists, or has since
    # become the active dataset, is refused by the helper and the dialog simply
    # closes. Cancel, X, Escape and the backdrop all
    # close it with nothing deleted. Either way the pending id is cleared. The row
    # and the selector option disappear through the existing registry-driven
    # render callbacks.
    @app.callback(
        Output(ids.STORE_DATASETS, "data", allow_duplicate=True),
        Output(ids.STORE_PENDING_DATASET_DELETE, "data", allow_duplicate=True),
        Output(ids.DATASET_DELETE_MODAL, "opened", allow_duplicate=True),
        Output(ids.DATASET_NOTIFICATIONS, "children", allow_duplicate=True),
        Input(ids.DATASET_DELETE_CONFIRM_BTN, "n_clicks"),
        Input(ids.DATASET_DELETE_CANCEL_BTN, "n_clicks"),
        Input(ids.DATASET_DELETE_MODAL, "opened"),
        State(ids.STORE_PENDING_DATASET_DELETE, "data"),
        State(ids.STORE_DATASETS, "data"),
        State(ids.STORE_ACTIVE_DATASET_ID, "data"),
        prevent_initial_call=True,
    )
    def resolve_dataset_delete(
        _confirm, _cancel, opened, target, registry, active_dataset_id
    ):
        trig = ctx.triggered_id
        if trig == ids.DATASET_DELETE_MODAL:
            # Opening is `request_dataset_delete`'s job; only a dismissal (X,
            # Escape, backdrop) is handled here.
            if opened or target is None:
                return no_update, no_update, no_update, no_update
            return no_update, None, no_update, no_update
        if not ctx.triggered[0].get("value"):
            return no_update, no_update, no_update, no_update
        if trig != ids.DATASET_DELETE_CONFIRM_BTN or target is None:
            return no_update, None, False, no_update
        updated, note = delete_dataset_entry(registry, target, active_dataset_id)
        if updated is None:
            # Refused, or not deleted / not confirmed: the entry stays as it was.
            return no_update, None, False, no_update if note is None else note
        return updated, None, False, no_update

    # ---- Open the modal from the header's Import button on a CLEAN slate: the
    # File source selected, no picked file, no parse in flight, both lookup
    # fields blank and no leftover status line. Doing the reset on open (rather
    # than on close and again after a successful import) is one writer instead of
    # several, so reopening after either a success or a cancel can never show the
    # previous attempt's state.
    #
    # This is transient IMPORT UI state only. The imported dataset stores, the
    # dataset registry, the active dataset id and STORE_DATASET_FILE are
    # deliberately untouched: the record that was just imported stays loaded.
    #
    # This is IMPORT_MODAL's base `opened` writer; every other writer below uses
    # allow_duplicate=True.
    @app.callback(
        Output(ids.IMPORT_MODAL, "opened"),
        Output(ids.IMPORT_SOURCE, "value"),
        Output(ids.STORE_IMPORT, "data", allow_duplicate=True),
        Output(ids.IMPORT_TIMER, "disabled", allow_duplicate=True),
        Output(ids.IMPORT_TIMER, "n_intervals", allow_duplicate=True),
        Output(ids.AUTOFILL_DOI_INPUT, "value"),
        Output(ids.AUTOFILL_ACCN_INPUT, "value"),
        Output(ids.AUTOFILL_LOOKUP_STATUS, "children", allow_duplicate=True),
        Input(ids.HEADER_IMPORT_BTN, "n_clicks"),
        prevent_initial_call=True,
    )
    def open_import_modal(n_clicks):
        # Guards the synthetic n_clicks=0 firing a freshly mounted button produces.
        if not n_clicks:
            return (no_update,) * 8
        return True, "file", {"file": None, "status": "idle"}, True, 0, "", "", None

    # Cancel closes without importing. X / Escape / backdrop are handled by DMC
    # itself; every one of those routes, Cancel included, ends in `opened=False`,
    # which `invalidate_import_on_close` below turns into a cancellation.
    @app.callback(
        Output(ids.IMPORT_MODAL, "opened", allow_duplicate=True),
        Input(ids.IMPORT_CANCEL_BTN, "n_clicks"),
        prevent_initial_call=True,
    )
    def cancel_import(n_clicks):
        if not n_clicks:
            return no_update
        return False

    # Closing the modal by ANY route while an import is still STAGING (its file
    # being parsed or its accession being looked up) invalidates that request:
    # the pending request is dropped, so the late result no longer matches it and
    # the coordinator applies nothing and writes nothing. Once the record has
    # been accepted the coordinator itself closes the modal; the request is then
    # capturing or committing, not staging, and is left alone.
    @app.callback(
        Output(ids.STORE_PENDING_DATASET_SWITCH, "data", allow_duplicate=True),
        Output(ids.IMPORT_TIMER, "disabled", allow_duplicate=True),
        Input(ids.IMPORT_MODAL, "opened"),
        State(ids.STORE_PENDING_DATASET_SWITCH, "data"),
        prevent_initial_call=True,
    )
    def invalidate_import_on_close(opened, pending):
        if opened or not _staging_import(pending):
            return no_update, no_update
        return None, True

    # Source switch: show one panel, hide the other two. Every panel stays
    # MOUNTED (only `style` changes), so the dropzone, both lookup inputs and
    # both lookup buttons are always in the tree and no callback below loses an
    # Input to a control that was removed.
    @app.callback(
        Output(ids.IMPORT_FILE_PANEL, "style"),
        Output(ids.IMPORT_DOI_PANEL, "style"),
        Output(ids.IMPORT_ACCN_PANEL, "style"),
        Input(ids.IMPORT_SOURCE, "value"),
    )
    def show_import_source(source):
        hidden = {"display": "none"}
        return tuple({} if source == key else hidden for key in ("file", "doi", "ncei"))

    # Ingest: the browser writes the picked file's metadata (+ text, for this
    # zone's data-read-text="1" .xml case) into upload-incoming-store. Take the
    # first file (import is single-file), record an IMPORT request (phase
    # "staging") for the dataset active right now, stage the file in import-store
    # under that request's token, and start the (mock) parse-delay timer.
    #
    # A file read that finishes after the modal was closed is ignored here, and a
    # new pick while an earlier import is still staging supersedes it (a new
    # token), so the earlier parse can never apply.
    @app.callback(
        Output(ids.STORE_IMPORT, "data"),
        Output(ids.IMPORT_TIMER, "disabled"),
        Output(ids.IMPORT_TIMER, "n_intervals"),
        Output(ids.STORE_PENDING_DATASET_SWITCH, "data", allow_duplicate=True),
        Input(ids.STORE_UPLOAD_INCOMING, "data"),
        State(ids.IMPORT_MODAL, "opened"),
        State(ids.STORE_PENDING_DATASET_SWITCH, "data"),
        State(ids.STORE_ACTIVE_DATASET_ID, "data"),
        State(ids.STORE_ACTIVE_SECTION, "data"),
        prevent_initial_call=True,
    )
    def receive_import(incoming, opened, pending, active_dataset_id, active_section):
        idle = (no_update,) * 4
        picked = (incoming or {}).get("files") or []
        if not picked or not opened or not active_dataset_id or not _may_stage_import(pending):
            return idle
        meta = picked[0]
        file = {
            "name": meta.get("name") or "file",
            "size": meta.get("size") or 0,
            "type": meta.get("type") or "",
        }
        request = dataset_persistence.new_request(
            dataset_persistence.KIND_IMPORT,
            active_dataset_id,
            active_section or DEFAULT_SECTION,
        )
        staged_file = {
            "file": file,
            "text": incoming.get("text"),
            "status": "parsing",
            "token": request["token"],
            "outgoing_id": active_dataset_id,
        }
        # Enable the timer (reset n_intervals) to simulate the backend parse.
        return staged_file, False, 0, request

    # Parse complete; the IMPORT_TIMER tick stands in for the parse round trip's
    # visible delay. Parse the file's text through import_service (if any text
    # was read, see assets/upload.js's data-read-text guard) and build the
    # incoming snapshot, then hand the result, tagged with the request token and
    # outgoing dataset recorded at pick time, to the coordinator. Nothing here
    # touches a live store, the registry or the database, and nothing here
    # decides whether the result still applies: app.py's `advance_transition`
    # checks it against the CURRENT pending request when it arrives.
    @app.callback(
        Output(ids.STORE_TRANSITION_STAGED, "data", allow_duplicate=True),
        Output(ids.IMPORT_TIMER, "disabled", allow_duplicate=True),
        Input(ids.IMPORT_TIMER, "n_intervals"),
        State(ids.STORE_IMPORT, "data"),
        State(ids.STORE_ACTIVE_PERSON, "data"),
        State(ids.STORE_ACTIVE_VARIABLE, "data"),
        prevent_initial_call=True,
    )
    def stage_upload(n_intervals, store, active_person, active_variable):
        store = store or {}
        if (
            not n_intervals
            or not store.get("file")
            or not store.get("token")
            or store.get("status") != "parsing"
        ):
            return no_update, no_update
        base = {
            "token": store["token"],
            "outgoing_id": store.get("outgoing_id"),
            "kind": dataset_persistence.KIND_IMPORT,
        }
        file = store["file"]
        text = store.get("text")
        if not text:
            # Not XML text (unsupported: wrong extension or too large, see
            # assets/upload.js's data-read-text guard).
            return {**base, "ok": False, "import_status": "unsupported", "file": file}, True
        try:
            result = import_service.import_metadata_from_xml(text)
            filename = file.get("name") or None
            snapshot = (
                stage_import_snapshot(
                    result.document, active_person, active_variable, dataset_file=filename
                )
                if result.ok
                else None
            )
        except Exception:
            # Staging must always answer, or the request would stay blocked.
            return {**base, "ok": False, "import_status": "error", "file": file}, True
        if not result.ok:
            # It did not parse as OCADS, or its investigator references could not
            # be resolved. Nothing is applied.
            staged = {**base, "ok": False, "import_status": "error", "file": file}
            if result.problems:
                staged["import_error"] = result.summary()
            return staged, True
        return {
            **base,
            "ok": True,
            "snapshot": snapshot,
            "source": {"type": "xml", "value": filename},
        }, True

    # Remove the picked file: clear import-store (the card disappears via the
    # render callback) and stop the pending parse timer so it can't hand off.
    #
    # This ALSO clears STORE_DATASET_FILE (the header's filename fallback), but
    # only when the file being removed is the one that store currently
    # represents, meaning this exact file both finished a SUCCESSFUL import and
    # is still what STORE_DATASET_FILE names. Removing a failed or unsupported
    # pick, or a different file than the one backing a still-valid fallback from
    # an earlier successful import, must leave that fallback alone. This never
    # touches the already-applied people, citation, variables or special stores:
    # removing the source-file card clears the file selection and the filename
    # fallback, not the populated dataset.
    #
    # Removing the file while it is still being parsed also CANCELS that import:
    # its staging request is dropped, so the late parse result cannot apply.
    @app.callback(
        Output(ids.STORE_IMPORT, "data", allow_duplicate=True),
        Output(ids.IMPORT_TIMER, "disabled", allow_duplicate=True),
        Output(ids.STORE_DATASET_FILE, "data", allow_duplicate=True),
        Output(ids.STORE_PENDING_DATASET_SWITCH, "data", allow_duplicate=True),
        Input(ids.IMPORT_REMOVE, "n_clicks"),
        State(ids.STORE_IMPORT, "data"),
        State(ids.STORE_DATASET_FILE, "data"),
        State(ids.STORE_PENDING_DATASET_SWITCH, "data"),
        prevent_initial_call=True,
    )
    def remove_import(n_clicks, store, dataset_file, pending):
        if not n_clicks:
            return no_update, no_update, no_update, no_update
        current = store or {}
        removed_name = (current.get("file") or {}).get("name")
        represents_removed_file = (
            current.get("status") == "done"
            and dataset_file is not None
            and removed_name == dataset_file
        )
        new_dataset_file = None if represents_removed_file else no_update
        cancelled = None if _staging_import(pending) else no_update
        return {"file": None, "status": "idle"}, True, new_dataset_file, cancelled

    # DOI / NCEI-accession lookup, in two steps so the request exists in the
    # browser BEFORE the slow lookup starts and can therefore be cancelled while
    # it runs. The click only validates the typed value and RECORDS an import
    # request (phase "staging") plus a stage request naming the lookup; nothing is
    # fetched, parsed or applied here.
    @app.callback(
        Output(ids.AUTOFILL_LOOKUP_STATUS, "children"),
        Output(ids.STORE_PENDING_DATASET_SWITCH, "data", allow_duplicate=True),
        Output(ids.STORE_TRANSITION_STAGE_REQUEST, "data"),
        Input(ids.AUTOFILL_DOI_BTN, "n_clicks"),
        Input(ids.AUTOFILL_ACCN_BTN, "n_clicks"),
        State(ids.AUTOFILL_DOI_INPUT, "value"),
        State(ids.AUTOFILL_ACCN_INPUT, "value"),
        State(ids.STORE_PENDING_DATASET_SWITCH, "data"),
        State(ids.STORE_ACTIVE_DATASET_ID, "data"),
        State(ids.STORE_ACTIVE_SECTION, "data"),
        prevent_initial_call=True,
    )
    def request_lookup(
        doi_clicks, accn_clicks, doi_value, accn_value, pending, active_dataset_id, active_section
    ):
        # Dash can fire this with n_clicks=0 when these buttons first mount, and
        # prevent_initial_call does not cover that synthetic firing. Require a
        # truthy n_clicks so opening the modal never shows "enter a
        # DOI/accession" before the user has done anything; these fields are not
        # required, only validated on an explicit lookup.
        idle = (no_update,) * 3
        trig = ctx.triggered_id
        if trig == ids.AUTOFILL_DOI_BTN and doi_clicks:
            value = (doi_value or "").strip()
            if not value:
                return dmc.Text("Enter a DOI first.", c="red", size="xs"), no_update, no_update
            lookup = {"type": "doi", "value": value}
        elif trig == ids.AUTOFILL_ACCN_BTN and accn_clicks:
            value = (accn_value or "").strip()
            if not value:
                return (
                    dmc.Text("Enter an NCEI accession number first.", c="red", size="xs"),
                    no_update,
                    no_update,
                )
            lookup = {"type": "ncei", "value": value}
        else:
            return idle
        if not active_dataset_id or not _may_stage_import(pending):
            return idle
        request = dataset_persistence.new_request(
            dataset_persistence.KIND_IMPORT,
            active_dataset_id,
            active_section or DEFAULT_SECTION,
        )
        return (
            dmc.Text("Looking up the record…", c="dimmed", size="xs"),
            request,
            {**dataset_persistence.staged_base(request), "lookup": lookup},
        )

    # The lookup itself: locate the record's XML (fetch_xml_by_doi or
    # fetch_xml_by_accession), parse it and build the incoming snapshot, then
    # hand the result, tagged with its request, to the coordinator, which checks
    # it against the CURRENT pending request when it arrives. A missing record,
    # an unreadable one or the unsupported DOI path comes back as a failure with
    # its status line; nothing here touches a live store or the database.
    @app.callback(
        Output(ids.STORE_TRANSITION_STAGED, "data", allow_duplicate=True),
        Input(ids.STORE_TRANSITION_STAGE_REQUEST, "data"),
        State(ids.STORE_ACTIVE_PERSON, "data"),
        State(ids.STORE_ACTIVE_VARIABLE, "data"),
        prevent_initial_call=True,
    )
    def stage_lookup(request, active_person, active_variable):
        if (
            not isinstance(request, dict)
            or request.get("kind") != dataset_persistence.KIND_IMPORT
            or not isinstance(request.get("lookup"), dict)
        ):
            return no_update
        base = dataset_persistence.staged_base(request)
        lookup = request["lookup"]
        value = lookup.get("value") or ""
        unreadable = "Found a record, but couldn't read it as an OCADS metadata file."
        try:
            if lookup.get("type") == "doi":
                xml_str = import_service.fetch_xml_by_doi(value)
            else:
                xml_str = import_service.fetch_xml_by_accession(value)
        except Exception:
            # Staging must always answer, or the request would stay blocked.
            return {**base, "ok": False, "lookup_message": "No record found for that value."}
        if not xml_str:
            # DOI-to-XML resolution is not implemented at all, so it never
            # "found nothing": say which it was rather than implying the DOI was
            # looked up and missed.
            message = (
                "DOI lookup is not supported yet. Upload the metadata XML "
                "or try an NCEI accession."
                if lookup.get("type") == "doi"
                else "No record found for that value."
            )
            return {**base, "ok": False, "lookup_message": message}
        try:
            result = import_service.import_metadata_from_xml(xml_str)
            # A DOI/accession record carries no manual upload filename: its
            # fallback is None and its provenance is the looked-up value.
            snapshot = (
                stage_import_snapshot(
                    result.document, active_person, active_variable, dataset_file=None
                )
                if result.ok
                else None
            )
        except Exception:
            return {**base, "ok": False, "lookup_message": unreadable}
        if not result.ok:
            # Unreadable, or its investigator references couldn't be resolved:
            # nothing is applied, so the current dataset survives intact.
            return {**base, "ok": False, "lookup_message": unreadable}
        return {
            **base,
            "ok": True,
            "snapshot": snapshot,
            "source": {"type": lookup.get("type"), "value": value},
        }

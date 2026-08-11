"""Autofill tab (the editor's default landing tab).

Lets a researcher pre-populate the record three ways — a DOI, an NCEI accession
number, or dropping an existing OCADS metadata file (XML / Excel / CSV) — and
have the parsed contents autofill the rest of the record, so they don't retype
everything. This is the legacy app's "upload" behaviour, which was really an
*import*: the actual file-upload/data-package tab will be a separate tab built
later with the original engineers.

Flow:
  1. The user enters a DOI or NCEI accession and clicks "Look up", OR drops a
     file on the zone (or picks one with "Choose files").
  2. For the file path: the picked file appears in the lower-half panel with a
     "Reading…" status.
  3. `shared/import_service.py` parses the record (XML text for uploads; a
     locate-then-parse round trip for DOI/accession) into the document stores
     (people so far; citation / variables land later); once that's done the tab
     hands off to Investigators so the user continues from populated fields.

Backend seam — `shared/import_service.py` is an in-process stand-in for
Patrick's future backend endpoint (same seam pattern as orcid_service.lookup).
The browser (assets/upload.js) captures the picked file's name/size/type via the
File API and, for this tab's dropzone only (`data-read-text="1"`), also its text
content when it's a small .xml file — pushed into `upload-incoming-store`.
`IMPORT_TIMER` stands in for the parse round-trip's visible delay.
"""

import dash_mantine_components as dmc
from dash import Input, Output, State, ctx, dcc, html, no_update

from shared import ids
from shared.components import icon, section_header
from shared import import_identity, import_service
from state import adjacent_sections, continue_payload

# Metadata files we accept for import (data-value string for the browser picker).
IMPORT_ACCEPT = ".xml,.xlsx,.xls,.csv"

# Mock parse duration (ms). Replace IMPORT_TIMER with the real backend parse
# callback when it lands — this only makes the "Importing…" state visible.
PARSE_DELAY_MS = 1400


def human_size(num_bytes) -> str:
    """Bytes → a compact human string (e.g. '2.4 MB')."""
    try:
        size = float(num_bytes or 0)
    except (TypeError, ValueError):
        return "—"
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
    """The big drag-and-drop surface. assets/upload.js watches `.upload-dropzone`
    and `.upload-choose`, opens a programmatic file picker on click, and reads
    only the picked file's metadata (never its bytes)."""
    return html.Div(
        id=ids.IMPORT_DROPZONE,
        className="upload-dropzone import-dropzone",
        # data-read-text="1": this zone also reads small .xml files' text (not
        # just name/size/type) so import_service can parse them — see
        # assets/upload.js. Must be on both this Div (drag/drop) and the
        # "Choose files" button below (click-to-pick).
        **{"data-read-text": "1"},
        children=[
            icon("tabler:file-import", 54, "#1a64b3"),
            dmc.Text("Drag and drop files here to import", fw=600, size="md"),
            dmc.Text("or", c="dimmed", size="xs"),
            html.Button(
                "Choose files",
                type="button",
                className="upload-choose",
                # NOTE: multiple=false is enforced JS-side for import (single file).
                **{"data-accept": IMPORT_ACCEPT, "data-single": "1", "data-read-text": "1"},
            ),
            dmc.Text(
                "Accepted formats: .xml, .xlsx, .xls, .csv",
                c="dimmed", size="xs", className="upload-formats",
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


def layout():
    return html.Div(
        className="shell-main__inner import-tab",
        children=[
            section_header(
                "Autofill",
                "Autofill the record from a DOI, NCEI accession, or an existing "
                "metadata file.",
            ),
            html.Div(
                className="autofill-card",
                children=[
                    # Top band (~40%): the DOI / NCEI-accession lookups.
                    html.Div(
                        className="autofill-top",
                        children=[
                            html.Div(
                                className="autofill-lookup",
                                children=[
                                    _lookup_row(
                                        ids.AUTOFILL_DOI_INPUT, "DOI", "10.25921/8bs1-0q97",
                                        ids.AUTOFILL_DOI_BTN,
                                    ),
                                    _lookup_row(
                                        ids.AUTOFILL_ACCN_INPUT, "NCEI accession number",
                                        "0242068", ids.AUTOFILL_ACCN_BTN,
                                    ),
                                ],
                            ),
                            html.Div(id=ids.AUTOFILL_LOOKUP_STATUS),
                        ],
                    ),
                    html.Div("or", className="autofill-divider"),
                    # Bottom band (~60%): the drag-and-drop import surface.
                    html.Div(
                        className="autofill-bottom",
                        children=[
                            _dropzone(),
                            # Lower-half panel: the picked file + its parse status (render callback).
                            html.Div(id=ids.IMPORT_SELECTED, className="import-selected"),
                            # Stands in for the backend parse round-trip; armed on file pick.
                            dcc.Interval(
                                id=ids.IMPORT_TIMER,
                                interval=PARSE_DELAY_MS,
                                max_intervals=1,
                                disabled=True,
                            ),
                        ],
                    ),
                ],
            ),
        ],
    )


# ---------------------------------------------------------------------------
# Selected-file panel (rendered from import-store)
# ---------------------------------------------------------------------------
def _selected_body(store: dict):
    store = store or {}
    f = store.get("file")
    if not f:
        return None  # nothing picked yet — the dropzone owns the screen
    status = store.get("status", "idle")
    if status == "done":
        note = dmc.Group(
            gap="xs",
            children=[
                icon("tabler:circle-check-filled", 18, "#2f9e44"),
                dmc.Text("Autofilled — records applied. Continuing to Investigators…",
                         size="xs", c="dimmed"),
            ],
        )
    elif status == "error":
        note = dmc.Group(
            gap="xs",
            children=[
                icon("tabler:alert-circle-filled", 18, "#e03131"),
                dmc.Text("Couldn't read this file as an OCADS metadata record.",
                         size="xs", c="red"),
            ],
        )
    elif status == "unsupported":
        note = dmc.Group(
            gap="xs",
            children=[
                icon("tabler:info-circle-filled", 18, "#8a93a1"),
                dmc.Text(
                    "This file type isn't autofilled automatically yet — only "
                    ".xml metadata records are parsed right now.",
                    size="xs", c="dimmed",
                ),
            ],
        )
    else:
        note = dmc.Group(
            gap="xs",
            children=[
                dmc.Loader(size="xs"),
                dmc.Text("Reading the record and autofilling…",
                         size="xs", c="dimmed"),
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
            html.Div(note, className="import-file__status"),
        ],
    )


def _people_store(doc: dict) -> dict:
    """doc is a normalized import document — build the STORE_PEOPLE shape
    investigators.py's callbacks read/write."""
    return {"people": doc["people"], "next_seq": doc["next_seq"]}


# The canonical empty state of each imported section, used when a valid record
# simply omits that section — so nothing from the previous dataset survives.
EMPTY_VARIABLES = {"variables": [], "next_seq": 1}


def _dataset_replacement(doc: dict, active_person, active_variable) -> tuple:
    """The complete, coordinated store payload for one imported dataset.

    Returned as a single tuple so Citation, Investigators, Variables and Special
    Sections are applied in ONE callback invocation — no section is ever left
    holding the previous dataset's values, and nothing depends on callback
    ordering. Investigator and Variable drafts/validation state are cleared here
    too: a new dataset is a new boundary, and a reused id must never inherit the
    previous dataset's editing state.
    """
    variables = doc.get("variables") or {}
    variables_store = variables.get("store") or EMPTY_VARIABLES
    variable_values = variables.get("values") or {}
    special = doc.get("special_sections") or {}
    people = doc["people"]
    return (
        _people_store(doc),                                     # STORE_PEOPLE
        import_identity.reconcile_active(active_person, people),  # STORE_ACTIVE_PERSON
        doc.get("citation") or {},                              # STORE_CITATION
        # The imported record REPLACES Dataset Information, so its working draft
        # and working row structure belong to the previous dataset and go with it.
        # The committed row structure is reset to {} rather than computed here:
        # with no entry for a path the form engine derives that array's rows from
        # the imported values' own indices, which preserves every imported entry
        # and its order (and matches how this tab rendered imports before).
        None,                                                   # STORE_CITATION_DRAFT
        {},                                                     # STORE_CITATION_ARRAYS
        None,                                                   # STORE_CITATION_ARRAYS_DRAFT
        {},                                                     # STORE_PERSON_DRAFTS
        [],                                                     # STORE_VALIDATED_PEOPLE
        variables_store,                                        # STORE_VARIABLES
        variable_values,                                        # STORE_VARIABLE_VALUES
        # Every Variables draft belongs to the PREVIOUS dataset — cleared with it,
        # exactly like the investigator drafts above, so an imported value can
        # never lose to a stale unsaved edit under a reused instance_id.
        {},                                                     # STORE_VARIABLE_DRAFTS
        # Same "keep it only if it still exists" convention as the active person.
        import_identity.reconcile_active(
            active_variable,
            [{"object_id": v["instance_id"]} for v in variables_store["variables"]]),
        special.get("values") or {},                            # STORE_SPECIAL_VALUES
        special.get("arrays") or {},                            # STORE_EXTENSIONS_ARRAYS
        # The imported record REPLACES Special Sections too, so its working draft
        # and working row structure belong to the previous dataset and go with it.
        # A record that omits Special Sections commits the empty {} above, so
        # nothing from the previous dataset can survive either layer.
        None,                                                   # STORE_SPECIAL_DRAFT
        None,                                                   # STORE_EXTENSIONS_ARRAYS_DRAFT
        # Variables repeatable-row STRUCTURE belongs to the dataset it was
        # captured in, so both layers are reset: the imported values' own dotted
        # row indices then drive the form engine's fallback until the user
        # captures or saves an explicit structure — which preserves every
        # imported row and its order, and means a reused instance_id can never
        # inherit the previous dataset's row count or row ids.
        {},                                                     # STORE_VARIABLE_ARRAYS
        {},                                                     # STORE_VARIABLE_ARRAY_DRAFTS
    )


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

    # ---- Header "Save & continue" while Autofill is the active section: pure
    # navigation, no commit — Autofill has no editable form of its own to save.
    # Guarded on STORE_ACTIVE_SECTION so this only acts while Autofill is
    # actually on screen (the header button is a single shared Input firing
    # every section's own continue handler on every click, regardless of which
    # tab is open). Writes the dedicated STORE_IMPORT_CONTINUE signal store —
    # never STORE_ACTIVE_SECTION directly — so app.py's `navigate` stays the
    # sole writer of STORE_ACTIVE_SECTION; see ids.py for why. A successful
    # import (finish_import / lookup_record below) still navigates by writing
    # STORE_ACTIVE_SECTION directly — that path is unrelated to this button.
    @app.callback(
        Output(ids.STORE_IMPORT_CONTINUE, "data"),
        Input(ids.HEADER_CONTINUE_BTN, "n_clicks"),
        State(ids.STORE_ACTIVE_SECTION, "data"),
        prevent_initial_call=True,
    )
    def continue_from_import(n_clicks, active_section):
        if not n_clicks or active_section != "import":
            return no_update
        _prev, nxt = adjacent_sections("import")
        return continue_payload(nxt, n_clicks) or no_update

    # Ingest: the browser writes the picked file's metadata (+ text, for this
    # zone's data-read-text="1" .xml case) into upload-incoming-store. Take the
    # first file (import is single-file), stage it in import-store as
    # "parsing", and start the (mock) parse-delay timer.
    @app.callback(
        Output(ids.STORE_IMPORT, "data"),
        Output(ids.IMPORT_TIMER, "disabled"),
        Output(ids.IMPORT_TIMER, "n_intervals"),
        Input(ids.STORE_UPLOAD_INCOMING, "data"),
        prevent_initial_call=True,
    )
    def receive_import(incoming):
        picked = (incoming or {}).get("files") or []
        if not picked:
            return no_update, no_update, no_update
        meta = picked[0]
        file = {
            "name": meta.get("name") or "file",
            "size": meta.get("size") or 0,
            "type": meta.get("type") or "",
        }
        # Enable the timer (reset n_intervals) to simulate the backend parse.
        return {"file": file, "text": incoming.get("text"), "status": "parsing"}, False, 0

    # Parse complete (the IMPORT_TIMER tick stands in for the parse round-trip's
    # visible delay). Parse the file's text (if any was read — see
    # assets/upload.js's data-read-text guard) via import_service, autofill the
    # people store, and hand off to Investigators; otherwise report why nothing
    # was autofilled and stay on this tab.
    @app.callback(
        Output(ids.STORE_ACTIVE_SECTION, "data", allow_duplicate=True),
        Output(ids.STORE_IMPORT, "data", allow_duplicate=True),
        Output(ids.IMPORT_TIMER, "disabled", allow_duplicate=True),
        Output(ids.STORE_PEOPLE, "data", allow_duplicate=True),
        Output(ids.STORE_ACTIVE_PERSON, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_ARRAYS, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_ARRAYS_DRAFT, "data", allow_duplicate=True),
        # The imported record REPLACES the people registry, so every
        # Investigators draft / attempted-Save entry from the previous dataset is
        # stale and is cleared with it — never carried over through a reused id.
        Output(ids.STORE_PERSON_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_VALIDATED_PEOPLE, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLES, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_VALUES, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_ACTIVE_VARIABLE, "data", allow_duplicate=True),
        Output(ids.STORE_SPECIAL_VALUES, "data", allow_duplicate=True),
        Output(ids.STORE_EXTENSIONS_ARRAYS, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_ARRAYS, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_SPECIAL_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_EXTENSIONS_ARRAYS_DRAFT, "data", allow_duplicate=True),
        # The header's filename fallback — recorded only on a SUCCESSFUL manual
        # upload (a second upload replaces it); untouched when the import fails.
        Output(ids.STORE_DATASET_FILE, "data", allow_duplicate=True),
        Input(ids.IMPORT_TIMER, "n_intervals"),
        State(ids.STORE_IMPORT, "data"),
        State(ids.STORE_ACTIVE_PERSON, "data"),
        State(ids.STORE_ACTIVE_VARIABLE, "data"),
        prevent_initial_call=True,
    )
    def finish_import(n_intervals, store, active_person, active_variable):
        # Fires only after receive_import armed the timer and it ticked once.
        idle = (no_update,) * 22
        if not n_intervals or not (store or {}).get("file"):
            return idle
        store = dict(store)
        text = store.get("text")
        result = import_service.import_metadata_from_xml(text) if text else None
        if result is not None and result.ok:
            # One coordinated replacement — Citation, Investigators, Variables and
            # Special Sections in a single callback return, with the previous
            # dataset's drafts, validation and selections reconciled/cleared.
            store["status"] = "done"
            store.pop("import_error", None)
            return (("investigators", store, True) + _dataset_replacement(
                result.document, active_person, active_variable)
                + ((store.get("file") or {}).get("name") or None,))
        # Either not XML text (unsupported: wrong extension/too large — see
        # assets/upload.js's data-read-text guard), it didn't parse as OCADS, or
        # its investigator references couldn't be resolved. Nothing is applied —
        # the previously loaded dataset and all its live state stay as they are.
        store["status"] = "error" if text else "unsupported"
        if result is not None and result.problems:
            # Internal detail only (never rendered): which reference failed.
            store["import_error"] = result.summary()
        return (no_update, store, True) + (no_update,) * 19

    # Remove the picked file: clear import-store (the card disappears via the
    # render callback) and stop the pending parse timer so it can't hand off.
    #
    # This ALSO clears STORE_DATASET_FILE (the header's filename fallback), but
    # only when the file being removed is the one that store currently
    # represents — i.e. this exact file both finished a SUCCESSFUL import and
    # is still what STORE_DATASET_FILE names. Removing a failed/unsupported
    # pick, or a different file than the one backing a still-valid fallback
    # from an earlier successful import, must leave that fallback alone. This
    # never touches the already-applied people/citation/variables/special
    # stores — removing the source-file card clears the file selection and
    # filename fallback, not the populated dataset.
    @app.callback(
        Output(ids.STORE_IMPORT, "data", allow_duplicate=True),
        Output(ids.IMPORT_TIMER, "disabled", allow_duplicate=True),
        Output(ids.STORE_DATASET_FILE, "data", allow_duplicate=True),
        Input(ids.IMPORT_REMOVE, "n_clicks"),
        State(ids.STORE_IMPORT, "data"),
        State(ids.STORE_DATASET_FILE, "data"),
        prevent_initial_call=True,
    )
    def remove_import(n_clicks, store, dataset_file):
        if not n_clicks:
            return no_update, no_update, no_update
        current = store or {}
        removed_name = (current.get("file") or {}).get("name")
        represents_removed_file = (current.get("status") == "done"
                                   and dataset_file is not None
                                   and removed_name == dataset_file)
        new_dataset_file = None if represents_removed_file else no_update
        return {"file": None, "status": "idle"}, True, new_dataset_file

    # DOI / NCEI-accession lookup: locate the record's XML (fetch_xml_by_doi /
    # fetch_xml_by_accession), parse it, and — on success — autofill the people
    # store and hand off to Investigators, same shape as the upload path.
    @app.callback(
        Output(ids.STORE_ACTIVE_SECTION, "data", allow_duplicate=True),
        Output(ids.AUTOFILL_LOOKUP_STATUS, "children"),
        # The same coordinated dataset replacement finish_import applies, in the
        # same order (see _dataset_replacement).
        Output(ids.STORE_PEOPLE, "data", allow_duplicate=True),
        Output(ids.STORE_ACTIVE_PERSON, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_ARRAYS, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_ARRAYS_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_PERSON_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_VALIDATED_PEOPLE, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLES, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_VALUES, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_ACTIVE_VARIABLE, "data", allow_duplicate=True),
        Output(ids.STORE_SPECIAL_VALUES, "data", allow_duplicate=True),
        Output(ids.STORE_EXTENSIONS_ARRAYS, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_ARRAYS, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_SPECIAL_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_EXTENSIONS_ARRAYS_DRAFT, "data", allow_duplicate=True),
        # A successful DOI/accession import is a different dataset, so the manual
        # upload's filename fallback is cleared rather than carried over.
        Output(ids.STORE_DATASET_FILE, "data", allow_duplicate=True),
        Input(ids.AUTOFILL_DOI_BTN, "n_clicks"),
        Input(ids.AUTOFILL_ACCN_BTN, "n_clicks"),
        State(ids.AUTOFILL_DOI_INPUT, "value"),
        State(ids.AUTOFILL_ACCN_INPUT, "value"),
        State(ids.STORE_ACTIVE_PERSON, "data"),
        State(ids.STORE_ACTIVE_VARIABLE, "data"),
        prevent_initial_call=True,
    )
    def lookup_record(doi_clicks, accn_clicks, doi_value, accn_value, active_person,
                      active_variable):
        # Dash fires this once when these buttons first mount (the Autofill tab's
        # content is inserted via render_section, not the static initial layout),
        # with n_clicks=0 — prevent_initial_call doesn't cover that synthetic
        # firing. Require an actual click (truthy n_clicks) so landing on the tab
        # never shows "enter a DOI/accession" before the user has done anything;
        # these fields aren't required, only validated on an explicit lookup.
        # Nothing applied: only the status line (if any) is returned.
        def _status(message=no_update):
            return (no_update, message) + (no_update,) * 19

        trig = ctx.triggered_id
        if trig == ids.AUTOFILL_DOI_BTN and doi_clicks:
            value = (doi_value or "").strip()
            if not value:
                return _status(dmc.Text("Enter a DOI first.", c="red", size="xs"))
            xml_str = import_service.fetch_xml_by_doi(value)
        elif trig == ids.AUTOFILL_ACCN_BTN and accn_clicks:
            value = (accn_value or "").strip()
            if not value:
                return _status(dmc.Text("Enter an NCEI accession number first.",
                                        c="red", size="xs"))
            xml_str = import_service.fetch_xml_by_accession(value)
        else:
            return _status()

        if not xml_str:
            return _status(dmc.Text("No record found for that value.", c="red", size="xs"))

        result = import_service.import_metadata_from_xml(xml_str)
        if not result.ok:
            # Unreadable, or its investigator references couldn't be resolved:
            # nothing is applied, so the current dataset survives intact. Same
            # status line as any other unreadable record.
            return _status(dmc.Text(
                "Found a record, but couldn't read it as an OCADS metadata file.",
                c="red", size="xs"))

        # One coordinated replacement, identical to the upload path above.
        # Status left as no_update — the tab switches away immediately, so a
        # message here would render only to be instantly unmounted.
        return (("investigators", no_update) + _dataset_replacement(
            result.document, active_person, active_variable) + (None,))

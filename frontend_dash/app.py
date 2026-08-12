"""SDIS Metaeditor: Dash frontend entry point.

Run:  python app.py   ->   http://127.0.0.1:8050

Mounts the app shell (see layout.py), owns top-level navigation, and registers
every section's callbacks. All state is client-side in `dcc.Store`; there is no
backend yet, so XML preview, validation and NCEI submission are placeholder
buttons on the Overview tab. No completion tracking anywhere.
"""

import dash_mantine_components as dmc
import dash._dash_renderer
from dash import ALL, Dash, Input, Output, State, ctx, html, no_update

# DMC 0.14+ requires React 18 (uses hooks like useId); Dash defaults to React 16.
dash._dash_renderer._set_react_version("18.2.0")

from layout import DEFAULT_DATASET_LABEL, app_layout
from shared import ids
from state import DEFAULT_SECTION, SECTION_BY_ID, adjacent_sections

# Section modules. Each exposes layout() and register_callbacks(app), both of
# which are called below by iterating SECTION_MODULES, not by direct reference.
from sections.investigators import investigators
from sections.citation import citation
from sections.variables import variables
from sections.extensions import extensions
from sections.upload import upload
from sections.overview import overview

SECTION_MODULES = {
    "import": upload,  # the Autofill tab; its module folder is sections/upload
    "investigators": investigators,
    "citation": citation,
    "variables": variables,
    "extensions": extensions,
    "overview": overview,
}

app = Dash(
    __name__,
    title="SDIS Metaeditor",
    external_stylesheets=dmc.styles.ALL,
    suppress_callback_exceptions=True,  # section content is added dynamically
)
server = app.server
app.layout = app_layout()


# The single-writer "commit succeeded, navigate to <section>" signal store for
# each editable section plus Autofill (see ids.py). `navigate` below is
# STORE_ACTIVE_SECTION's ONLY writer and reacts to whichever of these just fired.
# Every payload has `state.continue_payload`'s `{"target": <section id>,
# "token": <n_clicks>}` shape; `target` is what is read, never a bare string.
_CONTINUE_SIGNAL_STORES = {
    ids.STORE_INVESTIGATORS_CONTINUE: "inv_signal",
    ids.STORE_CITATION_CONTINUE: "cit_signal",
    ids.STORE_VARIABLES_CONTINUE: "var_signal",
    ids.STORE_EXTENSIONS_CONTINUE: "ext_signal",
    ids.STORE_IMPORT_CONTINUE: "import_signal",
}


# ---- Navigation. An ordinary tab click navigates immediately and only captures
# the mounted editor into its draft; see each section's `capture_on_leave`.
#
# HEADER_CONTINUE_BTN must NOT be an Input here. It would create a dependency
# diamond: the same click would fire this callback directly AND, through a
# section's own `save_and_continue`, one of the signal stores below, racing on
# stale State and silently swallowing the navigation. Instead every section
# reacts to that click itself, the four editable ones through their own
# `save_and_continue` (which commits FIRST, then signals) and Autofill through
# `continue_from_import` (pure navigation, no commit), each reporting through its
# own dedicated signal store. Overview needs no signal store: it is terminal, so
# nothing should ever navigate away from it.
@app.callback(
    Output(ids.STORE_ACTIVE_SECTION, "data"),
    Input({"type": "section-tab", "section": ALL}, "n_clicks"),
    Input(ids.STORE_INVESTIGATORS_CONTINUE, "data"),
    Input(ids.STORE_CITATION_CONTINUE, "data"),
    Input(ids.STORE_VARIABLES_CONTINUE, "data"),
    Input(ids.STORE_EXTENSIONS_CONTINUE, "data"),
    Input(ids.STORE_IMPORT_CONTINUE, "data"),
    prevent_initial_call=True,
)
def navigate(_tab_clicks, inv_signal, cit_signal, var_signal, ext_signal, import_signal):
    trig = ctx.triggered_id
    if isinstance(trig, dict) and trig.get("type") == "section-tab":
        if not ctx.triggered[0].get("value"):
            return no_update
        return trig["section"]
    # Map the triggering store id to ITS OWN callback argument by name, never
    # `ctx.triggered[0]["value"]`, which duplicates, and can drift from, what
    # Dash already resolved into these named parameters.
    args = {
        "inv_signal": inv_signal,
        "cit_signal": cit_signal,
        "var_signal": var_signal,
        "ext_signal": ext_signal,
        "import_signal": import_signal,
    }
    if trig in _CONTINUE_SIGNAL_STORES:
        payload = args[_CONTINUE_SIGNAL_STORES[trig]]
        target = (payload or {}).get("target")
        return target if target else no_update
    return no_update


# ---- Highlight the active tab ----------------------------------------------
@app.callback(
    Output({"type": "section-tab", "section": ALL}, "className"),
    Input(ids.STORE_ACTIVE_SECTION, "data"),
    State({"type": "section-tab", "section": ALL}, "id"),
)
def highlight_active(active_section, tab_ids):
    return [
        "shell-tab is-active" if t["section"] == active_section else "shell-tab" for t in tab_ids
    ]


# ---- Header "Save & continue" label follows the active section -------------
@app.callback(
    Output(ids.HEADER_CONTINUE_LABEL, "children"),
    Input(ids.STORE_ACTIVE_SECTION, "data"),
)
def continue_label(active):
    _prev, nxt = adjacent_sections(active or DEFAULT_SECTION)
    return f"Save & continue: {SECTION_BY_ID[nxt]['label']}" if nxt else "Save & continue"


# ---- Header dataset label: the LOGICAL Dataset Information title, meaning its
# working draft when one exists (even a blank one) and otherwise the committed
# document, then the filename of the last successful manual XML upload, then the
# default label. This is why Clear, Discard and Save on that tab show up here
# immediately, since a Clear's blank draft is a real draft and wins over the
# committed title with no merging, while ordinary keystrokes do not: the tab has
# no per-keystroke callback, so the draft changes only at an editing boundary.
@app.callback(
    Output(ids.HEADER_DATASET_SELECT, "children"),
    Output(ids.HEADER_DATASET_SELECT, "title"),
    Input(ids.STORE_CITATION, "data"),
    Input(ids.STORE_CITATION_DRAFT, "data"),
    Input(ids.STORE_DATASET_FILE, "data"),
)
def dataset_label(citation, citation_draft, filename):
    committed_citation = citation or {}
    # Explicit None test, never truthiness: an intentionally blank draft, whether
    # {} or one with a cleared title, must still win over the committed title.
    logical = citation_draft if citation_draft is not None else committed_citation
    title = (logical.get("dataset_title") or "").strip()
    label = title or (filename or "").strip() or DEFAULT_DATASET_LABEL
    # The full value stays in the option and the native title; CSS does the
    # visible truncation, so the header width is fixed however long the label is.
    return [html.Option(label, value=label)], label


# ---- Render the active section into the content area -----------------------
@app.callback(
    Output(ids.SECTION_CONTENT, "children"),
    Input(ids.STORE_ACTIVE_SECTION, "data"),
)
def render_section(section_id):
    section_id = section_id if section_id in SECTION_MODULES else DEFAULT_SECTION
    return SECTION_MODULES[section_id].layout()


# ---- Register each section's own callbacks ---------------------------------
for module in SECTION_MODULES.values():
    module.register_callbacks(app)


if __name__ == "__main__":
    app.run(debug=True)

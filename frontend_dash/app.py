"""SDIS Metaeditor — Dash frontend entry point.

Run:  python app.py   →   http://127.0.0.1:8050

Builds the app shell (navy header + top icon section tabs + sticky footer, ported
from the React frontend look) and wires navigation + each section's callbacks.
State is client-side (dcc.Store); no backend yet — XML preview / validation /
NCEI submission are mock buttons only. No completion tracking anywhere.
"""

import dash_mantine_components as dmc
import dash._dash_renderer
from dash import ALL, Dash, Input, Output, State, ctx, html, no_update

# DMC 0.14+ requires React 18 (uses hooks like useId); Dash defaults to React 16.
dash._dash_renderer._set_react_version("18.2.0")

from layout import DEFAULT_DATASET_LABEL, app_layout
from shared import ids
from state import DEFAULT_SECTION, SECTION_BY_ID, adjacent_sections

# Section modules — each exposes layout() and register_callbacks(app).
from sections.investigators import investigators
from sections.citation import citation
from sections.variables import variables
from sections.extensions import extensions
from sections.upload import upload
from sections.overview import overview

SECTION_MODULES = {
    "import": upload,  # the "Import" tab — module folder is still sections/upload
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
# each editable section PLUS Autofill (see ids.py) — `navigate` is
# STORE_ACTIVE_SECTION's ONLY writer, reacting to whichever of these just
# fired. Every payload is `state.continue_payload`'s `{"target": <section id>,
# "token": <n_clicks>}` shape; `target` is what's read, never a bare string.
_CONTINUE_SIGNAL_STORES = {
    ids.STORE_INVESTIGATORS_CONTINUE: "inv_signal",
    ids.STORE_CITATION_CONTINUE: "cit_signal",
    ids.STORE_VARIABLES_CONTINUE: "var_signal",
    ids.STORE_EXTENSIONS_CONTINUE: "ext_signal",
    ids.STORE_IMPORT_CONTINUE: "import_signal",
}


# ---- Navigation: tab clicks always navigate immediately (and only capture the
# active mounted editor into its draft — see each section's `capture_on_leave`).
#
# HEADER_CONTINUE_BTN is deliberately NOT an Input here. It used to be, and that
# built a dependency diamond: the same click fired this callback directly AND
# (via a section's own `save_and_continue`) one of the signal stores below,
# racing on stale State and silently swallowing the navigation. Instead, every
# section reacts to that click itself — the four editable ones via their own
# `save_and_continue` (which commits FIRST, then signals), Autofill via its own
# small `continue_from_import` (sections/upload/upload.py, pure navigation, no
# commit) — and reports the result through its own dedicated signal store.
# Overview has no signal store and needs none: it's terminal, so nothing should
# ever navigate away from it.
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
    # Map the triggering store id to ITS OWN callback argument by name — never
    # `ctx.triggered[0]["value"]`, which duplicates (and can drift from) what
    # Dash already resolved into these named parameters.
    args = {"inv_signal": inv_signal, "cit_signal": cit_signal, "var_signal": var_signal,
            "ext_signal": ext_signal, "import_signal": import_signal}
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
        "shell-tab is-active" if t["section"] == active_section else "shell-tab"
        for t in tab_ids
    ]


# ---- Header "Save & continue" label follows the active section -------------
@app.callback(
    Output(ids.HEADER_CONTINUE_LABEL, "children"),
    Input(ids.STORE_ACTIVE_SECTION, "data"),
)
def continue_label(active):
    _prev, nxt = adjacent_sections(active or DEFAULT_SECTION)
    return f"Save & continue: {SECTION_BY_ID[nxt]['label']}" if nxt else "Save & continue"


# ---- Header dataset label: the LOGICAL Dataset Information title (its working
# draft when one exists, even a blank one — else the committed document), else
# the filename of the last successful manual XML upload, else the default
# label. This is why Clear/Discard/Save on that tab all show up here
# immediately (a Clear's blank draft, being a real draft, wins over the
# committed title with no merging) while ordinary keystrokes don't (the tab has
# no per-keystroke callback — the draft only changes at an editing boundary).
@app.callback(
    Output(ids.HEADER_DATASET_SELECT, "children"),
    Output(ids.HEADER_DATASET_SELECT, "title"),
    Input(ids.STORE_CITATION, "data"),
    Input(ids.STORE_CITATION_DRAFT, "data"),
    Input(ids.STORE_DATASET_FILE, "data"),
)
def dataset_label(citation, citation_draft, filename):
    committed_citation = citation or {}
    # Explicit key/None test, never truthiness — an intentionally blank draft
    # ({} or one with a cleared title) must still win over the committed title.
    logical = citation_draft if citation_draft is not None else committed_citation
    title = (logical.get("dataset_title") or "").strip()
    label = title or (filename or "").strip() or DEFAULT_DATASET_LABEL
    # The full value stays in the option + native title; CSS does the visible
    # truncation, so the header width is unchanged however long the label is.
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

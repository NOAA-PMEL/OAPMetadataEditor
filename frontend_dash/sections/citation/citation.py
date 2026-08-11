"""Dataset Information tab — dataset-level documentation (title, abstract, purpose,
identifiers, funding, license, time & location, platforms, references).

A single-record, descriptor-driven form laid out with the SAME dynamic-scroll
shell as the Investigators tab: a "Sections" nav on the left and ALL section cards
stacked in one internally-scrolling right column (`.editor-scroll`). Clicking a
section smooth-scrolls to its card and scrolling the form moves the active
highlight in the nav — all handled client-side by `assets/scrollspy.js` (it
watches every `.editor-card` inside `.editor-scroll`, which the form engine already
emits with matching `id`/`data-target` anchors). No page-swapping.

`CITATION_DESCRIPTOR` is rendered by the shared form engine under the "citation"
id namespace so its ids don't collide with Variables. Rendering happens inside
`register_callbacks`'s `render_content` callback (reactive to `STORE_CITATION`,
which the Upload/Autofill tab populates from a parsed OCADS XML file) rather than
in `layout()`, so autofilled values actually show up once the store changes —
`layout()` just mounts the empty `#citation-content` container the callback fills.

State model (the same explicit draft → commit model as the Variables tab; DMC
session persistence is OFF for this tab's leaves, `persist=False`, so a stale
browser value can never resurrect discarded or pre-import data):

  citation-store              COMMITTED values — the last explicit Save or a
                              successful import.
  citation-draft-store        UNCOMMITTED working values (None = no draft).
  citation-arrays-store       COMMITTED repeatable-row structure.
  citation-arrays-draft-store UNCOMMITTED row structure (None = none).

Typing stays entirely client-side: the leaves have no callbacks. Every structural
or lifecycle event that rebuilds or unmounts the form — adding/removing a row,
leaving the tab, Save — snapshots the mounted fields into the draft first, so
nothing typed is lost and ordinary editing never rewrites the committed document.
An ordinary top tab click still only captures the draft on the way out (Save is
what commits it) — but the header's "Save & continue" now commits the complete
mounted form (the same arithmetic `save_citation` uses) and clears both drafts
BEFORE navigating, as one ordered transaction (see `save_and_continue`), so
navigation can never race the commit or resurrect a just-cleared draft. The
client never emits/validates XML.
"""

import time

import dash_mantine_components as dmc
from dash import ALL, MATCH, Input, Output, State, ctx, html, no_update

from shared import ids, validation
from shared.components import icon, section_header, section_nav_card
from shared.descriptor_index import array_items
from shared.form_engine import render_editor_body, build_array_row, form_action_footer
from descriptors.citation import CITATION_DESCRIPTOR
from state import adjacent_sections, continue_payload

from . import model

# This tab's array-path → item descriptor lookup, derived once from the static
# descriptor and never mutated. Adding a row resolves its item from here instead
# of from a render-time global, so it can't depend on what has rendered.
ARRAY_ITEMS = array_items(CITATION_DESCRIPTOR)

INTRO = ("Describe the dataset for citation: its title, abstract and purpose, the "
         "identifiers, time and location coverage, platforms used, who funded it, "
         "the data license, and any references. Cited authors are managed in the "
         "Investigators tab.")

# The live form, as pattern-matching State — the Dataset Information analog of
# variables.EDITOR_STATES. Ordinary leaves carry `value`, checkboxes carry
# `checked` (hence their own `citation-check` id, which the form engine emits
# only for persist=False callers), and every repeatable row's remove-button id
# carries its array path + row id, which is how the row STRUCTURE is read back.
# All-ALL patterns resolve to empty lists when the tab isn't mounted, which
# `model.values_from_snapshot` reports as None ("nothing to capture").
_S_VALUES = [
    State(ids.field_id("citation", ALL), "value"),
    State(ids.field_id("citation", ALL), "id"),
    State(ids.check_id("citation", ALL), "checked"),
    State(ids.check_id("citation", ALL), "id"),
]
# Every mounted row's remove-button id: {"path": …, "row": …}, in DOM order.
# `array_edit` deliberately does NOT take this one — it already has the
# MATCH-scoped remove ids for the single array it is editing, and asking for the
# same prop twice under two different wildcards in one callback is best avoided.
_S_ROWS = State(ids.array_remove_id("citation", ALL, ALL), "id")

EDITOR_STATES = _S_VALUES + [_S_ROWS]


def _write(new, old):
    """`no_update` when nothing actually changed, else the new value.

    Strict equality on purpose: None (no draft) and {} (an intentionally emptied
    draft) are different states for this tab and must both be written through.
    """
    return no_update if new == old else new


def layout():
    return html.Div(
        className="shell-main__inner",
        children=[
            section_header("Dataset Information", INTRO),
            html.Div(id=ids.CITATION_CONTENT),
            # Empty, zero-size — a callback drops a dmc.Notification into it on
            # Save / Save & continue (see _missing_info_toast). Mounted once
            # here (not inside _form(), which is rebuilt/re-keyed by Discard/
            # Clear) so it survives every in-tab re-render.
            html.Div(id=ids.CITATION_NOTIFICATIONS),
        ],
    )


def _missing_info_toast(values, people, drafts):
    """ONE aggregated advisory toast for Save / Save & continue: the required
    Dataset Information fields still missing from `values` (the complete
    working form about to be committed), plus a check that at least one
    investigator's EFFECTIVE roles include Author. Purely advisory — never
    blocks the commit and never modifies any investigator. Returns None when
    there is nothing to report, so a clean Save produces no toast at all
    (same rule as the Investigators tab's own advisory toast).
    """
    parts = [f"{label} is required" for label in validation.citation_issues(values)]
    if not validation.has_author(people, drafts):
        parts.append("at least one investigator should have the Author role")
    if not parts:
        return None
    return dmc.Notification(
        id="citation-missing-info",
        action="show",
        color="yellow",
        title="Saved with issues",
        message="Saved with issues: " + "; ".join(parts) + ".",
        icon=icon("tabler:alert-triangle", 16),
        autoClose=6000,
    )


# ---------------------------------------------------------------------------
# The form itself — one builder shared by the render and discard callbacks, so
# both produce the identical tree (only `revision` differs).
# ---------------------------------------------------------------------------
def _footer():
    """Save / Discard changes / Clear — the shared action footer
    (shared/form_engine.form_action_footer), the same one every other editable
    section mounts."""
    return form_action_footer(save_id=ids.SAVE_CITATION_BTN,
                              discard_id=ids.DISCARD_CITATION_BTN,
                              clear_id=ids.CLEAR_CITATION_BTN)


def _form(values: dict, arrays: dict | None, revision=None):
    """The tab's workspace for `values` + row structure `arrays`.

    `persist=False`: this tab owns its values in citation-store /
    citation-draft-store, so DMC's browser-side session persistence must not
    cache (and later resurrect) them.

    `revision` becomes part of the wrapper's React key. Handing back a
    structurally identical tree keeps every mounted DMC input alive — React
    reconciles them in place and each control holds on to what the user typed, so
    the re-render is invisible. A new `revision` changes the key, forcing React to
    mount fresh controls built from `values` — which is what makes a discard show
    up. Left None everywhere except the discard path.
    """
    cards, steps = render_editor_body(CITATION_DESCRIPTOR, values, [], ns="citation",
                                      array_state=arrays, persist=False)
    # Pre-highlight the first section on load; scrollspy.js moves the highlight
    # as the user clicks a step or scrolls the form.
    if steps:
        steps[0].children.className = "stepcard is-active"

    nav = section_nav_card(steps, title="Sections", subtitle="Jump to a section")
    left = html.Div([nav], className="left-rail")
    # All cards stacked in one internally-scrolling column — same shell as the
    # Investigators editor-pane, so the shared scroll-spy JS drives it unchanged.
    right = html.Div(
        html.Div(cards + [_footer()], className="editor-scroll"),
        className="editor-pane",
    )
    # `citation-workspace` scopes the compact (~80%) card sizing to this tab
    # only — Investigators/Variables keep their default density.
    key = "citation-form" if revision is None else f"citation-form-{revision}"
    return html.Div([left, right], className="workspace-split citation-workspace",
                    key=key)


def register_callbacks(app):
    # Rebuilds the form whenever STORE_CITATION changes (an import) and whenever
    # the tab is (re-)mounted — `layout()` mounts #citation-content empty and this
    # callback fills it, so returning to the tab runs it again.
    # Values resolve draft → committed → descriptor default, and the row structure
    # the same way; both drafts are State, never Input, so capturing what was typed
    # can't itself rebuild the form.
    @app.callback(
        Output(ids.CITATION_CONTENT, "children"),
        Input(ids.STORE_CITATION, "data"),
        State(ids.STORE_CITATION_DRAFT, "data"),
        State(ids.STORE_CITATION_ARRAYS, "data"),
        State(ids.STORE_CITATION_ARRAYS_DRAFT, "data"),
    )
    def render_content(data, draft, arrays, arrays_draft):
        return _form(model.logical_values(draft, data),
                     model.logical_arrays(arrays_draft, arrays))

    # Repeatable arrays: add appends a row, remove drops it (existing rows kept).
    # Mirrors the Variables tab's array_edit, but on the citation-* id namespace so
    # the two tabs never cross-fire. No people (citation has no personSelect).
    #
    # This half only patches the rows in place, exactly as before. It stays a pure
    # MATCH callback: Dash requires every Output of a MATCH callback to carry the
    # same MATCH keys, so the draft-store writes (plain, non-wildcard ids) cannot
    # live here — they are the separate ALL callback below.
    @app.callback(
        Output({"type": "citation-array-rows", "path": MATCH}, "children"),
        Input({"type": "citation-array-add", "path": MATCH}, "n_clicks"),
        Input({"type": "citation-array-remove", "path": MATCH, "row": ALL}, "n_clicks"),
        State({"type": "citation-array-rows", "path": MATCH}, "children"),
        State({"type": "citation-array-rows", "path": MATCH}, "id"),
        State({"type": "citation-array-remove", "path": MATCH, "row": ALL}, "id"),
        prevent_initial_call=True,
    )
    def array_edit(_add, rm_clicks, children, rows_id, rm_ids):
        path = rows_id["path"]
        children = children or []
        trig = ctx.triggered_id
        if isinstance(trig, dict) and trig.get("type") == "citation-array-add":
            if not ctx.triggered[0].get("value"):
                return no_update
            item = ARRAY_ITEMS.get(path)
            if item is None:
                return no_update
            nxt = model.next_row_id([rid["row"] for rid in rm_ids])
            return children + [build_array_row(path, nxt, {}, [], ns="citation",
                                               item=item, persist=False)]
        if isinstance(trig, dict) and trig.get("type") == "citation-array-remove":
            if not any(n for n in (rm_clicks or [])):
                return no_update
            row = trig["row"]
            return [c for c, rid in zip(children, rm_ids) if rid["row"] != row]
        return no_update

    # ...and this half records the same row change as STATE. A row edit is a
    # structural event, so it captures the form into the working draft — values
    # first, then the new structure — which is what lets an empty added row (and a
    # removal) survive navigation. Only the DRAFT stores are written: the committed
    # document and its committed structure stay untouched until Save, so Discard
    # can put a removed row back.
    # It fires on the same click as `array_edit` and reads the SAME pre-patch DOM,
    # so the two agree on the new row's id without communicating —
    # `model.next_row_id` is the single rule both use.
    @app.callback(
        Output(ids.STORE_CITATION_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_ARRAYS_DRAFT, "data", allow_duplicate=True),
        Input(ids.array_add_id("citation", ALL), "n_clicks"),
        Input(ids.array_remove_id("citation", ALL, ALL), "n_clicks"),
        *EDITOR_STATES,
        State(ids.STORE_CITATION_DRAFT, "data"),
        State(ids.STORE_CITATION, "data"),
        State(ids.STORE_CITATION_ARRAYS_DRAFT, "data"),
        State(ids.STORE_CITATION_ARRAYS, "data"),
        prevent_initial_call=True,
    )
    def capture_array_edit(_adds, _removes, f_vals, f_ids, c_vals, c_ids, rm_ids,
                           draft, committed, arrays_draft, arrays):
        trig = ctx.triggered_id
        if not isinstance(trig, dict) or not ctx.triggered[0].get("value"):
            return no_update, no_update
        path = trig["path"]
        mounted = model.values_from_snapshot(f_vals, f_ids, c_vals, c_ids)
        captured = model.capture(model.logical_values(draft, committed), mounted)
        # Every array's structure as it is right now, over whatever was recorded
        # before (paths whose rows aren't mounted keep their recorded entry).
        structure = model.merge_rows(model.logical_arrays(arrays_draft, arrays),
                                     model.rows_from_snapshot(rm_ids))
        entry = structure.get(path) or {"row_ids": [], "next_seq": 0}
        row_ids = list(entry["row_ids"])

        if trig.get("type") == "citation-array-add":
            nxt = model.next_row_id(row_ids)
            structure = model.set_rows(structure, path, row_ids + [nxt], nxt + 1)
        else:
            row = trig["row"]
            # Capture WITHOUT the row being removed, so the snapshot can't
            # resurrect the values that are going away.
            captured = model.drop_row_values(captured, path, row)
            structure = model.set_rows(structure, path,
                                       [r for r in row_ids if r != row],
                                       entry["next_seq"])
        return _write(captured, draft), _write(structure, arrays_draft)

    def _capture_commit(f_vals, f_ids, c_vals, c_ids, rm_ids,
                        draft, committed, arrays_draft, arrays):
        """The complete working form as Save would commit it: mounted values laid
        over whatever's currently in force, plus the exact row structure on
        screen — or None when nothing is mounted (nothing to commit). Shared by
        `save_citation` and the header's `save_and_continue` so both apply
        identical state arithmetic.
        """
        mounted = model.values_from_snapshot(f_vals, f_ids, c_vals, c_ids)
        if mounted is None:
            return None
        values = model.capture(model.logical_values(draft, committed), mounted)
        structure = model.merge_rows(model.logical_arrays(arrays_draft, arrays),
                                     model.rows_from_snapshot(rm_ids))
        return values, structure

    # ---- Save: the ONLY action that writes the committed document (besides the
    # header's `save_and_continue`, which applies this identical arithmetic).
    # It commits the complete working form — mounted values laid over whatever
    # was already in force — plus the exact row structure on screen, so rows the
    # user removed are gone from the committed state rather than lingering.
    # Incomplete metadata still saves; nothing here validates or blocks. Both
    # drafts are cleared, so the form is no longer dirty, and no other tab's
    # state is touched. Writing STORE_CITATION re-fires `render_content` once
    # (it is that callback's Input) — which repaints from exactly what was just
    # committed.
    @app.callback(
        Output(ids.STORE_CITATION, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_ARRAYS, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_ARRAYS_DRAFT, "data", allow_duplicate=True),
        Output(ids.CITATION_NOTIFICATIONS, "children", allow_duplicate=True),
        Input(ids.SAVE_CITATION_BTN, "n_clicks"),
        *EDITOR_STATES,
        State(ids.STORE_CITATION_DRAFT, "data"),
        State(ids.STORE_CITATION, "data"),
        State(ids.STORE_CITATION_ARRAYS_DRAFT, "data"),
        State(ids.STORE_CITATION_ARRAYS, "data"),
        State(ids.STORE_PEOPLE, "data"),
        State(ids.STORE_PERSON_DRAFTS, "data"),
        prevent_initial_call=True,
    )
    def save_citation(n_clicks, f_vals, f_ids, c_vals, c_ids, rm_ids,
                      draft, committed, arrays_draft, arrays, people_data, person_drafts):
        # The button is re-created by every form render (n_clicks -> 0) and Dash
        # fires the Input on that reset too — hence the truthy guard.
        if not n_clicks:
            return no_update, no_update, no_update, no_update, no_update
        result = _capture_commit(f_vals, f_ids, c_vals, c_ids, rm_ids,
                                 draft, committed, arrays_draft, arrays)
        if result is None:
            return no_update, no_update, no_update, no_update, no_update
        values, structure = result
        # Issues are reported AFTER the commit, never used to gate it — advisory
        # only, same rule as the Investigators tab's Save.
        toast = _missing_info_toast(values, (people_data or {}).get("people", []),
                                    person_drafts)
        return (_write(values, committed), _write(structure, arrays),
                _write(None, draft), _write(None, arrays_draft),
                toast if toast is not None else no_update)

    # ---- Clear: replace the complete working draft (values AND row structure)
    # with an EXPLICIT blank/pristine form state — an uncommitted editing
    # operation, never a revert-to-committed (that's Discard's job). `{}` is a
    # real blank draft (wins over committed field by field); `None` would mean
    # "no draft", which would let the committed document show back through, so
    # this must never use it. Forces a repaint via `revision`, same reasoning as
    # `discard_citation` below.
    @app.callback(
        Output(ids.STORE_CITATION_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_ARRAYS_DRAFT, "data", allow_duplicate=True),
        Output(ids.CITATION_CONTENT, "children", allow_duplicate=True),
        Input(ids.CLEAR_CITATION_BTN, "n_clicks"),
        State(ids.STORE_CITATION_DRAFT, "data"),
        State(ids.STORE_CITATION_ARRAYS_DRAFT, "data"),
        prevent_initial_call=True,
    )
    def clear_citation(n_clicks, draft, arrays_draft):
        if not n_clicks:
            return no_update, no_update, no_update
        return (_write({}, draft), _write({}, arrays_draft),
                _form({}, {}, revision=time.monotonic_ns()))

    # ---- Discard changes: drop ONLY this tab's working draft and working row
    # structure, and repaint the form from the committed document + committed row
    # structure (descriptor defaults and the initial rows when nothing has ever
    # been saved or imported). The committed stores are not written, no other tab
    # is touched, and nothing navigates.
    # Deliberately NO editor State here: snapshotting the mounted fields would
    # capture the very edits being discarded and write them straight back. Nothing
    # else can recapture them either — the capture paths are the structural row
    # edits, Save, and leaving the tab, none of which this triggers.
    # The `revision` is what makes it visible: dropping the draft alone leaves the
    # already-mounted controls showing their old values (see `_form`).
    @app.callback(
        Output(ids.STORE_CITATION_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_ARRAYS_DRAFT, "data", allow_duplicate=True),
        Output(ids.CITATION_CONTENT, "children", allow_duplicate=True),
        Input(ids.DISCARD_CITATION_BTN, "n_clicks"),
        State(ids.STORE_CITATION, "data"),
        State(ids.STORE_CITATION_ARRAYS, "data"),
        State(ids.STORE_CITATION_DRAFT, "data"),
        State(ids.STORE_CITATION_ARRAYS_DRAFT, "data"),
        prevent_initial_call=True,
    )
    def discard_citation(n_clicks, committed, arrays, draft, arrays_draft):
        if not n_clicks:
            return no_update, no_update, no_update
        return (_write(None, draft), _write(None, arrays_draft),
                _form(dict(committed or {}), arrays, revision=time.monotonic_ns()))

    # ---- Leaving the tab via an ORDINARY top tab click unmounts the whole
    # form, so capture on the way out — into the working draft only, never
    # committed. (The header's "Save & continue" is handled by
    # `save_and_continue` below, which captures AND commits in one ordered
    # transaction — it deliberately does NOT also trigger this draft-only
    # capture, so the two can't race.) This is the app shell's own tab-click
    # Input; the click that switches sections still sees the form's live values
    # here. When the tab isn't mounted every editor State is empty and this
    # no-ops.
    @app.callback(
        Output(ids.STORE_CITATION_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_ARRAYS_DRAFT, "data", allow_duplicate=True),
        Input(ids.section_tab(ALL), "n_clicks"),
        *EDITOR_STATES,
        State(ids.STORE_CITATION_DRAFT, "data"),
        State(ids.STORE_CITATION, "data"),
        State(ids.STORE_CITATION_ARRAYS_DRAFT, "data"),
        State(ids.STORE_CITATION_ARRAYS, "data"),
        prevent_initial_call=True,
    )
    def capture_on_leave(_tabs, f_vals, f_ids, c_vals, c_ids, rm_ids,
                         draft, committed, arrays_draft, arrays):
        if not ctx.triggered[0].get("value"):
            return no_update, no_update
        mounted = model.values_from_snapshot(f_vals, f_ids, c_vals, c_ids)
        if mounted is None:
            return no_update, no_update
        captured = model.capture(model.logical_values(draft, committed), mounted)
        structure = model.merge_rows(model.logical_arrays(arrays_draft, arrays),
                                     model.rows_from_snapshot(rm_ids))
        return _write(captured, draft), _write(structure, arrays_draft)

    # ---- Header "Save & continue": commit the complete mounted form using the
    # SAME arithmetic `save_citation` uses, clear both drafts, and signal the
    # next section — all as one ordered transaction, so navigation can never
    # race the commit or resurrect a draft this same click just cleared.
    #
    # Guarded on STORE_ACTIVE_SECTION so this only acts while Dataset
    # Information is the section actually on screen: the header button is a
    # single shared Input firing this callback (and Investigators'/Variables'/
    # Special Sections' own) on every click regardless of which tab is open.
    #
    # Writes STORE_CITATION_CONTINUE rather than STORE_ACTIVE_SECTION directly
    # — app.py's `navigate` is STORE_ACTIVE_SECTION's sole writer and reacts to
    # this store; see ids.py for why (making STORE_ACTIVE_SECTION itself a
    # multi-writer output merges every editable section's otherwise-independent
    # duplicate-output group into one, which breaks Dash's client-side
    # dependency validation at load).
    #
    # The form is always mounted while this tab is active (no empty-selection
    # state like Investigators/Variables), so an unavailable snapshot means
    # something unexpected — bail without navigating rather than risk silently
    # losing edits.
    @app.callback(
        Output(ids.STORE_CITATION, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_ARRAYS, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_ARRAYS_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_CONTINUE, "data"),
        Output(ids.CITATION_NOTIFICATIONS, "children", allow_duplicate=True),
        Input(ids.HEADER_CONTINUE_BTN, "n_clicks"),
        *EDITOR_STATES,
        State(ids.STORE_CITATION_DRAFT, "data"),
        State(ids.STORE_CITATION, "data"),
        State(ids.STORE_CITATION_ARRAYS_DRAFT, "data"),
        State(ids.STORE_CITATION_ARRAYS, "data"),
        State(ids.STORE_ACTIVE_SECTION, "data"),
        State(ids.STORE_PEOPLE, "data"),
        State(ids.STORE_PERSON_DRAFTS, "data"),
        prevent_initial_call=True,
    )
    def save_and_continue(n_clicks, f_vals, f_ids, c_vals, c_ids, rm_ids,
                          draft, committed, arrays_draft, arrays, active_section,
                          people_data, person_drafts):
        idle = (no_update,) * 6
        if not n_clicks or active_section != "citation":
            return idle
        result = _capture_commit(f_vals, f_ids, c_vals, c_ids, rm_ids,
                                 draft, committed, arrays_draft, arrays)
        if result is None:
            # Can't safely capture a form that should be mounted — emit no
            # signal and don't navigate, rather than risk losing edits.
            return idle
        values, structure = result
        _prev, nxt = adjacent_sections("citation")
        signal = continue_payload(nxt, n_clicks) or no_update
        toast = _missing_info_toast(values, (people_data or {}).get("people", []),
                                    person_drafts)
        return (_write(values, committed), _write(structure, arrays),
                _write(None, draft), _write(None, arrays_draft), signal,
                toast if toast is not None else no_update)

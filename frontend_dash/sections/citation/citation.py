"""Dataset Information tab (module and ids are internally named "citation"):
dataset-level documentation - title, abstract, purpose, identifiers, funding,
license, time and location, platforms, references.

A single-record, descriptor-driven form. `CITATION_DESCRIPTOR` renders under the
"citation" id namespace so its pattern-matching ids never cross-fire with the
other descriptor-driven tabs. `layout()` mounts an empty `#citation-content`
container and `render_content` fills it, keyed on STORE_CITATION so an import
repaints the form.

State model (leaves render with `persist=False`, so no browser-cached value can
resurrect discarded or pre-import data):

  citation-store              COMMITTED values (Save, or a successful import).
  citation-draft-store        UNCOMMITTED working values. None = no draft;
                              {} = a real blank draft that wins field by field.
  citation-arrays-store       COMMITTED repeatable-row structure.
  citation-arrays-draft-store UNCOMMITTED row structure (None = no draft).

Typing triggers no callback. Every event that rebuilds or unmounts the form
(adding or removing a row, leaving the tab, a header Save) snapshots the mounted
fields into the draft first. This module never commits: the header Save is a
coordinated transition in app.py that waits for this capture, then commits every
section's drafts and persists the whole dataset (`shared/dataset_persistence.py`).

The client never emits or validates XML.
"""

import time

import dash_mantine_components as dmc
from dash import ALL, MATCH, Input, Output, State, ctx, html, no_update

from backend_dash.services import validation
from backend_dash.descriptors.citation import CITATION_DESCRIPTOR
from frontend_dash.shared import ids
from frontend_dash.shared.capture_boundary import acknowledgement, capture_boundary_decision
from frontend_dash.shared.components import icon, section_header, section_nav_card
from backend_dash.domain.descriptor_index import array_items, condition_for, conditions, normalize_path
from frontend_dash.shared.form_engine import (
    HELP_TOOLTIP,
    build_array_row,
    condition_reader,
    evaluate_condition,
    form_action_footer,
    render_editor_body,
)

from backend_dash.models import citation

# This tab's array-path -> item descriptor lookup, derived once from the static
# descriptor. Adding a row resolves its item from here rather than a render-time
# global, so it cannot depend on what has rendered.
ARRAY_ITEMS = array_items(CITATION_DESCRIPTOR)

INTRO = (
    "Describe the dataset for citation: its title, abstract and purpose, the "
    "identifiers, time and location coverage, platforms used, who funded it, "
    "the data license, and any references. Cited authors are managed in the "
    "Investigators tab."
)

# The live form, as pattern-matching State. Ordinary leaves carry `value`,
# checkboxes carry `checked` (hence their own `citation-check` id type, which the
# form engine emits only for persist=False callers), and every repeatable row's
# remove-button id carries its array path plus row id, which is how the row
# STRUCTURE is read back. When the tab isn't mounted every pattern resolves to an
# empty list, which `model.values_from_snapshot` reports as None: nothing to
# capture.
_S_VALUES = [
    State(ids.field_id("citation", ALL), "value"),
    State(ids.field_id("citation", ALL), "id"),
    State(ids.check_id("citation", ALL), "checked"),
    State(ids.check_id("citation", ALL), "id"),
    # The branch selects (submission type; each publication's format and each of
    # its components' types) render under their own id type, so their values need
    # their own pattern-matching pair to be captured into the draft.
    State(ids.branch_id("citation", ALL), "value"),
    State(ids.branch_id("citation", ALL), "id"),
]
# Every mounted row's remove-button id: {"path": ..., "row": ...}, in DOM order.
# `array_edit` deliberately does NOT take this one: it already has the
# MATCH-scoped remove ids for the single array it is editing, and asking for the
# same prop twice under two different wildcards in one callback is best avoided.
_S_ROWS = State(ids.array_remove_id("citation", ALL, ALL), "id")

EDITOR_STATES = _S_VALUES + [_S_ROWS]


# `when` conditions the descriptor declares, indexed once: the single visibility
# callback below resolves every gated wrapper's condition from here, including the
# row-scoped ones inside a repeatable group.
_CITATION_CONDS = conditions(CITATION_DESCRIPTOR)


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
            # No CITATION_NOTIFICATIONS sink here. That id lives in the permanent
            # app shell (see layout.app_layout()), not in this routed layout.
        ],
    )


def _missing_info_toast(values, people, cited, cited_draft):
    """ONE aggregated advisory toast (currently unused: the header Save is not
    advisory-validating): the required
    Dataset Information fields still missing from `values` (the complete working
    form about to be committed), plus a check that the dataset's EFFECTIVE
    cited-author list names at least one registered person. That list, not the
    People order or anyone's role chips, is the canonical citation relationship.
    Purely advisory: never blocks the commit, and never modifies any investigator
    or the citation list. Returns None when there is nothing to report, so a
    clean Save produces no toast at all.
    """
    parts = [f"{label} is required" for label in validation.citation_issues(values)]
    if not validation.has_author(cited, cited_draft, people):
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
# The form: one builder shared by the render, clear and discard callbacks, so
# all three produce an identical tree (only `revision` differs).
# ---------------------------------------------------------------------------
def _footer():
    """The shared Discard changes / Clear action footer."""
    return form_action_footer(
        discard_id=ids.DISCARD_CITATION_BTN,
        clear_id=ids.CLEAR_CITATION_BTN,
    )


def _form(values: dict, arrays: dict | None, revision=None):
    """The tab's workspace for `values` and row structure `arrays`.

    `persist=False`: this tab owns its values in citation-store and
    citation-draft-store, so DMC's browser-side session persistence must not
    cache and later resurrect them.

    `revision` becomes part of the wrapper's React key. A structurally identical
    tree is reconciled in place, leaving every mounted DMC input holding what the
    user typed, so the repaint would be invisible; a new `revision` changes the
    key and forces fresh controls built from `values`. Only Clear and Discard
    pass one.
    """
    # This tab opts into tooltip help (a "?" beside each label or title); every
    # other tab keeps the shared renderer's inline default.
    cards, steps = render_editor_body(
        CITATION_DESCRIPTOR,
        values,
        [],
        ns="citation",
        array_state=arrays,
        persist=False,
        help_display=HELP_TOOLTIP,
    )
    # Pre-highlight the first section on load; scrollspy.js moves the highlight
    # as the user clicks a step or scrolls the form.
    if steps:
        steps[0].children.className = "stepcard is-active"

    nav = section_nav_card(steps, title="Sections", subtitle="Jump to a section")
    left = html.Div([nav], className="left-rail")
    # All cards stack in one internally-scrolling column, the same shell the
    # other editors mount, so the shared scroll-spy JS drives it unchanged.
    right = html.Div(
        html.Div(cards + [_footer()], className="editor-scroll"),
        className="editor-pane",
    )
    # `citation-workspace` scopes the compact card sizing to this tab;
    # Investigators and Variables keep their default density.
    key = "citation-form" if revision is None else f"citation-form-{revision}"
    return html.Div([left, right], className="workspace-split citation-workspace", key=key)


def register_callbacks(app):
    # Rebuilds the form whenever STORE_CITATION changes (an import) and whenever
    # the tab is re-mounted: `layout()` mounts #citation-content empty and this
    # callback fills it, so returning to the tab runs it again. Values resolve
    # draft -> committed -> descriptor default, row structure the same way. Both
    # drafts are State, never Input, so capturing what was typed cannot itself
    # rebuild the form.
    @app.callback(
        Output(ids.CITATION_CONTENT, "children"),
        Input(ids.STORE_CITATION, "data"),
        State(ids.STORE_CITATION_DRAFT, "data"),
        State(ids.STORE_CITATION_ARRAYS, "data"),
        State(ids.STORE_CITATION_ARRAYS_DRAFT, "data"),
    )
    def render_content(data, draft, arrays, arrays_draft):
        return _form(citation.logical_values(draft, data), citation.logical_arrays(arrays_draft, arrays))

    # ---- Conditional visibility: ONE descriptor-driven callback for the whole
    # tab, the same shape Variables and Special Sections use. The branch selects
    # (submission type, a publication's format, a component's type) are its only
    # Inputs, so typing still triggers nothing, and every `when`-gated wrapper is
    # resolved from the descriptor's own conditions index through the engine's
    # evaluator. It toggles styles only: no store is written, no form is rebuilt,
    # and the arm that went out of view keeps its values mounted for the ordinary
    # capture, so selecting that format again brings them back unchanged.
    #
    # `condition_reader`, keyed on the wrapper's own key, is what makes a
    # condition inside a repeatable row resolve against THAT row (`./kind`), for
    # any stable row id, exactly as `_cond_props` resolved it at render time. An
    # absolute condition (the two submission event groups) reads the branch map
    # directly, so the previous submission behaviour is unchanged. A key the
    # descriptor gates nothing at stays visible.
    #
    # Initial render, import, Discard and Clear never pass through here; they
    # derive the same visibility from the values `_form` renders with.
    @app.callback(
        Output(ids.cond_id("citation", ALL), "style"),
        Input(ids.branch_id("citation", ALL), "value"),
        State(ids.branch_id("citation", ALL), "id"),
        State(ids.cond_id("citation", ALL), "id"),
        prevent_initial_call=True,
    )
    def toggle_visibility(branch_values, branch_ids, cond_ids):
        values = {
            bid["path"]: value
            for bid, value in zip(branch_ids or [], branch_values or [])
            if isinstance(bid, dict) and "path" in bid
        }
        styles = []
        for cid in cond_ids or []:
            cond = condition_for(_CITATION_CONDS, cid["key"])
            visible = (
                evaluate_condition(cond, condition_reader(values, cid["key"]))
                if cond
                else True
            )
            styles.append({} if visible else {"display": "none"})
        return styles

    # Repeatable arrays: add appends a row, remove drops it, existing rows kept.
    # This half only patches the rows in place, and stays a pure MATCH callback:
    # Dash requires every Output of a MATCH callback to carry the same MATCH keys,
    # so the draft-store writes (plain, non-wildcard ids) cannot live here. They
    # are the separate ALL callback below.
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
            # `normalize_path` so a NESTED array's concrete path resolves through
            # its row template: `publications.7.reference.parts` finds the
            # `publications.*.reference.parts` item descriptor.
            item = ARRAY_ITEMS.get(normalize_path(path))
            if item is None:
                return no_update
            nxt = citation.next_row_id([rid["row"] for rid in rm_ids])
            # Empty people list: this descriptor has no personSelect leaves.
            # persist=False like every other leaf here, so the values live in the
            # tab's stores rather than DMC's browser-side session persistence.
            return children + [
                build_array_row(
                    path,
                    nxt,
                    {},
                    [],
                    ns="citation",
                    item=item,
                    persist=False,
                    help_display=HELP_TOOLTIP,
                )
            ]
        if isinstance(trig, dict) and trig.get("type") == "citation-array-remove":
            if not any(n for n in (rm_clicks or [])):
                return no_update
            row = trig["row"]
            return [c for c, rid in zip(children, rm_ids) if rid["row"] != row]
        return no_update

    # ...and this half records the same row change as STATE. A row edit is a
    # structural event, so it captures the form into the working draft (values
    # first, then the new structure), which is what lets an empty added row, and a
    # removal, survive navigation. Only the DRAFT stores are written: the
    # committed document and its committed structure stay untouched until Save, so
    # Discard can put a removed row back. It fires on the same click as
    # `array_edit` and reads the SAME pre-patch DOM, and `model.next_row_id` is
    # the single rule both use, so the two agree on the new row's id without
    # communicating.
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
    def capture_array_edit(
        _adds,
        _removes,
        f_vals,
        f_ids,
        c_vals,
        c_ids,
        b_vals,
        b_ids,
        rm_ids,
        draft,
        committed,
        arrays_draft,
        arrays,
    ):
        trig = ctx.triggered_id
        if not isinstance(trig, dict) or not ctx.triggered[0].get("value"):
            return no_update, no_update
        path = trig["path"]
        mounted = citation.values_from_snapshot(f_vals, f_ids, c_vals, c_ids, b_vals, b_ids)
        captured = citation.capture(citation.logical_values(draft, committed), mounted)
        # Every array's structure as it is right now, over whatever was recorded
        # before (paths whose rows aren't mounted keep their recorded entry).
        structure = citation.merge_rows(
            citation.logical_arrays(arrays_draft, arrays), citation.rows_from_snapshot(rm_ids)
        )
        entry = structure.get(path) or {"row_ids": [], "next_seq": 0}
        row_ids = list(entry["row_ids"])

        if trig.get("type") == "citation-array-add":
            nxt = citation.next_row_id(row_ids)
            structure = citation.set_rows(structure, path, row_ids + [nxt], nxt + 1)
        else:
            row = trig["row"]
            # Capture WITHOUT the row being removed, so the snapshot can't
            # resurrect the values that are going away - and drop the recorded
            # structure of any array NESTED in that row too (a publication's
            # reference components), AFTER the pre-removal snapshot has been merged
            # above, or that merge would put the removed row's nested rows back.
            captured = citation.drop_row_values(captured, path, row)
            structure = citation.drop_row_arrays(structure, path, row)
            structure = citation.set_rows(
                structure, path, [r for r in row_ids if r != row], entry["next_seq"]
            )
        return _write(captured, draft), _write(structure, arrays_draft)

    def _capture_form(
        f_vals,
        f_ids,
        c_vals,
        c_ids,
        b_vals,
        b_ids,
        rm_ids,
        draft,
        committed,
        arrays_draft,
        arrays,
    ):
        """The complete working form as it stands on screen: mounted values laid
        over whatever is currently in force, plus the exact row structure
        mounted. `(values, structure)`, or None when nothing is mounted (nothing
        to capture).

        Reads the mounted fields and reports the "nothing is on screen" case;
        the values/structure arithmetic itself is `model.prepare_values`, which
        the whole-dataset finalizer calls with nothing mounted, so the draft-only
        capture paths (`capture_on_leave`, `capture_for_dataset_boundary`) and
        that finalizer cannot drift apart.
        """
        mounted = citation.values_from_snapshot(f_vals, f_ids, c_vals, c_ids, b_vals, b_ids)
        if mounted is None:
            return None
        return citation.prepare_values(
            draft,
            committed,
            arrays_draft,
            arrays,
            mounted=mounted,
            mounted_rows=citation.rows_from_snapshot(rm_ids),
        )

    # ---- Clear: replace the complete working draft (values AND row structure)
    # with an EXPLICIT blank form state. An uncommitted editing operation, never a
    # revert-to-committed (that is Discard's job) and never a delete. `{}` is a
    # real blank draft that wins over the committed values field by field; `None`
    # would mean "no draft" and let the committed document show back through, so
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
        return (
            _write({}, draft),
            _write({}, arrays_draft),
            _form({}, {}, revision=time.monotonic_ns()),
        )

    # ---- Discard changes: drop ONLY this tab's working draft and working row
    # structure, and repaint from the committed document plus committed row
    # structure (descriptor defaults and initial rows when nothing has ever been
    # saved or imported). The committed stores are not written, no other tab is
    # touched, and nothing navigates.
    # Deliberately NO editor State here: snapshotting the mounted fields would
    # capture the very edits being discarded and write them straight back. Nothing
    # else can recapture them either, since the capture paths are the structural
    # row edits, Save, and leaving the tab, none of which this triggers.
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
        return (
            _write(None, draft),
            _write(None, arrays_draft),
            # Through the tab's one effective-values boundary (with no draft), so
            # the committed document is normalized exactly as every render is.
            _form(citation.logical_values(None, committed), arrays, revision=time.monotonic_ns()),
        )

    # ---- Leaving the tab via an ORDINARY top tab click unmounts the whole form,
    # so capture on the way out, into the working drafts only and never the
    # committed stores. The header Save never navigates: it captures through
    # `capture_for_dataset_boundary` below and app.py's coordinated transition
    # commits. This is the app shell's own tab-click Input, and the
    # click that switches sections still sees the form's live values here. When
    # the tab isn't mounted every editor State is empty and this no-ops.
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
    def capture_on_leave(
        _tabs,
        f_vals,
        f_ids,
        c_vals,
        c_ids,
        b_vals,
        b_ids,
        rm_ids,
        draft,
        committed,
        arrays_draft,
        arrays,
    ):
        if not ctx.triggered[0].get("value"):
            return no_update, no_update
        result = _capture_form(
            f_vals,
            f_ids,
            c_vals,
            c_ids,
            b_vals,
            b_ids,
            rm_ids,
            draft,
            committed,
            arrays_draft,
            arrays,
        )
        if result is None:
            return no_update, no_update
        values, structure = result
        return _write(values, draft), _write(structure, arrays_draft)

    # ---- An accepted DATASET transition (a header Save, a switch, opening a
    # saved dataset, or an import whose record was already parsed and accepted)
    # is a draft-capture boundary too: the outgoing dataset is saved or parked.
    # Opening the Import modal no longer captures; the import captures here,
    # through its own request, only once its record is ready. Until something
    # snapshots them, the newest mounted values live only in the DOM. This is the
    # same draft-only capture as `capture_on_leave` above: nothing is committed.
    # Guarded on STORE_ACTIVE_SECTION so it acts only while this tab is on
    # screen; when it is not mounted every editor State is empty anyway.
    #
    # The SWITCH trigger is the switch timer's tick, not the pending-switch store
    # itself: the atomic switch callback in app.py clears that store, so reading
    # it as an Input here would be a dependency cycle across callbacks, which
    # Dash rejects. It is read as State instead, and the tick is also what gives
    # the browser a frame to paint the switching dialog first. After capturing,
    # this echoes the request's target and token back (plus `captured`, False when
    # an editor that should be mounted could not be read) so app.py's coordinated
    # transition knows this section's editor is safe to replace or to save. The
    # same capture serves a header Save, a dataset switch and opening a saved
    # dataset: the pending request says which.
    @app.callback(
        Output(ids.STORE_CITATION_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_ARRAYS_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_SWITCH_READY, "data"),
        Input(ids.DATASET_SWITCH_TIMER, "n_intervals"),
        *EDITOR_STATES,
        State(ids.STORE_CITATION_DRAFT, "data"),
        State(ids.STORE_CITATION, "data"),
        State(ids.STORE_CITATION_ARRAYS_DRAFT, "data"),
        State(ids.STORE_CITATION_ARRAYS, "data"),
        State(ids.STORE_ACTIVE_SECTION, "data"),
        State(ids.STORE_PENDING_DATASET_SWITCH, "data"),
        prevent_initial_call=True,
    )
    def capture_for_dataset_boundary(
        _n_intervals,
        f_vals,
        f_ids,
        c_vals,
        c_ids,
        b_vals,
        b_ids,
        rm_ids,
        draft,
        committed,
        arrays_draft,
        arrays,
        active_section,
        pending,
    ):
        should_capture, ready_payload = capture_boundary_decision(
            switching=ctx.triggered_id == ids.DATASET_SWITCH_TIMER,
            pending=pending,
            active_section=active_section,
            section="citation",
        )
        if not should_capture:
            return no_update, no_update, no_update
        # Every accepted transition gets an acknowledgement.
        result = _capture_form(
            f_vals,
            f_ids,
            c_vals,
            c_ids,
            b_vals,
            b_ids,
            rm_ids,
            draft,
            committed,
            arrays_draft,
            arrays,
        )
        # This form is always mounted while the tab is active, so nothing read
        # back means it was NOT captured. The request is still answered (or it
        # would wait forever), with `captured` False so it settles with an error
        # instead of persisting stale drafts.
        ready = acknowledgement(ready_payload, result is not None) or no_update
        if result is None:
            return no_update, no_update, ready
        values, structure = result
        return _write(values, draft), _write(structure, arrays_draft), ready

"""Variables tab — the single polymorphic-variable tab (Dash port of the React
VariablesSection + the pH/TA descriptor editors).

3-column workspace: col1 = the in-form subsection nav (step-cards, empty until a
variable is open); col2 = a persistent list pane ("Add variable" + a card per
added variable, which grows downward); col3 = the descriptor-driven editor for
the selected variable's type (collapsible content cards). pH and TA have built
descriptors; the other types open a "not built yet" panel.

"Add variable" opens a modal (dmc.Modal + a CheckboxGroup) where the user checks
one or more variable types and confirms to add them all at once, mirroring the
Investigators tab's list/nav rail (frozen list card at the top, Sections nav
frozen at the bottom) and its drag-to-reorder + trash-icon card pattern.

No completion tracking anywhere. Conditional fields are toggled by the two branch
selects via the form engine's visibility callback.

Store ownership (which callback below writes/reads STORE_VARIABLES,
STORE_ACTIVE_VARIABLE, STORE_VARIABLES_REORDER, and this tab's read-only use of
STORE_PEOPLE) is documented once, authoritatively, in `state.py` next to each
store's declaration — see the comments there rather than re-deriving it from the
callbacks below. Keeping a single copy avoids the two going stale independently
as callbacks are added or split.
"""

import sys
import time

from dash import ALL, MATCH, Input, Output, State, ctx, html, no_update

from shared import ids
from shared.components import section_header
from shared.form_engine import evaluate_condition, build_array_row
from descriptors.variable_types import variable_type
from state import adjacent_sections, continue_payload

from sections.variables import descriptor_index, model, view
from sections.variables.view import INTRO


# ---------------------------------------------------------------------------
# The live variable editor, as pattern-matching State — the Variables analog of
# investigators.EDITOR_STATES. The leaf inputs are not callbacks of their own
# (typing triggers nothing), so every callback that re-renders or unmounts the
# editor captures what's on screen into the ACTIVE variable's draft first.
#
# Three id types, three props: ordinary leaves carry `value`, checkboxes carry
# `checked` (hence their own `var-check` id — see ids.check_id), and branch
# selects carry `value` under `var-branch`. Every one of them is scoped by
# instance_id, so a snapshot can only ever describe one variable.
# All-ALL patterns resolve to empty lists when the tab isn't mounted, which
# `model.values_from_snapshot` reports as None ("nothing to capture").
# ---------------------------------------------------------------------------
EDITOR_STATES = [
    State(ids.field_id("var", ALL, instance_id=ALL), "value"),
    State(ids.field_id("var", ALL, instance_id=ALL), "id"),
    State(ids.check_id("var", ALL, instance_id=ALL), "checked"),
    State(ids.check_id("var", ALL, instance_id=ALL), "id"),
    State(ids.branch_id("var", ALL, instance_id=ALL), "value"),
    State(ids.branch_id("var", ALL, instance_id=ALL), "id"),
    # Every mounted repeatable row's remove-button id: {"path", "row",
    # "instance_id"}, in DOM order — the row STRUCTURE half of the snapshot,
    # read back by model.rows_from_snapshot. `array_edit` deliberately does NOT
    # take this one: it already has the MATCH-scoped remove ids for the single
    # array it is patching.
    State(ids.array_remove_id("var", ALL, ALL, instance_id=ALL), "id"),
]

EMPTY = {"variables": [], "next_seq": 1}


def _unchanged(new, old) -> bool:
    """True when a computed store value is structurally identical to the current
    one (None/{}/[] count as the same emptiness), so the callback can `no_update`
    instead of triggering a pointless re-render."""
    return new == old or (not new and not old)


def _write(new, old):
    """`no_update` when nothing actually changed, else the new value."""
    return no_update if _unchanged(new, old) else new


# ---------------------------------------------------------------------------
# Static layout — the whole workspace skeleton, built ONCE per navigation,
# PLUS a persistent "Add variable(s)" modal, which must live outside
# #variables-content so it survives that container's children being replaced.
#
# `display: contents` on the outer wrapper is load-bearing: styles.css targets
# `#variables-content` by id (`#section-content, #variables-content { flex: 1 1
# auto; min-height: 0; ... }`) to pass the shell's fixed height through to
# .editor-scroll, which only works if #variables-content is a flex ITEM of
# #section-content. A plain wrapper div here would break that chain (the form
# stops scrolling and the left nav's scroll-to-section clicks stop working,
# since both rely on .editor-scroll actually being the scrollable ancestor).
# `display: contents` removes the wrapper from the box model so its children —
# #variables-content and the modal (which Mantine portals out anyway) — are
# effectively direct children of #section-content again.
#
# Step 5 split: #variables-content's own children are now built ONCE, right
# here, instead of by a callback on every store change. Three of the elements
# inside it carry ids so two separate callbacks can target them independently
# (`render_rail` / `render_editor` below) rather than one callback rebuilding
# the whole subtree (which used to mean reordering or deleting a *different*
# variable also wiped and re-rendered whatever editor form was open):
#   - VARIABLES_WORKSPACE on the `.workspace-split.variables-workspace` grid —
#     `render_editor` writes its `className` (to add/drop `has-variable`).
#   - VARIABLES_RAIL on the `.left-rail` div — `render_rail` writes its
#     `children` (the list pane + Sections nav).
#   - VARIABLES_EDITOR on the `.editor-scroll` div — `render_editor` writes
#     its `children` (the empty state / not-built panel / descriptor cards).
# These three ids MUST stay on exactly these elements, with NO extra wrapper
# inserted anywhere in this tree: assets/styles.css:988 makes
# `.variables-workspace` a CSS Grid whose direct children are `.left-rail` and
# `.editor-pane`, and assets/styles.css:1014 makes `.left-rail` ITSELF a CSS
# Grid whose direct children are the list-pane card and the Sections-nav card.
# A grid's `display: grid` only lays out its own direct children — inserting a
# wrapper div around either pair would make the grid see one item instead of
# two and collapse the whole two-column/two-row layout. So the split reuses
# these exact pre-existing elements (adding only an `id=`) rather than nesting
# any new element around them.
# ---------------------------------------------------------------------------
def layout():
    return html.Div(
        [
            html.Div(
                id=ids.VARIABLES_CONTENT,
                children=html.Div(
                    className="shell-main__inner",
                    children=[
                        section_header("Variables", INTRO),
                        html.Div(
                            id=ids.VARIABLES_WORKSPACE,
                            className="workspace-split variables-workspace",
                            children=[
                                html.Div(id=ids.VARIABLES_RAIL, className="left-rail"),
                                html.Div(
                                    html.Div(id=ids.VARIABLES_EDITOR, className="editor-scroll"),
                                    className="editor-pane",
                                ),
                            ],
                        ),
                    ],
                ),
            ),
            view.type_modal(),
        ],
        style={"display": "contents"},
    )


# ---------------------------------------------------------------------------
# Callbacks
# ---------------------------------------------------------------------------
def register_callbacks(app):
    def _snapshot(states, active_id):
        """The on-screen editor as `{dotted_path: value}` for the ACTIVE variable,
        or None when nothing is mounted (see model.values_from_snapshot)."""
        return model.values_from_snapshot(*states, active_id)

    def _capture(drafts, active_id, states):
        """`drafts` with the on-screen editor folded into the ACTIVE variable's
        draft. Returns `drafts` untouched when there's no selection or nothing on
        screen — an empty capture must never blank an existing draft."""
        return model.set_entry(drafts, active_id, _snapshot(states, active_id))

    def _capture_arrays(array_drafts, arrays, active_id, rm_ids):
        """`array_drafts` with the ACTIVE variable's on-screen row structure
        folded into its draft entry, laid over whatever structure was already in
        force. Paths that aren't mounted keep their recorded entry; nothing is
        written when no rows are on screen at all."""
        captured = model.rows_from_snapshot(rm_ids, active_id)
        if active_id is None or not captured:
            return array_drafts or {}
        base = model.resolve_arrays(array_drafts, arrays, active_id)
        return model.set_entry(array_drafts, active_id,
                               model.merge_rows(base, captured))

    def _logical_values(values, drafts, active_id):
        """The values in force for the ACTIVE variable: its committed values with
        its draft laid over them (descriptor defaults are the renderer's job).
        Used as the base a capture merges the mounted fields onto, so a field the
        renderer isn't currently building keeps its stored value."""
        return model.resolve_values({}, (values or {}).get(active_id),
                                    (drafts or {}).get(active_id))

    def _commit_one(iid, values, drafts, arrays, array_drafts, mounted, mounted_rows):
        """The `(committed_values, structure)` ONE variable would get from Save:
        its logical values (committed, then draft) with `mounted` fields — the
        on-screen editor, non-None only for the variable currently open — laid
        over them, pruned to the row structure in force with `mounted_rows` (the
        on-screen row edits, same caller-only condition) merged in.

        Shared by `save_variable` and the header's `save_and_continue` so both
        apply identical state arithmetic to every variable they commit.
        """
        base = model.resolve_values({}, (values or {}).get(iid), (drafts or {}).get(iid))
        captured = {**base, **(mounted or {})}
        structure = model.merge_rows(model.resolve_arrays(array_drafts, arrays, iid),
                                     mounted_rows or {})
        return model.prune_values(captured, structure), structure

    # Left rail: the Variables list card + the persistent Sections nav. Fires
    # whenever the variables list itself changes or the active selection
    # changes (the nav needs to swap to the newly-active variable's type), but
    # NOT when only `people-store` changes — unlike the old single-callback
    # `render_content`, this one has no `people` dependency at all.
    #
    # `sections_nav` is called with `people=[]` rather than threading the real
    # `people-store` through as a State: it returns only the step-card nav, and
    # `people` only ever affects leaf `personSelect` option lists, which the nav
    # doesn't contain. It now builds those steps with `form_engine.build_steps`
    # instead of taking the `steps` half of `render_editor_body` and throwing the
    # `cards` half away — that discarded half was a SECOND full construction of
    # the same (up to ~86-field) descriptor form on every variable selection.
    @app.callback(
        Output(ids.VARIABLES_RAIL, "children"),
        Input(ids.STORE_VARIABLES, "data"),
        Input(ids.STORE_ACTIVE_VARIABLE, "data"),
        # Committed leaf values: an Input, because a Save is what makes a
        # variable's own name appear on its list card (an import writes this too).
        # It repaints ONLY the rail — the editor is a separate callback keyed on
        # the selection, so nothing rebuilds the open form.
        Input(ids.STORE_VARIABLE_VALUES, "data"),
        # Unsaved drafts are ALSO an Input: Clear and Discard write ONLY this
        # store (an explicit blank draft, or dropping one) without touching
        # STORE_VARIABLES/STORE_ACTIVE_VARIABLE/STORE_VARIABLE_VALUES, so the
        # card's draft-over-committed "Full variable name" (view.list_pane ->
        # model.display_name) wouldn't otherwise repaint until some unrelated
        # boundary happened to fire this callback. Typing itself still writes
        # nothing, so this doesn't add a per-keystroke repaint.
        Input(ids.STORE_VARIABLE_DRAFTS, "data"),
    )
    def render_rail(data, active_id, values_by_id, drafts):
        data = data or EMPTY
        return [view.list_pane(data, active_id, values_by_id, drafts),
                view.sections_nav(data, active_id, [], values_by_id, drafts)]

    # Right column: the descriptor editor for the active variable, plus the
    # workspace grid's `has-variable` class (retunes the left-rail row split —
    # see assets/styles.css:1014). Fires only on active-selection changes, so
    # reordering the list or deleting a *non-active* variable no longer
    # rebuilds the (up to ~86-field) open editor form — the whole point of the
    # Step 5 split. `people-store` stays a State here (unlike render_rail)
    # because `editor_body`'s `cards` half DOES need real people for
    # personSelect options.
    @app.callback(
        Output(ids.VARIABLES_EDITOR, "children"),
        Output(ids.VARIABLES_WORKSPACE, "className"),
        Input(ids.STORE_ACTIVE_VARIABLE, "data"),
        State(ids.STORE_VARIABLES, "data"),
        State(ids.STORE_PEOPLE, "data"),
        State(ids.STORE_VARIABLE_VALUES, "data"),
        # Drafts are State, never Input: capturing what was typed must not itself
        # rebuild the open form. The capture always happens in the SAME callback
        # that changes the selection, so by the time this one runs the incoming
        # variable's draft (if any) is already in the store and wins over its
        # committed values — see view._values / model.resolve_values.
        State(ids.STORE_VARIABLE_DRAFTS, "data"),
        # The row STRUCTURE stores, State for exactly the same reason: recording
        # an added/removed row must not rebuild the open form (the add/remove
        # callback patches only that array's children). Resolved draft-over-
        # committed for the incoming variable alone.
        State(ids.STORE_VARIABLE_ARRAYS, "data"),
        State(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data"),
    )
    def render_editor(active_id, data, people_data, values_by_id, drafts, arrays,
                      array_drafts):
        data = data or EMPTY
        people = (people_data or {}).get("people", [])
        editor = view.editor_body(data, active_id, people, values_by_id, drafts,
                                  arrays=model.resolve_arrays(array_drafts, arrays,
                                                              active_id))
        v = model.find(data.get("variables", []), active_id) if active_id else None
        # `variables-workspace` mirrors `investigators-workspace`'s state-dependent
        # rail alignment (list frozen at top, nav frozen at bottom) — see the CSS
        # block of the same name in assets/styles.css.
        workspace_class = ("workspace-split variables-workspace"
                          + (" has-variable" if v is not None else ""))
        return editor, workspace_class

    # Open the "Add variable(s)" modal, resetting any previously checked types.
    # ADD_VARIABLE_BTN lives inside render_rail's output (view.list_pane), so
    # it's recreated (n_clicks reset to 0) every time STORE_VARIABLES/
    # STORE_ACTIVE_VARIABLE change — e.g. selecting a card, removing one, or
    # reordering. Dash's frontend fires this Input on that reset too, so guard
    # on a truthy click count (same trick as `mutate`'s
    # ctx.triggered[0]["value"] guard below).
    @app.callback(
        Output(ids.VARIABLE_TYPE_MODAL, "opened"),
        Output(ids.VARIABLE_TYPE_CHECKS, "value"),
        Input(ids.ADD_VARIABLE_BTN, "n_clicks"),
        prevent_initial_call=True,
    )
    def open_type_modal(n):
        if not n:
            return no_update, no_update
        return True, []

    # Confirm: append one new variable per checked type (in the order checked),
    # select the first newly-added one, and close the modal. A no-op (modal just
    # closes) if nothing was checked.
    # Selecting a new variable replaces the open editor, so the outgoing one is
    # captured into its draft first; each newly added variable gets its own empty
    # draft, which leaves every existing variable's state untouched.
    @app.callback(
        Output(ids.STORE_VARIABLES, "data", allow_duplicate=True),
        Output(ids.STORE_ACTIVE_VARIABLE, "data", allow_duplicate=True),
        Output(ids.VARIABLE_TYPE_MODAL, "opened", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data", allow_duplicate=True),
        Input(ids.VARIABLE_TYPE_CONFIRM_BTN, "n_clicks"),
        State(ids.VARIABLE_TYPE_CHECKS, "value"),
        State(ids.STORE_VARIABLES, "data"),
        *EDITOR_STATES,
        State(ids.STORE_ACTIVE_VARIABLE, "data"),
        State(ids.STORE_VARIABLE_DRAFTS, "data"),
        State(ids.STORE_VARIABLE_ARRAYS, "data"),
        State(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data"),
        prevent_initial_call=True,
    )
    def confirm_add(_n, checked, data, f_vals, f_ids, c_vals, c_ids, b_vals, b_ids,
                    rm_ids, active, drafts, arrays, array_drafts):
        if not checked:
            return no_update, no_update, False, no_update, no_update
        states = (f_vals, f_ids, c_vals, c_ids, b_vals, b_ids)
        captured = _capture(drafts, active, states)
        # The outgoing variable's row structure goes with its values; the newly
        # added variables get NO structure entry, so they render through the
        # descriptor's existing initial-row behaviour rather than inheriting any.
        captured_arrays = _capture_arrays(array_drafts, arrays, active, rm_ids)
        before = {v["instance_id"] for v in (data or EMPTY).get("variables", [])}
        new_data, first_new = model.add_types(data or EMPTY, checked)
        added = [v["instance_id"] for v in new_data["variables"]
                 if v["instance_id"] not in before]
        return (new_data, first_new, False,
                _write(model.seed_entries(captured, added), drafts),
                _write(captured_arrays, array_drafts))

    @app.callback(
        Output(ids.VARIABLE_TYPE_MODAL, "opened", allow_duplicate=True),
        Input(ids.VARIABLE_TYPE_CANCEL_BTN, "n_clicks"),
        prevent_initial_call=True,
    )
    def close_type_modal(_n):
        return False

    # Select a variable from the list, or remove one via its card's trash icon.
    # Adding is handled entirely by the type-modal callbacks above.
    #
    # Both branches replace or re-render the open editor, so both capture the
    # outgoing variable into ITS draft first (never committing it) — that is what
    # makes an unsaved edit survive switching variables and coming back. Removal
    # additionally drops every trace of the deleted instance_id: its committed
    # values and its draft, so a value can never resurface on another variable.
    # ONE callback owns this capture so nothing races it for the drafts store.
    @app.callback(
        Output(ids.STORE_VARIABLES, "data"),
        Output(ids.STORE_ACTIVE_VARIABLE, "data"),
        Output(ids.STORE_VARIABLE_DRAFTS, "data"),
        Output(ids.STORE_VARIABLE_VALUES, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data"),
        Output(ids.STORE_VARIABLE_ARRAYS, "data", allow_duplicate=True),
        Input({"type": "variable-card", "id": ALL}, "n_clicks"),
        Input({"type": "variable-remove", "id": ALL}, "n_clicks"),
        *EDITOR_STATES,
        State(ids.STORE_VARIABLES, "data"),
        State(ids.STORE_ACTIVE_VARIABLE, "data"),
        State(ids.STORE_VARIABLE_DRAFTS, "data"),
        State(ids.STORE_VARIABLE_VALUES, "data"),
        State(ids.STORE_VARIABLE_ARRAYS, "data"),
        State(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data"),
        prevent_initial_call=True,
    )
    def mutate(_open, _remove, f_vals, f_ids, c_vals, c_ids, b_vals, b_ids, rm_ids,
               data, active, drafts, values, arrays, array_drafts):
        trig = ctx.triggered_id
        if not trig or not ctx.triggered[0].get("value"):
            return (no_update,) * 6
        data = data or EMPTY
        states = (f_vals, f_ids, c_vals, c_ids, b_vals, b_ids)
        captured = _capture(drafts, active, states)
        # The outgoing variable's row structure is captured alongside its values,
        # so an unsaved add/remove survives switching variables exactly as a typed
        # value does.
        captured_arrays = _capture_arrays(array_drafts, arrays, active, rm_ids)

        if isinstance(trig, dict) and trig.get("type") == "variable-card":
            clicked = trig["id"]
            new_active = no_update if clicked == active else clicked
            return (no_update, new_active, _write(captured, drafts), no_update,
                    _write(captured_arrays, array_drafts), no_update)

        if isinstance(trig, dict) and trig.get("type") == "variable-remove":
            iid = trig["id"]
            new_data, new_active = model.remove(data, iid, active)
            # Every trace of the deleted instance_id goes: its committed values and
            # draft, and its committed and draft row structure.
            return (new_data,
                    no_update if new_active == active else new_active,
                    _write(model.drop_entry(captured, iid), drafts),
                    _write(model.drop_entry(values, iid), values),
                    _write(model.drop_entry(captured_arrays, iid), array_drafts),
                    _write(model.drop_entry(arrays, iid), arrays))

        return (no_update,) * 6

    # Drag-and-drop reorder (assets/reorder.js), same mechanism as the People
    # list's reorder_people: the browser reports the new instance_id order on
    # drop, and this callback applies it to the variables list.
    # Committed values and drafts are keyed by instance_id, never by list
    # position, so reordering carries both along untouched — this callback
    # deliberately doesn't write either store (and doesn't capture: reordering
    # changes list order only, and the open editor isn't re-rendered by it).
    @app.callback(
        Output(ids.STORE_VARIABLES, "data", allow_duplicate=True),
        Input(ids.STORE_VARIABLES_REORDER, "data"),
        State(ids.STORE_VARIABLES, "data"),
        prevent_initial_call=True,
    )
    def reorder_variables(reorder, data):
        order = (reorder or {}).get("order") or []
        if not order:
            return no_update
        return model.apply_order(data or EMPTY, order)

    # ---- Save: the ONLY editor action that writes the committed values, and it
    # writes exactly one instance_id — every other variable's committed values and
    # drafts are left as they are. The whole mounted form is committed as-is:
    # incomplete variable metadata still saves (no completeness gate here).
    # The committed variable's draft is dropped, so it is no longer dirty and the
    # next render resolves straight to what was just committed. No re-render is
    # forced: the on-screen controls already show these values.
    @app.callback(
        Output(ids.STORE_VARIABLE_VALUES, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_ARRAYS, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data", allow_duplicate=True),
        Input(ids.SAVE_VARIABLE_BTN, "n_clicks"),
        *EDITOR_STATES,
        State(ids.STORE_ACTIVE_VARIABLE, "data"),
        State(ids.STORE_VARIABLE_VALUES, "data"),
        State(ids.STORE_VARIABLE_DRAFTS, "data"),
        State(ids.STORE_VARIABLE_ARRAYS, "data"),
        State(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data"),
        prevent_initial_call=True,
    )
    def save_variable(n_clicks, f_vals, f_ids, c_vals, c_ids, b_vals, b_ids, rm_ids,
                      active, values, drafts, arrays, array_drafts):
        # The button is re-created with every editor render (n_clicks -> 0) and
        # Dash fires the Input on that reset too — hence the truthy guard.
        if not n_clicks or active is None:
            return (no_update,) * 4
        states = (f_vals, f_ids, c_vals, c_ids, b_vals, b_ids)
        mounted = _snapshot(states, active)
        if mounted is None and (drafts or {}).get(active) is None:
            # Editor not mounted and this variable has no draft: nothing to commit.
            return (no_update,) * 4
        mounted_rows = model.rows_from_snapshot(rm_ids, active)
        committed_values, structure = _commit_one(active, values, drafts, arrays,
                                                   array_drafts, mounted, mounted_rows)
        # Arrays that aren't mounted (structure falsy) keep their recorded entry
        # rather than being silently dropped.
        new_arrays = (model.set_entry(arrays, active, structure) if structure
                      else (arrays or {}))
        return (_write(model.set_entry(values, active, committed_values), values),
                _write(model.drop_entry(drafts, active), drafts),
                _write(new_arrays, arrays),
                _write(model.drop_entry(array_drafts, active), array_drafts))

    # ---- "Discard changes" (id DISCARD_VARIABLE_BTN): REVERT the open variable
    # to its last committed state. Its unsaved draft is dropped and the editor is
    # re-rendered ONCE from that variable's committed values — falling back to the
    # descriptor defaults when it has never been saved. The variable is not
    # deleted, variable-values-store is not written, and no other variable's
    # values/drafts — and no other tab — are touched.
    #
    # Why this needs the `revision`: dropping the draft entry alone changed
    # nothing on screen. The editor's leaf values live in mounted DMC components,
    # and returning a structurally identical tree lets React reconcile them in
    # place, so every control kept the internal state the user had typed — the
    # re-render was invisible. `revision` changes the content wrapper's React key
    # (see view.editor_body), which unmounts those controls and mounts fresh ones
    # built from the committed values. It's a wall-clock-based value precisely so
    # it can never collide with the key currently mounted: the button is re-created
    # by each editor render, so its n_clicks resets to 0 and could not serve as a
    # monotonic revision.
    #
    # Deliberately NO editor State here: snapshotting the mounted fields would
    # capture the very edits being discarded and write them straight back into the
    # draft. This is also why the capture-on-select/leave callbacks can't do the
    # revert — they exist to preserve typed values, this one exists to drop them.
    #
    # This is the second writer of the editor's children (the selection renderer
    # above is the first): a revert has to repaint the same active variable, which
    # a selection-driven callback can't be made to do without a fake selection
    # change. The two can't collide — they're driven by different triggers and
    # each renders the same `view.editor_body`.
    @app.callback(
        Output(ids.STORE_VARIABLE_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data", allow_duplicate=True),
        Output(ids.VARIABLES_EDITOR, "children", allow_duplicate=True),
        Input(ids.DISCARD_VARIABLE_BTN, "n_clicks"),
        State(ids.STORE_ACTIVE_VARIABLE, "data"),
        State(ids.STORE_VARIABLES, "data"),
        State(ids.STORE_PEOPLE, "data"),
        State(ids.STORE_VARIABLE_VALUES, "data"),
        State(ids.STORE_VARIABLE_DRAFTS, "data"),
        State(ids.STORE_VARIABLE_ARRAYS, "data"),
        State(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data"),
        prevent_initial_call=True,
    )
    def discard_variable(n_clicks, active, data, people_data, values, drafts, arrays,
                         array_drafts):
        # The button is re-created by every editor render (n_clicks -> 0) and Dash
        # fires the Input on that reset too — hence the truthy guard.
        if not n_clicks or active is None:
            return no_update, no_update, no_update
        # Only THIS instance_id's draft goes; every other variable's draft (and
        # every committed value, including this variable's) is left alone.
        reverted = model.drop_entry(drafts, active)
        # Its working ROW STRUCTURE goes with it, so rows added since the last
        # Save disappear and rows removed since then come back — the committed
        # structure (and, with none, the value-derived fallback) takes over again.
        reverted_arrays = model.drop_entry(array_drafts, active)
        people = (people_data or {}).get("people", [])
        # Always re-render, even when this variable had no draft yet: typing
        # doesn't write the draft store, so the discarded edits may exist only in
        # the mounted controls. `revision` forces those controls to be replaced.
        editor = view.editor_body(data or EMPTY, active, people, values, reverted,
                                  arrays=model.resolve_arrays(reverted_arrays, arrays,
                                                              active),
                                  revision=time.monotonic_ns())
        return _write(reverted, drafts), _write(reverted_arrays, array_drafts), editor

    # ---- Clear (id CLEAR_VARIABLE_BTN): reset the open variable's WORKING form
    # to the pristine state of a newly added variable of its type — an
    # uncommitted editing operation, never a revert-to-committed (that's
    # Discard's job) and never a delete. The variable stays selected,
    # variable-values-store is not written, and no other variable is touched.
    #
    # `descriptor_index.pristine_state` walks the type's descriptor to build an
    # EXPLICIT blank value for every leaf it defines (including row 0 of every
    # repeatable array's item template) — a plain `{}` draft would leave any
    # already-committed value showing through (the draft is a sparse overlay),
    # so every leaf the type could carry has to be named here. Intentional
    # new-variable defaults (e.g. `reporting_method`) are layered back on top
    # from the type's own `defaults`, matching what "Add variable" seeds. Each
    # array path is pinned to a single blank starter row in the array draft, so
    # an already-committed variable's extra rows can't reappear (a bare `{}`
    # array entry alone isn't enough — the form engine would still infer extra
    # rows from any leftover higher-index keys in the committed values).
    #
    # Same forced-remount reasoning as Discard: dropping/replacing the draft
    # alone doesn't change what a mounted DMC control is showing, so this writes
    # VARIABLES_EDITOR.children directly with a fresh `revision`.
    @app.callback(
        Output(ids.STORE_VARIABLE_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data", allow_duplicate=True),
        Output(ids.VARIABLES_EDITOR, "children", allow_duplicate=True),
        Input(ids.CLEAR_VARIABLE_BTN, "n_clicks"),
        State(ids.STORE_ACTIVE_VARIABLE, "data"),
        State(ids.STORE_VARIABLES, "data"),
        State(ids.STORE_PEOPLE, "data"),
        State(ids.STORE_VARIABLE_VALUES, "data"),
        State(ids.STORE_VARIABLE_DRAFTS, "data"),
        State(ids.STORE_VARIABLE_ARRAYS, "data"),
        State(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data"),
        prevent_initial_call=True,
    )
    def clear_variable(n_clicks, active, data, people_data, values, drafts, arrays,
                       array_drafts):
        if not n_clicks or active is None:
            return no_update, no_update, no_update
        v = model.find((data or EMPTY).get("variables", []), active)
        if v is None:
            return no_update, no_update, no_update
        vtype = variable_type(v["xsi_type"])
        blank, array_paths = descriptor_index.pristine_state(v["xsi_type"])
        blank_values = {**blank, **((vtype or {}).get("defaults") or {})}
        blank_arrays = {path: {"row_ids": [0], "next_seq": 1} for path in array_paths}
        new_drafts = model.set_entry(drafts, active, blank_values)
        new_array_drafts = model.set_entry(array_drafts, active, blank_arrays)
        people = (people_data or {}).get("people", [])
        editor = view.editor_body(data or EMPTY, active, people, values, new_drafts,
                                  arrays=model.resolve_arrays(new_array_drafts, arrays,
                                                              active),
                                  revision=time.monotonic_ns())
        return _write(new_drafts, drafts), _write(new_array_drafts, array_drafts), editor

    # ---- Leaving the tab via an ORDINARY top tab click unmounts the whole
    # editor, so capture on the way out — into the ACTIVE variable's draft only,
    # never committed. Returning to Variables then re-renders from that draft.
    # (The header's "Save & continue" is handled by `save_and_continue` below,
    # which captures AND commits in one ordered transaction — it deliberately
    # does NOT also trigger this draft-only capture, so the two can't race.)
    # This is the app shell's own tab-click Input; the click that switches
    # sections still sees the editor's live values here, and when the tab isn't
    # mounted every editor State is empty and this no-ops.
    @app.callback(
        Output(ids.STORE_VARIABLE_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data", allow_duplicate=True),
        Input(ids.section_tab(ALL), "n_clicks"),
        *EDITOR_STATES,
        State(ids.STORE_ACTIVE_VARIABLE, "data"),
        State(ids.STORE_VARIABLE_DRAFTS, "data"),
        State(ids.STORE_VARIABLE_ARRAYS, "data"),
        State(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data"),
        prevent_initial_call=True,
    )
    def capture_on_leave(_tabs, f_vals, f_ids, c_vals, c_ids, b_vals,
                         b_ids, rm_ids, active, drafts, arrays, array_drafts):
        if not ctx.triggered[0].get("value"):
            return no_update, no_update
        states = (f_vals, f_ids, c_vals, c_ids, b_vals, b_ids)
        return (_write(_capture(drafts, active, states), drafts),
                _write(_capture_arrays(array_drafts, arrays, active, rm_ids),
                       array_drafts))

    # ---- Header "Save & continue": commit EVERY variable that has anything
    # drafted — the currently mounted (active) one plus every other existing
    # variable's already-captured draft — then signal the next section, all as
    # one ordered transaction so navigation can never race the commit or
    # resurrect a draft this same click just cleared.
    #
    # Guarded on STORE_ACTIVE_SECTION so this only acts while Variables is the
    # section actually on screen: the header button is a single shared Input
    # firing this callback (and Investigators'/Citation's/Special's own) on
    # every click regardless of which tab is open.
    #
    # Each dirty variable is committed with the SAME `_commit_one` arithmetic
    # `save_variable` uses — `mounted`/`mounted_rows` are only non-None for the
    # ACTIVE variable (the only one with anything actually on screen); every
    # other dirty variable's already-captured draft alone is what gets
    # committed, exactly as leaving the tab and coming back to Save would do.
    # An empty variables list (or nothing drafted at all) is a valid no-op
    # save — Save & continue still navigates. Variables has no Save validation/
    # notification system (see save_variable); this doesn't invent one either.
    #
    # Writes STORE_VARIABLES_CONTINUE rather than STORE_ACTIVE_SECTION directly
    # — app.py's `navigate` is STORE_ACTIVE_SECTION's sole writer and reacts to
    # this store; see ids.py for why (making STORE_ACTIVE_SECTION itself a
    # multi-writer output merges every editable section's otherwise-independent
    # duplicate-output group into one, which breaks Dash's client-side
    # dependency validation at load).
    @app.callback(
        Output(ids.STORE_VARIABLE_VALUES, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_ARRAYS, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLES_CONTINUE, "data"),
        Input(ids.HEADER_CONTINUE_BTN, "n_clicks"),
        *EDITOR_STATES,
        State(ids.STORE_VARIABLES, "data"),
        State(ids.STORE_VARIABLE_VALUES, "data"),
        State(ids.STORE_VARIABLE_DRAFTS, "data"),
        State(ids.STORE_VARIABLE_ARRAYS, "data"),
        State(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data"),
        State(ids.STORE_ACTIVE_VARIABLE, "data"),
        State(ids.STORE_ACTIVE_SECTION, "data"),
        prevent_initial_call=True,
    )
    def save_and_continue(n_clicks, f_vals, f_ids, c_vals, c_ids, b_vals, b_ids, rm_ids,
                          data, values, drafts, arrays, array_drafts, active,
                          active_section):
        idle = (no_update,) * 5
        if not n_clicks or active_section != "variables":
            return idle
        _prev, nxt = adjacent_sections("variables")
        signal = continue_payload(nxt, n_clicks) or no_update
        data = data or EMPTY
        states = (f_vals, f_ids, c_vals, c_ids, b_vals, b_ids)
        # Fold the currently open variable's on-screen edits into ITS draft
        # first — the same capture leaving the tab performs — so it's included
        # below alongside every OTHER variable's already-captured draft.
        captured_drafts = _capture(drafts, active, states)
        captured_array_drafts = _capture_arrays(array_drafts, arrays, active, rm_ids)

        existing_ids = {v["instance_id"] for v in data.get("variables", [])}
        dirty_ids = ({iid for iid in captured_drafts if iid in existing_ids}
                     | {iid for iid in captured_array_drafts if iid in existing_ids})
        if not dirty_ids:
            # A valid no-op save (nothing drafted, or no variables at all) —
            # still signal so the header navigates.
            return no_update, no_update, no_update, no_update, signal

        new_values = dict(values or {})
        new_arrays = dict(arrays or {})
        for iid in dirty_ids:
            # Only the ACTIVE variable has anything actually mounted right now.
            mounted = _snapshot(states, active) if iid == active else None
            mounted_rows = model.rows_from_snapshot(rm_ids, active) if iid == active else {}
            committed_values, structure = _commit_one(
                iid, values, captured_drafts, arrays, captured_array_drafts,
                mounted, mounted_rows)
            new_values[iid] = committed_values
            if structure:
                new_arrays[iid] = structure

        final_drafts = {oid: v for oid, v in captured_drafts.items() if oid not in dirty_ids}
        final_array_drafts = {oid: v for oid, v in captured_array_drafts.items()
                              if oid not in dirty_ids}
        return (_write(new_values, values), _write(final_drafts, drafts),
                _write(new_arrays, arrays), _write(final_array_drafts, array_drafts),
                signal)

    # Conditional visibility: branch selects toggle every `when`-gated wrapper.
    #
    # The `when` for each `var-cond` key is resolved from the ACTIVE variable's
    # own xsi_type via `descriptor_index.conditions` (feature-local, keyed by
    # type), a pure walk of that type's static descriptor — never from render-time
    # state. `descriptor_index.condition_for` also resolves a row-scoped
    # array-item key (f"{path}.{row}.{child_path}") through the row template, so
    # a condition inside a repeatable row works for any stable row id without
    # depending on which rows rendered before. A key the descriptor doesn't gate
    # (including when the active xsi_type can't be resolved) stays visible, as it
    # always has.
    @app.callback(
        Output(ids.cond_id("var", ALL, instance_id=ALL), "style"),
        Input(ids.branch_id("var", ALL, instance_id=ALL), "value"),
        State(ids.branch_id("var", ALL, instance_id=ALL), "id"),
        State(ids.cond_id("var", ALL, instance_id=ALL), "id"),
        State(ids.STORE_ACTIVE_VARIABLE, "data"),
        State(ids.STORE_VARIABLES, "data"),
        prevent_initial_call=True,
    )
    def toggle_visibility(branch_values, branch_ids, cond_ids, active_id, variables_data):
        get_map = {bid["path"]: val for bid, val in zip(branch_ids, branch_values)}
        v = model.find((variables_data or {}).get("variables", []), active_id) if active_id else None
        by_type = descriptor_index.conditions(v["xsi_type"]) if v else {}
        styles = []
        for cid in cond_ids:
            cond = descriptor_index.condition_for(by_type, cid["key"])
            visible = evaluate_condition(cond, get_map.get) if cond else True
            styles.append({} if visible else {"display": "none"})
        return styles

    # Repeatable arrays: add appends a row, remove drops it (existing rows kept).
    #
    # The array-item descriptor for `path` is resolved from the ACTIVE
    # variable's own xsi_type via `descriptor_index` (feature-local, keyed by
    # type), a pure walk of that type's static descriptor. If the active
    # variable can't be resolved (removed mid-flight) or `descriptor_index` has
    # no entry for (xsi_type, path) there is nothing to build a correct row
    # from, so the rows are left exactly as they are.
    @app.callback(
        Output(ids.array_rows_id("var", MATCH, instance_id=MATCH), "children"),
        Input(ids.array_add_id("var", MATCH, instance_id=MATCH), "n_clicks"),
        Input(ids.array_remove_id("var", MATCH, ALL, instance_id=MATCH), "n_clicks"),
        State(ids.array_rows_id("var", MATCH, instance_id=MATCH), "children"),
        State(ids.array_rows_id("var", MATCH, instance_id=MATCH), "id"),
        State(ids.array_remove_id("var", MATCH, ALL, instance_id=MATCH), "id"),
        State(ids.STORE_PEOPLE, "data"),
        State(ids.STORE_ACTIVE_VARIABLE, "data"),
        State(ids.STORE_VARIABLES, "data"),
        # The row structure in force, so the new row's id comes from the recorded
        # `next_seq` when that is ahead of the rows on screen — `capture_array_edit`
        # below reads the SAME pre-click state through the SAME `model.next_row_id`
        # rule, so the two agree on the id without communicating.
        State(ids.STORE_VARIABLE_ARRAYS, "data"),
        State(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data"),
        prevent_initial_call=True,
    )
    def array_edit(_add, rm_clicks, children, rows_id, rm_ids, people_data,
                    active_id, variables_data, arrays, array_drafts):
        path = rows_id["path"]
        children = children or []
        trig = ctx.triggered_id
        if isinstance(trig, dict) and trig.get("type") == "var-array-add":
            if not ctx.triggered[0].get("value"):
                return no_update
            entry = model.resolve_arrays(array_drafts, arrays, active_id).get(path)
            nxt = model.next_row_id([rid["row"] for rid in rm_ids], entry)
            people = (people_data or {}).get("people", [])

            v = model.find((variables_data or {}).get("variables", []), active_id) if active_id else None
            resolved_item = descriptor_index.array_item(v["xsi_type"], path) if v else None
            if resolved_item is None:
                reason = "no active variable resolved" if v is None else f"no array_item for xsi_type={v['xsi_type']!r}"
                print(f"[variables.array_edit] no item descriptor for path={path!r} "
                      f"(active_id={active_id!r}): {reason}", file=sys.stderr)
                return no_update
            # persist=False, like every other leaf this tab builds: the values
            # live in variable-values-store / variable-drafts-store, not in DMC's
            # browser-side session persistence.
            row = build_array_row(path, nxt, {}, people, item=resolved_item,
                                  instance_id=active_id, persist=False)
            return children + [row]
        if isinstance(trig, dict) and trig.get("type") == "var-array-remove":
            if not any(n for n in (rm_clicks or [])):
                return no_update
            row = trig["row"]
            return model.drop_row(children, rm_ids, row)
        return no_update

    # ...and this half records the same row change as STATE, for the ACTIVE
    # variable only. A row edit is a structural event, so it captures the form
    # into that variable's working draft — values first, then the new structure —
    # which is what lets an empty added row (and a removal) survive switching
    # variables and leaving the tab. Only the DRAFT stores are written: the
    # committed values and committed structure stay untouched until Save, so
    # Discard can put a removed row and its values back.
    # It fires on the same click as `array_edit` and reads the SAME pre-patch DOM,
    # so both derive the new row's id from `model.next_row_id` on identical input.
    @app.callback(
        Output(ids.STORE_VARIABLE_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data", allow_duplicate=True),
        Input(ids.array_add_id("var", ALL, instance_id=ALL), "n_clicks"),
        Input(ids.array_remove_id("var", ALL, ALL, instance_id=ALL), "n_clicks"),
        *EDITOR_STATES,
        State(ids.STORE_ACTIVE_VARIABLE, "data"),
        State(ids.STORE_VARIABLE_VALUES, "data"),
        State(ids.STORE_VARIABLE_DRAFTS, "data"),
        State(ids.STORE_VARIABLE_ARRAYS, "data"),
        State(ids.STORE_VARIABLE_ARRAY_DRAFTS, "data"),
        prevent_initial_call=True,
    )
    def capture_array_edit(_adds, _removes, f_vals, f_ids, c_vals, c_ids, b_vals,
                           b_ids, rm_ids, active, values, drafts, arrays,
                           array_drafts):
        trig = ctx.triggered_id
        # Guards the synthetic n_clicks=0 firing every re-render produces, and any
        # id that doesn't belong to the variable currently open.
        if not isinstance(trig, dict) or not ctx.triggered[0].get("value"):
            return no_update, no_update
        if active is None or trig.get("instance_id") != active:
            return no_update, no_update
        path = trig["path"]
        states = (f_vals, f_ids, c_vals, c_ids, b_vals, b_ids)
        mounted = _snapshot(states, active)
        captured = {**_logical_values(values, drafts, active), **(mounted or {})}
        # Every array's structure as it is right now, over whatever was recorded
        # before (paths whose rows aren't mounted keep their recorded entry).
        structure = model.merge_rows(model.resolve_arrays(array_drafts, arrays, active),
                                     model.rows_from_snapshot(rm_ids, active))
        entry = structure.get(path) or {"row_ids": [], "next_seq": 0}
        row_ids = list(entry["row_ids"])

        if trig.get("type") == "var-array-add":
            nxt = model.next_row_id(row_ids, entry)
            structure = model.set_rows(structure, path, row_ids + [nxt], nxt + 1)
        else:
            row = trig["row"]
            # Capture WITHOUT the row being removed, so the snapshot can't
            # resurrect the values that are going away — and `next_seq` is kept,
            # so its id is retired rather than handed out again.
            captured = model.drop_row_values(captured, path, row)
            structure = model.set_rows(structure, path,
                                       [r for r in row_ids if r != row],
                                       entry["next_seq"])
        return (_write(model.set_entry(drafts, active, captured), drafts),
                _write(model.set_entry(array_drafts, active, structure), array_drafts))

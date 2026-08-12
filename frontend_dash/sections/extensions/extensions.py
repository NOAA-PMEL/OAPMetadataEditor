"""Special Sections tab: optional v4.9 modules (biological observations,
physiological response studies, mCDR field trials, model output, sediment
studies).

A single-record, descriptor-driven form. `SPECIAL_SECTIONS_DESCRIPTOR` renders
under the "special" id namespace so its pattern-matching ids never cross-fire
with the other descriptor-driven tabs. `layout()` mounts an empty
`#special-content` grid and `render_content` fills it on mount, which is what
lets that callback read the stores as State rather than Input.

State model (leaves render with `persist=False`, so no browser-cached value can
resurrect discarded or pre-import data):

  special-values-store          COMMITTED values (Save, or a successful import).
  special-draft-store           UNCOMMITTED working values. None = no draft;
                                {} = a real blank draft that wins field by field.
  extensions-arrays-store       COMMITTED repeatable-row structure.
  extensions-arrays-draft-store UNCOMMITTED row structure (None = no draft).

Typing triggers no callback. Every event that rebuilds or unmounts the form
(adding or removing a row, leaving the tab, Save) snapshots the mounted fields
into the draft first. An ordinary tab click captures the draft only; Save is what
commits. "Save & continue" commits and clears both drafts before signalling
navigation, as one ordered transaction, so navigation cannot race the commit.

Row structure is explicit because `app.py`'s `render_section` rebuilds this tab
from scratch on every switch. Row ids are monotonic per array and never reused:
`next_seq` only moves forward, so removing a middle row cannot shift another
row's values onto it or resurrect a deleted one.

The client never emits or validates XML.
"""

import time

from dash import ALL, Input, Output, State, ctx, html, no_update

from descriptors.special_sections import SPECIAL_SECTIONS_DESCRIPTOR
from shared import ids
from shared.components import section_header, section_nav_card
from shared.descriptor_index import array_items
from shared.form_engine import build_array_row, form_action_footer, render_editor_body
from state import adjacent_sections, continue_payload

from . import model

# This tab's array-path -> item descriptor lookup (biological_subjects,
# field_trial.permits), derived once from the static descriptor. Not a
# render-time global: a row builds the same way whatever has rendered before it.
ARRAY_ITEMS = array_items(SPECIAL_SECTIONS_DESCRIPTOR)

INTRO = (
    "Optional metadata for specialized studies: biological observations, "
    "physiological response experiments, mCDR field trials, and model output. "
    "Fill in only the sections relevant to this dataset."
)

# The live form, as pattern-matching State. Ordinary leaves carry `value`,
# checkboxes carry `checked` (hence their own `special-check` id type, which the
# form engine emits only for persist=False callers), and every repeatable row's
# remove-button id carries its array path plus row id, which is how the row
# STRUCTURE is read back. When the tab isn't mounted every pattern resolves to an
# empty list, which `model.values_from_snapshot` reports as None: nothing to
# capture.
_S_VALUES = [
    State(ids.field_id("special", ALL), "value"),
    State(ids.field_id("special", ALL), "id"),
    State(ids.check_id("special", ALL), "checked"),
    State(ids.check_id("special", ALL), "id"),
]
# Every mounted row's remove-button id: {"path": …, "row": …}, in DOM order.
_S_ROWS = State(ids.array_remove_id("special", ALL, ALL), "id")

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
            section_header("Special Sections", INTRO),
            # The render target is the EXISTING workspace grid, not a new wrapper
            # around it: `.shell-main__inner` -> `.workspace-split` -> rail/pane
            # is a height chain (see those rules in assets/styles.css), and an
            # extra div in the middle collapses it, so `.editor-scroll` stops
            # being a bounded scroll box and scrollspy.js's `scrollTo` does
            # nothing. `citation-workspace` scopes the compact card sizing to this
            # tab; Investigators and Variables keep their default density.
            html.Div(id=ids.SPECIAL_CONTENT, className="workspace-split citation-workspace"),
        ],
    )


# ---------------------------------------------------------------------------
# The form: one builder shared by the render, clear and discard callbacks, so
# all three produce an identical tree (only `revision` differs).
# ---------------------------------------------------------------------------
def _footer():
    """The shared Save / Discard changes / Clear action footer."""
    return form_action_footer(
        save_id=ids.SAVE_SPECIAL_BTN,
        discard_id=ids.DISCARD_SPECIAL_BTN,
        clear_id=ids.CLEAR_SPECIAL_BTN,
    )


def _form(values: dict, arrays: dict | None, revision=None):
    """The grid's two children (left rail + editor pane) for `values` and row
    structure `arrays`.

    `persist=False`: this tab owns its values in special-values-store and
    special-draft-store, so DMC's browser-side session persistence must not cache
    and later resurrect them.

    `revision` becomes part of the editor pane's React key. A structurally
    identical tree is reconciled in place, leaving every mounted DMC input
    holding what the user typed, so the repaint would be invisible; a new
    `revision` changes the key and forces fresh controls built from `values`.
    Only Clear and Discard pass one. The key rides on the existing
    `.editor-pane` element, so the height chain and component hierarchy are
    unchanged.
    """
    cards, steps = render_editor_body(
        SPECIAL_SECTIONS_DESCRIPTOR, values, [], ns="special", array_state=arrays, persist=False
    )
    # Pre-highlight the first section on load; scrollspy.js moves the highlight as
    # the user clicks a step or scrolls the form.
    if steps:
        steps[0].children.className = "stepcard is-active"

    nav = section_nav_card(steps, title="Sections", subtitle="Jump to a section")
    left = html.Div([nav], className="left-rail", key="special-rail")
    # All cards stack in one internally-scrolling column, the same shell the
    # other editors mount, so the shared scroll-spy JS drives it unchanged.
    right = html.Div(
        html.Div(cards + [_footer()], className="editor-scroll"),
        className="editor-pane",
        key="special-pane" if revision is None else f"special-pane-{revision}",
    )
    return [left, right]


def register_callbacks(app):
    # Fills the workspace grid once per tab mount. The trigger is that grid's own
    # `id` prop, which fires on mount and never changes, so every store is read as
    # State. None of them may be an Input: an add/remove or a capture writes the
    # drafts, and an Input would rebuild this whole subtree on every row change,
    # dropping focus and racing `array_edit`'s own output on a descendant of it.
    # Values resolve draft -> committed -> descriptor default, row structure the
    # same way. Returns the rail + pane; the grid element comes from `layout()`.
    @app.callback(
        Output(ids.SPECIAL_CONTENT, "children"),
        Input(ids.SPECIAL_CONTENT, "id"),
        State(ids.STORE_SPECIAL_DRAFT, "data"),
        State(ids.STORE_SPECIAL_VALUES, "data"),
        State(ids.STORE_EXTENSIONS_ARRAYS_DRAFT, "data"),
        State(ids.STORE_EXTENSIONS_ARRAYS, "data"),
    )
    def render_content(_mounted, draft, values, arrays_draft, arrays):
        return _form(
            model.logical_values(draft, values), model.logical_arrays(arrays_draft, arrays)
        )

    # Repeatable arrays: add appends a row, remove drops it, existing rows kept.
    # This half only patches the rows in place. The new row's id comes from the
    # LOGICAL structure's monotonic `next_seq` (floored above the rows on screen
    # for an array with no recorded entry yet) via `model.next_row_id`;
    # `capture_array_edit` below applies the same rule to the same pre-click
    # state, so the two agree on the id without communicating.
    #
    # ALL rather than MATCH on the path keeps scope effectively narrow: every
    # array except the triggering one is returned `no_update`, so untouched
    # arrays are not re-rendered.
    @app.callback(
        Output({"type": "special-array-rows", "path": ALL}, "children"),
        Input({"type": "special-array-add", "path": ALL}, "n_clicks"),
        Input({"type": "special-array-remove", "path": ALL, "row": ALL}, "n_clicks"),
        State({"type": "special-array-rows", "path": ALL}, "children"),
        State({"type": "special-array-rows", "path": ALL}, "id"),
        State({"type": "special-array-remove", "path": ALL, "row": ALL}, "id"),
        State(ids.STORE_EXTENSIONS_ARRAYS_DRAFT, "data"),
        State(ids.STORE_EXTENSIONS_ARRAYS, "data"),
        prevent_initial_call=True,
    )
    def array_edit(_add, rm_clicks, all_children, rows_ids, rm_ids, arrays_draft, arrays):
        trig = ctx.triggered_id
        if not isinstance(trig, dict):
            return [no_update] * len(rows_ids)
        if not ctx.triggered[0].get("value"):
            return [no_update] * len(rows_ids)

        path = trig.get("path")
        # Which of the ALL-matched rows containers this trigger belongs to.
        target = next((i for i, rid in enumerate(rows_ids) if rid["path"] == path), None)
        if target is None:
            return [no_update] * len(rows_ids)

        children = list(all_children[target] or [])
        # The remove buttons belonging to THIS array, in render order. The rows
        # container's children line up with them one-for-one.
        path_rm_ids = [rid for rid in rm_ids if rid["path"] == path]

        if trig.get("type") == "special-array-add":
            item = ARRAY_ITEMS.get(path)
            if item is None:
                return [no_update] * len(rows_ids)
            entry = model.entry_for(model.logical_arrays(arrays_draft, arrays), path)
            new_id = model.next_row_id(entry, [rid["row"] for rid in path_rm_ids])
            # Empty people list: this descriptor has no personSelect leaves.
            # persist=False like every other leaf here, so the values live in the
            # tab's stores rather than DMC's browser-side session persistence.
            children = children + [
                build_array_row(path, new_id, {}, [], ns="special", item=item, persist=False)
            ]
        elif trig.get("type") == "special-array-remove":
            row = trig["row"]
            children = [c for c, rid in zip(children, path_rm_ids) if rid["row"] != row]
        else:
            return [no_update] * len(rows_ids)

        out = [no_update] * len(rows_ids)
        out[target] = children
        return out

    # ...and this half records the same row change as STATE. A row edit is a
    # structural event, so it captures the form into the working draft (values
    # first, then the new structure), which is what lets an empty added row, and a
    # removal, survive navigation. Only the DRAFT stores are written: the
    # committed document and its committed structure stay untouched until Save, so
    # Discard can put a removed row and its committed values back. It fires on the
    # same click as `array_edit` and reads the SAME pre-patch DOM, so both derive
    # the new row's id from `model.next_row_id` on identical input.
    @app.callback(
        Output(ids.STORE_SPECIAL_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_EXTENSIONS_ARRAYS_DRAFT, "data", allow_duplicate=True),
        Input({"type": "special-array-add", "path": ALL}, "n_clicks"),
        Input({"type": "special-array-remove", "path": ALL, "row": ALL}, "n_clicks"),
        *EDITOR_STATES,
        State(ids.STORE_SPECIAL_DRAFT, "data"),
        State(ids.STORE_SPECIAL_VALUES, "data"),
        State(ids.STORE_EXTENSIONS_ARRAYS_DRAFT, "data"),
        State(ids.STORE_EXTENSIONS_ARRAYS, "data"),
        prevent_initial_call=True,
    )
    def capture_array_edit(
        _adds,
        _removes,
        f_vals,
        f_ids,
        c_vals,
        c_ids,
        rm_ids,
        draft,
        committed,
        arrays_draft,
        arrays,
    ):
        trig = ctx.triggered_id
        # Guards the synthetic n_clicks=0 firing a remounted button produces.
        if not isinstance(trig, dict) or not ctx.triggered[0].get("value"):
            return no_update, no_update
        path = trig["path"]
        mounted = model.values_from_snapshot(f_vals, f_ids, c_vals, c_ids)
        captured = model.capture(model.logical_values(draft, committed), mounted)
        # Every array's structure as it is right now, over whatever was recorded
        # before (paths whose rows aren't mounted keep their recorded entry, and
        # `next_seq` only moves forward).
        structure = model.merge_rows(
            model.logical_arrays(arrays_draft, arrays), model.rows_from_snapshot(rm_ids)
        )
        entry = model.entry_for(structure, path)
        row_ids = list(entry["row_ids"])

        if trig.get("type") == "special-array-add":
            nxt = model.next_row_id(entry, row_ids)
            structure = model.set_rows(structure, path, row_ids + [nxt], nxt + 1)
        else:
            row = trig["row"]
            # Capture WITHOUT the row being removed, so the snapshot can't
            # resurrect the values that are going away. `next_seq` is kept, so the
            # removed row's id is retired rather than handed out again.
            captured = model.drop_row_values(captured, path, row)
            structure = model.set_rows(
                structure, path, [r for r in row_ids if r != row], entry["next_seq"]
            )
        return _write(captured, draft), _write(structure, arrays_draft)

    def _capture_commit(
        f_vals, f_ids, c_vals, c_ids, rm_ids, draft, committed, arrays_draft, arrays
    ):
        """The complete working form as Save would commit it: mounted values laid
        over whatever is currently in force, plus the exact row structure on
        screen, with rows absent from an EXPLICIT entry pruned so their stale
        committed values go too. None when nothing is mounted (nothing to
        commit). Shared by `save_special` and the header's `save_and_continue`
        so both apply identical state arithmetic.
        """
        mounted = model.values_from_snapshot(f_vals, f_ids, c_vals, c_ids)
        if mounted is None:
            return None
        values = model.capture(model.logical_values(draft, committed), mounted)
        structure = model.merge_rows(
            model.logical_arrays(arrays_draft, arrays), model.rows_from_snapshot(rm_ids)
        )
        values = model.prune_values(values, structure)
        return values, structure

    # ---- Save: the only action that writes the committed document, besides the
    # header's `save_and_continue`, which applies identical arithmetic. It commits
    # the complete working form (mounted values over whatever was in force) plus
    # the exact row structure on screen, so rows the user removed are gone from
    # the committed state rather than lingering. Incomplete metadata still saves;
    # nothing here validates or blocks. Both drafts are cleared, leaving the form
    # clean, and no other tab's state is touched. Nothing navigates and no
    # re-render is forced: the on-screen controls already show these values.
    @app.callback(
        Output(ids.STORE_SPECIAL_VALUES, "data", allow_duplicate=True),
        Output(ids.STORE_EXTENSIONS_ARRAYS, "data", allow_duplicate=True),
        Output(ids.STORE_SPECIAL_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_EXTENSIONS_ARRAYS_DRAFT, "data", allow_duplicate=True),
        Input(ids.SAVE_SPECIAL_BTN, "n_clicks"),
        *EDITOR_STATES,
        State(ids.STORE_SPECIAL_DRAFT, "data"),
        State(ids.STORE_SPECIAL_VALUES, "data"),
        State(ids.STORE_EXTENSIONS_ARRAYS_DRAFT, "data"),
        State(ids.STORE_EXTENSIONS_ARRAYS, "data"),
        prevent_initial_call=True,
    )
    def save_special(
        n_clicks, f_vals, f_ids, c_vals, c_ids, rm_ids, draft, committed, arrays_draft, arrays
    ):
        # The button is re-created by every form render (n_clicks -> 0) and Dash
        # fires the Input on that reset too, hence the truthy guard.
        if not n_clicks:
            return no_update, no_update, no_update, no_update
        result = _capture_commit(
            f_vals, f_ids, c_vals, c_ids, rm_ids, draft, committed, arrays_draft, arrays
        )
        if result is None:
            return no_update, no_update, no_update, no_update
        values, structure = result
        return (
            _write(values, committed),
            _write(structure, arrays),
            _write(None, draft),
            _write(None, arrays_draft),
        )

    # ---- Clear: replace the complete working draft (values AND row structure)
    # with an EXPLICIT blank form state. An uncommitted editing operation, never a
    # revert-to-committed (that is Discard's job) and never a delete. `{}` is a
    # real blank draft that wins over the committed values field by field; `None`
    # would mean "no draft" and let the committed document show back through, so
    # this must never use it. Forces a repaint via `revision`, same reasoning as
    # `discard_special` below.
    @app.callback(
        Output(ids.STORE_SPECIAL_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_EXTENSIONS_ARRAYS_DRAFT, "data", allow_duplicate=True),
        Output(ids.SPECIAL_CONTENT, "children", allow_duplicate=True),
        Input(ids.CLEAR_SPECIAL_BTN, "n_clicks"),
        State(ids.STORE_SPECIAL_DRAFT, "data"),
        State(ids.STORE_EXTENSIONS_ARRAYS_DRAFT, "data"),
        prevent_initial_call=True,
    )
    def clear_special(n_clicks, draft, arrays_draft):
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
        Output(ids.STORE_SPECIAL_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_EXTENSIONS_ARRAYS_DRAFT, "data", allow_duplicate=True),
        Output(ids.SPECIAL_CONTENT, "children", allow_duplicate=True),
        Input(ids.DISCARD_SPECIAL_BTN, "n_clicks"),
        State(ids.STORE_SPECIAL_VALUES, "data"),
        State(ids.STORE_EXTENSIONS_ARRAYS, "data"),
        State(ids.STORE_SPECIAL_DRAFT, "data"),
        State(ids.STORE_EXTENSIONS_ARRAYS_DRAFT, "data"),
        prevent_initial_call=True,
    )
    def discard_special(n_clicks, committed, arrays, draft, arrays_draft):
        if not n_clicks:
            return no_update, no_update, no_update
        return (
            _write(None, draft),
            _write(None, arrays_draft),
            _form(dict(committed or {}), arrays, revision=time.monotonic_ns()),
        )

    # ---- Leaving the tab via an ORDINARY top tab click unmounts the whole form,
    # so capture on the way out, into the working drafts only and never the
    # committed stores. The header's "Save & continue" is handled by
    # `save_and_continue` below, which captures AND commits in one ordered
    # transaction and deliberately does not also trigger this draft-only capture,
    # so the two cannot race. This is the app shell's own tab-click Input, and the
    # click that switches sections still sees the form's live values here. When
    # the tab isn't mounted every editor State is empty and this no-ops.
    @app.callback(
        Output(ids.STORE_SPECIAL_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_EXTENSIONS_ARRAYS_DRAFT, "data", allow_duplicate=True),
        Input(ids.section_tab(ALL), "n_clicks"),
        *EDITOR_STATES,
        State(ids.STORE_SPECIAL_DRAFT, "data"),
        State(ids.STORE_SPECIAL_VALUES, "data"),
        State(ids.STORE_EXTENSIONS_ARRAYS_DRAFT, "data"),
        State(ids.STORE_EXTENSIONS_ARRAYS, "data"),
        prevent_initial_call=True,
    )
    def capture_on_leave(
        _tabs, f_vals, f_ids, c_vals, c_ids, rm_ids, draft, committed, arrays_draft, arrays
    ):
        if not ctx.triggered[0].get("value"):
            return no_update, no_update
        mounted = model.values_from_snapshot(f_vals, f_ids, c_vals, c_ids)
        if mounted is None:
            return no_update, no_update
        captured = model.capture(model.logical_values(draft, committed), mounted)
        structure = model.merge_rows(
            model.logical_arrays(arrays_draft, arrays), model.rows_from_snapshot(rm_ids)
        )
        return _write(captured, draft), _write(structure, arrays_draft)

    # ---- Header "Save & continue": commit the complete mounted form with the
    # SAME arithmetic `save_special` uses, clear both drafts, then signal the next
    # section, all as one ordered transaction, so navigation cannot race the
    # commit or resurrect a draft this same click just cleared.
    #
    # Guarded on STORE_ACTIVE_SECTION so this only acts while Special Sections is
    # the section on screen: the header button is a single shared Input that fires
    # this callback, and each other editable section's own, on every click.
    #
    # Writes STORE_EXTENSIONS_CONTINUE rather than STORE_ACTIVE_SECTION directly.
    # app.py's `navigate` is STORE_ACTIVE_SECTION's sole writer and reacts to this
    # store; see ids.py for why single-writer routing is required.
    #
    # The form is always mounted while this tab is active (there is no
    # empty-selection state), so an unavailable snapshot means something
    # unexpected: bail without navigating rather than risk losing edits.
    @app.callback(
        Output(ids.STORE_SPECIAL_VALUES, "data", allow_duplicate=True),
        Output(ids.STORE_EXTENSIONS_ARRAYS, "data", allow_duplicate=True),
        Output(ids.STORE_SPECIAL_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_EXTENSIONS_ARRAYS_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_EXTENSIONS_CONTINUE, "data"),
        Input(ids.HEADER_CONTINUE_BTN, "n_clicks"),
        *EDITOR_STATES,
        State(ids.STORE_SPECIAL_DRAFT, "data"),
        State(ids.STORE_SPECIAL_VALUES, "data"),
        State(ids.STORE_EXTENSIONS_ARRAYS_DRAFT, "data"),
        State(ids.STORE_EXTENSIONS_ARRAYS, "data"),
        State(ids.STORE_ACTIVE_SECTION, "data"),
        prevent_initial_call=True,
    )
    def save_and_continue(
        n_clicks,
        f_vals,
        f_ids,
        c_vals,
        c_ids,
        rm_ids,
        draft,
        committed,
        arrays_draft,
        arrays,
        active_section,
    ):
        idle = (no_update,) * 5
        if not n_clicks or active_section != "extensions":
            return idle
        result = _capture_commit(
            f_vals, f_ids, c_vals, c_ids, rm_ids, draft, committed, arrays_draft, arrays
        )
        if result is None:
            # Can't safely capture a form that should be mounted: emit no
            # signal and don't navigate, rather than risk losing edits.
            return idle
        values, structure = result
        _prev, nxt = adjacent_sections("extensions")
        signal = continue_payload(nxt, n_clicks) or no_update
        return (
            _write(values, committed),
            _write(structure, arrays),
            _write(None, draft),
            _write(None, arrays_draft),
            signal,
        )

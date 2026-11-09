"""Special Sections tab: optional v4.9 modules (biological observations,
physiological response studies, mCDR field trials, gridded products, model
output, sediment studies).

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
(adding or removing a row, leaving the tab, a header Save) snapshots the mounted
fields into the draft first. This module never commits: the header Save is a
coordinated transition in app.py that waits for this capture, then commits every
section's drafts (pruning removed rows' values) and persists the whole dataset
(`shared/dataset_persistence.py`).

Row structure is explicit because `app.py`'s `render_section` rebuilds this tab
from scratch on every switch. Row ids are monotonic per array and never reused:
`next_seq` only moves forward, so removing a middle row cannot shift another
row's values onto it or resurrect a deleted one.

The client never emits or validates XML.
"""

import time

import dash_mantine_components as dmc
from dash import ALL, Input, Output, State, ctx, html, no_update

from backend_dash.descriptors.special_sections import SPECIAL_SECTIONS_DESCRIPTOR
from frontend_dash.shared import ids
from frontend_dash.shared.capture_boundary import acknowledgement, capture_boundary_decision
from frontend_dash.shared.components import help_tip, icon, section_header, section_nav_card, stepcard
from backend_dash.domain.descriptor_index import array_items, condition_for, conditions
from frontend_dash.shared.form_engine import (
    HELP_TOOLTIP,
    build_array_row,
    card_dom_id,
    evaluate_condition,
    form_action_footer,
    render_editor_body,
    render_field,
)
from backend_dash.services import xml_serializer

from backend_dash.models import extensions

# This tab's array-path -> item descriptor lookup (biological_subjects,
# field_trial.permits), derived once from the static descriptor. Not a
# render-time global: a row builds the same way whatever has rendered before it.
ARRAY_ITEMS = array_items(SPECIAL_SECTIONS_DESCRIPTOR)
# `{condition_key: when}` for every `when`-gated node in the descriptor (the
# specialized-type card `when`s plus their `step-<anchor>` twins), derived once
# the same way ARRAY_ITEMS is, and walked by `toggle_visibility` below exactly
# as the Variables tab's own branch->cond callback walks its own index.
CONDITIONS = conditions(SPECIAL_SECTIONS_DESCRIPTOR)

# The descriptor's one un-anchored top-level entry is the specialized-dataset-type
# control (see descriptors/special_sections.py): its `label`/`help` are the
# left-rail control card's heading and supporting line, and its single leaf is
# that card's select. Everything anchored is a right-hand form card. Split here,
# at render time only: SPECIAL_SECTIONS_DESCRIPTOR itself is untouched, so the
# leaf index, conditions index, array index, validator and serializer all still
# see exactly the tree they saw before.
_SELECTOR_GROUP = next(f for f in SPECIAL_SECTIONS_DESCRIPTOR["fields"] if not f.get("anchor"))
_SELECTOR_FIELD = _SELECTOR_GROUP["children"][0]
_CARD_FIELDS = [f for f in SPECIAL_SECTIONS_DESCRIPTOR["fields"] if f.get("anchor")]
_CARDS_DESCRIPTOR = {**SPECIAL_SECTIONS_DESCRIPTOR, "fields": _CARD_FIELDS}

# The mutually-exclusive specialized sections (dataset_metadata.xsd's
# specialized-dataset-type xs:choice). All four now have a card in THIS tab, so
# the switching guard covers every one of them, and the registry is
# `xml_serializer.SPECIALIZED_SECTIONS` itself rather than a second copy that can
# drift from what the export preflight enforces. The labels come from the
# selector's own options, so a section is named in exactly one place.
EXCLUSIVE_SECTIONS_HERE = xml_serializer.SPECIALIZED_SECTIONS
_SECTION_LABELS = {
    option["value"]: option["label"]
    for option in _SELECTOR_FIELD["options"]
    if option["value"]
}

INTRO = (
    "Optional metadata for specialized studies: biological observations, "
    "physiological response experiments, mCDR field trials, gridded products, "
    "and model output. Fill in only the sections relevant to this dataset."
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
    # The specialized-dataset-type selector renders as a branch control (same
    # id type Variables' own reporting_method select uses), so its value needs
    # its own pattern-matching pair to be captured into the draft.
    State(ids.branch_id("special", ALL), "value"),
    State(ids.branch_id("special", ALL), "id"),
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
            # nothing.
            #
            # The class list is the Investigators rail's populated state, reused
            # VERBATIM rather than reimplemented, because this tab's rail is the
            # same shape (a control card on top, the Sections nav below) and must
            # keep the same alignment:
            #   .workspace-split         15/85 columns, 1.25rem gap, both columns
            #                            top-aligned with the first form card.
            #   .investigators-workspace + .has-person
            #                            the 9.5fr / 0.5fr row split every other
            #                            editor uses, so the shell stops on the
            #                            same 95% line instead of overflowing
            #                            further down than the rest of the app,
            #                            and `.left-rail__nav { margin-top: auto }`
            #                            drops the Sections card to the BOTTOM of
            #                            the rail, where its bottom edge meets the
            #                            editor shell's. The card stays at its
            #                            content height, so extra sections grow it
            #                            UPWARD from that frozen bottom edge and
            #                            the alignment never moves.
            # `has-person` is unconditional here: unlike Investigators this tab has
            # no empty-selection state, its form is always mounted.
            # NOTE: `investigators-workspace` is used as a CLASS; the id of the
            # same name (ids.INVESTIGATORS_WORKSPACE) stays unique to that tab.
            html.Div(
                id=ids.SPECIAL_CONTENT,
                className="workspace-split investigators-workspace has-person",
            ),
            # Empty, zero-size sink: the specialized-dataset-type guard drops a
            # dmc.Notification into it when it rejects a type change or reports an
            # imported legacy conflict. Mounted here, outside `_form()`, so it
            # survives every in-tab re-render (same placement as
            # CITATION_NOTIFICATIONS).
            html.Div(id=ids.SPECIAL_NOTIFICATIONS),
        ],
    )


# ---------------------------------------------------------------------------
# The form: one builder shared by the render, clear and discard callbacks, so
# all three produce an identical tree (only `revision` differs).
# ---------------------------------------------------------------------------
def _footer():
    """The shared Discard changes / Clear action footer."""
    return form_action_footer(
        discard_id=ids.DISCARD_SPECIAL_BTN,
        clear_id=ids.CLEAR_SPECIAL_BTN,
    )


def _type_pane(values: dict):
    """The left rail's TOP card: the specialized-dataset-type control.

    The same `.people-pane` card the Investigators "People" and Variables
    "Variables" control cards use, so the rail's card border, padding, radius and
    full-rail width match them and the nav card below exactly. The heading and
    supporting line come from the selector group's own `label`/`help`, and the
    select is the descriptor's own leaf rendered through the shared form engine:
    same `specialized_type` path, same branch id, same `persist=False`, so every
    existing capture, guard and toggle callback still sees the control it saw
    when it lived in the form column.
    """
    return html.Div(
        className="people-pane",
        children=[
            html.Div(
                # The selector group's help as a tooltip beside its title, like
                # every help text on this tab.
                className="people-pane__head has-help-tip",
                children=[
                    dmc.Text(_SELECTOR_GROUP["label"], fw=700, size="sm"),
                    help_tip(
                        _SELECTOR_GROUP.get("help"), _SELECTOR_GROUP["label"], "card-help__text"
                    ),
                ],
            ),
            render_field(
                _SELECTOR_FIELD,
                "",
                values,
                [],
                "special",
                persist=False,
                help_display=HELP_TOOLTIP,
            ),
        ],
    )


def _nav_steps(values: dict):
    """The step items for the sections a user can actually reach at `values`.

    Hidden sections are DROPPED rather than rendered with `display: none`, so the
    numbering can be contiguous: `1, 2, 3` over what is on screen, instead of the
    descriptor's own ordinals (which would read `2`, `3`, `5` once the exclusive
    cards hide). Card order is preserved, so a step's number still matches the
    order its card appears in the form column. Nothing about the descriptor,
    anchors, card DOM ids or scroll targets changes: only which buttons exist and
    what number each one shows.
    """
    items = []
    number = 0
    for field in _CARD_FIELDS:
        when = field.get("when")
        if when and not evaluate_condition(when, values.get):
            continue
        number += 1
        anchor = field["anchor"]
        items.append(
            html.Li(
                stepcard(
                    ids.stepcard_id("special", anchor),
                    number,
                    field.get("label") or anchor,
                    card_dom_id(anchor),
                )
            )
        )
    return items


def _nav_card(values: dict):
    """The left rail's SECOND card: the compact Sections nav for `values`.

    Content-height by design (three entries at most in normal use). It is NOT
    stretched to fill the rail: the Investigators rail rules this tab reuses pin
    its BOTTOM edge to the bottom of the editor shell (`.left-rail__nav {
    margin-top: auto }`), so a section appearing or disappearing grows or shrinks
    the card upward from that fixed edge and the two columns stay aligned.
    """
    steps = _nav_steps(values)
    # Pre-highlight the first visible section on load; scrollspy.js moves the
    # highlight as the user clicks a step or scrolls the form.
    if steps:
        steps[0].children.className = "stepcard is-active"
    return section_nav_card(steps, title="Sections", subtitle="Jump to a section")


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
    # `_CARDS_DESCRIPTOR`, not the full descriptor: the specialized-type control
    # is rendered into the left rail below, so the form column starts at the first
    # real section card and its top edge lines up with the rail's top card. The
    # engine's own step items are discarded; `_nav_card` builds the nav so hidden
    # sections can be dropped and the visible ones renumbered contiguously.
    # Help is shown as a "?" tooltip beside each label or title (shared opt-in).
    cards, _steps = render_editor_body(
        _CARDS_DESCRIPTOR,
        values,
        [],
        ns="special",
        array_state=arrays,
        persist=False,
        help_display=HELP_TOOLTIP,
    )
    # Same rail shape as Investigators: a control card on top, then the Sections
    # nav in a `.left-rail__nav` wrapper the nav callback can refill on its own.
    # The rail carries `revision` too, because the specialized-type select now
    # lives in it: a stable key would let Clear and Discard reconcile that select
    # in place and leave the rejected/discarded selection mounted, exactly the
    # stale-control problem `revision` exists to prevent in the pane.
    left = html.Div(
        [
            _type_pane(values),
            html.Aside(id=ids.SPECIAL_NAV, className="left-rail__nav", children=_nav_card(values)),
        ],
        className="left-rail",
        key="special-rail" if revision is None else f"special-rail-{revision}",
    )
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
            extensions.logical_values(draft, values), extensions.logical_arrays(arrays_draft, arrays)
        )

    # The specialized-dataset-type selector is a BRANCH control (see
    # form_engine.BRANCH_PATHS), so its value toggles the `when`-gated cards the
    # same way Variables' reporting_method select toggles measured/calculated,
    # via CONDITIONS (this descriptor's own conditions index, mirroring
    # descriptor_index.conditions(v["xsi_type"]) in variables.py's own callback
    # of the same name). No per-instance scoping is needed: there is exactly one
    # Special Sections document, not one per record.
    @app.callback(
        Output(ids.cond_id("special", ALL), "style"),
        Input(ids.branch_id("special", ALL), "value"),
        State(ids.branch_id("special", ALL), "id"),
        State(ids.cond_id("special", ALL), "id"),
        prevent_initial_call=True,
    )
    def toggle_visibility(branch_values, branch_ids, cond_ids):
        get_map = {bid["path"]: val for bid, val in zip(branch_ids, branch_values)}
        styles = []
        for cid in cond_ids:
            cond = condition_for(CONDITIONS, cid["key"])
            visible = evaluate_condition(cond, get_map.get) if cond else True
            styles.append({} if visible else {"display": "none"})
        return styles

    # The nav's twin of `toggle_visibility`: those cards toggle their `display`,
    # but a nav entry is DROPPED rather than hidden so the visible numbering stays
    # contiguous, which no style can express, so this re-renders the nav card's
    # children instead. It is deliberately fed the SAME information
    # `toggle_visibility` resolves its conditions from - the branch value and
    # nothing else - so the two can never disagree about which sections are on
    # screen. The nav holds no values, so re-rendering it captures nothing and
    # loses nothing, and scrollspy.js delegates from `document`, so the rebuilt
    # buttons stay live.
    @app.callback(
        Output(ids.SPECIAL_NAV, "children"),
        Input(ids.branch_id("special", "specialized_type"), "value"),
        prevent_initial_call=True,
    )
    def render_nav(selected):
        return _nav_card({"specialized_type": selected or ""})

    # ---- Specialized-type EXCLUSIVITY guard: reject a change away from a
    # section that still holds data, rather than silently clearing it, hiding it
    # uncommitted, or picking a section for the user. Data presence is read
    # through `xml_serializer.specialized_sections`, the SAME function the export
    # preflight uses, so this guard and the export gate can never disagree about
    # what counts as "populated". All four exclusive sections, Gridded Product
    # included, go through this one path; the decision itself is
    # `model.blocked_type_change`, so it is testable without Dash.
    @app.callback(
        Output(ids.branch_id("special", "specialized_type"), "value"),
        Output(ids.SPECIAL_NOTIFICATIONS, "children"),
        Input(ids.branch_id("special", "specialized_type"), "value"),
        State(ids.STORE_SPECIAL_DRAFT, "data"),
        State(ids.STORE_SPECIAL_VALUES, "data"),
        State(ids.STORE_EXTENSIONS_ARRAYS_DRAFT, "data"),
        State(ids.STORE_EXTENSIONS_ARRAYS, "data"),
        prevent_initial_call=True,
    )
    def guard_specialized_type(new_value, draft, committed, arrays_draft, arrays):
        values = extensions.logical_values(draft, committed)
        row_structure = extensions.logical_arrays(arrays_draft, arrays)
        populated = xml_serializer.specialized_sections(
            {"special": {"values": values, "arrays": row_structure}}
        )
        blocked = extensions.blocked_type_change(
            values.get("specialized_type"), new_value, populated, EXCLUSIVE_SECTIONS_HERE
        )
        if not blocked:
            return no_update, no_update
        label = _SECTION_LABELS[blocked]
        return blocked, dmc.Notification(
            id="special-type-guard",
            action="show",
            color="yellow",
            title="Clear the current section first",
            message=(
                f"{label} still has data. Clear it before choosing a different "
                "specialized dataset type."
            ),
            icon=icon("tabler:alert-triangle", 16),
            autoClose=6000,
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
            entry = extensions.entry_for(extensions.logical_arrays(arrays_draft, arrays), path)
            new_id = extensions.next_row_id(entry, [rid["row"] for rid in path_rm_ids])
            # Empty people list: this descriptor has no personSelect leaves.
            # persist=False like every other leaf here, so the values live in the
            # tab's stores rather than DMC's browser-side session persistence.
            children = children + [
                build_array_row(
                    path,
                    new_id,
                    {},
                    [],
                    ns="special",
                    item=item,
                    persist=False,
                    help_display=HELP_TOOLTIP,
                )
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
        b_vals,
        b_ids,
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
        mounted = extensions.values_from_snapshot(f_vals, f_ids, c_vals, c_ids, b_vals, b_ids)
        captured = extensions.capture(extensions.logical_values(draft, committed), mounted)
        # Every array's structure as it is right now, over whatever was recorded
        # before (paths whose rows aren't mounted keep their recorded entry, and
        # `next_seq` only moves forward).
        structure = extensions.merge_rows(
            extensions.logical_arrays(arrays_draft, arrays), extensions.rows_from_snapshot(rm_ids)
        )
        entry = extensions.entry_for(structure, path)
        row_ids = list(entry["row_ids"])

        if trig.get("type") == "special-array-add":
            nxt = extensions.next_row_id(entry, row_ids)
            structure = extensions.set_rows(structure, path, row_ids + [nxt], nxt + 1)
        else:
            row = trig["row"]
            # Capture WITHOUT the row being removed, so the snapshot can't
            # resurrect the values that are going away. `next_seq` is kept, so the
            # removed row's id is retired rather than handed out again.
            captured = extensions.drop_row_values(captured, path, row)
            structure = extensions.set_rows(
                structure, path, [r for r in row_ids if r != row], entry["next_seq"]
            )
        return _write(captured, draft), _write(structure, arrays_draft)

    def _capture_form(
        f_vals, f_ids, c_vals, c_ids, b_vals, b_ids, rm_ids, draft, committed, arrays_draft, arrays
    ):
        """The complete working form as it stands on screen: mounted values laid
        over whatever is currently in force, plus the exact row structure
        mounted. `(values, structure)`, or None when nothing is mounted (nothing
        to capture).

        Reads the mounted controls and reports the "nothing is on screen" case;
        the values/structure arithmetic itself is `model.prepare_values`, which
        the whole-dataset finalizer calls with nothing mounted. Used by the
        draft-only paths (`capture_on_leave`, `capture_for_dataset_boundary`). No
        prune here: dropping a removed row's stale values is a COMMIT-time step
        (the finalizer's), so a draft can still carry them and Discard can put the
        row back.
        """
        mounted = extensions.values_from_snapshot(f_vals, f_ids, c_vals, c_ids, b_vals, b_ids)
        if mounted is None:
            return None
        return extensions.prepare_values(
            draft,
            committed,
            arrays_draft,
            arrays,
            mounted=mounted,
            mounted_rows=extensions.rows_from_snapshot(rm_ids),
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
    # committed stores. The header Save never navigates: it captures through
    # `capture_for_dataset_boundary` below and app.py's coordinated transition
    # commits. This is the app shell's own tab-click Input, and the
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
            f_vals, f_ids, c_vals, c_ids, b_vals, b_ids, rm_ids, draft, committed, arrays_draft, arrays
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
        Output(ids.STORE_SPECIAL_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_EXTENSIONS_ARRAYS_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_EXTENSIONS_SWITCH_READY, "data"),
        Input(ids.DATASET_SWITCH_TIMER, "n_intervals"),
        *EDITOR_STATES,
        State(ids.STORE_SPECIAL_DRAFT, "data"),
        State(ids.STORE_SPECIAL_VALUES, "data"),
        State(ids.STORE_EXTENSIONS_ARRAYS_DRAFT, "data"),
        State(ids.STORE_EXTENSIONS_ARRAYS, "data"),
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
            section="extensions",
        )
        if not should_capture:
            return no_update, no_update, no_update
        # Draft-only capture: nothing is committed here and no row's values are
        # pruned.
        result = _capture_form(
            f_vals, f_ids, c_vals, c_ids, b_vals, b_ids, rm_ids, draft, committed, arrays_draft, arrays
        )
        # This form is always mounted while the tab is active, so nothing read
        # back means it was NOT captured. The request is still answered (or it
        # would wait forever), with `captured` False so it settles with an error
        # instead of persisting stale drafts. Only a transition gets an
        # acknowledgement.
        ready = acknowledgement(ready_payload, result is not None) or no_update
        if result is None:
            return no_update, no_update, ready
        values, structure = result
        return _write(values, draft), _write(structure, arrays_draft), ready

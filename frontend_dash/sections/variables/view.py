"""Variables tab — pure component builders.

No `@app.callback`, no reads of any `dcc.Store` — every value these functions
need comes in as a function argument. `dash` / `dash_mantine_components`
imports are fine; Dash *wiring* (callbacks) is not.
"""

import dash_mantine_components as dmc
from dash import html

from shared import ids
from shared.components import empty_editor_state, icon, section_nav_card
from shared.form_engine import build_steps, form_action_footer, render_editor_body
from descriptors.variable_types import picker_options, variable_type

from sections.variables import model

INTRO = (
    "Add each variable in your dataset and choose its type. DIC, TA, pH and the "
    "pCO2 types share the same base fields; the editor adds only the fields "
    "specific to the type you pick."
)


def type_modal():
    """The "Add variable(s)" modal: a checkbox per registered type + Cancel/Add."""
    opts = picker_options()
    return dmc.Modal(
        id=ids.VARIABLE_TYPE_MODAL,
        title="Add variable(s)",
        opened=False,
        centered=True,
        children=[
            dmc.CheckboxGroup(
                id=ids.VARIABLE_TYPE_CHECKS,
                value=[],
                children=dmc.Stack(
                    [dmc.Checkbox(label=o["label"], value=o["value"]) for o in opts],
                    gap="xs",
                ),
            ),
            dmc.Group(
                justify="flex-end",
                mt="md",
                children=[
                    dmc.Button("Cancel", id=ids.VARIABLE_TYPE_CANCEL_BTN, n_clicks=0,
                               variant="default"),
                    dmc.Button("Add", id=ids.VARIABLE_TYPE_CONFIRM_BTN, n_clicks=0),
                ],
            ),
        ],
    )


# ---------------------------------------------------------------------------
# List view
# ---------------------------------------------------------------------------
def variable_card(v: dict, suffix: str, active: bool, name: str = ""):
    vtype = variable_type(v["xsi_type"])
    # The variable's own name when it has one (imported, saved, or captured in a
    # draft); otherwise the unchanged generic type label + its ordinal suffix.
    label = name or ((vtype["label"] if vtype else v["xsi_type"]) + suffix)
    iid = v["instance_id"]
    # Drag handle: the only draggable element in the card, mirroring the People
    # list's card (assets/reorder.js reads `data-instance-id` off the card below
    # to report the new order on drop).
    handle = html.Span(
        icon("tabler:grip-vertical", 16),
        className="variable-card__handle",
        draggable="true",
        title="Drag to reorder",
    )
    # The card body is a button (selects/opens the variable); the trash sits
    # beside it (removes the variable) — same open/remove split as person cards,
    # so a click on the trash never also selects the card.
    open_btn = html.Button(
        id=ids.variable_card(iid),
        n_clicks=0,
        className="variable-card__open",
        children=html.Span(
            className="variable-card__body",
            # The full label stays in the native hover title; the card's existing
            # CSS ellipsis decides how much of it is visible.
            children=[html.Span(label, title=label, className="variable-card__title")],
        ),
    )
    remove = dmc.Tooltip(
        label="Remove variable",
        children=dmc.ActionIcon(
            icon("tabler:trash", 14),
            id=ids.variable_remove(iid),
            n_clicks=0,
            variant="subtle",
            color="red",
            size="sm",
        ),
    )
    return html.Div(
        className="variable-card" + (" variable-card--active" if active else ""),
        key=f"variable-card-{iid}",
        **{"data-instance-id": iid},
        children=[handle, open_btn, html.Div(remove, className="variable-card__remove")],
    )


# ---------------------------------------------------------------------------
# col2 — the persistent list pane ("Add variable" + the growing card list)
# ---------------------------------------------------------------------------
def list_pane(data: dict, active_id, values_by_id=None, drafts=None):
    """The Variables list card. `values_by_id` / `drafts` are the committed and
    unsaved per-variable documents; each card's label resolves through the same
    draft-over-committed rule the editor renders from (see `_values`), so a name
    shows up after an import, after a Save, and when the tab is rebuilt from a
    captured draft — with the generic type label kept for a variable that has
    none (or whose draft cleared it)."""
    variables = data.get("variables", [])
    head = dmc.Group(
        justify="space-between",
        className="people-pane__head",
        children=[
            dmc.Text(f"Variables ({len(variables)})", fw=700, size="sm"),
            dmc.Button("Add variable", id=ids.ADD_VARIABLE_BTN, n_clicks=0, size="xs",
                       leftSection=icon("tabler:plus", 14)),
        ],
    )
    if variables:
        suffixes = model.ordinal_suffixes(variables)
        # Direct children of .people-pane__scroll (no Ul wrapper) so the reorder
        # script's sibling-based insertBefore logic works exactly like the People
        # list. Cards scroll after ~3 so the list never takes over the left rail.
        body = html.Div(
            [variable_card(
                v, s, v["instance_id"] == active_id,
                model.display_name(model.resolve_values(
                    {},
                    (values_by_id or {}).get(v["instance_id"]),
                    (drafts or {}).get(v["instance_id"]))))
             for v, s in zip(variables, suffixes)],
            className="people-pane__scroll",
        )
    else:
        body = html.P("No variables yet. Click \"Add variable\" to pick a type.",
                      className="variables-list__empty")
    return html.Div([head, body], className="people-pane")


# ---------------------------------------------------------------------------
# col3 — editor / empty states
# ---------------------------------------------------------------------------
def empty_editor():
    return empty_editor_state(
        "tabler:variable",
        "No variable selected",
        "Pick a type and add a variable, or choose one from the list, to manage its "
        "identity, sampling, analysis, and QC details here.",
    )


def not_built_panel(label: str):
    return dmc.Card(
        withBorder=True, className="editor-card",
        children=[
            dmc.Text(label, fw=700, size="lg"),
            dmc.Text(
                f"The {label} form is not yet available. It uses the same shared base "
                f"fields as the other variable types, with the fields specific to {label}.",
                c="dimmed", size="sm", mt="xs",
            ),
        ],
    )


# ---------------------------------------------------------------------------
# Shared resolver — used by both sections_nav and editor_body so their
# active-variable/descriptor resolution logic (and its output) stays identical.
# ---------------------------------------------------------------------------
def _resolve(data: dict, active_id) -> tuple[dict | None, dict | None]:
    v = model.find(data.get("variables", []), active_id) if active_id else None
    vtype = variable_type(v["xsi_type"]) if v is not None else None
    return v, vtype


def _values(vtype: dict, v: dict, values_by_id=None, drafts=None) -> dict:
    """The flat `{dotted_path: value}` this variable renders from: the type's
    `defaults`, then the COMMITTED values for THIS variable's instance_id, then
    its unsaved DRAFT — each layer overriding the previous one per field (see
    model.resolve_values). With nothing committed and no draft this is exactly
    `vtype["defaults"]`."""
    iid = v["instance_id"]
    return model.resolve_values(vtype.get("defaults", {}),
                                (values_by_id or {}).get(iid),
                                (drafts or {}).get(iid))


def editor_footer():
    """Save / Discard changes / Clear for the open variable — the shared action
    footer (shared/form_engine.form_action_footer), the same one every other
    editable section mounts. Save commits the mounted fields to this variable's
    committed values; Discard changes reverts it to them; Clear resets its
    working form to the pristine state of a newly added variable of its type
    (see variables.py's `clear_variable`)."""
    return form_action_footer(save_id=ids.SAVE_VARIABLE_BTN,
                              discard_id=ids.DISCARD_VARIABLE_BTN,
                              clear_id=ids.CLEAR_VARIABLE_BTN)


def sections_nav(data: dict, active_id, people, values_by_id=None, drafts=None):
    """The col1 Sections nav card — resolves the active variable (if any) and
    returns the same `section_nav_card(...)` value `render_content` built inline.

    Uses `build_steps`, NOT `render_editor_body`: the nav needs only the step
    items, and building the discarded `cards` half meant constructing the whole
    descriptor form a second time on every selection. `people` is accepted (and
    ignored) because steps never depend on it — only leaf `personSelect` options
    do, and those live in the cards this path no longer builds."""
    v, vtype = _resolve(data, active_id)
    if v is None:
        return section_nav_card([], title="Sections", subtitle="Jump to a section",
                                 helper="Select a variable to edit its sections.",
                                 disabled=True)
    label = vtype["label"] if vtype else v["xsi_type"]
    descriptor = vtype.get("descriptor") if vtype else None
    if not descriptor:
        return section_nav_card([], title="Sections", subtitle="Jump to a section",
                                 helper=f"The {label} editor isn't available yet.",
                                 disabled=True)
    values = _values(vtype, v, values_by_id, drafts)
    steps = build_steps(descriptor, values, instance_id=v["instance_id"])
    return section_nav_card(steps, title=label, subtitle=None)


def editor_body(data: dict, active_id, people, values_by_id=None, drafts=None,
                arrays=None, revision=None):
    """The col3 editor content — resolves the active variable (if any) and
    returns the same value `render_content` built inline: `empty_editor()` /
    `not_built_panel(label)` / `html.Div(cards, className="workspace__content")`,
    the last of which now ends with the Save/Clear footer.

    Leaves are built with `persist=False`: this tab owns its values in
    variable-values-store + variable-drafts-store, so DMC's browser-side session
    persistence must not cache (and later resurrect) them.

    `arrays` is THIS variable's repeatable-row structure — `{array_path:
    {"row_ids": [...], "next_seq": int}}`, already resolved draft-over-committed
    by `model.resolve_arrays` — handed straight to the form engine's
    `array_state`. Paths with no entry (and `None`/`{}` overall) keep the
    engine's existing value-derived row behaviour, so a new or freshly imported
    variable renders exactly as before.

    `revision` becomes part of the content wrapper's React `key`. Handing back a
    structurally identical tree keeps every mounted DMC input ALIVE — React
    reconciles them by position/type, so each control holds on to the internal
    state the user typed and the re-render is invisible. Passing a `revision`
    that differs from the mounted one changes the key, which forces React to
    unmount that subtree and mount fresh controls initialised from `values` —
    the one thing that makes a revert actually show up. `render_editor` leaves
    it None (the key is then just the instance_id, so selecting a variable still
    mounts exactly once); `clear_variable` supplies a fresh one per click."""
    v, vtype = _resolve(data, active_id)
    if v is None:
        return empty_editor()
    label = vtype["label"] if vtype else v["xsi_type"]
    descriptor = vtype.get("descriptor") if vtype else None
    if not descriptor:
        return not_built_panel(label)
    values = _values(vtype, v, values_by_id, drafts)
    cards, _steps = render_editor_body(descriptor, values, people,
                                       instance_id=v["instance_id"],
                                       array_state=arrays, persist=False)
    key = f"var-editor-{v['instance_id']}"
    if revision is not None:
        key = f"{key}-{revision}"
    return html.Div(cards + [editor_footer()], className="workspace__content", key=key)

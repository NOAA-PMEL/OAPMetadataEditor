"""Variables tab: pure component builders.

No `@app.callback`, no reads of any `dcc.Store`. Every value these functions need
comes in as an argument. `dash` and `dash_mantine_components` imports are fine;
Dash *wiring* (callbacks) is not.
"""

import dash_mantine_components as dmc
from dash import html

from backend_dash.descriptors.variable_types import picker_options, variable_type
from backend_dash.models import variables as variables_model
from frontend_dash.shared import ids
from frontend_dash.shared.components import empty_editor_state, icon, section_nav_card
from frontend_dash.shared.form_engine import (
    HELP_TOOLTIP,
    build_steps,
    form_action_footer,
    render_editor_body,
)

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
                    dmc.Button(
                        "Cancel", id=ids.VARIABLE_TYPE_CANCEL_BTN, n_clicks=0, variant="default"
                    ),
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
    # The card body is a button (selects/opens the variable) and the trash sits
    # beside it (removes the variable), the same open/remove split the People
    # cards use, so a click on the trash never also selects the card.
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
# Left rail, upper card: the persistent list pane ("Add variable" + the cards)
# ---------------------------------------------------------------------------
def list_pane(data: dict, active_id, values_by_id=None, drafts=None):
    """The Variables list card. `values_by_id` / `drafts` are the committed and
    unsaved per-variable documents; each card's label resolves through the same
    draft-over-committed rule the editor renders from (see `_values`), so a name
    shows up after an import, after a Save, and when the tab is rebuilt from a
    captured draft. A variable with no name, or whose draft cleared it, keeps the
    generic type label."""
    variables = data.get("variables", [])
    # One row in the narrow rail: the compact button keeps "Add variable" beside
    # the heading instead of wrapping under it.
    head = dmc.Group(
        justify="space-between",
        wrap="nowrap",
        gap="xs",
        className="people-pane__head",
        children=[
            dmc.Text(f"Variables ({len(variables)})", fw=700, size="sm"),
            dmc.Button(
                "Add variable",
                id=ids.ADD_VARIABLE_BTN,
                n_clicks=0,
                size="compact-xs",
                leftSection=icon("tabler:plus", 12),
            ),
        ],
    )
    if variables:
        suffixes = variables_model.ordinal_suffixes(variables)
        # Direct children of .people-pane__scroll (no Ul wrapper) so the reorder
        # script's sibling-based insertBefore logic works exactly like the People
        # list. Cards scroll after ~3 so the list never takes over the left rail.
        body = html.Div(
            [
                variable_card(
                    v,
                    s,
                    v["instance_id"] == active_id,
                    variables_model.display_name(
                        variables_model.resolve_values(
                            {},
                            (values_by_id or {}).get(v["instance_id"]),
                            (drafts or {}).get(v["instance_id"]),
                        )
                    ),
                )
                for v, s in zip(variables, suffixes)
            ],
            className="people-pane__scroll",
        )
    else:
        body = html.P(
            'No variables yet. Click "Add variable" to pick a type.',
            className="variables-list__empty",
        )
    return html.Div([head, body], className="people-pane")


# ---------------------------------------------------------------------------
# Right pane: editor and empty states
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
        withBorder=True,
        className="editor-card",
        children=[
            dmc.Text(label, fw=700, size="lg"),
            dmc.Text(
                f"The {label} form is not yet available. It uses the same shared base "
                f"fields as the other variable types, with the fields specific to {label}.",
                c="dimmed",
                size="sm",
                mt="xs",
            ),
        ],
    )


# ---------------------------------------------------------------------------
# Shared resolver, used by both sections_nav and editor_body so their
# active-variable and descriptor resolution stays identical.
# ---------------------------------------------------------------------------
def _resolve(data: dict, active_id) -> tuple[dict | None, dict | None]:
    v = variables_model.find(data.get("variables", []), active_id) if active_id else None
    vtype = variable_type(v["xsi_type"]) if v is not None else None
    return v, vtype


def _values(vtype: dict, v: dict, values_by_id=None, drafts=None) -> dict:
    """The flat `{dotted_path: value}` this variable renders from: the type's
    `defaults`, then the COMMITTED values for THIS variable's instance_id, then
    its unsaved DRAFT, each layer overriding the previous one per field (see
    model.resolve_values). With nothing committed and no draft this is exactly
    `vtype["defaults"]`."""
    iid = v["instance_id"]
    return variables_model.resolve_values(
        vtype.get("defaults", {}), (values_by_id or {}).get(iid), (drafts or {}).get(iid)
    )


def editor_footer():
    """The shared Discard changes / Clear action footer for the open variable.
    Discard reverts it to its committed values, and Clear resets the working form
    to the pristine state of a newly added variable of its type. Saving is the
    header's one Save."""
    return form_action_footer(
        discard_id=ids.DISCARD_VARIABLE_BTN,
        clear_id=ids.CLEAR_VARIABLE_BTN,
    )


def sections_nav(data: dict, active_id, people, values_by_id=None, drafts=None):
    """The left rail's Sections nav card for the active variable, disabled with a
    helper line when nothing is selected or the type has no descriptor.

    Uses `build_steps`, NOT `render_editor_body`: the nav needs only the step
    items, so building the full descriptor form just to discard its cards would
    be wasted work. `people` is accepted and ignored, because steps never depend
    on it; only leaf `personSelect` options do, and those live in the cards this
    path does not build."""
    v, vtype = _resolve(data, active_id)
    if v is None:
        return section_nav_card(
            [],
            title="Sections",
            subtitle="Jump to a section",
            helper="Select a variable to edit its sections.",
            disabled=True,
        )
    label = vtype["label"] if vtype else v["xsi_type"]
    descriptor = vtype.get("descriptor") if vtype else None
    if not descriptor:
        return section_nav_card(
            [],
            title="Sections",
            subtitle="Jump to a section",
            helper=f"The {label} editor isn't available yet.",
            disabled=True,
        )
    values = _values(vtype, v, values_by_id, drafts)
    steps = build_steps(descriptor, values, instance_id=v["instance_id"])
    return section_nav_card(steps, title=label, subtitle=None)


def editor_body(
    data: dict, active_id, people, values_by_id=None, drafts=None, arrays=None, revision=None
):
    """The right pane's editor content for the active variable: `empty_editor()`
    when nothing is selected, `not_built_panel(label)` when the type has no
    descriptor, otherwise the descriptor cards plus the action footer.

    Leaves are built with `persist=False`: this tab owns its values in
    variable-values-store and variable-drafts-store, so DMC's browser-side
    session persistence must not cache and later resurrect them.

    `arrays` is THIS variable's repeatable-row structure, `{array_path:
    {"row_ids": [...], "next_seq": int}}`, already resolved draft-over-committed
    by `model.resolve_arrays` and handed straight to the form engine's
    `array_state`. Paths with no entry, and `None` or `{}` overall, fall back to
    the engine's value-derived rows, which is how a new or freshly imported
    variable renders.

    `revision` becomes part of the content wrapper's React `key`. A structurally
    identical tree is reconciled in place, leaving every mounted DMC input
    holding what the user typed, so the repaint would be invisible; a `revision`
    differing from the mounted one changes the key and forces fresh controls
    initialised from `values`. `render_editor` leaves it None, so the key is just
    the instance_id and selecting a variable mounts exactly once;
    `discard_variable` and `clear_variable` each supply a fresh one per click."""
    v, vtype = _resolve(data, active_id)
    if v is None:
        return empty_editor()
    label = vtype["label"] if vtype else v["xsi_type"]
    descriptor = vtype.get("descriptor") if vtype else None
    if not descriptor:
        return not_built_panel(label)
    values = _values(vtype, v, values_by_id, drafts)
    # Help is shown as a "?" tooltip beside each label or title (shared opt-in).
    cards, _steps = render_editor_body(
        descriptor,
        values,
        people,
        instance_id=v["instance_id"],
        array_state=arrays,
        persist=False,
        help_display=HELP_TOOLTIP,
    )
    key = f"var-editor-{v['instance_id']}"
    if revision is not None:
        key = f"{key}-{revision}"
    return html.Div(cards + [editor_footer()], className="workspace__content", key=key)

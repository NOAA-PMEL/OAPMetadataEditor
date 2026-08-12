"""Descriptor-to-DMC renderer for the descriptor-driven editors.

A descriptor (descriptors/*.py) is a tree of field dicts. `render_editor_body`
turns it into the stack of collapsible content cards plus the left step-card nav.
There is no completion tracking.

Namespacing: every pattern-matching id is built from a `ns` string, so the
descriptor-driven tabs coexist without their callbacks cross-firing. Variables
uses ns="var" (the default), Dataset Information ns="citation", and Special
Sections ns="special".

Rendering registers NOTHING: this module holds no mutable state and builds no
lookup as a side effect. A section callback that needs an array's item descriptor
or a `when` resolves it from a descriptor-derived index of its own
(`shared/descriptor_index.py`, or the Variables tab's per-type
`sections/variables/descriptor_index.py`), scoped by namespace and canonical path
and independent of what has rendered.

Reactivity model (Dash, not React): only the *branch* selects, whose paths are
listed in BRANCH_PATHS, drive conditional visibility. Every `when`-gated node is
wrapped or tagged with a `<ns>-cond` id, and a single callback registered by the
owning section re-evaluates each condition when a branch changes and toggles
`display`. Text inputs never trigger a re-render, so focus is never lost.
"""

import dash_mantine_components as dmc
from dash import html

from descriptors.vocab import vocab_labels, vocab_options
from shared import ids
from shared.components import icon
from shared.mock_data import person_display_name

# Paths whose select drives conditional visibility (rendered with a branch id).
BRANCH_PATHS = {"reporting_method", "measured.sampling.type"}


# ---------------------------------------------------------------------------
# Paths and conditions
# ---------------------------------------------------------------------------
def join_path(base: str, name: str | None) -> str:
    if not name:
        return base
    return f"{base}.{name}" if base else name


def card_dom_id(anchor: str) -> str:
    return f"card-{anchor}"


def evaluate_condition(cond: dict, get) -> bool:
    if cond is None:
        return True
    if "and" in cond:
        return all(evaluate_condition(c, get) for c in cond["and"])
    if "or" in cond:
        return any(evaluate_condition(c, get) for c in cond["or"])
    if "not" in cond:
        return not evaluate_condition(cond["not"], get)
    if "eq" in cond:
        return get(cond["eq"][0]) == cond["eq"][1]
    if "ne" in cond:
        return get(cond["ne"][0]) != cond["ne"][1]
    if "in" in cond:
        return get(cond["in"][0]) in cond["in"][1]
    if "truthy" in cond:
        return bool(get(cond["truthy"]))
    return True


def has_required_leaf(fields: list[dict]) -> bool:
    for f in fields:
        if f["kind"] == "group":
            if has_required_leaf(f["children"]):
                return True
        elif f["kind"] == "array":
            continue
        elif f.get("required"):
            return True
    return False


# ---------------------------------------------------------------------------
# Leaf widgets
# ---------------------------------------------------------------------------
def _leaf_widget(
    field: dict,
    path: str,
    values: dict,
    people: list[dict],
    ns: str,
    instance_id=None,
    persist: bool = True,
):
    kind = field["kind"]
    value = values.get(path)
    label = field.get("label")
    help_ = field.get("help")
    placeholder = field.get("placeholder")
    required = bool(field.get("required"))
    is_branch = path in BRANCH_PATHS
    fid = ids.branch_id(ns, path, instance_id) if is_branch else ids.field_id(ns, path, instance_id)
    common = {"id": fid, "label": label, "description": help_}
    # `persist=False`: the caller owns a committed and draft value store, so
    # DMC's browser-side session persistence must NOT also cache these values, or
    # a stale cached value wins over an imported or reverted one.
    if persist:
        common.update(persistence=True, persistence_type="session")

    if kind in ("text", "number"):
        return dmc.TextInput(
            value=value or "", placeholder=placeholder, withAsterisk=required, **common
        )
    if kind == "textarea":
        return dmc.Textarea(
            value=value or "",
            placeholder=placeholder,
            autosize=True,
            minRows=2,
            withAsterisk=required,
            **common,
        )
    if kind == "select":
        if field.get("vocabulary"):
            data = vocab_options(field["vocabulary"])
        else:
            data = field.get("options", [])
        return dmc.Select(
            data=data,
            value=value,
            placeholder=placeholder or "Select…",
            searchable=True,
            clearable=True,
            withAsterisk=required,
            **common,
        )
    if kind == "vocab":
        return dmc.Autocomplete(
            data=vocab_labels(field.get("vocabulary", "")),
            value=value or "",
            placeholder=placeholder,
            withAsterisk=required,
            **common,
        )
    if kind == "checkbox":
        common.pop("label")
        # A checkbox carries its state on `checked`, not `value`. Draft-store
        # callers (persist=False) snapshot their mounted fields with one
        # pattern-matching State per prop, so those checkboxes need their own id
        # type (see ids.check_id). Persisting callers keep the plain field id.
        if not persist:
            common["id"] = ids.check_id(ns, path, instance_id)
        return dmc.Checkbox(label=label, checked=bool(value), **common)
    if kind == "personSelect":
        opts = [{"value": p["object_id"], "label": person_display_name(p)} for p in (people or [])]
        return dmc.Select(
            data=opts,
            value=value,
            placeholder="Choose a person…",
            searchable=True,
            clearable=True,
            **common,
        )
    # Fallback (e.g. orcidImport, not used in variables): plain text.
    return dmc.TextInput(value=value or "", placeholder=placeholder, **common)


# ---------------------------------------------------------------------------
# Field / group / array renderers
# ---------------------------------------------------------------------------
def _cond_props(field: dict, key: str, values: dict, ns: str, instance_id=None) -> dict:
    """If the field has a `when`, return id/style props that hide it when the
    condition is false (toggled later by the visibility callback, which resolves
    the same `when` from its own descriptor index)."""
    when = field.get("when")
    if not when:
        return {}
    visible = evaluate_condition(when, values.get)
    return {
        "id": ids.cond_id(ns, key, instance_id),
        "style": {} if visible else {"display": "none"},
    }


def render_field(
    field: dict,
    base: str,
    values: dict,
    people: list[dict],
    ns: str,
    instance_id=None,
    array_state=None,
    persist: bool = True,
):
    kind = field["kind"]
    if kind == "group":
        return _render_nested_group(
            field, base, values, people, ns, instance_id, array_state=array_state, persist=persist
        )
    if kind == "array":
        return _render_array(
            field, base, values, people, ns, instance_id, array_state=array_state, persist=persist
        )

    path = join_path(base, field.get("name"))
    widget = _leaf_widget(field, path, values, people, ns, instance_id, persist)
    full = field.get("fullWidth") or kind == "textarea"
    return html.Div(
        widget,
        className="field field--full" if full else "field",
        **_cond_props(field, path, values, ns, instance_id),
    )


def _render_nested_group(
    field: dict,
    base: str,
    values: dict,
    people: list[dict],
    ns: str,
    instance_id=None,
    array_state=None,
    persist: bool = True,
):
    path = join_path(base, field.get("name"))
    children = [
        render_field(
            c, path, values, people, ns, instance_id, array_state=array_state, persist=persist
        )
        for c in field["children"]
    ]
    body = [
        html.P(field["label"], className="nested-group__title") if field.get("label") else None,
        html.P(field["help"], className="nested-group__help") if field.get("help") else None,
        html.Div(children, className="field-grid"),
    ]
    return html.Div(
        body, className="nested-group", **_cond_props(field, path, values, ns, instance_id)
    )


def _render_subsection(
    field: dict,
    number: int,
    base: str,
    values: dict,
    people: list[dict],
    ns: str,
    instance_id=None,
    array_state=None,
    persist: bool = True,
):
    path = join_path(base, field.get("name"))
    body = []
    for child in field["children"]:
        body.append(
            render_field(
                child,
                path,
                values,
                people,
                ns,
                instance_id,
                array_state=array_state,
                persist=persist,
            )
        )
    return html.Section(
        className="card-sub",
        children=[
            html.H4(
                [
                    html.Span(str(number), className="card-sub__num"),
                    " " + (field.get("label") or ""),
                ],
                className="card-sub__title",
            ),
            html.P(field["help"], className="card-sub__help") if field.get("help") else None,
            html.Div(body, className="field-grid"),
        ],
        **_cond_props(field, path, values, ns, instance_id),
    )


def build_array_row(
    path: str,
    i: int,
    values: dict,
    people: list[dict],
    ns: str = "var",
    *,
    item: dict,
    instance_id=None,
    persist: bool = True,
):
    """One repeatable row of the array at `path`, under row id `i`.

    `item`, the array's item descriptor, is supplied by the caller, resolved
    from a descriptor-derived index (see `shared/descriptor_index.py`), so
    building a row never depends on what this process has rendered before.
    """
    item_base = join_path(f"{path}.{i}", item.get("name"))
    grid = html.Div(
        [
            render_field(c, item_base, values, people, ns, instance_id, persist=persist)
            for c in item["children"]
        ],
        className="field-grid",
    )
    remove = dmc.ActionIcon(
        icon("tabler:trash", 16),
        id=ids.array_remove_id(ns, path, i, instance_id),
        variant="subtle",
        color="red",
        className="array__remove",
    )
    return html.Div([grid, remove], className="array__row")


def _count_array_rows(path: str, values: dict) -> int:
    """How many rows to render for the array at `path`, inferred from the highest
    populated index in `values` (flat dotted-path keys like f"{path}.{i}.{child}").
    Always at least 1 (an empty starter row) when values has no entries for this path."""
    prefix = f"{path}."
    max_index = -1
    for key in values:
        if key.startswith(prefix):
            rest = key[len(prefix) :]
            idx_str = rest.split(".", 1)[0]
            if idx_str.isdigit():
                max_index = max(max_index, int(idx_str))
    return max_index + 1 if max_index >= 0 else 1


def _array_row_ids(path: str, values: dict, array_state) -> list[int]:
    """The row ids to render for the array at `path`, in display order.

    When `array_state` carries an explicit entry for this path, those ids win
    verbatim, including an empty list, which means the user removed every row.
    A path with no recorded entry, and any caller that passes no `array_state`,
    falls back to deriving row indices from `values`.
    """
    entry = (array_state or {}).get(path)
    if isinstance(entry, dict) and isinstance(entry.get("row_ids"), list):
        return [rid for rid in entry["row_ids"] if isinstance(rid, int)]
    return list(range(_count_array_rows(path, values)))


def _render_array(
    field: dict,
    base: str,
    values: dict,
    people: list[dict],
    ns: str,
    instance_id=None,
    array_state=None,
    persist: bool = True,
):
    path = join_path(base, field["name"])
    row_ids = _array_row_ids(path, values, array_state)
    rows = [
        build_array_row(
            path,
            i,
            values,
            people,
            ns,
            item=field["item"],
            instance_id=instance_id,
            persist=persist,
        )
        for i in row_ids
    ]
    return html.Div(
        className="array",
        children=[
            html.P(field["label"], className="nested-group__title") if field.get("label") else None,
            html.P(field["help"], className="nested-group__help") if field.get("help") else None,
            html.Div(rows, id=ids.array_rows_id(ns, path, instance_id), className="array__rows"),
            dmc.Button(
                field.get("addLabel", "Add"),
                id=ids.array_add_id(ns, path, instance_id),
                variant="subtle",
                size="xs",
                leftSection=icon("tabler:plus", 14),
                className="array__add",
            ),
        ],
    )


# ---------------------------------------------------------------------------
# Card + step-card nav
# ---------------------------------------------------------------------------
def _render_card(
    field: dict,
    breadcrumb: str,
    values: dict,
    people: list[dict],
    ns: str,
    instance_id=None,
    array_state=None,
    persist: bool = True,
):
    anchor = field["anchor"]
    base = join_path("", field.get("name"))
    body = []
    if field.get("help"):
        body.append(html.P(field["help"], className="editor-card__intro"))
    number = 0
    for child in field["children"]:
        if child["kind"] == "group":
            number += 1
            body.append(
                _render_subsection(
                    child,
                    number,
                    base,
                    values,
                    people,
                    ns,
                    instance_id,
                    array_state=array_state,
                    persist=persist,
                )
            )
        else:
            body.append(
                html.Div(
                    render_field(
                        child,
                        base,
                        values,
                        people,
                        ns,
                        instance_id,
                        array_state=array_state,
                        persist=persist,
                    ),
                    className="field-grid",
                )
            )

    toggle = html.Button(
        className="editor-card__toggle",
        children=[
            html.Span(field["label"], className="editor-card__title-text"),
            # Presentation-only opt-out: a card may set "hideRequiredBadge" to
            # suppress this badge when its field-level asterisks already carry
            # the message. It does not touch any child's `required` flag, so
            # asterisks and validation are unaffected.
            html.Span("Required", className="editor-card__required")
            if has_required_leaf(field["children"]) and not field.get("hideRequiredBadge")
            else None,
            icon("tabler:chevron-down", 18, className="editor-card__chevron"),
        ],
    )
    head = html.Div(
        className="editor-card__head",
        children=[
            html.P(breadcrumb, className="editor-card__crumb"),
            html.H3(toggle, className="editor-card__title"),
        ],
    )
    section = html.Section(
        id=card_dom_id(anchor),
        className="editor-card",
        children=[head, html.Div(body, className="editor-card__body")],
    )

    when = field.get("when")
    if when:
        visible = evaluate_condition(when, values.get)
        return html.Div(
            section,
            id=ids.cond_id(ns, anchor, instance_id),
            style={} if visible else {"display": "none"},
        )
    return section


def _step_card(anchor: str, number: int, label: str, ns: str, instance_id=None):
    return html.Button(
        id=ids.stepcard_id(ns, anchor, instance_id),
        n_clicks=0,
        className="stepcard",
        **{"data-target": card_dom_id(anchor)},
        children=html.Span(
            className="stepcard__body",
            children=html.Span(
                [html.Span(f"{number}.", className="stepcard__num"), f" {label}"],
                className="stepcard__label",
            ),
        ),
    )


def _step_item(field: dict, number: int, values: dict, ns: str, instance_id=None):
    """One `<li>` of the step-card nav for an anchored top-level group.

    Shared by `build_steps` and `render_editor_body` so the nav is built by
    exactly one piece of code no matter which of the two produced it.
    """
    anchor = field["anchor"]
    label = field.get("label") or anchor
    btn = _step_card(anchor, number, label, ns, instance_id)
    when = field.get("when")
    if when:
        visible = evaluate_condition(when, values.get)
        return html.Li(
            btn,
            id=ids.cond_id(ns, f"step-{anchor}", instance_id),
            style={} if visible else {"display": "none"},
        )
    return html.Li(btn)


def form_action_footer(*, save_id, discard_id, clear_id, save_label="Save", footer_id=None):
    """The shared Save / Discard changes / Clear action footer for the four
    editable-section editors (Investigators, Variables, Dataset Information,
    Special Sections), giving all of them the same `.editor-pane__footer`
    wrapper, classes, order and sizing from one place.

    Stateless: every id is supplied by the caller and no Dash callback lives
    here. Each section owns its own Save, Discard and Clear state transitions in
    its `register_callbacks`; this only builds the buttons.

    `footer_id`, when given, is set on the outer wrapper. Investigators uses it
    as the "Save" step nav's scroll target (`person_card_dom_id("save")`); every
    other caller omits it.
    """
    props = {
        "justify": "flex-end",
        "className": "editor-pane__footer",
        "children": [
            dmc.Group(
                [
                    dmc.Button(
                        "Clear", id=clear_id, n_clicks=0, variant="subtle", color="red", size="sm"
                    ),
                    dmc.Button(
                        "Discard changes", id=discard_id, n_clicks=0, variant="default", size="sm"
                    ),
                    dmc.Button(
                        save_label,
                        id=save_id,
                        n_clicks=0,
                        size="sm",
                        leftSection=icon("tabler:check", 14),
                    ),
                ]
            ),
        ],
    }
    if footer_id is not None:
        props["id"] = footer_id
    return dmc.Group(**props)


def build_steps(descriptor: dict, values: dict, ns: str = "var", instance_id=None):
    """Just the step-card nav items for `descriptor`: no cards, no leaf fields.

    The navigation path needs only this half of `render_editor_body`'s
    `(cards, steps)`, so building the full form and discarding its cards would be
    wasted work. Steps depend on the descriptor's anchored groups plus `values`
    for a group-level `when`, never on the leaves, so this stops before them.
    """
    steps = []
    number = 0
    for field in descriptor["fields"]:
        if field.get("kind") == "group" and field.get("anchor"):
            number += 1
            steps.append(_step_item(field, number, values, ns, instance_id))
    return steps


def render_editor_body(
    descriptor: dict,
    values: dict,
    people: list[dict],
    ns: str = "var",
    instance_id=None,
    array_state=None,
    persist: bool = True,
):
    """Return (cards, step_items) for a descriptor at `values`, under id namespace `ns`.

    `instance_id`, when given, scopes every dynamic id built for this render to
    one owning record (see `ids.field_id`'s docstring). Pass the Variables tab's
    active `instance_id`; leave it None for namespaces with no such record,
    namely Dataset Information and Special Sections.

    `array_state`, when given, pins the repeatable arrays' row STRUCTURE:
    `{"<array_path>": {"row_ids": [int, ...], "next_seq": int}}`. Arrays with an
    entry render exactly those ids, in that order; only `row_ids` is read here,
    since `next_seq` belongs to the owning callback. Arrays with no entry, and
    every caller that omits `array_state` entirely, derive row indices from
    `values` instead. Dataset Information passes its tab-wide structure and
    Variables passes the ACTIVE variable's own, resolved by
    `sections/variables/model.resolve_arrays`. It carries structure only; leaf
    values still come from the flat dotted-path `values` contract.

    `persist=False` opts the leaf widgets out of DMC session persistence, for
    callers that own the values themselves in a committed plus draft store, where
    a browser-cached value would compete with an imported or reverted one.
    """
    section_label = descriptor.get("title") or "Variable"
    cards = []
    steps = []
    number = 0
    for field in descriptor["fields"]:
        if field.get("kind") == "group" and field.get("anchor"):
            label = field.get("label") or field["anchor"]
            number += 1
            cards.append(
                _render_card(
                    field,
                    f"{section_label} › {label}",
                    values,
                    people,
                    ns,
                    instance_id,
                    array_state=array_state,
                    persist=persist,
                )
            )
            steps.append(_step_item(field, number, values, ns, instance_id))
        else:
            cards.append(
                render_field(
                    field,
                    "",
                    values,
                    people,
                    ns,
                    instance_id,
                    array_state=array_state,
                    persist=persist,
                )
            )
    return cards, steps

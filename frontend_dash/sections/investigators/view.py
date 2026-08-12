"""Investigators tab: component factories (no callbacks, no state).

Everything the user sees in the tab is built here: the left People list cards,
the Sections nav card, and the person editor (Researcher IDs, Identity &
contact, Affiliations, Roles, Save footer) plus its empty state. Each builder is
a pure function of the values handed to it. `investigators.py` owns the Dash
wiring and `model.py` owns the state arithmetic.
"""

import dash_mantine_components as dmc
from dash import html

from shared import ids, orcid_service
from shared.components import (
    card,
    empty_editor_state,
    icon,
    section_nav_card,
    stepcard,
)
from shared.form_engine import form_action_footer
from shared.mock_data import (
    RESEARCHER_ID_TYPES,
    ROLE_OPTIONS,
    ROLE_TOOLTIPS,
    person_display_name,
)
from shared.validation import (
    affiliation_is_missing,
    affiliation_row_is_required,
    field_is_missing,
    field_is_required,
)

# The person editor's subsections, in order. Each is a content card (right shell)
# AND a left-rail Sections nav entry. Researcher IDs lead the form: importing
# from ORCID here autofills the rest, so it's the first thing a user sees rather
# than something to scroll down for.
PERSON_SECTIONS = [
    ("ids", "Researcher IDs", "tabler:id-badge-2"),
    ("identity", "Identity & contact", "tabler:user"),
    ("affiliations", "Affiliations", "tabler:building-bank"),
    ("roles", "Roles", "tabler:shield"),
    ("save", "Save", "tabler:device-floppy"),
]


# ---------------------------------------------------------------------------
# Left people list. Membership, order and every stable object_id come from the
# COMMITTED registry; the text each card DISPLAYS comes from that person's draft
# when one exists, so Clear and Discard show on the card immediately.
# ---------------------------------------------------------------------------
def _initials(person: dict) -> str:
    a = (person.get("first_name") or " ")[:1]
    b = (person.get("last_name") or " ")[:1]
    return (a + b).upper().strip() or "?"


def _person_card(person: dict, active: bool, draft: dict | None = None):
    """One People-list card. `person`, the COMMITTED record, is the source of the
    card's identity: `object_id`, its key, and every drag, select and remove
    target, since registry membership, order and stable ids only ever come from
    STORE_PEOPLE. `draft`, when this person HAS a working draft, is what the
    VISIBLE name, initials and roles resolve from instead, so Clear's
    blank-person draft and Discard's dropped draft both show on the card
    immediately rather than only after a Save. The test is explicit key/None:
    `list_pane` passes `drafts.get(object_id)` and it is never tested for
    truthiness, so a deliberately blanked draft still wins."""
    oid = person["object_id"]
    display = draft if draft is not None else person
    roles = ", ".join(display.get("roles") or []) or "No role assigned"
    # Drag handle: the only draggable element in the card, so a drag can only
    # start from here, never from the "open" button or the trash icon. Reorder
    # itself is handled entirely in the browser (assets/reorder.js), which reads
    # `data-object-id` off the card below to report the new order.
    handle = html.Span(
        icon("tabler:grip-vertical", 16),
        className="person-card__handle",
        draggable="true",
        title="Drag to reorder",
    )
    # The card body is a button (selects/edits the person); the trash sits beside
    # it (removes the person), mirroring the Variables tab's open/remove split,
    # so a click on the trash never also selects the card.
    open_btn = html.Button(
        id=ids.person_card(oid),
        n_clicks=0,
        className="person-card__open",
        children=dmc.Group(
            gap="sm",
            wrap="nowrap",
            children=[
                dmc.Avatar(_initials(display), radius="xl", color="blue", size="sm"),
                html.Div(
                    [
                        dmc.Text(person_display_name(display), fw=600, size="sm"),
                        # A span rather than a dmc.Text so the FULL
                        # comma-separated list can live in the native hover
                        # `title`, which dmc.Text has no prop for; the Mantine
                        # xs/dimmed typography is applied in
                        # .person-card__roles instead. The card clamps it to two
                        # complete lines; nothing is ever half-clipped.
                        html.Span(roles, title=roles, className="person-card__roles"),
                    ]
                ),
            ],
        ),
    )
    remove = dmc.Tooltip(
        label="Remove person",
        children=dmc.ActionIcon(
            icon("tabler:trash", 14),
            id=ids.person_remove(oid),
            n_clicks=0,
            variant="subtle",
            color="red",
            size="sm",
        ),
    )
    return html.Div(
        className="person-card" + (" person-card--active" if active else ""),
        key=f"person-card-{oid}",
        **{"data-object-id": oid},
        children=[handle, open_btn, html.Div(remove, className="person-card__remove")],
    )


def list_pane(data: dict, active_id, drafts=None):
    """The People list card: count + "Add person" + one card per committed
    person, each card's visible name/initials/roles resolved draft-over-
    committed (see `_person_card`). Membership, order and count stay exactly the
    committed registry's; only what each card DISPLAYS can follow a draft.
    """
    # No role-based ranking: cards stay in whatever order the store holds
    # (insertion order, rewritten by a drag reorder).
    people = data.get("people", [])
    drafts = drafts or {}
    cards = [
        _person_card(p, p["object_id"] == active_id, drafts.get(p["object_id"])) for p in people
    ]
    return [
        dmc.Group(
            justify="space-between",
            className="people-pane__head",
            children=[
                dmc.Text(f"People ({len(people)})", fw=700, size="sm", id="people-count"),
                dmc.Button(
                    "Add person",
                    id=ids.add_person_btn("head"),
                    size="xs",
                    leftSection=icon("tabler:plus", 14),
                ),
            ],
        ),
        # The pane grows downward as people are added, then scrolls after ~3 so it
        # never collides with the frozen Sections nav below.
        html.Div(cards, className="people-pane__scroll"),
    ]


# ---------------------------------------------------------------------------
# Left-rail Sections nav
# ---------------------------------------------------------------------------
def sections_nav():
    """One frozen card style: the same clickable step nav whether or not a person
    is selected yet, with no separate disabled placeholder card."""
    steps = [
        html.Li(stepcard(ids.person_stepcard(anchor), i + 1, label, ids.person_card_dom_id(anchor)))
        for i, (anchor, label, _icon) in enumerate(PERSON_SECTIONS)
    ]
    return section_nav_card(steps, title="Jump to a section", subtitle=None)


def workspace_class(has_person: bool) -> str:
    """The workspace grid's className. `has-person` retunes the left-rail row
    split (see the `.investigators-workspace` rules in assets/styles.css)."""
    return "workspace-split investigators-workspace" + (" has-person" if has_person else "")


# ---------------------------------------------------------------------------
# Right editor (renders the DRAFT for the active person)
# ---------------------------------------------------------------------------
def _text_field(
    person,
    field,
    label,
    *,
    required=False,
    full=False,
    placeholder="",
    textarea=False,
    show_errors=False,
):
    value = person.get(field) or ""
    missing = required and show_errors and field_is_missing(person, field)
    common = {
        "id": ids.person_field(field),
        "label": label,
        "value": value,
        "placeholder": placeholder,
        "withAsterisk": required,
        "error": "Required" if missing else None,
        "className": "field" + (" field--full" if full else ""),
    }
    return dmc.Textarea(autosize=True, minRows=2, **common) if textarea else dmc.TextInput(**common)


def _identity_card(person, show_errors):
    # Required identity fields. Email is required only while this person carries
    # the Data Submitter role (shared/validation.py). The same predicate drives
    # both the asterisk and the error, so the two can never disagree.
    required_fields = [
        _text_field(
            person,
            "first_name",
            "First name",
            required=True,
            placeholder="e.g. Emma",
            show_errors=show_errors,
        ),
        _text_field(person, "middle", "Middle initial", placeholder="e.g. K"),
        _text_field(
            person,
            "last_name",
            "Last name",
            required=True,
            placeholder="e.g. Rodriguez",
            show_errors=show_errors,
        ),
        _text_field(
            person,
            "email",
            "Email address",
            required=field_is_required(person, "email"),
            full=True,
            placeholder="name@institution.edu",
            show_errors=show_errors,
        ),
    ]
    # Optional contact + full mailing address.
    optional_fields = [
        _text_field(person, "phone", "Phone number", placeholder="(206) 555-0100"),
        _text_field(person, "extension", "Extension", placeholder="e.g. 123"),
        _text_field(
            person, "address1", "Address line 1", full=True, placeholder="Street and number"
        ),
        _text_field(
            person,
            "address2",
            "Address line 2",
            full=True,
            placeholder="(Optional) Suite, building, etc.",
        ),
        _text_field(person, "city", "City", placeholder="e.g. Seattle"),
        _text_field(person, "state", "State / Province", placeholder="e.g. Washington"),
        _text_field(person, "zip", "Zip / Postal code", placeholder="e.g. 98115"),
        _text_field(person, "country", "Country", placeholder="e.g. U.S.A."),
    ]
    fields = required_fields + optional_fields

    return card(
        "Identity & contact",
        [html.Div(fields, className="field-grid")],
        id=ids.person_card_dom_id("identity"),
    )


def _affiliation_row(idx, aff, affiliations, show_errors):
    # "At least one meaningful affiliation", not one per row: only the first row
    # carries the requirement, and it only complains while NO row has a name, so
    # a blank extra row is never an error and cannot block Save.
    name_missing = show_errors and affiliation_is_missing(affiliations, idx)
    name_input = dmc.TextInput(
        id=ids.aff_field(idx, "name"),
        label="Institution / Organization",
        value=aff.get("name") or "",
        placeholder="e.g. University of Washington",
        withAsterisk=affiliation_row_is_required(idx),
        error="Required" if name_missing else None,
        className="field field--full",
    )
    children = [
        name_input,
        dmc.TextInput(
            id=ids.aff_field(idx, "ror_uri"),
            label="ROR ID (optional)",
            value=aff.get("ror_uri") or "",
            placeholder="https://ror.org/02bfn4816",
            className="field field--full",
        ),
    ]
    remove = dmc.Tooltip(
        label="Remove affiliation",
        children=dmc.ActionIcon(
            icon("tabler:trash", 16),
            id=ids.aff_remove(idx),
            variant="subtle",
            color="red",
            className="aff-remove",
        ),
    )
    # Stable key so React reconciles this row by identity, not list position, as
    # rows are added and removed. Mixing keyed and unkeyed siblings breaks that.
    return html.Div(
        [html.Div(children, className="field-grid"), remove],
        className="aff-row",
        key=f"aff-row-{idx}",
    )


def _affiliations_card(person, show_errors):
    affiliations = person.get("affiliations") or [{"name": "", "ror_uri": ""}]
    rows = [
        _affiliation_row(i, aff, affiliations, show_errors) for i, aff in enumerate(affiliations)
    ]
    add = dmc.Button(
        "Add another affiliation",
        id=ids.ADD_AFF_BTN,
        n_clicks=0,
        variant="subtle",
        size="xs",
        leftSection=icon("tabler:plus", 14),
    )
    # Keyed wrapper so the add button is keyed like the rows above it (see the
    # note in _researcher_ids_card): consistent keying stops React remounting rows.
    children = rows + [html.Div(add, key="aff-add-wrap")]
    return card("Affiliations", children, id=ids.person_card_dom_id("affiliations"))


# ---------------------------------------------------------------------------
# Researcher IDs (repeatable {type, value}; ORCID rows get an Import button).
# ---------------------------------------------------------------------------
# What the user is told when an ORCID lookup fails, per orcid_service status. The
# service's statuses are internal; the wording lives here, and nothing technical
# (exception, URL, HTTP body) is ever surfaced.
ORCID_STATUS_MESSAGES = {
    orcid_service.INVALID: "Enter a valid ORCID iD.",
    orcid_service.NOT_FOUND: "No ORCID record was found for this iD.",
    orcid_service.UNAVAILABLE: "ORCID lookup is unavailable right now. Please try again.",
}

# The slot collapses to nothing when empty (same `display: none` idiom the row's
# Import button already uses) rather than relying on a new CSS rule.
ORCID_STATUS_HIDDEN = {"display": "none"}


def orcid_status_slot():
    """The empty, hidden ORCID feedback slot, mounted once per person editor.

    Rebuilt empty by `editor_body` on every editor render, so switching
    investigator or reconstructing the editor clears any previous failure without
    a second callback writing to it.
    """
    return html.Div(
        id=ids.RID_ORCID_STATUS,
        style=ORCID_STATUS_HIDDEN,
        role="alert",
        **{"aria-live": "polite"},
    )


def orcid_status(status: str):
    """`(children, style)` for the ORCID status slot given a lookup status.

    A successful (or unrecognized) status returns the empty, hidden state, so the
    one callback that writes this slot also clears it on success.
    """
    message = ORCID_STATUS_MESSAGES.get(status)
    if not message:
        return None, ORCID_STATUS_HIDDEN
    alert = dmc.Alert(
        message,
        color="red",
        variant="light",
        mt="xs",
        icon=icon("tabler:alert-circle", 16),
    )
    return alert, None


def _researcher_id_row(idx, rid, oid):
    rid_type = (rid.get("type") or "").strip()
    # `value=""` (never None) keeps the Select a CONTROLLED component: handed
    # `None` it falls back to whatever it was last displaying, which is how one
    # person's "ORCID" used to survive into the next person's empty row. An empty
    # string matches no option, so the "Pick an ID type" placeholder shows.
    type_select = dmc.Select(
        id=ids.rid_type(idx, oid),
        label="ID type",
        data=RESEARCHER_ID_TYPES,
        value=rid_type,
        placeholder="Pick an ID type",
        clearable=True,
        className="field",
    )
    value_input = dmc.TextInput(
        id=ids.rid_value(idx, oid),
        label="Researcher ID",
        value=rid.get("value") or "",
        placeholder="0000-0002-1825-0097" if rid_type == "ORCID" else "ID",
        className="field",
    )
    # The "Import from ORCID" button is ALWAYS mounted; only its visibility
    # toggles with the ID type. Mounting it conditionally would inject a new
    # pattern-matching Input into an already-rendered row, which leaves Dash
    # without a click binding for it, so the import callback never fires. Keeping
    # it permanently in the tree registers it once, when the row is created, the
    # same way the remove button beside it is registered.
    import_btn = dmc.Button(
        "Import from ORCID",
        id=ids.rid_import(idx, oid),
        n_clicks=0,
        variant="light",
        size="sm",
        leftSection=icon("tabler:download", 14),
        className="field rid-import-btn",
        style=None if rid_type == "ORCID" else {"display": "none"},
    )
    fields = [type_select, value_input, import_btn]
    remove = dmc.Tooltip(
        label="Remove ID",
        children=dmc.ActionIcon(
            icon("tabler:trash", 16),
            id=ids.rid_remove(idx, oid),
            variant="subtle",
            color="red",
            className="aff-remove",
        ),
    )
    # Stable key so React reconciles rows by identity, not position, as rows are
    # added and removed. Scoped by person too, so another investigator's row 0 is
    # never reconciled into this one.
    return html.Div(
        [html.Div(fields, className="field-grid"), remove],
        className="aff-row",
        key=f"rid-row-{oid}-{idx}",
    )


def _researcher_ids_card(person):
    oid = person.get("object_id")
    rids = person.get("researcher_ids") or [{"type": "", "value": ""}]
    rows = [_researcher_id_row(i, rid, oid) for i, rid in enumerate(rids)]
    add = dmc.Button(
        "Add another ID",
        id=ids.ADD_RID_BTN,
        n_clicks=0,
        variant="subtle",
        size="xs",
        leftSection=icon("tabler:plus", 14),
    )
    intro = dmc.Text(
        "Persistent identifiers (ORCID, Researcher ID, Ocean Expert) that "
        "unambiguously identify this person.",
        c="dimmed",
        size="xs",
        mb="xs",
        id="rid-intro",
    )
    status = orcid_status_slot()
    # The rows are keyed html.Divs; wrap the intro + add siblings in keyed divs too
    # so EVERY child of this card body is keyed. Mixing keyed rows with unkeyed
    # siblings made React remount the rows on any re-render, silently dropping the
    # newly added "Import from ORCID" button's click handler (import never fired).
    # (DMC components don't accept a `key` prop, so the wrapper div carries it.)
    children = (
        [html.Div(intro, key="rid-intro-wrap")]
        + rows
        + [html.Div(status, key="rid-status-wrap"), html.Div(add, key="rid-add-wrap")]
    )
    return card("Researcher IDs", children, id=ids.person_card_dom_id("ids"))


def _role_chip(role: str):
    """A role chip wrapped in a tooltip describing what the role covers.

    The Chip still reads its ChipGroup context through the Tooltip wrapper, so
    selection continues to work; the Tooltip just adds the hover description.
    """
    slug = role.lower().replace(" ", "-").replace("/", "")
    chip = dmc.Chip(role, value=role, size="sm", id=f"role-chip-{slug}")
    tip = ROLE_TOOLTIPS.get(role)
    if not tip:
        return chip
    return dmc.Tooltip(chip, label=tip, withArrow=True, multiline=True, w=260, position="top")


def _roles_card(person):
    chips = [_role_chip(r) for r in ROLE_OPTIONS]
    group = dmc.ChipGroup(
        id=ids.roles_group(),
        multiple=True,
        value=person.get("roles") or [],
        children=dmc.Group(chips, gap="xs"),
    )
    return card(
        "Roles",
        [
            dmc.Text(
                "Select all roles this person plays. Hover a role to see what it covers.",
                c="dimmed",
                size="xs",
                mb="xs",
                id="roles-help",
            ),
            group,
        ],
        id=ids.person_card_dom_id("roles"),
    )


def saved_with_issues_toast(issues):
    """A transient warning toast summarizing what the just-saved person is missing.

    Save always commits the whole draft; this only reports, never blocking and
    never changing what was written. `issues` comes from
    `validation.person_issues`, so the toast and the red field cues cannot disagree.
    Returns None when there is nothing to report.
    """
    if not issues:
        return None
    summary = "; ".join(f"{label} is required" for label in issues)
    return dmc.Notification(
        id="person-saved-issues",
        action="show",
        color="yellow",
        title="Saved with issues",
        message=f"Saved with issues: {summary}.",
        icon=icon("tabler:alert-triangle", 16),
        autoClose=6000,
    )


def saved_with_issues_toast_multi(issues_by_person):
    """ONE aggregated warning toast for the header's Save & continue, when any
    of the people it just committed still has outstanding required-field
    issues. `issues_by_person` is `[(person, issues), ...]`, where `issues` is
    the same `validation.person_issues` shape `saved_with_issues_toast` reports
    for a single person. Returns None when nobody committed has any issues, so a
    clean Save & continue produces no toast at all, the same rule as a single
    Save."""
    parts = [
        f"{person_display_name(person)} ({', '.join(issues)})"
        for person, issues in issues_by_person
        if issues
    ]
    if not parts:
        return None
    return dmc.Notification(
        id="people-saved-issues",
        action="show",
        color="yellow",
        title="Saved with issues",
        message="Saved with issues: " + "; ".join(parts) + ".",
        icon=icon("tabler:alert-triangle", 16),
        autoClose=6000,
    )


def empty_state():
    """The right-hand pane when no investigator is selected."""
    return html.Div(
        empty_editor_state(
            "tabler:user-plus",
            "No person selected",
            "Add a person to get started. You'll be able to manage their contact "
            "details, affiliations, and roles here.",
            action=dmc.Button(
                "Add person",
                id=ids.add_person_btn("empty"),
                n_clicks=0,
                leftSection=icon("tabler:plus", 16),
            ),
        ),
        className="editor-scroll",
    )


def editor_body(person, show_errors: bool, revision=None):
    """The person editor for `person` (the active investigator's DRAFT), or the
    empty state when nothing is selected.

    `revision`, when given, becomes part of the scrolling card stack's React key.
    A structurally identical tree is reconciled in place, leaving every mounted
    DMC input holding what the user typed, so the repaint would be invisible; a
    new `revision` changes the key and forces fresh controls built from `person`.
    This is the same mechanism Variables, Dataset Information and Special
    Sections use to make Discard and Clear show up, and only those two actions
    pass one.
    """
    if person is None:
        return empty_state()

    # The "Remove person" action lives as a trash icon inside each person card in
    # the list (see _person_card), so the editor header is just the label.
    header = dmc.Group(
        justify="space-between",
        className="editor-pane__head",
        children=[
            dmc.Text(f"Editing: {person_display_name(person)}", fw=700, id="editing-label"),
        ],
    )
    # Scroll target for the "Save" nav step: the shared footer's own `footer_id`.
    footer = form_action_footer(
        save_id=ids.SAVE_PERSON_BTN,
        discard_id=ids.DISCARD_PERSON_BTN,
        clear_id=ids.CLEAR_PERSON_BTN,
        save_label="Save person",
        footer_id=ids.person_card_dom_id("save"),
    )
    # Researcher IDs first (ORCID import autofills the rest), then identity +
    # affiliations, then roles.
    cards = [
        _researcher_ids_card(person),
        _identity_card(person, show_errors),
        _affiliations_card(person, show_errors),
        _roles_card(person),
        footer,
    ]
    key = f"person-editor-{person.get('object_id')}"
    if revision is not None:
        key = f"{key}-{revision}"
    # The floating "Editing: <name>" header stays OUTSIDE the scroll box so it
    # isn't clipped; the cards + save footer scroll inside .editor-scroll.
    return [header, html.Div(dmc.Stack(cards, gap="md"), className="editor-scroll", key=key)]

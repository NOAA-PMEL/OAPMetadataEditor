"""Investigators tab: component factories (no callbacks, no state).

Everything the user sees in the tab is built here: the left People list cards,
the Sections nav card, and the person editor (Researcher IDs, Identity &
contact, Affiliations, Roles, actions footer) plus its empty state. Each builder is
a pure function of the values handed to it. `investigators.py` owns the Dash
wiring and `model.py` owns the state arithmetic.
"""

import dash_mantine_components as dmc
from dash import html

from backend_dash.domain import organization_fields
from backend_dash.services import orcid_service
from frontend_dash.shared import ids
from frontend_dash.shared.components import (
    card,
    empty_editor_state,
    help_label_props,
    icon,
    section_nav_card,
    stepcard,
)
from frontend_dash.shared.form_engine import form_action_footer
from backend_dash.domain.mock_data import (
    RESEARCHER_ID_TYPES,
    ROLE_OPTIONS,
    ROLE_TOOLTIPS,
    person_display_name,
)
from backend_dash.services.validation import (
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
    ("save", "Actions", "tabler:adjustments"),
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
# Cited Authors: the heading-row button and its compact read-only modal.
#
# Membership and ORDER come from the cited-author stores, never from the People
# list's order or from anyone's `roles`; the modal only shows that order and lets
# it be dragged. Person details are edited in the person editor, so there is no
# edit, delete or role control here, and nothing in the modal ever commits.
# ---------------------------------------------------------------------------
CITED_AUTHORS_HELP = "Drag authors to set their order in the dataset citation and generated XML."
CITED_AUTHORS_EMPTY = "No cited authors. Assign the Author role to someone in the People list."


def cited_authors_label(count: int) -> str:
    """The button's text. `count` is the EFFECTIVE (draft-over-committed) list's
    length, so an unsaved membership change shows immediately."""
    return f"View Cited Authors ({count})"


def cited_authors_button(count: int = 0):
    """The right-aligned action on the Investigators heading row. Only its
    `children` are rewritten as the count changes, so the button itself is
    mounted once and its click binding is never re-registered."""
    return dmc.Button(
        cited_authors_label(count),
        id=ids.CITED_AUTHORS_BTN,
        n_clicks=0,
        variant="light",
        size="sm",
        leftSection=icon("tabler:list-numbers", 16),
    )


def _cited_author_row(rank: int, entry: dict):
    """One modal row: 1-based rank, drag handle, effective name, affiliation.

    `data-object-id` is what assets/reorder.js reads back as the new order, the
    same contract the People cards use, so the browser only ever reports
    canonical person ids.
    """
    oid = entry["object_id"]
    affiliation = entry.get("affiliation") or ""
    body = [dmc.Text(entry.get("name") or "", fw=600, size="sm")]
    if affiliation:
        body.append(
            html.Span(affiliation, title=affiliation, className="cited-author-row__affiliation")
        )
    handle = html.Span(
        icon("tabler:grip-vertical", 16),
        className="cited-author-row__handle",
        draggable="true",
        title="Drag to reorder",
    )
    return html.Div(
        className="cited-author-row",
        key=f"cited-author-{oid}",
        **{"data-object-id": oid},
        children=[
            # Left as readable text, not decoration: the rank IS the author's
            # position in the citation, so it is announced along with the name.
            html.Span(str(rank), className="cited-author-row__rank"),
            handle,
            html.Div(body, className="cited-author-row__body"),
        ],
    )


def cited_authors_list(entries: list):
    """The modal body: the help line plus the ordered rows, or the empty state.

    `entries` is `model.resolve_authors`'s output, already resolved
    draft-over-committed against the People registry, so a renamed but unsaved
    investigator shows their working name here.
    """
    help_text = dmc.Text(CITED_AUTHORS_HELP, c="dimmed", size="xs", mb="sm")
    if not entries:
        return [help_text, dmc.Text(CITED_AUTHORS_EMPTY, c="dimmed", size="sm")]
    rows = [_cited_author_row(i + 1, entry) for i, entry in enumerate(entries)]
    return [help_text, html.Div(rows, id=ids.CITED_AUTHORS_LIST, className="cited-authors-list")]


def cited_authors_modal():
    """The modal shell, mounted closed once by `layout()`.

    Its X, Escape and backdrop close only set `opened` to False: closing is not a
    Save, and no callback listens for it.
    """
    return dmc.Modal(
        id=ids.CITED_AUTHORS_MODAL,
        title="Cited Authors",
        opened=False,
        centered=True,
        size="md",
        children=[],
    )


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
    description="",
):
    """One person field, captured by `model.person_from_snapshot` through its
    `ids.person_field` id like every other field here.

    `description` is the helper sentence for a field whose meaning needs one
    (when its value is exported, say), shown as a help tooltip beside the label.
    No field needs a callback of its own.
    """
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
    common.update(help_label_props(label, description))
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
        # person_name/suffix: optional, its own element, never folded into the
        # last name.
        _text_field(person, "suffix", "Name suffix", placeholder="e.g. Jr., III"),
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


def _aff_input(idx, aff, field, label, *, placeholder="", description="", textarea=False):
    """One affiliation-row control, captured by `model.person_from_snapshot`
    through its `ids.aff_field` id like every other field in the row."""
    common = {
        "id": ids.aff_field(idx, field),
        "label": label,
        "value": aff.get(field) or "",
        "placeholder": placeholder,
        "className": "field field--full",
    }
    common.update(help_label_props(label, description))
    return dmc.Textarea(autosize=True, minRows=2, **common) if textarea else dmc.TextInput(**common)


def _affiliation_row(idx, aff, affiliations, show_errors):
    # The row holds the organization's own DEFINITION (name, identifier,
    # description) and this reference's own annotations (role, comment); the
    # export writes the definition once and each reference's annotations with it
    # (see shared/organization_fields.py).
    aff = organization_fields.normalize_organization_row(aff)
    # "At least one meaningful affiliation", not one per row: only the first row
    # carries the requirement, and it only complains while NO row has a name, so
    # a blank extra row is never an error and cannot block Save.
    name_missing = show_errors and affiliation_is_missing(affiliations, idx)
    name_input = dmc.TextInput(
        id=ids.aff_field(idx, organization_fields.NAME),
        label="Institution / Organization",
        value=aff.get(organization_fields.NAME) or "",
        placeholder="e.g. University of Washington",
        withAsterisk=affiliation_row_is_required(idx),
        error="Required" if name_missing else None,
        className="field field--full",
    )
    children = [
        name_input,
        # `typed_pid`: the identifier and its own type. Not a ROR-only field any
        # more - an identifier of another authority keeps its type and is never
        # shown or exported as a ROR.
        _aff_input(
            idx,
            aff,
            organization_fields.IDENTIFIER_TYPE,
            "Identifier type",
            placeholder="e.g. ROR",
        ),
        _aff_input(
            idx,
            aff,
            organization_fields.IDENTIFIER_VALUE,
            "Organization identifier",
            placeholder="https://ror.org/02bfn4816",
        ),
        _aff_input(
            idx,
            aff,
            organization_fields.DESCRIPTION,
            "Organization description",
            textarea=True,
            description="About the organization itself; exported with its definition.",
        ),
        _aff_input(
            idx,
            aff,
            organization_fields.ROLE,
            "Affiliation role description",
            placeholder="e.g. Host institution",
            description="About this person's link to the organization, not the organization.",
        ),
        _aff_input(
            idx,
            aff,
            organization_fields.COMMENT,
            "Affiliation comment",
            textarea=True,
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
    affiliations = person.get("affiliations") or [organization_fields.empty_row()]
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
        children=dmc.Group(chips, gap="xs", className="roles-chips"),
    )
    # The exported `<dataset_contact><person>` reference's own optional <role> and
    # <comment>: free text about the relationship, NOT a role chip. They belong to
    # this person's record, so they stay with them when the Point of Contact
    # changes, and they are written only while this person holds that role.
    contact_annotations = [
        _text_field(
            person,
            "dataset_contact_role",
            "Dataset contact role description",
            full=True,
            placeholder="e.g. Scientific contact for carbonate measurements",
            description="Exported with the dataset contact reference while this person "
                        "has the Point of Contact role.",
        ),
        _text_field(
            person,
            "dataset_contact_comment",
            "Dataset contact comment",
            full=True,
            textarea=True,
            description="Optional note about contacting this person, exported the same way.",
        ),
    ]
    return card(
        "Roles",
        [
            group,
            html.Div(contact_annotations, className="field-grid"),
        ],
        id=ids.person_card_dom_id("roles"),
        help="Select all roles this person plays. Hover a role to see what it covers.",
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
    """ONE aggregated warning toast (currently unused: the header Save does not
    validate), when any
    of the people it just committed still has outstanding required-field
    issues. `issues_by_person` is `[(person, issues), ...]`, where `issues` is
    the same `validation.person_issues` shape `saved_with_issues_toast` reports
    for a single person. Returns None when nobody committed has any issues, so a
    clean commit produces no toast at all."""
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

    # Scroll target for the "Actions" nav step: the shared footer's own `footer_id`
    # (its anchor id keeps the historical "save" key).
    footer = form_action_footer(
        discard_id=ids.DISCARD_PERSON_BTN,
        clear_id=ids.CLEAR_PERSON_BTN,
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
    # No "Editing: <name>" header: the active card in the People list already
    # says who is being edited. The cards + actions footer scroll inside .editor-scroll.
    return [html.Div(dmc.Stack(cards, gap="md"), className="editor-scroll", key=key)]

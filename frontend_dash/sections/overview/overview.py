"""Overview tab: the dataset-wide review and export shell.

The tab is the record's read-only review, on the same 15/85 shell every editable
tab uses (`.workspace-split` plus the Investigators rail rules, which fix the left
rail in place):

  header       "Overview" + subtitle, with Preview XML / Download XML in the
               shared section header's existing right-hand action slot, and an
               "Includes unsaved changes" badge beside them when that is true.
  left rail    the validation attention card, then the "Review by section" nav.
  right column the four read-only review cards, as one ordinary stack inside the
               shared bounded `.editor-scroll` box. It leads with the first card,
               so its top edge sits level with the rail's alert card.

Two actions remain, because they act on the WHOLE record rather than on whichever
tab is being edited:

  Preview XML    still INERT. XSLT preview is deferred, so the button is present
                 and deliberately has no callback; nothing below touches it.
  Download XML   exports the CURRENT working metadata, unsaved changes included:
                 it finalizes the active dataset's drafts (every section) on a
                 copy, assembles and re-checks THAT snapshot, serializes it ONCE,
                 validates those bytes against the local OCADS v4.9 XSD, and starts
                 the download, with the outcome reported. It is read-only: it never
                 writes a live store, clears a draft, moves the saved baseline or
                 touches the database; saving is the header's one Save.

There is no visible Validate button. Editor validation is AUTOMATIC: rendering
this tab assembles the document, runs `validation.validate_document` exactly once,
and derives everything the tab shows from that single result _ the attention card,
the modal's complete issue list, the left-rail statuses and the review-card
statuses.

Download XML is deliberately NOT gated on that result. An ordinary missing field,
and an XSD error too, is reported rather than withheld: the file is exported, and
when the XSD rejects it the diagnostics are both shown here and appended to the
file as a trailing XML comment (`shared/schema_validation.append_validation_comment`),
so the copy the user sends on says what is wrong with it. Only findings marked
`blocks_export` stop it _ data the writer would have to pick between, merge or
discard _ and a genuine serializer defect keeps its own error path. Either way a
stopped export changes nothing and leaves every draft in place.

One snapshot, one assembler, no second source of truth: every live store resolved
DRAFT-over-committed (`dataset_state.document_inputs` into
`assemble_effective_document`). That is what the review cards show, what is
validated, and what Download XML writes. Viewing this tab commits
nothing; the badge comes from the boundary autosave's own unsaved-work check
(`dataset_persistence.has_unsaved_work`: working metadata against the last
confirmed database baseline), never from a draft merely existing.

The tab stays thin on purpose: assembly (`shared/document_assembler.py`),
validation (`shared/validation.validate_document`) and serialization
(`shared/xml_serializer.serialize_ocads_v49`) are pure services with no Dash
dependency, so a future backend endpoint can reuse all three unchanged.

XSD validation sits between serialization and download, in
`shared/schema_validation.py`, and runs on the exact serialized bytes. It is
separate from the editor result above: a clean editor review does not mean the XML
conforms, and schema diagnostics never overwrite the editor's attention counts.
"""

import base64
import datetime

import dash_mantine_components as dmc
from dash import ALL, Input, Output, State, ctx, dcc, html, no_update

from backend_dash.domain import descriptor_index, provenance, row_paths
from backend_dash.services import document_assembler, schema_validation, validation, xml_serializer
from backend_dash.descriptors.citation import CITATION_DESCRIPTOR
from backend_dash.descriptors.special_sections import SPECIAL_SECTIONS_DESCRIPTOR
from backend_dash.descriptors.variable_types import variable_type
from backend_dash.models import variables as variables_model
from frontend_dash.shared import (
    dataset_persistence,
    dataset_state,
    ids,
)
from frontend_dash.shared.components import icon, section_header, section_nav_card, toast
from frontend_dash.shared.dataset_callback_io import live_inputs, live_states
from backend_dash.services.document_assembler import assemble_effective_document
from backend_dash.domain.mock_data import person_display_name
from backend_dash.domain.value_units import unit_path

# Leaf indexes for the read-only review, derived ONCE from the same static
# descriptors the editors render from, so a field's review label is the field's
# own label and this module declares no copy of its own.
_CITATION_LEAVES = descriptor_index.leaf_index(CITATION_DESCRIPTOR)
_SPECIAL_LEAVES = descriptor_index.leaf_index(SPECIAL_SECTIONS_DESCRIPTOR)

# `specialized_type` is the Special Sections tab's own discriminator, not record
# content (see descriptors/special_sections.py: the serializer never reads it), so
# it is neither reviewed nor counted as "this section holds data".
_SPECIAL_UI_PATHS = ("specialized_type", "specialized_conflict")

# One entry per reviewed section, holding everything the four review cards and
# the four nav entries actually differ by: where "Edit section" navigates, and
# which DOM id the nav button scrolls to. The two orders below index into it, so
# a section is described once and the card builder, the nav builder and the
# status map all read the same row. The card body is the only other difference,
# and `_review_body` owns that one.
SECTION_CONFIG = {
    validation.SECTION_INVESTIGATORS: {"target": "investigators", "anchor": "investigators"},
    validation.SECTION_CITATION: {"target": "citation", "anchor": "citation"},
    validation.SECTION_VARIABLES: {"target": "variables", "anchor": "variables"},
    validation.SECTION_SPECIAL: {"target": "extensions", "anchor": "special"},
}
# The left rail's "Review by section" entries, in the tab order the user knows.
NAV_ORDER = (
    validation.SECTION_INVESTIGATORS,
    validation.SECTION_CITATION,
    validation.SECTION_VARIABLES,
    validation.SECTION_SPECIAL,
)
# The right column's review cards, top to bottom. One ordinary stack: every card
# goes through the same builder and is separated by `.editor-card`'s own margin,
# Special Sections included.
CARD_ORDER = (
    validation.SECTION_CITATION,
    validation.SECTION_INVESTIGATORS,
    validation.SECTION_VARIABLES,
    validation.SECTION_SPECIAL,
)
# A nav button carries its destination section id, so this reads it back to the
# validator label the two orders and the status map are keyed by.
_SECTION_BY_TARGET = {config["target"]: section for section, config in SECTION_CONFIG.items()}

# The review card's classes, expanded and collapsed. Both the builder and the
# nav callback below use these, so "open" means the same string in both places.
_CARD_CLASS = "editor-card overview-card"
_CARD_CLASS_COLLAPSED = f"{_CARD_CLASS} is-collapsed"

STATUS_READY = "ready"
STATUS_ATTENTION = "attention"
STATUS_EMPTY = "empty"
# Mantine colour names, not new tokens: the badge and the rail's status line read
# from the same map so the two can never disagree about a section.
_STATUS_COLOR = {STATUS_READY: "green", STATUS_ATTENTION: "orange", STATUS_EMPTY: "gray"}
_STATUS_TEXT = {STATUS_READY: "green", STATUS_ATTENTION: "orange", STATUS_EMPTY: "dimmed"}

INTRO = "Review the current record, then download the OCADS v4.9 XML."
CURRENT_NOTE = "This review shows the current record, including any unsaved changes."
UNSAVED_BADGE = "Includes unsaved changes"
EXPORT_LABEL = "Download XML"
READY_TITLE = "Everything looks ready"
XSD_NOTE = "OCADS v4.9 XSD validation runs when you download the XML."
BLOCKED_NOTE = (
    "Nothing was exported: these items cannot be represented in the exported "
    "file. Your unsaved changes are still in place."
)
EXPORT_ERROR = (
    "XML could not be generated because of an internal exporter error. Nothing was "
    "exported, and your unsaved changes are still in place."
)
COMMIT_ERROR = (
    "The current record could not be prepared for export, so nothing was "
    "exported. Your unsaved changes are still in place."
)
# The schema result's own headline. The download request SUCCEEDED in every case
# that reaches it, so none of these may read as a failure _ and none may claim
# the browser finished saving the file. Exporting writes nothing to the database.
EXPORT_TITLE = "XML download started."
# Said for an invalid or unavailable result, where the same diagnostics are in
# the file itself.
DIAGNOSTICS_IN_FILE = (
    "The same details are included as a comment at the end of the exported file."
)
DETAILS_LABEL = "View validation details"
# The read-only panel of everything imported that the editor does not own.
HISTORY_TITLE = "Imported archive and submission information"
HISTORY_NOTE = (
    "Imported submission and revision information is preserved from the source XML. "
    "The archive assigns official dates and versions. Current edits do not change "
    "these records, and Download XML carries them automatically."
)
# At most two issues are previewed in the rail; the modal always carries all of
# them, the two previewed ones included.
INLINE_ISSUE_LIMIT = 2
# Preview summaries are truncated so the attention card's height stays bounded
# whatever the validator reports; the untruncated message is in the modal.
_SUMMARY_CHARS = 90


def layout():
    return html.Div(
        className="shell-main__inner",
        children=[
            # The actions ride in the shared header's EXISTING right slot (the
            # same one Investigators uses for "Cited Authors"), not in a row of
            # their own above the review cards, so the review column starts at
            # its heading and lines up with the top of the rail's alert card.
            section_header("Overview", INTRO, right=_action_group()),
            # The render target is the EXISTING workspace grid, not a wrapper
            # around it: `.shell-main__inner` -> `.workspace-split` -> rail/pane is
            # a height chain (assets/styles.css), and an extra div in the middle
            # collapses it, so `.editor-scroll` stops being a bounded scroll box.
            # The class list is the Investigators rail's populated state, reused
            # verbatim: it fixes the LEFT RAIL, putting the attention card at the
            # top of the workspace and freezing the nav card in place below it, so
            # neither a longer attention card nor an opened review card can move
            # either one. It is a rail rule only; the right column is an ordinary
            # stack in its own bounded scroll box and its bottom edge is no longer
            # tied to the nav card's. `has-person` is unconditional: this tab has
            # no empty-selection state.
            # NOTE: `investigators-workspace` is used as a CLASS; the element id of
            # the same name (ids.INVESTIGATORS_WORKSPACE) stays unique to that tab.
            html.Div(
                id=ids.OVERVIEW_CONTENT,
                className="workspace-split investigators-workspace has-person",
            ),
            # Sits BELOW the aligned shell on purpose: it is a footnote about the
            # review, not part of the two columns whose bottoms must line up.
            dmc.Text(CURRENT_NOTE, c="dimmed", size="xs", mt="xs"),
            # Shared result modal, mounted closed and OUTSIDE the grid, so opening
            # it overlays the page and contributes nothing to the shell's flow or
            # its bottom alignment. Its X / Escape / backdrop close only set
            # `opened` to False; no callback listens, so closing can never save,
            # export or change state.
            dmc.Modal(
                id=ids.OVERVIEW_RESULT_MODAL,
                title="Validation results",
                opened=False,
                centered=True,
                size="lg",
                children=html.Div(id=ids.OVERVIEW_RESULT_BODY),
            ),
            # The download sink. Bytes go straight from memory to the browser:
            # no temporary file, no disk access, and no generated-XML store that
            # could go stale between clicks.
            dcc.Download(id=ids.OVERVIEW_DOWNLOAD),
            # Download XML's own toast sink, reusing the root NotificationProvider.
            # Mounted with the button, since nothing else writes it.
            html.Div(id=ids.OVERVIEW_NOTIFICATIONS),
        ],
    )


# ---------------------------------------------------------------------------
# The snapshot (through the ONE assembler; no second document shape exists)
# ---------------------------------------------------------------------------
def _effective(snapshot: dict) -> dict:
    """The dataset in `snapshot` resolved draft-over-committed: what the review
    shows, what is validated, and what Download XML writes.

    An ordinary tab click captures the mounted editor into its draft first, so
    edits the user typed but has not Saved are already in these stores; a capture
    that lands after this tab first rendered re-renders it (the live stores are
    the render's Inputs).
    """
    return assemble_effective_document(
        document_date=datetime.date.today().isoformat(),
        **dataset_state.document_inputs(snapshot),
    )


# ---------------------------------------------------------------------------
# Section status (derived from the ONE validation result, never re-validated)
# ---------------------------------------------------------------------------
def _has_values(values, skip=()) -> bool:
    for path, value in (values or {}).items():
        if path in skip:
            continue
        if not document_assembler.is_blank(value):
            return True
    return False


def _section_has_data(section: str, document: dict) -> bool:
    if section == validation.SECTION_INVESTIGATORS:
        return bool(document.get("people"))
    if section == validation.SECTION_CITATION:
        return _has_values(document.get("citation"))
    if section == validation.SECTION_VARIABLES:
        return bool(document.get("variables"))
    return _has_values((document.get("special") or {}).get("values"), skip=_SPECIAL_UI_PATHS)


def _section_states(issues: list, document: dict) -> dict:
    """`{section_label: state}` for every reviewed section.

    Presentation only: a section that holds data and drew no issue reads Ready,
    one nobody filled in reads Not started, and neither state gates the export.
    The canonical validator stays the only thing that decides what a record must
    contain, and no requirement is invented here.
    """
    states = {}
    for section, config in SECTION_CONFIG.items():
        section_issues = [i for i in issues if (i.get("section") or "") == section]
        has_data = _section_has_data(section, document)
        if section_issues:
            status = STATUS_ATTENTION
            count = len(section_issues)
            label = f"{count} issue{'' if count == 1 else 's'}"
        elif has_data:
            status, label = STATUS_READY, "Ready"
        else:
            status, label = STATUS_EMPTY, "Not started"
        states[section] = {
            "section": section,
            "target": config["target"],
            "anchor": config["anchor"],
            "status": status,
            "status_label": label,
            "issues": section_issues,
        }
    return states


def _blocking_issues(result: dict) -> list:
    """The findings that genuinely stop an export, off the canonical result.

    One traversal of the validator's own list, keyed on the flag
    `shared/validation._issue` sets; no predicate is re-implemented here.
    """
    return [issue for issue in (result.get("issues") or []) if issue.get("blocks_export")]


# ---------------------------------------------------------------------------
# Read-only review bodies (pure component construction from the EFFECTIVE document)
# ---------------------------------------------------------------------------
def _text(value) -> str:
    if value is None or value is False:
        return ""
    if value is True:
        return "Yes"
    return str(value).strip()


def review_leaf_text(leaf: dict, values: dict, path: str) -> str:
    """The review text of one leaf at a concrete `path`.

    A `value_unit` leaf shows its quantity WITH its actual unit: the editable
    unit stored beside the value, or the schema-fixed label. A units-only entry
    (a unit typed or imported with no number) is still shown, marked, so it can
    be corrected; a fixed label with no value is nothing _ no entry is created
    for an untouched fixed-unit field. Every other kind is its stored text.
    """
    value = _text(values.get(path))
    if leaf.get("kind") != "value_unit":
        return value
    fixed = leaf.get("unit_mode") == "fixed"
    unit = leaf.get("fixed_unit", "") if fixed else _text(values.get(unit_path(path)))
    if not value:
        return f"Unit: {unit} (value not supplied)" if unit and not fixed else ""
    return f"{value} {unit}".strip()


def _value_rows(leaves: dict, values, arrays, skip=()) -> list:
    """`[(label, text), ...]` for every non-blank leaf, in descriptor order.

    Labels come from the descriptor leaf itself, so the review never carries its
    own copy of a field name. Repeatable leaves are expanded over the row ids the
    record actually holds (`row_paths.concrete_paths`, which defers to
    `document_assembler.row_ids_for`, the same helper the validator and
    serializer walk rows with), so a removed row cannot reappear.

    The `(n)` in a repeatable label is a DISPLAY POSITION, counted over the rows
    that exist before any blank one is dropped, never the stored row id: rows
    `[0, 7]` read as `(1)` and `(2)`, and neither number ever reaches a path.
    """
    rows = []
    values = values or {}
    for template, leaf in leaves.items():
        if template in skip:
            continue
        label = leaf.get("label") or template.rsplit(".", 1)[-1].replace("_", " ").capitalize()
        array_path = row_paths.template_array_path(template)
        if array_path is None:
            text = review_leaf_text(leaf, values, template)
            if text:
                rows.append((label, text))
            continue
        for position, concrete in enumerate(
            row_paths.concrete_paths(template, values, arrays), start=1
        ):
            text = review_leaf_text(leaf, values, concrete)
            if text:
                rows.append((f"{label} ({position})", text))
    return rows


def _empty_body(message: str):
    return dmc.Text(message, c="dimmed", size="sm")


def _field_list(rows: list, empty: str):
    if not rows:
        return _empty_body(empty)
    return dmc.Stack(
        gap="xs",
        children=[
            html.Div(
                [
                    dmc.Text(label, c="dimmed", size="xs"),
                    dmc.Text(text, size="sm"),
                ]
            )
            for label, text in rows
        ],
    )


def _record_list(records: list, empty: str):
    """One row per person or variable: its name, then its supporting line."""
    if not records:
        return _empty_body(empty)
    return dmc.Stack(
        gap="xs",
        children=[
            html.Div(
                [
                    dmc.Text(name, fw=600, size="sm"),
                    dmc.Text(detail, c="dimmed", size="xs"),
                ]
            )
            for name, detail in records
        ],
    )


def _review_body(section: str, document: dict):
    if section == validation.SECTION_CITATION:
        # Every descriptor leaf this tab owns. Submission information is not one
        # of them any more: the archive owns it, and what was imported is shown,
        # read-only, by the imported-information panel instead.
        return _field_list(
            _value_rows(
                _CITATION_LEAVES, document.get("citation"), document.get("citation_arrays")
            ),
            "No dataset information yet.",
        )
    if section == validation.SECTION_INVESTIGATORS:
        return _record_list(
            [
                (
                    person_display_name(person),
                    ", ".join(person.get("roles") or []) or "No role selected",
                )
                for person in (document.get("people") or [])
            ],
            "No investigators yet.",
        )
    if section == validation.SECTION_VARIABLES:
        records = []
        for variable in document.get("variables") or []:
            registered = variable_type(variable.get("xsi_type")) or {}
            type_label = registered.get("label") or variable.get("xsi_type") or "Variable"
            name = variables_model.display_name(variable.get("values")) or type_label
            records.append((name, type_label))
        return _record_list(records, "No variables yet.")
    special = document.get("special") or {}
    return _field_list(
        _value_rows(
            _SPECIAL_LEAVES, special.get("values"), special.get("arrays"), skip=_SPECIAL_UI_PATHS
        ),
        "No special sections yet.",
    )


def _status_badge(state: dict):
    return dmc.Badge(
        state["status_label"],
        color=_STATUS_COLOR[state["status"]],
        variant="light",
        size="sm",
    )


def _review_card(state: dict, document: dict):
    """One read-only review card, built from the SAME `.editor-card` chrome the
    descriptor-driven editors use, so its border, padding, radius, title, chevron
    and inter-card margin are the established ones and assets/scrollspy.js already
    knows how to collapse it and how to scroll to it. All four sections go through
    this one builder; only `_review_body` differs between them.

    The "Edit section" control is a SIBLING of `.editor-card__toggle`, never a
    descendant: scrollspy.js collapses on `closest(".editor-card__toggle")`, so a
    click on Edit cannot also toggle the card on its way to navigating.
    """
    toggle = html.Button(
        className="editor-card__toggle",
        children=[
            html.Span(state["section"], className="editor-card__title-text"),
            icon("tabler:chevron-down", 18, className="editor-card__chevron"),
        ],
    )
    head = html.Div(
        className="editor-card__head",
        children=dmc.Group(
            justify="space-between",
            wrap="nowrap",
            gap="sm",
            children=[
                html.H3(toggle, className="editor-card__title"),
                dmc.Group(
                    gap="xs",
                    wrap="nowrap",
                    children=[
                        _status_badge(state),
                        dmc.Button(
                            "Edit section",
                            id=ids.overview_edit(state["target"]),
                            n_clicks=0,
                            variant="subtle",
                            size="xs",
                            leftSection=icon("tabler:pencil", 14),
                        ),
                    ],
                ),
            ],
        ),
    )
    return html.Section(
        id=review_card_dom_id(state["anchor"]),
        className=_CARD_CLASS_COLLAPSED,
        children=[
            head,
            html.Div(_review_body(state["section"], document), className="editor-card__body"),
        ],
    )


def review_card_dom_id(anchor: str) -> str:
    """The scroll target a "Review by section" nav button points at."""
    return f"review-{anchor}"


# ---------------------------------------------------------------------------
# Left rail
# ---------------------------------------------------------------------------
def _summary(issue: dict) -> str:
    text = f"{issue.get('section') or ''}: {issue.get('message') or ''}".strip(": ").strip()
    if len(text) <= _SUMMARY_CHARS:
        return text
    return text[: _SUMMARY_CHARS - 1].rstrip() + "…"


def _attention_card(issues: list):
    """The rail's top card: at most two issue summaries, plus the modal trigger
    only when there are more than two.

    Its height is bounded by construction (one heading, two truncated lines, one
    optional button), and the rail freezes the nav card's bottom edge regardless,
    so nothing this card shows can move the shell's baseline.
    """
    count = len(issues)
    if not count:
        return html.Div(
            className="people-pane",
            children=[
                dmc.Group(
                    gap="xs",
                    wrap="nowrap",
                    className="people-pane__head",
                    children=[
                        icon("tabler:circle-check-filled", 18, "#2f9e44"),
                        dmc.Text(READY_TITLE, fw=700, size="sm"),
                    ],
                ),
                dmc.Text(XSD_NOTE, c="dimmed", size="xs"),
            ],
        )

    heading = "1 item needs attention" if count == 1 else f"{count} items need attention"
    body = [
        dmc.Group(
            gap="xs",
            wrap="nowrap",
            className="people-pane__head",
            children=[
                icon("tabler:alert-triangle-filled", 18, "#c05600"),
                dmc.Text(heading, fw=700, size="sm"),
            ],
        ),
        dmc.Stack(
            gap="xs",
            children=[
                dmc.Text(_summary(issue), c="dimmed", size="xs")
                for issue in issues[:INLINE_ISSUE_LIMIT]
            ],
        ),
    ]
    if count > INLINE_ISSUE_LIMIT:
        body.append(
            dmc.Button(
                DETAILS_LABEL,
                id=ids.OVERVIEW_DETAILS_BTN,
                n_clicks=0,
                variant="subtle",
                size="xs",
                mt="xs",
            )
        )
    return html.Div(body, className="people-pane")


def _nav_card(states: dict):
    """The rail's "Review by section" card: one heading, four entries, each
    carrying its section's status.

    Reuses the shared `.section-nav-card` / `.stepcard` chrome, so a click scrolls
    to the matching review card and takes the established blue selected state
    through assets/scrollspy.js, with no callback of its own.
    """
    items = []
    for number, section in enumerate(NAV_ORDER, start=1):
        state = states[section]
        items.append(
            html.Li(
                html.Button(
                    id=ids.overview_step(state["target"]),
                    n_clicks=0,
                    className="stepcard",
                    **{"data-target": review_card_dom_id(state["anchor"])},
                    children=html.Span(
                        className="stepcard__body",
                        children=[
                            html.Span(
                                [
                                    html.Span(f"{number}.", className="stepcard__num"),
                                    f" {section}",
                                ],
                                className="stepcard__label",
                            ),
                            dmc.Text(
                                state["status_label"],
                                size="xs",
                                c=_STATUS_TEXT[state["status"]],
                            ),
                        ],
                    ),
                )
            )
        )
    return section_nav_card(items, title="Review by section", subtitle=None)


# ---------------------------------------------------------------------------
# Right column
# ---------------------------------------------------------------------------
def _changes_badge(has_changes: bool):
    """The "Includes unsaved changes" indicator, or nothing."""
    if not has_changes:
        return None
    return dmc.Badge(UNSAVED_BADGE, color="orange", variant="light", size="sm")


def _action_group():
    """Preview XML + Download XML for the shared section header's `right` slot.

    No separate row of its own: `shared.components.section_header` already has a
    right-hand action area (the same one Investigators puts "Cited Authors" in),
    so the review column starts at the heading and the buttons sit on the header's
    right edge. `.section-header` top-aligns that slot with the H2, so the group
    carries one ordinary Mantine margin-top to drop onto the subtitle's line;
    nothing is positioned absolutely or pulled with a negative margin. The
    unsaved-changes badge rides in the same group, filled by `render_overview`.

    Download XML is always enabled: an incomplete or schema-invalid record still
    produces a file, with its diagnostics reported and attached, so there is no
    readiness gate on this button and no callback writes its `disabled` prop (it
    only shows its loading state while the export runs).
    """
    return dmc.Group(
        justify="flex-end",
        gap="sm",
        mt="xs",
        children=[
            html.Span(id=ids.OVERVIEW_CHANGES_INDICATOR),
            # Inert by design: XSLT preview is deferred, so this button has no
            # callback and must not gain one in this pass.
            dmc.Button(
                "Preview XML",
                id=ids.OVERVIEW_PREVIEW_BTN,
                n_clicks=0,
                variant="default",
                size="sm",
                leftSection=icon("tabler:file-code", 16),
            ),
            dmc.Button(
                EXPORT_LABEL,
                id=ids.OVERVIEW_DOWNLOAD_BTN,
                n_clicks=0,
                variant="default",
                size="sm",
                leftSection=icon("tabler:download", 16),
            ),
        ],
    )


def _history_panel(history):
    """The read-only imported-information card, or None when the active dataset
    preserves nothing.

    Everything shown is derived from the stored snapshots by
    `provenance.provenance_summary`: an imported root `<initial_submission>` /
    `<revision>` (the archive's own record of this submission), archive-history
    identifiers, URLs and dates with the original submission and its revisions in
    source order, each submitter resolved against the FROZEN source definitions
    (never the editable People list), the source document's producer and date as
    imported context, and whether archive-specific content is preserved. Event
    order is the source's, never re-sorted by date. No control here edits, saves
    or clears anything; the same `.editor-card` chrome as the review cards.
    """
    summary = provenance.provenance_summary(history)
    if summary is None:
        return None
    rows = list(summary["rows"])
    for position, event in enumerate(summary["events"], start=1):
        detail = " · ".join(
            part
            for part in (
                f"version {event['version']}" if event["version"] else "",
                event["submission_date"],
                f"submitted by {event['submitter_label']}" if event["submitter_label"] else "",
                event["revision_description"],
            )
            if part
        )
        rows.append((f"{event['kind']} ({position})", detail or "(no details recorded)"))
    context = summary["source_context"]
    if context["document_date"] or context["document_source"]:
        producer = " · ".join(
            part
            for part in (
                f"produced by {context['document_source']}" if context["document_source"] else "",
                context["document_date"],
            )
            if part
        )
        rows.append(("Source document (imported context)", producer))
    if context["comment"]:
        rows.append(("Source document comment", context["comment"]))
    if summary["has_archive_specific_content"]:
        rows.append(("Archive-specific content", "Preserved verbatim (not shown)"))
    head = html.Div(
        className="editor-card__head",
        children=html.H3(
            html.Span(HISTORY_TITLE, className="editor-card__title-text"),
            className="editor-card__title",
        ),
    )
    body = html.Div(
        [
            dmc.Text(HISTORY_NOTE, c="dimmed", size="xs", mb="sm"),
            _field_list(rows, "No imported details were recorded."),
        ],
        className="editor-card__body",
    )
    return html.Section(className=_CARD_CLASS, children=[head, body])


def _review_column(states: dict, document: dict):
    """The right column: the four review cards as one stack, and nothing above
    them.

    The column leads with the first card so its top edge is the column's top edge,
    level with the alert card at the top of the rail. There is no heading block in
    front of it to offset the two: the section header already names the tab, and
    each card names its own section.

    Ordinary document flow inside the shared `.editor-scroll` box, on the shared
    `.workspace__content` wrapper the Variables editor already uses. Nothing
    stretches, spaces out or anchors a card: adjacent cards are separated by
    `.editor-card`'s own margin, and expanding one grows the stack downward and
    scrolls inside that box.
    """
    cards = [_review_card(states[section], document) for section in CARD_ORDER]
    history = _history_panel(document.get("provenance"))
    if history is not None:
        cards.append(history)
    return html.Div(cards, className="workspace__content")


# ---------------------------------------------------------------------------
# Validation report (the modal body: the COMPLETE list, previewed issues included)
# ---------------------------------------------------------------------------
def _issue_report(issues: list, *, blocked: bool = False):
    """Every issue the validator reported, in the validator's own order.

    Nothing is grouped, re-sorted or dropped, so the two summaries previewed in
    the attention card are in here too and the modal is a superset of the card by
    construction. `blocked` adds the note that the click was a Download XML, so
    the user knows no file was produced.
    """
    count = len(issues)
    heading = "1 item needs attention" if count == 1 else f"{count} items need attention"
    header = [dmc.Text(heading, fw=700, size="sm")]
    if blocked:
        header.append(dmc.Text(BLOCKED_NOTE, c="red", size="xs", mt=4))
    entries = []
    for issue in issues:
        context = " · ".join(
            part for part in (issue.get("section"), issue.get("label")) if part
        )
        entries.append(
            html.Div(
                [
                    dmc.Text(context, c="dimmed", size="xs") if context else None,
                    dmc.Text(issue.get("message") or "", size="sm"),
                ]
            )
        )
    return html.Div(header + [dmc.Stack(entries, gap="sm", mt="sm")])


def _passed_report():
    return html.Div(
        [
            dmc.Group(
                gap="xs",
                children=[
                    icon("tabler:circle-check-filled", 18, "#2f9e44"),
                    dmc.Text(READY_TITLE, fw=700, size="sm"),
                ],
            ),
            dmc.Text(XSD_NOTE, c="dimmed", size="xs", mt=4),
        ]
    )


def _error_report(message: str):
    return html.Div(
        [
            dmc.Group(
                gap="xs",
                children=[
                    icon("tabler:alert-circle-filled", 18, "#e03131"),
                    dmc.Text("Export failed", fw=700, size="sm"),
                ],
            ),
            dmc.Text(message, c="red", size="xs", mt=4),
        ]
    )


def _schema_report(result: dict):
    """The XSD outcome for the record that was just exported.

    Built from the SAME `schema_validation` helpers the file's own comment footer
    uses, so the screen and the file can never word an outcome differently. The
    download was requested in every case that reaches here, hence one title for all
    three statuses; only the colour and the summary change. Every diagnostic is listed _ nothing is truncated _ and each is
    rendered as text, never markup.
    """
    status = result["status"]
    messages = [
        schema_validation.format_schema_issue(issue) for issue in result.get("issues") or []
    ]
    body = [dmc.Text(schema_validation.validation_summary(result), size="sm")]
    if status != "valid":
        body.append(dmc.Text(DIAGNOSTICS_IN_FILE, size="xs", mt=4))
    body.extend(dmc.Text(message, size="xs", mt=4) for message in messages)
    return dmc.Alert(
        title=EXPORT_TITLE,
        color="green" if status == "valid" else "red",
        children=body,
    )


# ---------------------------------------------------------------------------
# Download XML
# ---------------------------------------------------------------------------
def build_download(live) -> tuple:
    """The four outputs of the Download XML callback for the live dataset `live`
    (values in `dataset_state.SNAPSHOT_KEYS` order): `(download, modal_opened,
    report, notification)`, each `no_update` where it does not apply.

    READ-ONLY by construction: the drafts are finalized on a detached copy, used
    only to read the effective record, and nothing here is written back to a
    store or handed to the persistence adapter. Neither the input nor any
    committed store, draft, saved baseline or database revision changes.
    """

    def stopped(report):
        # Nothing downloaded: only the reason is shown.
        return (no_update, True, report, no_update)

    current = dataset_state.snapshot_from_live(live)
    # A detached, drafts-committed COPY, used only to read the effective
    # record. It is never applied to a store and never persisted.
    prepared, _changed = dataset_state.finalize_snapshot_for_switch(current)
    if not dataset_state.is_valid_snapshot(prepared):
        return stopped(_error_report(COMMIT_ERROR))

    document = _effective(prepared)
    result = validation.validate_document(document)
    blocking = _blocking_issues(result)
    if blocking:
        # Data the writer cannot represent without choosing for the user or
        # dropping something. No XML is generated on this path at all, and
        # only the blocking findings are shown: the advisory ones are already
        # in the review behind this modal.
        return stopped(_issue_report(blocking, blocked=True))

    try:
        xml_bytes = xml_serializer.serialize_ocads_v49(document)
        filename = xml_serializer.export_filename(document)
    except (TypeError, ValueError, KeyError, AttributeError):
        # An exporter defect, not a user error: report it concisely, expose no
        # traceback, and leave every metadata store exactly as it was. The
        # exception types are listed rather than bare `Exception` so a genuine
        # programming error elsewhere still surfaces instead of being
        # swallowed as "internal exporter error".
        return stopped(_error_report(EXPORT_ERROR))

    # The serialized bytes are validated as they are, then handed on. A
    # passing result is returned untouched; otherwise the diagnostics are
    # appended AFTER the document element, so the metadata prefix is still
    # byte-for-byte what was validated.
    schema_result = schema_validation.validate_xml_bytes(xml_bytes)
    download_bytes = schema_validation.append_validation_comment(xml_bytes, schema_result)

    # Base64, so the bytes reach the browser exactly as generated. They never
    # touch the filesystem; `filename` is a sanitized basename used only as
    # the browser's suggested name, never as a server-side path.
    payload = {
        "content": base64.b64encode(download_bytes).decode("ascii"),
        "filename": filename,
        "type": "application/xml",
        "base64": True,
    }
    # The file is exported in all three schema cases, so the report is never
    # a failure notice. The modal is opened only when there is something to
    # act on; a clean result gets the short toast instead.
    valid = schema_result["status"] == "valid"
    note = toast("overview-export", EXPORT_LABEL, EXPORT_TITLE, "blue") if valid else no_update
    return (payload, not valid, _schema_report(schema_result), note)


# ---------------------------------------------------------------------------
# Callbacks
# ---------------------------------------------------------------------------
def register_callbacks(app):
    # ---- Automatic validation, from the EFFECTIVE dataset. The first trigger is
    # the workspace grid's own `id` prop, which fires once when this tab is
    # mounted. Assembly and validation each run EXACTLY ONCE per render, and the
    # attention card, the modal's issue list, the rail statuses, the review cards
    # and the unsaved-changes badge are all derived from that single snapshot, so
    # they cannot disagree. Nothing here writes a store, so viewing this tab never
    # commits a draft or moves the saved baseline. The Download XML button is not
    # among the outputs: it carries no readiness gate.
    #
    # The ACTIVE DATASET ID is what lets a dataset switch be completed while this
    # tab is the active one: switching does not navigate, so the grid is never
    # remounted. app.py's atomic switch writes every live store AND the active id
    # in ONE response, so exactly one rebuild happens, from one dataset's state.
    #
    # The live stores are Inputs too. No editor is mounted while this tab is, so
    # they change only when something replaces or commits the dataset (a switch,
    # an import, the header Save) or when the leaving tab's draft capture lands
    # after this tab first rendered _ exactly the cases the review must follow.
    # Dash does not run this while the tab is not mounted (its grid Input is
    # absent), so ordinary edits elsewhere never rebuild it.
    @app.callback(
        Output(ids.OVERVIEW_CONTENT, "children"),
        Output(ids.OVERVIEW_RESULT_BODY, "children"),
        Output(ids.OVERVIEW_CHANGES_INDICATOR, "children"),
        Input(ids.OVERVIEW_CONTENT, "id"),
        Input(ids.STORE_ACTIVE_DATASET_ID, "data"),
        # The registry-side unsaved-work summary (app.py), so the badge follows a
        # confirmed Save, reopen or Use latest even when no live store changed.
        Input(ids.STORE_DATASET_WORK, "data"),
        *live_inputs(),
        State(ids.OVERVIEW_RESULT_MODAL, "opened"),
    )
    def render_overview(_mounted, _active_dataset_id, work_summary, *args):
        *live, modal_open = args
        snapshot = dataset_state.snapshot_from_live(live)
        document = _effective(snapshot)
        result = validation.validate_document(document)
        issues = result.get("issues") or []
        states = _section_states(issues, document)

        rail = html.Div(
            [
                _attention_card(issues),
                html.Aside(_nav_card(states), className="left-rail__nav"),
            ],
            className="left-rail",
        )
        pane = html.Div(
            html.Div(_review_column(states, document), className="editor-scroll"),
            className="editor-pane",
        )
        # The modal body is filled now, with the COMPLETE list, so
        # "View validation details" only has to open it. A refresh caused only
        # by the stores (e.g. the header Save's commit) leaves an OPEN modal's
        # body alone, so the export outcome on screen is not replaced under the
        # user.
        stores_only = bool(ctx.triggered_prop_ids) and not any(
            component in (ids.OVERVIEW_CONTENT, ids.STORE_ACTIVE_DATASET_ID)
            for component in ctx.triggered_prop_ids.values()
        )
        if stores_only and modal_open:
            report = no_update
        else:
            report = _issue_report(issues) if issues else _passed_report()
        # The same unsaved-work definition as the leave-page warning and the
        # boundary autosave: working metadata vs the confirmed database baseline.
        badge = _changes_badge(
            dataset_persistence.active_has_unsaved_work(work_summary, snapshot)
        )
        return [rail, pane], report, badge

    # ---- "Review by section": clicking a rail entry OPENS its review card.
    # assets/scrollspy.js already scrolls to the card and takes the active
    # highlight on the same click, entirely in the browser; this adds the one
    # thing that needs the server, since the card's collapsed state is a Dash
    # prop. Only the clicked card's `className` is written and every other card
    # is left `no_update`, which keeps the existing multi-open policy: opening one
    # section never closes another, and a card the user collapsed by its own
    # header stays exactly as they left it.
    #
    # It re-renders nothing: `children` belong to `render_overview`, so no
    # validation runs, no store is read or written, and the review content is
    # untouched.
    @app.callback(
        [
            Output(review_card_dom_id(SECTION_CONFIG[section]["anchor"]), "className")
            for section in CARD_ORDER
        ],
        Input(ids.overview_step(ALL), "n_clicks"),
        prevent_initial_call=True,
    )
    def open_reviewed_card(_clicks):
        idle = [no_update] * len(CARD_ORDER)
        trigger = ctx.triggered_id
        # Guards the synthetic n_clicks=0 a freshly mounted button produces.
        if not isinstance(trigger, dict) or not ctx.triggered[0].get("value"):
            return idle
        section = _SECTION_BY_TARGET.get(trigger.get("section"))
        if section not in CARD_ORDER:
            return idle
        opened = list(idle)
        opened[CARD_ORDER.index(section)] = _CARD_CLASS
        return opened

    # ---- "View validation details": opening only. The body is already the full
    # list, so this neither validates nor re-renders anything.
    @app.callback(
        Output(ids.OVERVIEW_RESULT_MODAL, "opened"),
        Input(ids.OVERVIEW_DETAILS_BTN, "n_clicks"),
        prevent_initial_call=True,
    )
    def open_details(n_clicks):
        # The button is re-created whenever the tab is mounted (n_clicks -> 0) and
        # Dash fires the Input on that reset too, hence the truthy guard.
        return True if n_clicks else no_update

    # ---- The result modal is TRANSIENT per dataset, so a switch closes it: its
    # body is the previous dataset's issue list until `render_overview` above
    # refills it, and an open dialog left standing over a switch would show that
    # stale report. `opened` alone is written here; the body itself belongs to
    # the render callback, which is fed by the same active-dataset-id change, so
    # the two cannot disagree about which dataset is on screen.
    @app.callback(
        Output(ids.OVERVIEW_RESULT_MODAL, "opened", allow_duplicate=True),
        Input(ids.STORE_ACTIVE_DATASET_ID, "data"),
        prevent_initial_call=True,
    )
    def close_details_on_dataset_change(_active_dataset_id):
        return False

    # ---- Download XML: read-only, and ONE callback, so the snapshot that is
    # validated is the snapshot that is serialized. Its Input is the button; the
    # whole active dataset is State.
    #
    # The order is: finalize the drafts ON A COPY (the whole-dataset finalizer, so
    # the export reads the same effective record the Save would persist) ->
    # assemble THAT snapshot -> hard blockers -> serialize once -> XSD-validate
    # those exact bytes -> attach diagnostics -> start the download. The prepared
    # copy is never applied back to a live store and the persistence adapter is
    # never called: drafts, committed stores, the saved baseline, the database
    # revision and the unsaved-changes badge are exactly what they were. Every stop
    # along the way returns nothing but the report, so no download starts. Ordinary
    # editor and XSD findings stop nothing; only `blocks_export` findings and the
    # serializer's own defect path do.
    #
    # There is no editor mounted on this tab, so nothing newer than the snapshot
    # can be lost. While it runs, the dataset selector, Import, Saved datasets and
    # the header Save are disabled (`running`), and a click made while a transition
    # is already pending is ignored, so the export never reads a dataset that is
    # being switched or saved underneath it.
    @app.callback(
        Output(ids.OVERVIEW_DOWNLOAD, "data"),
        Output(ids.OVERVIEW_RESULT_MODAL, "opened", allow_duplicate=True),
        Output(ids.OVERVIEW_RESULT_BODY, "children", allow_duplicate=True),
        Output(ids.OVERVIEW_NOTIFICATIONS, "children"),
        Input(ids.OVERVIEW_DOWNLOAD_BTN, "n_clicks"),
        State(ids.STORE_PENDING_DATASET_SWITCH, "data"),
        *live_states(),
        running=[
            (Output(ids.OVERVIEW_DOWNLOAD_BTN, "loading"), True, False),
            (Output(ids.HEADER_DATASET_SELECT, "disabled"), True, False),
            (Output(ids.HEADER_IMPORT_BTN, "disabled"), True, False),
            (Output(ids.HEADER_SAVED_BTN, "disabled"), True, False),
            (Output(ids.HEADER_SAVE_BTN, "disabled"), True, False),
        ],
        prevent_initial_call=True,
    )
    def download_xml(n_clicks, pending, *live):
        """Export the current working record's XML. Writes nothing else."""
        # The button is re-created whenever the tab is mounted (n_clicks -> 0)
        # and Dash fires the Input on that reset too, hence the truthy guard.
        if not ctx.triggered[0].get("value") or pending is not None:
            return (no_update,) * 4
        return build_download(live)

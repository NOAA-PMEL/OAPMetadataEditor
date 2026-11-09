"""Investigators tab: layout and Dash wiring.

The single editor of people, implementing the v4.9 "enter each person once,
reference everywhere" model. Left is the people list you populate; right is the
editor for the selected person (identity, affiliations, roles) with ORCID import
and red highlighting on empty required fields. Components live in `view.py`, pure
state arithmetic in `model.py`.

  people-store          COMMITTED registry: the people as of the last commit, in
                        their saved order. Written only by Add, Delete and Reorder
                        here, by the whole-dataset commit the header Save and the
                        dataset-switch autosave perform (app.py), and by the
                        header Import modal's import.
  person-drafts-store   UNCOMMITTED editor state per object_id. Every ordinary
                        edit (typing, affiliation and researcher-ID rows, ORCID
                        results) lands here, so editing never rewrites committed
                        records and switching people keeps what was typed.
  active-person-store   the current selection.
  validated-people-store  object_ids whose Save has been attempted, which gates
                        the red required-field cues.
  cited-authors-store   COMMITTED citation relationship: an ORDERED list of
                        references to people, where position is author rank.
                        Separate from the registry above on purpose, so People
                        order can never decide citation order and no person
                        detail is duplicated.
  cited-authors-draft-store  its UNCOMMITTED working list. None means "no
                        citation draft"; {"authors": []} is a real, explicitly
                        empty one. Written by the Author chip and the Cited
                        Authors modal's drag, committed by the header Save.

The Author role chip stays in the Roles card, but it is a synchronized
PROJECTION of the cited-author list, not a second source of truth: toggling it
edits membership in that list (`_sync_authors`), and nothing derives author order
from `person["roles"]` or from the People list.

People are identified by a stable `object_id`, never by list position, so
reordering or deleting one never moves another's values.

Draft capture: the person editor's inputs are not callbacks of their own, so the
typed values live in the DOM until something re-renders or unmounts the editor.
Every such callback therefore captures the whole editor into the ACTIVE person's
draft first (`_capture`), so nothing typed is lost and a draft can never land on
a different investigator.
"""

import time

from dash import ALL, Input, Output, State, ctx, html, no_update

from backend_dash.domain import reference_integrity
from backend_dash.services import orcid_service
from backend_dash.descriptors.citation import CITATION_DESCRIPTOR
from backend_dash.descriptors.special_sections import SPECIAL_SECTIONS_DESCRIPTOR
from backend_dash.descriptors.variable_types import VARIABLE_TYPES
from backend_dash.models import variables as variables_model
from frontend_dash.shared import ids
from frontend_dash.shared.capture_boundary import acknowledgement, capture_boundary_decision
from frontend_dash.shared.components import section_header

from . import view
from backend_dash.models import investigators

# Person-reference paths, DISCOVERED from each editor's descriptor (every
# `personSelect` leaf, with repeatable rows collapsed to a row template), never
# a hand-maintained list. Derived once from static descriptors and never mutated.
# A descriptor with no person reference yields an empty tuple, and sanitizing
# against it returns the document unchanged.
CITATION_PERSON_PATHS = reference_integrity.person_paths(CITATION_DESCRIPTOR)
SPECIAL_PERSON_PATHS = reference_integrity.person_paths(SPECIAL_SECTIONS_DESCRIPTOR)
# Variables: one descriptor per xsi_type, so the templates are resolved per
# variable record (its instance_id → its own type's descriptor).
_VARIABLE_PERSON_PATHS: dict = {
    v_type["xsi_type"]: reference_integrity.person_paths(v_type.get("descriptor") or {})
    for v_type in VARIABLE_TYPES
}


def _variable_person_paths(variables_data, instance_id) -> tuple:
    """The person-reference templates for ONE variable record, from its own
    xsi_type's descriptor. Empty for an unknown/removed instance_id."""
    v = variables_model.find((variables_data or {}).get("variables", []), instance_id)
    if v is None:
        return ()
    return _VARIABLE_PERSON_PATHS.get(v["xsi_type"], ())


# ---------------------------------------------------------------------------
# The live person editor, as pattern-matching State. Shared by every callback
# that has to capture what's on screen before the editor is re-rendered or
# unmounted. Order matters: it IS the `snapshot` tuple model.person_from_snapshot
# expects. All-ALL patterns resolve to empty lists when the tab (or a card) isn't
# mounted, which `model.snapshot_is_empty` treats as "nothing to capture".
# ---------------------------------------------------------------------------
_S_PERSON_FIELDS = [
    State(ids.person_field(ALL), "value"),
    State(ids.person_field(ALL), "id"),
]
_S_AFF_FIELDS = [
    State(ids.aff_field(ALL, ALL), "value"),
    State(ids.aff_field(ALL, ALL), "id"),
]
_S_RID_TYPE_VALUE = State(ids.rid_type(ALL, ALL), "value")
_S_RID_TYPE_ID = State(ids.rid_type(ALL, ALL), "id")
_S_RID_VALUE = [
    State(ids.rid_value(ALL, ALL), "value"),
    State(ids.rid_value(ALL, ALL), "id"),
]
_S_ROLES = State(ids.roles_group(ALL), "value")

# Full snapshot (9 states).
EDITOR_STATES = (
    _S_PERSON_FIELDS
    + _S_AFF_FIELDS
    + [_S_RID_TYPE_VALUE, _S_RID_TYPE_ID]
    + _S_RID_VALUE
    + [_S_ROLES]
)
# Same, minus the two props `edit_draft` takes as INPUTS instead (a component-prop
# can't be both Input and State in one callback):
#   - the researcher-ID *type* values, since a type change re-renders that row
#     to show or hide its ORCID button;
#   - the Roles value, since a role change re-renders the editor so Email's
#     native `withAsterisk` follows the draft's roles immediately (Data Submitter
#     makes Email required) rather than waiting for the next Save.
EDITOR_STATES_LIVE_RID_TYPE_ROLES = (
    _S_PERSON_FIELDS + _S_AFF_FIELDS + [_S_RID_TYPE_ID] + _S_RID_VALUE
)


def editor_captured(drafts, data, active_id, snapshot) -> bool:
    """Whether the on-screen person editor was read back at a capture boundary.

    A selected person's editor is always mounted, so an empty read-back (`snapshot`
    is the nine editor States) means it was NOT captured and the coordinated
    transition must settle with an error rather than save stale drafts. With
    nobody selected, or a stale selection, there is legitimately nothing to read.
    """
    expected = investigators.draft_for(drafts, data, active_id) is not None
    return not expected or not investigators.snapshot_is_empty(snapshot)


def _unchanged(new, old) -> bool:
    """True when a computed store value is structurally identical to the current
    one (None/{}/[] count as the same emptiness), so the callback can `no_update`
    instead of triggering a pointless re-render."""
    return new == old or (not new and not old)


def _write(new, old):
    """`no_update` when nothing actually changed, else the new value."""
    return no_update if _unchanged(new, old) else new


# ---------------------------------------------------------------------------
# Cited authors: the ordered citation relationship, kept OUT of the people
# registry. STORE_PEOPLE owns person details and its own list order; the two
# cited-author stores own citation membership and rank, and nothing here reads
# People order to decide it. The Author role chip is a synchronized PROJECTION of
# this list, written in one direction only (chip change -> `_sync_authors`).
# ---------------------------------------------------------------------------
# The cited-author list in force, with references to people who are no longer
# registered dropped. The arithmetic itself lives in `model.effective_authors`,
# which the dataset-switch autosave reuses; this alias keeps the call sites below
# reading the same as they always have. Never manufactures a draft: it only reads.
_effective_authors = investigators.effective_authors


def _sync_authors(cited, cited_draft, data, object_id, is_author):
    """The cited-author DRAFT to write so `object_id`'s membership matches the
    Author chip, or `no_update` when the effective list already agrees.

    Selecting Author appends them LAST; deselecting removes them. Neither touches
    any other author's rank, and neither writes the committed list.
    """
    current = _effective_authors(cited, cited_draft, data)
    updated = investigators.sync_author_role(current, object_id, is_author)
    if updated == current:
        return no_update
    return investigators.cited_payload(updated)


def _clear_author_draft(cited_draft):
    """Drop the working citation list (a Save committed it, or a Discard reverted
    it). `no_update` when there was no draft to begin with."""
    return no_update if cited_draft is None else None


# ---------------------------------------------------------------------------
# Static layout: containers filled by the render callbacks below.
# ---------------------------------------------------------------------------
def layout():
    return html.Div(
        className="shell-main__inner",
        children=[
            section_header(
                "Investigators",
                "Add the people who contributed to this dataset.",
                # The heading row's existing right-hand slot, previously unused
                # here: the Cited Authors action sits in it, so nothing about the
                # shell's widths, alignment or the workspace below changes.
                right=view.cited_authors_button(),
            ),
            # Mounted closed and rebuilt only through its `children`, so its click
            # binding is registered once and closing it can never commit.
            view.cited_authors_modal(),
            html.Div(
                id=ids.INVESTIGATORS_WORKSPACE,
                className="workspace-split investigators-workspace",
                children=[
                    # Left rail (30%): the People list card on top, then a persistent
                    # Sections nav card below. Right (70%): the selected person's editor.
                    html.Div(
                        className="left-rail",
                        children=[
                            html.Div(id=ids.PEOPLE_LIST, className="people-pane"),
                            html.Aside(id=ids.PEOPLE_NAV, className="left-rail__nav"),
                        ],
                    ),
                    html.Div(id=ids.PERSON_EDITOR, className="editor-pane"),
                ],
            ),
        ],
    )


# ---------------------------------------------------------------------------
# Callbacks
# ---------------------------------------------------------------------------
def register_callbacks(app):
    def _capture(drafts, data, active_id, snapshot):
        """`drafts` with the on-screen editor folded into the ACTIVE person's
        draft. Returns `drafts` untouched when there is nothing on screen, no
        selection, or a stale selection (a deleted person)."""
        base = investigators.draft_for(drafts, data, active_id)
        if base is None or investigators.snapshot_is_empty(snapshot):
            return drafts
        return investigators.set_draft(drafts, active_id, investigators.person_from_snapshot(base, snapshot))

    # ---- Left people list: registry membership, order, count and every stable
    # object_id come from STORE_PEOPLE, while each card's DISPLAYED name,
    # initials and roles follow that person's draft when one exists
    # (view.list_pane tests this by key/None, never truthiness) and the committed
    # record otherwise. That is what makes Clear's blank-person draft and
    # Discard's dropped draft show on the card immediately. STORE_PERSON_DRAFTS
    # is written only at editing BOUNDARIES (Clear, Discard, Save, adding,
    # selecting or leaving a person), never per keystroke, so this repaints only
    # at those boundaries.
    @app.callback(
        Output(ids.PEOPLE_LIST, "children"),
        Input(ids.STORE_PEOPLE, "data"),
        Input(ids.STORE_ACTIVE_PERSON, "data"),
        Input(ids.STORE_PERSON_DRAFTS, "data"),
    )
    def render_list(data, active_id, drafts):
        return view.list_pane(investigators.registry(data), active_id, drafts)

    # ---- Right editor: the ACTIVE person's draft (falling back to the committed
    # record when no draft exists yet), plus the validation cues.
    @app.callback(
        Output(ids.PERSON_EDITOR, "children"),
        Input(ids.STORE_ACTIVE_PERSON, "data"),
        Input(ids.STORE_PERSON_DRAFTS, "data"),
        Input(ids.STORE_VALIDATED_PEOPLE, "data"),
        State(ids.STORE_PEOPLE, "data"),
    )
    def render_editor(active_id, drafts, validated, data):
        person = investigators.draft_for(drafts, data, active_id)
        show_errors = person is not None and active_id in set(validated or [])
        return view.editor_body(person, show_errors)

    # ---- Cited Authors: the heading button's count and the modal's body, both
    # from the EFFECTIVE (draft-over-committed) citation list. People and the
    # person drafts are Inputs so a rename, a delete or an Author-chip change
    # repaints the list without a second callback; person drafts are only written
    # at editing boundaries, so this is not a per-keystroke render. Order comes
    # only from the citation list, never from the People list's order.
    @app.callback(
        Output(ids.CITED_AUTHORS_BTN, "children"),
        Output(ids.CITED_AUTHORS_MODAL, "children"),
        Input(ids.STORE_CITED_AUTHORS, "data"),
        Input(ids.STORE_CITED_AUTHORS_DRAFT, "data"),
        Input(ids.STORE_PEOPLE, "data"),
        Input(ids.STORE_PERSON_DRAFTS, "data"),
    )
    def render_cited_authors(cited, cited_draft, data, drafts):
        refs = _effective_authors(cited, cited_draft, data)
        entries = investigators.resolve_authors(refs, data, drafts)
        return view.cited_authors_label(len(entries)), view.cited_authors_list(entries)

    # ---- Opening the modal is a capture BOUNDARY, not a Save: the mounted editor
    # is folded into the active person's draft first, so an unsaved name shows in
    # the list, and only the modal's `opened` flag is written besides. Closing it
    # (X, Escape, backdrop) is handled entirely by DMC setting `opened` back to
    # False, with no callback listening, so nothing can commit on close.
    @app.callback(
        Output(ids.CITED_AUTHORS_MODAL, "opened"),
        Output(ids.STORE_PERSON_DRAFTS, "data", allow_duplicate=True),
        Input(ids.CITED_AUTHORS_BTN, "n_clicks"),
        *EDITOR_STATES,
        State(ids.STORE_ACTIVE_PERSON, "data"),
        State(ids.STORE_PERSON_DRAFTS, "data"),
        State(ids.STORE_PEOPLE, "data"),
        prevent_initial_call=True,
    )
    def open_cited_authors(
        n_clicks,
        pf_vals,
        pf_ids,
        af_vals,
        af_ids,
        rt_vals,
        rt_ids,
        rv_vals,
        rv_ids,
        roles_vals,
        active_id,
        drafts,
        data,
    ):
        if not n_clicks:
            return no_update, no_update
        snapshot = (pf_vals, pf_ids, af_vals, af_ids, rt_vals, rt_ids, rv_vals, rv_ids, roles_vals)
        return True, _write(_capture(drafts, data, active_id, snapshot), drafts)

    # ---- Modal drag reorder (assets/reorder.js reports the new object_id order
    # after the browser has done the dragging, exactly as it does for the People
    # and Variables lists). This writes the citation DRAFT only: reordering in the
    # modal is never a commit. A drag that changes nothing creates no draft.
    @app.callback(
        Output(ids.STORE_CITED_AUTHORS_DRAFT, "data", allow_duplicate=True),
        Input(ids.STORE_CITED_AUTHORS_REORDER, "data"),
        State(ids.STORE_CITED_AUTHORS, "data"),
        State(ids.STORE_CITED_AUTHORS_DRAFT, "data"),
        State(ids.STORE_PEOPLE, "data"),
        prevent_initial_call=True,
    )
    def reorder_cited_authors(reorder, cited, cited_draft, data):
        order = (reorder or {}).get("order") or []
        if not order:
            return no_update
        current = _effective_authors(cited, cited_draft, data)
        # Defensive by the same rule the People list uses: unknown ids in the
        # reported order are ignored and any current author the event left out is
        # appended, so a malformed event can reorder but never drop an author.
        updated = investigators.apply_author_order(current, order)
        if updated == current:
            return no_update
        return investigators.cited_payload(updated)

    # ---- Left-rail Sections card: one frozen card style, the same clickable
    # step nav whether or not a person is selected yet.
    @app.callback(
        Output(ids.PEOPLE_NAV, "children"),
        Output(ids.INVESTIGATORS_WORKSPACE, "className"),
        Input(ids.STORE_ACTIVE_PERSON, "data"),
        State(ids.STORE_PEOPLE, "data"),
    )
    def render_nav(active_id, data):
        has_person = investigators.find(investigators.registry(data)["people"], active_id) is not None
        return view.sections_nav(), view.workspace_class(has_person)

    # ---- The ONE structural callback: add / select / remove / reorder.
    # Selecting and adding switch the editor, and removing can re-render it, so
    # each of those branches captures the outgoing editor into its draft first.
    # Reorder deliberately doesn't: it changes committed order only, which the
    # editor doesn't render.
    # Every button here is re-created by `render_list` (n_clicks reset to 0), and
    # Dash fires the Input on that reset too, hence the truthy-value guard.
    @app.callback(
        Output(ids.STORE_PEOPLE, "data"),
        Output(ids.STORE_ACTIVE_PERSON, "data"),
        Output(ids.STORE_PERSON_DRAFTS, "data"),
        Output(ids.STORE_VALIDATED_PEOPLE, "data"),
        # Reference integrity: deleting an investigator has to clear their id out
        # of every descriptor-confirmed `personSelect` field in the same callback
        # return, committed AND draft, or the reference outlives the person and
        # survives Save / Discard / navigation / form reconstruction. Every other
        # branch below returns `no_update` for all six, so nothing unrelated is
        # rewritten.
        Output(ids.STORE_VARIABLE_VALUES, "data", allow_duplicate=True),
        Output(ids.STORE_VARIABLE_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION, "data", allow_duplicate=True),
        Output(ids.STORE_CITATION_DRAFT, "data", allow_duplicate=True),
        Output(ids.STORE_SPECIAL_VALUES, "data", allow_duplicate=True),
        Output(ids.STORE_SPECIAL_DRAFT, "data", allow_duplicate=True),
        # ...and out of the citation relationship, committed AND draft, so a
        # deleted investigator can never remain a cited author. A draft that was
        # None stays None: a deletion never manufactures one.
        Output(ids.STORE_CITED_AUTHORS, "data", allow_duplicate=True),
        Output(ids.STORE_CITED_AUTHORS_DRAFT, "data", allow_duplicate=True),
        Input(ids.add_person_btn(ALL), "n_clicks"),
        Input(ids.person_card(ALL), "n_clicks"),
        Input(ids.person_remove(ALL), "n_clicks"),
        Input(ids.STORE_PEOPLE_REORDER, "data"),
        *EDITOR_STATES,
        State(ids.STORE_PEOPLE, "data"),
        State(ids.STORE_ACTIVE_PERSON, "data"),
        State(ids.STORE_PERSON_DRAFTS, "data"),
        State(ids.STORE_VALIDATED_PEOPLE, "data"),
        State(ids.STORE_VARIABLES, "data"),
        State(ids.STORE_VARIABLE_VALUES, "data"),
        State(ids.STORE_VARIABLE_DRAFTS, "data"),
        State(ids.STORE_CITATION, "data"),
        State(ids.STORE_CITATION_DRAFT, "data"),
        State(ids.STORE_SPECIAL_VALUES, "data"),
        State(ids.STORE_SPECIAL_DRAFT, "data"),
        State(ids.STORE_CITED_AUTHORS, "data"),
        State(ids.STORE_CITED_AUTHORS_DRAFT, "data"),
        prevent_initial_call=True,
    )
    def registry_action(
        _add,
        _cards,
        _removes,
        reorder,
        pf_vals,
        pf_ids,
        af_vals,
        af_ids,
        rt_vals,
        rt_ids,
        rv_vals,
        rv_ids,
        roles_vals,
        data,
        active_id,
        drafts,
        validated,
        variables_data,
        var_values,
        var_drafts,
        citation_values,
        citation_draft,
        special_values,
        special_draft,
        cited,
        cited_draft,
    ):
        # The four investigator-owned outputs, then the eight reference-integrity
        # ones (six dependent documents + the two citation stores); only the
        # delete branch ever writes the latter.
        idle = (no_update,) * 12
        trig = ctx.triggered_id
        if trig is None:
            return idle

        # Drag-and-drop reorder (assets/reorder.js reports the new object_id
        # order after the browser has done the dragging). This changes the
        # REGISTRY's order only: the citation stores are deliberately left alone,
        # so dragging the People list can never re-rank the cited authors.
        if trig == ids.STORE_PEOPLE_REORDER:
            order = (reorder or {}).get("order") or []
            if not order:
                return idle
            return (
                _write(investigators.apply_order(data, order), data),
                no_update,
                no_update,
                no_update,
            ) + (no_update,) * 8

        # Everything else is a click; ignore the synthetic firing that follows
        # each list repaint (buttons mount with n_clicks=0).
        if not isinstance(trig, dict) or not ctx.triggered[0].get("value"):
            return idle

        snapshot = (pf_vals, pf_ids, af_vals, af_ids, rt_vals, rt_ids, rv_vals, rv_ids, roles_vals)
        captured = _capture(drafts, data, active_id, snapshot)
        kind = trig.get("type")

        if kind == "add-person":
            new_data, object_id = investigators.add_person(data)
            return (new_data, object_id, _write(captured, drafts), no_update) + (no_update,) * 8

        if kind == "person-card":
            clicked = trig["id"]
            new_active = no_update if clicked == active_id else clicked
            return (no_update, new_active, _write(captured, drafts), no_update) + (no_update,) * 8

        if kind == "person-remove":
            removed = trig["id"]
            # A stale delete event for someone already gone rewrites nothing.
            if investigators.find(investigators.registry(data)["people"], removed) is None:
                return idle
            new_data, new_active = investigators.remove_person(data, removed, active_id)
            # Drop the deleted person's draft and validation entry so nothing is
            # left pointing at an investigator who is no longer in the registry.
            new_drafts = investigators.drop_draft(captured, removed)
            new_validated = investigators.clear_attempted(validated, removed)
            # ...and clear their canonical id out of every dependent document.
            # Each sanitizer returns the SAME object when it found no reference,
            # so `_write` turns an unaffected store into `no_update`; a draft that
            # is None stays None (a deletion never manufactures one). Array
            # structure, row ids, record ids and record order are untouched: only
            # descriptor-confirmed person-reference leaves are cleared.
            new_var_values = reference_integrity.sanitize_by_record(
                var_values, lambda iid: _variable_person_paths(variables_data, iid), removed
            )
            new_var_drafts = reference_integrity.sanitize_by_record(
                var_drafts, lambda iid: _variable_person_paths(variables_data, iid), removed
            )
            new_citation = reference_integrity.sanitize_values(
                citation_values, CITATION_PERSON_PATHS, removed
            )
            new_citation_draft = reference_integrity.sanitize_draft(
                citation_draft, CITATION_PERSON_PATHS, removed
            )
            new_special = reference_integrity.sanitize_values(
                special_values, SPECIAL_PERSON_PATHS, removed
            )
            new_special_draft = reference_integrity.sanitize_draft(
                special_draft, SPECIAL_PERSON_PATHS, removed
            )
            # ...and out of the citation relationship. Both layers are pruned
            # against the NEW registry, so no dangling author id survives, while
            # every remaining author keeps its rank. A citation draft that did not
            # exist is not created here.
            remaining = new_data["people"]
            new_cited = investigators.cited_payload(
                investigators.sanitize_authors(investigators.cited_registry(cited), remaining)
            )
            new_cited_draft = (
                no_update
                if cited_draft is None
                else _write(
                    investigators.cited_payload(
                        investigators.sanitize_authors(investigators.cited_registry(cited_draft), remaining)
                    ),
                    cited_draft,
                )
            )
            return (
                _write(new_data, data),
                no_update if new_active == active_id else new_active,
                _write(new_drafts, drafts),
                _write(new_validated, validated),
                no_update if new_var_values is var_values else new_var_values,
                no_update if new_var_drafts is var_drafts else new_var_drafts,
                no_update if new_citation is citation_values else new_citation,
                no_update if new_citation_draft is citation_draft else new_citation_draft,
                no_update if new_special is special_values else new_special,
                no_update if new_special_draft is special_draft else new_special_draft,
                _write(new_cited, cited),
                new_cited_draft,
            )

        return idle

    # ---- Draft-only editing: add/remove an affiliation, add/remove a researcher
    # ID, change a researcher-ID type, or change the Roles selection. Each branch
    # captures the whole editor first, so nothing typed is lost in the re-render
    # that follows. The COMMITTED registry is never touched here.
    #
    # This is ALSO the single synchronization point between the Author chip and
    # the canonical cited-author list: the chip is a projection, so selecting it
    # appends this person to the end of the effective citation DRAFT and
    # deselecting it removes them, without disturbing any other author's rank. The
    # committed citation list is never written here, and the People list's order
    # is never consulted.
    @app.callback(
        Output(ids.STORE_PERSON_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_CITED_AUTHORS_DRAFT, "data", allow_duplicate=True),
        Input(ids.ADD_AFF_BTN, "n_clicks"),
        Input(ids.ADD_RID_BTN, "n_clicks"),
        Input(ids.aff_remove(ALL), "n_clicks"),
        Input(ids.rid_remove(ALL, ALL), "n_clicks"),
        Input(ids.rid_type(ALL, ALL), "value"),
        Input(ids.roles_group(ALL), "value"),
        *EDITOR_STATES_LIVE_RID_TYPE_ROLES,
        State(ids.STORE_ACTIVE_PERSON, "data"),
        State(ids.STORE_PERSON_DRAFTS, "data"),
        State(ids.STORE_PEOPLE, "data"),
        State(ids.STORE_CITED_AUTHORS, "data"),
        State(ids.STORE_CITED_AUTHORS_DRAFT, "data"),
        prevent_initial_call=True,
    )
    def edit_draft(
        _addaff,
        _addrid,
        _rmaff,
        _rmrid,
        rt_vals,
        roles_vals,
        pf_vals,
        pf_ids,
        af_vals,
        af_ids,
        rt_ids,
        rv_vals,
        rv_ids,
        active_id,
        drafts,
        data,
        cited,
        cited_draft,
    ):
        idle = (no_update, no_update)
        trig = ctx.triggered_id
        base = investigators.draft_for(drafts, data, active_id)
        if trig is None or base is None:
            return idle
        snapshot = (pf_vals, pf_ids, af_vals, af_ids, rt_vals, rt_ids, rv_vals, rv_ids, roles_vals)
        if investigators.snapshot_is_empty(snapshot):
            return idle
        person = investigators.person_from_snapshot(base, snapshot)
        clicked = ctx.triggered[0].get("value")

        if trig == ids.ADD_AFF_BTN:
            if not clicked:  # the button was just re-created (n_clicks -> 0)
                return idle
            person = investigators.add_affiliation(person)
        elif trig == ids.ADD_RID_BTN:
            if not clicked:
                return idle
            person = investigators.add_researcher_id(person)
        elif isinstance(trig, dict) and trig.get("type") == "aff-remove":
            if not clicked:
                return idle
            person = investigators.remove_affiliation(person, trig["idx"])
        elif isinstance(trig, dict) and trig.get("type") == "rid-remove":
            if not clicked:
                return idle
            person = investigators.remove_researcher_id(person, trig["idx"])
        # A researcher-ID *type* change and a Roles change both fall through: the
        # snapshot already carries the new value and the re-render is what applies
        # it, showing or hiding the row's ORCID button and making Email's native
        # `withAsterisk` follow the draft's roles (required only while Data
        # Submitter is selected, cleared the moment it is deselected). Save
        # validation reads those same draft roles through shared/validation.py.
        # If the draft ends up identical, for instance because this fired on a
        # re-render, nothing is written and the cycle stops.
        #
        # The citation draft follows the SAME captured roles, so the chip and the
        # canonical list can never drift apart; when the membership already
        # matches, `_sync_authors` returns `no_update` and no draft is created.
        return (
            _write(investigators.set_draft(drafts, active_id, person), drafts),
            _sync_authors(
                cited, cited_draft, data, active_id, investigators.person_has_author_role(person)
            ),
        )

    # ---- ORCID import: the only place that talks to an external service, and
    # the only trigger for it is this per-row button. The result is merged into
    # the ACTIVE person's draft, never into the committed registry and never into
    # another investigator.
    # This is also the ONLY writer of the inline ORCID status slot: it sets the
    # message on failure and clears it on success in the same invocation, so no
    # second callback competes for that Output. Any other clearing is handled by
    # `render_editor` rebuilding the editor (which recreates the slot empty), so
    # a message can never outlive the investigator it belongs to.
    @app.callback(
        Output(ids.STORE_PERSON_DRAFTS, "data", allow_duplicate=True),
        Output(ids.RID_ORCID_STATUS, "children"),
        Output(ids.RID_ORCID_STATUS, "style"),
        Input(ids.rid_import(ALL, ALL), "n_clicks"),
        *EDITOR_STATES,
        State(ids.STORE_ACTIVE_PERSON, "data"),
        State(ids.STORE_PERSON_DRAFTS, "data"),
        State(ids.STORE_PEOPLE, "data"),
        prevent_initial_call=True,
    )
    def import_from_orcid(
        _clicks,
        pf_vals,
        pf_ids,
        af_vals,
        af_ids,
        rt_vals,
        rt_ids,
        rv_vals,
        rv_ids,
        roles_vals,
        active_id,
        drafts,
        data,
    ):
        trig = ctx.triggered_id
        if not isinstance(trig, dict) or not ctx.triggered[0].get("value"):
            return no_update, no_update, no_update
        base = investigators.draft_for(drafts, data, active_id)
        snapshot = (pf_vals, pf_ids, af_vals, af_ids, rt_vals, rt_ids, rv_vals, rv_ids, roles_vals)
        if base is None or investigators.snapshot_is_empty(snapshot):
            return no_update, no_update, no_update
        person = investigators.person_from_snapshot(base, snapshot)
        # `lookup` never raises and never returns a record unless it succeeded;
        # it reports WHICH failure happened so the slot can say so.
        result = orcid_service.lookup(investigators.researcher_id_value(person, trig["idx"]))
        if result.status != orcid_service.OK:
            # Nothing is applied and the draft is left exactly as it was. The
            # editor does not re-render, so everything typed stays on screen and
            # is picked up by the next capture.
            children, style = view.orcid_status(result.status)
            return no_update, children, style
        person = investigators.apply_orcid(person, result.record)
        # Success: merged into this person's DRAFT only (never committed), and the
        # slot is explicitly cleared here so a previous failure can't survive even
        # when the merged draft happens to be unchanged.
        children, style = view.orcid_status(result.status)
        return _write(investigators.set_draft(drafts, active_id, person), drafts), children, style

    # ---- Clear: empty this person's WORKING form. The draft is REPLACED with
    # pristine `empty_person` defaults, so every editable value goes, ORCID-merged
    # ones included, leaving the single blank affiliation and researcher-ID row a
    # new person starts with. Because the draft is replaced rather than dropped,
    # leaving the tab and coming back keeps the cleared state instead of
    # rebuilding from the committed record: an uncommitted editing operation,
    # never a revert-to-committed (that is Discard's job below) and never a
    # delete. Roles go with it, so the re-render drops Email's Data-Submitter
    # asterisk, hides the ORCID import button and restores the "Pick an ID type"
    # placeholder.
    # The person stays selected and is NOT deleted; the committed store is not
    # written until Save. The Save attempt is forgotten so the red cues clear, and
    # the stale ORCID message is cleared in this same callback rather than by
    # adding another writer for that slot. No other investigator is touched.
    # Same forced-remount reasoning as Discard (below): dropping/replacing the
    # draft alone doesn't change what a mounted DMC control is showing, so this
    # writes PERSON_EDITOR.children directly with a fresh `revision`.
    @app.callback(
        Output(ids.STORE_PERSON_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_VALIDATED_PEOPLE, "data", allow_duplicate=True),
        Output(ids.RID_ORCID_STATUS, "children", allow_duplicate=True),
        Output(ids.RID_ORCID_STATUS, "style", allow_duplicate=True),
        Output(ids.PERSON_EDITOR, "children", allow_duplicate=True),
        # Clear blanks this person's roles, the Author chip included, so their
        # citation reference goes with them, in the working DRAFT only. Every
        # other author keeps their rank and the committed list is untouched.
        Output(ids.STORE_CITED_AUTHORS_DRAFT, "data", allow_duplicate=True),
        Input(ids.CLEAR_PERSON_BTN, "n_clicks"),
        State(ids.STORE_ACTIVE_PERSON, "data"),
        State(ids.STORE_PERSON_DRAFTS, "data"),
        State(ids.STORE_VALIDATED_PEOPLE, "data"),
        State(ids.STORE_PEOPLE, "data"),
        State(ids.STORE_CITED_AUTHORS, "data"),
        State(ids.STORE_CITED_AUTHORS_DRAFT, "data"),
        prevent_initial_call=True,
    )
    def clear_person(n_clicks, active_id, drafts, validated, data, cited, cited_draft):
        if not n_clicks or active_id is None:
            return (no_update,) * 6
        new_drafts = investigators.blank_draft(drafts, active_id)
        new_validated = investigators.clear_attempted(validated, active_id)
        children, style = view.orcid_status(orcid_service.OK)
        person = new_drafts.get(active_id)
        show_errors = person is not None and active_id in set(new_validated)
        editor = view.editor_body(person, show_errors, revision=time.monotonic_ns())
        return (
            _write(new_drafts, drafts),
            _write(new_validated, validated),
            children,
            style,
            editor,
            _sync_authors(cited, cited_draft, data, active_id, False),
        )

    # ---- Discard changes: REVERT the selected person to their last committed
    # record. Only THEIR draft is dropped; every other investigator's draft, and
    # every committed record including this one, is untouched. The person is not
    # deleted and the committed registry is not written.
    # Forced remount for the same reason as Clear: dropping the draft alone does
    # not change what a mounted DMC control is showing (Variables'
    # `discard_variable` carries the fuller explanation), so this writes
    # PERSON_EDITOR.children directly with a fresh `revision`.
    @app.callback(
        Output(ids.STORE_PERSON_DRAFTS, "data", allow_duplicate=True),
        Output(ids.PERSON_EDITOR, "children", allow_duplicate=True),
        # Discard also reverts the citation relationship to its last COMMITTED
        # membership and order, by dropping the working list outright. The
        # committed list is not written, and nothing is deleted.
        Output(ids.STORE_CITED_AUTHORS_DRAFT, "data", allow_duplicate=True),
        Input(ids.DISCARD_PERSON_BTN, "n_clicks"),
        State(ids.STORE_ACTIVE_PERSON, "data"),
        State(ids.STORE_PEOPLE, "data"),
        State(ids.STORE_PERSON_DRAFTS, "data"),
        State(ids.STORE_VALIDATED_PEOPLE, "data"),
        State(ids.STORE_CITED_AUTHORS_DRAFT, "data"),
        prevent_initial_call=True,
    )
    def discard_person(n_clicks, active_id, data, drafts, validated, cited_draft):
        if not n_clicks or active_id is None:
            return no_update, no_update, no_update
        committed = investigators.find(investigators.registry(data)["people"], active_id)
        if committed is None:
            return no_update, no_update, no_update
        new_drafts = investigators.drop_draft(drafts, active_id)
        show_errors = active_id in set(validated or [])
        editor = view.editor_body(committed, show_errors, revision=time.monotonic_ns())
        return _write(new_drafts, drafts), editor, _clear_author_draft(cited_draft)

    # ---- Leaving the tab via an ORDINARY top tab click unmounts the whole
    # editor, so capture on the way out, into the working draft only and never
    # the committed registry. The header Save never navigates: it captures through
    # `capture_for_dataset_boundary` below and app.py's coordinated transition
    # commits. This is the app shell's own tab-click Input, and the
    # click that switches sections still sees the editor's live values here. When
    # the tab isn't mounted every editor State is empty and this no-ops.
    @app.callback(
        Output(ids.STORE_PERSON_DRAFTS, "data", allow_duplicate=True),
        Input(ids.section_tab(ALL), "n_clicks"),
        *EDITOR_STATES,
        State(ids.STORE_ACTIVE_PERSON, "data"),
        State(ids.STORE_PERSON_DRAFTS, "data"),
        State(ids.STORE_PEOPLE, "data"),
        prevent_initial_call=True,
    )
    def capture_on_leave(
        _tabs,
        pf_vals,
        pf_ids,
        af_vals,
        af_ids,
        rt_vals,
        rt_ids,
        rv_vals,
        rv_ids,
        roles_vals,
        active_id,
        drafts,
        data,
    ):
        if not ctx.triggered[0].get("value"):
            return no_update
        snapshot = (pf_vals, pf_ids, af_vals, af_ids, rt_vals, rt_ids, rv_vals, rv_ids, roles_vals)
        return _write(_capture(drafts, data, active_id, snapshot), drafts)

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
        Output(ids.STORE_PERSON_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_INVESTIGATORS_SWITCH_READY, "data"),
        Input(ids.DATASET_SWITCH_TIMER, "n_intervals"),
        *EDITOR_STATES,
        State(ids.STORE_ACTIVE_PERSON, "data"),
        State(ids.STORE_PERSON_DRAFTS, "data"),
        State(ids.STORE_PEOPLE, "data"),
        State(ids.STORE_ACTIVE_SECTION, "data"),
        State(ids.STORE_PENDING_DATASET_SWITCH, "data"),
        prevent_initial_call=True,
    )
    def capture_for_dataset_boundary(
        _n_intervals,
        pf_vals,
        pf_ids,
        af_vals,
        af_ids,
        rt_vals,
        rt_ids,
        rv_vals,
        rv_ids,
        roles_vals,
        active_id,
        drafts,
        data,
        active_section,
        pending,
    ):
        should_capture, ready_payload = capture_boundary_decision(
            switching=ctx.triggered_id == ids.DATASET_SWITCH_TIMER,
            pending=pending,
            active_section=active_section,
            section="investigators",
        )
        if not should_capture:
            return no_update, no_update
        snapshot = (pf_vals, pf_ids, af_vals, af_ids, rt_vals, rt_ids, rv_vals, rv_ids, roles_vals)
        captured = editor_captured(drafts, data, active_id, snapshot)
        # Every accepted transition gets an acknowledgement.
        ready = acknowledgement(ready_payload, captured) or no_update
        # Only the ACTIVE person's draft is rewritten, so every other
        # investigator's unsaved edits survive untouched. The cited-author draft
        # lives in its own store and is not touched here at all.
        return _write(_capture(drafts, data, active_id, snapshot), drafts), ready

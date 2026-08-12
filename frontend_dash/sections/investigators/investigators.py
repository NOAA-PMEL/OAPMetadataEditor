"""Investigators tab: layout and Dash wiring.

The single editor of people, implementing the v4.9 "enter each person once,
reference everywhere" model. Left is the people list you populate; right is the
editor for the selected person (identity, affiliations, roles) with ORCID import
and red highlighting on empty required fields. Components live in `view.py`, pure
state arithmetic in `model.py`.

  people-store          COMMITTED registry: the last explicitly SAVED people, in
                        their saved order. Written only by Add, Delete, Reorder
                        and Save here, plus the Autofill tab's import.
  person-drafts-store   UNCOMMITTED editor state per object_id. Every ordinary
                        edit (typing, affiliation and researcher-ID rows, ORCID
                        results) lands here, so editing never rewrites committed
                        records and switching people keeps what was typed.
  active-person-store   the current selection.
  validated-people-store  object_ids whose Save has been attempted, which gates
                        the red required-field cues.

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

from descriptors.citation import CITATION_DESCRIPTOR
from descriptors.special_sections import SPECIAL_SECTIONS_DESCRIPTOR
from descriptors.variable_types import VARIABLE_TYPES
from sections.variables import model as variables_model
from shared import ids, orcid_service, reference_integrity, validation
from shared.components import section_header
from state import adjacent_sections, continue_payload

from . import model, view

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


def _unchanged(new, old) -> bool:
    """True when a computed store value is structurally identical to the current
    one (None/{}/[] count as the same emptiness), so the callback can `no_update`
    instead of triggering a pointless re-render."""
    return new == old or (not new and not old)


def _write(new, old):
    """`no_update` when nothing actually changed, else the new value."""
    return no_update if _unchanged(new, old) else new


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
            ),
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
        base = model.draft_for(drafts, data, active_id)
        if base is None or model.snapshot_is_empty(snapshot):
            return drafts
        return model.set_draft(drafts, active_id, model.person_from_snapshot(base, snapshot))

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
        return view.list_pane(model.registry(data), active_id, drafts)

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
        person = model.draft_for(drafts, data, active_id)
        show_errors = person is not None and active_id in set(validated or [])
        return view.editor_body(person, show_errors)

    # ---- Left-rail Sections card: one frozen card style, the same clickable
    # step nav whether or not a person is selected yet.
    @app.callback(
        Output(ids.PEOPLE_NAV, "children"),
        Output(ids.INVESTIGATORS_WORKSPACE, "className"),
        Input(ids.STORE_ACTIVE_PERSON, "data"),
        State(ids.STORE_PEOPLE, "data"),
    )
    def render_nav(active_id, data):
        has_person = model.find(model.registry(data)["people"], active_id) is not None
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
    ):
        # The four investigator-owned outputs, then the six reference-integrity
        # ones; only the delete branch ever writes the latter.
        idle = (no_update,) * 10
        trig = ctx.triggered_id
        if trig is None:
            return idle

        # Drag-and-drop reorder (assets/reorder.js reports the new object_id
        # order after the browser has done the dragging).
        if trig == ids.STORE_PEOPLE_REORDER:
            order = (reorder or {}).get("order") or []
            if not order:
                return idle
            return (
                _write(model.apply_order(data, order), data),
                no_update,
                no_update,
                no_update,
            ) + (no_update,) * 6

        # Everything else is a click; ignore the synthetic firing that follows
        # each list repaint (buttons mount with n_clicks=0).
        if not isinstance(trig, dict) or not ctx.triggered[0].get("value"):
            return idle

        snapshot = (pf_vals, pf_ids, af_vals, af_ids, rt_vals, rt_ids, rv_vals, rv_ids, roles_vals)
        captured = _capture(drafts, data, active_id, snapshot)
        kind = trig.get("type")

        if kind == "add-person":
            new_data, object_id = model.add_person(data)
            return (new_data, object_id, _write(captured, drafts), no_update) + (no_update,) * 6

        if kind == "person-card":
            clicked = trig["id"]
            new_active = no_update if clicked == active_id else clicked
            return (no_update, new_active, _write(captured, drafts), no_update) + (no_update,) * 6

        if kind == "person-remove":
            removed = trig["id"]
            # A stale delete event for someone already gone rewrites nothing.
            if model.find(model.registry(data)["people"], removed) is None:
                return idle
            new_data, new_active = model.remove_person(data, removed, active_id)
            # Drop the deleted person's draft and validation entry so nothing is
            # left pointing at an investigator who is no longer in the registry.
            new_drafts = model.drop_draft(captured, removed)
            new_validated = model.clear_attempted(validated, removed)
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
            )

        return idle

    # ---- Draft-only editing: add/remove an affiliation, add/remove a researcher
    # ID, change a researcher-ID type, or change the Roles selection. Each branch
    # captures the whole editor first, so nothing typed is lost in the re-render
    # that follows. The COMMITTED registry is never touched here.
    @app.callback(
        Output(ids.STORE_PERSON_DRAFTS, "data", allow_duplicate=True),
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
    ):
        trig = ctx.triggered_id
        base = model.draft_for(drafts, data, active_id)
        if trig is None or base is None:
            return no_update
        snapshot = (pf_vals, pf_ids, af_vals, af_ids, rt_vals, rt_ids, rv_vals, rv_ids, roles_vals)
        if model.snapshot_is_empty(snapshot):
            return no_update
        person = model.person_from_snapshot(base, snapshot)
        clicked = ctx.triggered[0].get("value")

        if trig == ids.ADD_AFF_BTN:
            if not clicked:  # the button was just re-created (n_clicks -> 0)
                return no_update
            person = model.add_affiliation(person)
        elif trig == ids.ADD_RID_BTN:
            if not clicked:
                return no_update
            person = model.add_researcher_id(person)
        elif isinstance(trig, dict) and trig.get("type") == "aff-remove":
            if not clicked:
                return no_update
            person = model.remove_affiliation(person, trig["idx"])
        elif isinstance(trig, dict) and trig.get("type") == "rid-remove":
            if not clicked:
                return no_update
            person = model.remove_researcher_id(person, trig["idx"])
        # A researcher-ID *type* change and a Roles change both fall through: the
        # snapshot already carries the new value and the re-render is what applies
        # it, showing or hiding the row's ORCID button and making Email's native
        # `withAsterisk` follow the draft's roles (required only while Data
        # Submitter is selected, cleared the moment it is deselected). Save
        # validation reads those same draft roles through shared/validation.py.
        # If the draft ends up identical, for instance because this fired on a
        # re-render, nothing is written and the cycle stops.
        return _write(model.set_draft(drafts, active_id, person), drafts)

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
        base = model.draft_for(drafts, data, active_id)
        snapshot = (pf_vals, pf_ids, af_vals, af_ids, rt_vals, rt_ids, rv_vals, rv_ids, roles_vals)
        if base is None or model.snapshot_is_empty(snapshot):
            return no_update, no_update, no_update
        person = model.person_from_snapshot(base, snapshot)
        # `lookup` never raises and never returns a record unless it succeeded;
        # it reports WHICH failure happened so the slot can say so.
        result = orcid_service.lookup(model.researcher_id_value(person, trig["idx"]))
        if result.status != orcid_service.OK:
            # Nothing is applied and the draft is left exactly as it was. The
            # editor does not re-render, so everything typed stays on screen and
            # is picked up by the next capture.
            children, style = view.orcid_status(result.status)
            return no_update, children, style
        person = model.apply_orcid(person, result.record)
        # Success: merged into this person's DRAFT only (never committed), and the
        # slot is explicitly cleared here so a previous failure can't survive even
        # when the merged draft happens to be unchanged.
        children, style = view.orcid_status(result.status)
        return _write(model.set_draft(drafts, active_id, person), drafts), children, style

    # ---- Save: the only editor action that writes the committed registry,
    # besides the header's `save_and_continue`, which applies identical
    # arithmetic to every dirty person. Validation for this person counts as
    # "attempted" from here on, which is what turns the red required-field cues
    # on; an incomplete record still saves in FULL, with the whole draft
    # committed and nothing filtered out or blocked. Validation is purely
    # advisory: alongside the field cues, a warning toast names what is missing
    # (`validation.person_issues`, the same predicates the cues use). The draft
    # is DROPPED once committed rather than kept holding the same values,
    # leaving the person clean, as in every other editable section's Save.
    @app.callback(
        Output(ids.STORE_PEOPLE, "data", allow_duplicate=True),
        Output(ids.STORE_PERSON_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_VALIDATED_PEOPLE, "data", allow_duplicate=True),
        Output(ids.NOTIFICATIONS, "children", allow_duplicate=True),
        Input(ids.SAVE_PERSON_BTN, "n_clicks"),
        *EDITOR_STATES,
        State(ids.STORE_PEOPLE, "data"),
        State(ids.STORE_ACTIVE_PERSON, "data"),
        State(ids.STORE_PERSON_DRAFTS, "data"),
        State(ids.STORE_VALIDATED_PEOPLE, "data"),
        prevent_initial_call=True,
    )
    def save_person(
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
        data,
        active_id,
        drafts,
        validated,
    ):
        base = model.draft_for(drafts, data, active_id)
        if not n_clicks or base is None:
            return no_update, no_update, no_update, no_update
        snapshot = (pf_vals, pf_ids, af_vals, af_ids, rt_vals, rt_ids, rv_vals, rv_ids, roles_vals)
        person = (
            base
            if model.snapshot_is_empty(snapshot)
            else model.person_from_snapshot(base, snapshot)
        )
        # Commit this one person in place, IN FULL: every other investigator and
        # the registry order are untouched, and no object_id is re-sequenced.
        # Issues are reported after the commit and never gate it; a clean record
        # produces no toast at all.
        toast = view.saved_with_issues_toast(validation.person_issues(person))
        return (
            _write(model.commit_person(data, person), data),
            _write(model.drop_draft(drafts, active_id), drafts),
            _write(model.mark_attempted(validated, active_id), validated),
            toast if toast is not None else no_update,
        )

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
        Input(ids.CLEAR_PERSON_BTN, "n_clicks"),
        State(ids.STORE_ACTIVE_PERSON, "data"),
        State(ids.STORE_PERSON_DRAFTS, "data"),
        State(ids.STORE_VALIDATED_PEOPLE, "data"),
        prevent_initial_call=True,
    )
    def clear_person(n_clicks, active_id, drafts, validated):
        if not n_clicks or active_id is None:
            return no_update, no_update, no_update, no_update, no_update
        new_drafts = model.blank_draft(drafts, active_id)
        new_validated = model.clear_attempted(validated, active_id)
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
        Input(ids.DISCARD_PERSON_BTN, "n_clicks"),
        State(ids.STORE_ACTIVE_PERSON, "data"),
        State(ids.STORE_PEOPLE, "data"),
        State(ids.STORE_PERSON_DRAFTS, "data"),
        State(ids.STORE_VALIDATED_PEOPLE, "data"),
        prevent_initial_call=True,
    )
    def discard_person(n_clicks, active_id, data, drafts, validated):
        if not n_clicks or active_id is None:
            return no_update, no_update
        committed = model.find(model.registry(data)["people"], active_id)
        if committed is None:
            return no_update, no_update
        new_drafts = model.drop_draft(drafts, active_id)
        show_errors = active_id in set(validated or [])
        editor = view.editor_body(committed, show_errors, revision=time.monotonic_ns())
        return _write(new_drafts, drafts), editor

    # ---- Leaving the tab via an ORDINARY top tab click unmounts the whole
    # editor, so capture on the way out, into the working draft only and never
    # the committed registry. The header's "Save & continue" is handled by
    # `save_and_continue` below, which captures AND commits in one ordered
    # transaction and deliberately does not also trigger this draft-only capture,
    # so the two cannot race. This is the app shell's own tab-click Input, and the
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

    # ---- Header "Save & continue": commit EVERY investigator that has anything
    # drafted, the currently selected one plus every other existing
    # investigator's already-captured draft, mark each committed person as
    # validation-attempted (the same advisory rule as a single Save, aggregated
    # into ONE toast), clear their drafts, then signal the next section, all as
    # one ordered transaction so navigation cannot race the commit or resurrect a
    # draft this same click just cleared.
    #
    # Guarded on STORE_ACTIVE_SECTION so this only acts while Investigators is
    # the section on screen: the header button is a single shared Input that
    # fires this callback, and each other editable section's own, on every click.
    #
    # Registry order and every stable object_id are preserved; this only replaces
    # the entries that have a draft, in place. An empty registry, or nothing
    # drafted at all, is a valid no-op save and still navigates.
    #
    # Writes STORE_INVESTIGATORS_CONTINUE rather than STORE_ACTIVE_SECTION
    # directly. app.py's `navigate` is STORE_ACTIVE_SECTION's sole writer and
    # reacts to this store; see ids.py for why single-writer routing is required.
    @app.callback(
        Output(ids.STORE_PEOPLE, "data", allow_duplicate=True),
        Output(ids.STORE_PERSON_DRAFTS, "data", allow_duplicate=True),
        Output(ids.STORE_VALIDATED_PEOPLE, "data", allow_duplicate=True),
        Output(ids.NOTIFICATIONS, "children", allow_duplicate=True),
        Output(ids.STORE_INVESTIGATORS_CONTINUE, "data"),
        Input(ids.HEADER_CONTINUE_BTN, "n_clicks"),
        *EDITOR_STATES,
        State(ids.STORE_PEOPLE, "data"),
        State(ids.STORE_ACTIVE_PERSON, "data"),
        State(ids.STORE_PERSON_DRAFTS, "data"),
        State(ids.STORE_VALIDATED_PEOPLE, "data"),
        State(ids.STORE_ACTIVE_SECTION, "data"),
        prevent_initial_call=True,
    )
    def save_and_continue(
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
        data,
        active_id,
        drafts,
        validated,
        active_section,
    ):
        idle = (no_update,) * 5
        if not n_clicks or active_section != "investigators":
            return idle
        _prev, nxt = adjacent_sections("investigators")
        signal = continue_payload(nxt, n_clicks) or no_update
        snapshot = (pf_vals, pf_ids, af_vals, af_ids, rt_vals, rt_ids, rv_vals, rv_ids, roles_vals)
        # Fold the currently selected person's on-screen edits into THEIR draft
        # first, the same capture leaving the tab performs, so it is included
        # below alongside every OTHER investigator's already-captured draft.
        captured = _capture(drafts, data, active_id, snapshot)
        reg = model.registry(data)
        committed_ids = {p["object_id"] for p in reg["people"]}
        to_commit = {
            oid: person for oid, person in (captured or {}).items() if oid in committed_ids
        }
        if not to_commit:
            # A valid no-op save (nobody drafted, or an empty registry): still
            # signal so the header navigates.
            return no_update, no_update, no_update, no_update, signal

        new_people = [to_commit.get(p["object_id"], p) for p in reg["people"]]
        new_data = {"people": new_people, "next_seq": reg["next_seq"]}
        new_drafts = {oid: person for oid, person in captured.items() if oid not in to_commit}
        new_validated = list(validated or [])
        for oid in to_commit:
            if oid not in new_validated:
                new_validated.append(oid)
        issues_by_person = [
            (person, validation.person_issues(person)) for person in to_commit.values()
        ]
        toast = view.saved_with_issues_toast_multi(issues_by_person)
        return (
            _write(new_data, data),
            _write(new_drafts, drafts),
            _write(new_validated, validated),
            toast if toast is not None else no_update,
            signal,
        )

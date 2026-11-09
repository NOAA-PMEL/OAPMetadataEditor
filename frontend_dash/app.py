"""SDIS Metaeditor: Dash frontend entry point.

Run from the repository root:  python -m frontend_dash.app   ->   http://127.0.0.1:8050

Mounts the app shell (see layout.py), owns top-level navigation, and registers
every section's callbacks. All state is client-side in `dcc.Store`; there is no
backend yet, so XML preview, validation and NCEI submission are placeholder
buttons on the Overview tab. No completion tracking anywhere.

The local launch above first starts the MongoDB-backed dataset backend (see
`main()`); it requires MONGODB_URI and MONGODB_DB in the repository-root .env.
No editor callback uses it yet.
"""

import json
import sys
import time

import dash_mantine_components as dmc
import dash._dash_renderer
from dash import ALL, Dash, Input, Output, State, ctx, no_update

# DMC 0.14+ requires React 18 (uses hooks like useId); Dash defaults to React 16.
dash._dash_renderer._set_react_version("18.2.0")

from frontend_dash.layout import app_layout, dataset_control
from frontend_dash.shared import dataset_persistence, dataset_state, ids
from frontend_dash.shared.components import toast
from frontend_dash.shared.dataset_callback_io import live_inputs, live_outputs, live_states
from frontend_dash.state import DEFAULT_SECTION

# Section modules. Each exposes layout() and register_callbacks(app), both of
# which are called below by iterating SECTION_MODULES, not by direct reference.
# `upload` is the exception: it is no longer a routed section (importing lives in
# the header's Import modal), so it has no layout() and its callbacks are
# registered separately, exactly once, at the bottom of this file.
from frontend_dash.sections.investigators import investigators
from frontend_dash.sections.citation import citation
from frontend_dash.sections.variables import variables
from frontend_dash.sections.extensions import extensions
from frontend_dash.sections.upload import upload
from frontend_dash.sections.overview import overview
from frontend_dash.sections import conflict_recovery, saved_datasets

SECTION_MODULES = {
    "investigators": investigators,
    "citation": citation,
    "variables": variables,
    "extensions": extensions,
    "overview": overview,
}

app = Dash(
    __name__,
    title="SDIS Metaeditor",
    external_stylesheets=dmc.styles.ALL,
    suppress_callback_exceptions=True,  # section content is added dynamically
)
server = app.server
app.layout = app_layout()


# ---- Navigation. An ordinary tab click navigates immediately and only captures
# the mounted editor into its draft; see each section's `capture_on_leave`. This
# is STORE_ACTIVE_SECTION's ONLY writer, and nothing else navigates: the header
# Save commits and persists but never changes the tab.
#
# The Overview tab's "Edit section" controls are read here too, exactly like a top
# tab click: they carry the destination section in their own pattern-matching id,
# so they reuse this single writer instead of adding a second navigation store.
#
# While a dataset transition (a header Save, a switch, opening a saved dataset) is
# pending, the active tab belongs to it: its dialog already keeps the page out of
# reach, and this ignores a click that still gets through, so a Save is always
# captured and committed against the tab it was requested on.
@app.callback(
    Output(ids.STORE_ACTIVE_SECTION, "data"),
    Input({"type": "section-tab", "section": ALL}, "n_clicks"),
    Input({"type": ids.OVERVIEW_EDIT_TYPE, "section": ALL}, "n_clicks"),
    State(ids.STORE_PENDING_DATASET_SWITCH, "data"),
    prevent_initial_call=True,
)
def navigate(_tab_clicks, _edit_clicks, pending):
    trig = ctx.triggered_id
    if not isinstance(trig, dict) or trig.get("type") not in (
        "section-tab",
        ids.OVERVIEW_EDIT_TYPE,
    ):
        return no_update
    # Guards the synthetic n_clicks=0 firing a freshly mounted button produces.
    if not ctx.triggered[0].get("value") or pending is not None:
        return no_update
    return trig["section"]


# ---- Highlight the active tab ----------------------------------------------
@app.callback(
    Output({"type": "section-tab", "section": ALL}, "className"),
    Input(ids.STORE_ACTIVE_SECTION, "data"),
    State({"type": "section-tab", "section": ALL}, "id"),
)
def highlight_active(active_section, tab_ids):
    return [
        "shell-tab is-active" if t["section"] == active_section else "shell-tab" for t in tab_ids
    ]


# ---- The header Save follows the in-flight transition. It is disabled for any
# pending transition (so a second Save, switch, open or import cannot start on
# top of one) and reads "Saving…" while a Save itself is the one running; both revert
# the moment the request settles and STORE_PENDING_DATASET_SWITCH clears.
@app.callback(
    Output(ids.HEADER_SAVE_BTN, "disabled"),
    Output(ids.HEADER_SAVE_LABEL, "children"),
    Input(ids.STORE_PENDING_DATASET_SWITCH, "data"),
)
def header_save_state(pending):
    saving = (
        isinstance(pending, dict) and pending.get("kind") == dataset_persistence.KIND_SAVE
    )
    return pending is not None, "Saving…" if saving else "Save"


# ---- Header dataset selector -----------------------------------------------
#
# One option per registry entry, in registry order, valued by STABLE DATASET ID
# and never by a title or filename. The ACTIVE entry's label is derived from the
# LIVE stores rather than from its parked snapshot, which keeps the existing
# immediate title behaviour: the LOGICAL Dataset Information title (its working
# draft when one exists, EVEN a blank one, else the committed document), then the
# filename of the last successful manual XML import, then the default label. That
# is why Clear, Discard and Save on that tab show up here at once, while ordinary
# keystrokes do not: the tab has no per-keystroke callback, so the draft changes
# only at an editing boundary. Inactive entries show the label stored with their
# snapshot. Titles shared by several datasets are numbered for display only (see
# dataset_state.display_options).
#
# The whole control is re-rendered instead of the selector's `value` being
# patched: that prop is the Input that REQUESTS a switch, and a callback
# downstream of it writing it back would be a dependency cycle spanning
# callbacks, which Dash rejects. Re-rendering also settles the visible selection
# back on the active dataset when a switch is refused, with no extra callback.
@app.callback(
    Output(ids.HEADER_DATASET_CONTROL, "children"),
    Output(ids.HEADER_DATASET_CONTROL, "title"),
    Input(ids.STORE_DATASETS, "data"),
    Input(ids.STORE_ACTIVE_DATASET_ID, "data"),
    Input(ids.STORE_CITATION, "data"),
    Input(ids.STORE_CITATION_DRAFT, "data"),
    Input(ids.STORE_DATASET_FILE, "data"),
    Input(ids.STORE_PENDING_DATASET_SWITCH, "data"),
)
def render_dataset_control(registry, active_id, citation, citation_draft, filename, pending):
    registry = registry or {}
    order = list(registry.get("order") or [])
    # The live dataset's label, resolved exactly as dataset_state resolves a
    # parked snapshot's (explicit `is not None` on the draft, never truthiness).
    active_label = dataset_state.label_from_snapshot(
        {
            "citation": citation,
            "citation_draft": citation_draft,
            "dataset_file": filename,
        }
    )
    overrides = {active_id: active_label} if active_id else None
    # Defensive: an active id missing from `order` still gets an option, so the
    # selector can never show a different dataset than the live stores hold.
    if active_id and active_id not in order:
        registry = {
            **registry,
            "order": order + [active_id],
            "items": {
                **(registry.get("items") or {}),
                active_id: {"dataset_id": active_id, "label": active_label},
            },
        }
    # One pipeline for both: the visible option text is duplicate-numbered and
    # shortened to dataset_state.MAX_DISPLAY_LABEL characters, while `title`
    # keeps the untruncated label for the tooltip.
    options = dataset_state.display_options(registry, overrides)
    if not options:
        active_id = active_id or "dataset-1"
        options = [
            {
                "value": active_id,
                "label": dataset_state.truncate_label(active_label),
                "title": active_label,
            }
        ]
    titles = {option["value"]: option["title"] for option in options}
    return (
        dataset_control(options, active_id, disabled=pending is not None),
        titles.get(active_id) or active_label,
    )


# ---- Requesting a dataset transition ----------------------------------------
#
# Every transition (a header Save, a dataset switch, opening a saved dataset, an
# import) runs the same four steps under ONE pending request:
#
#   STAGE    resolve and validate the destination; nothing is captured or written
#   CAPTURE  the destination is ready: capture the mounted outgoing editor
#   PERSIST  finalize on a copy and write the outgoing dataset when it must be
#   APPLY    publish the confirmed baseline, binding, registry and destination
#
# A request callback only RECORDS the request (`dataset_persistence.new_request`,
# phase "staging") and, when its destination is cheap to resolve, its staged
# result in STORE_TRANSITION_STAGED in the same response. Slow destinations (a
# saved dataset read from storage, an XML parse, an accession lookup) are staged
# by their own callbacks, which write the same store when they finish.
#
# `advance_transition` below is the ONE place a staged result or a capture
# acknowledgement is accepted or rejected, always against the CURRENT pending
# request, and `complete_dataset_transition` is the ONE path that persists and
# publishes. A non-empty STORE_PENDING_DATASET_SWITCH IS the busy state (there is
# no separate busy store), which is what makes a second request while one is in
# flight a no-op here, on top of the controls being disabled meanwhile.
#
# Choosing another option only RECORDS a request; it never changes the active
# dataset or any document store. The parked target is validated now (staging),
# before anything is captured or written.
@app.callback(
    Output(ids.STORE_PENDING_DATASET_SWITCH, "data"),
    Output(ids.STORE_TRANSITION_STAGED, "data"),
    Input(ids.HEADER_DATASET_SELECT, "value"),
    State(ids.STORE_ACTIVE_DATASET_ID, "data"),
    State(ids.STORE_DATASETS, "data"),
    State(ids.STORE_PENDING_DATASET_SWITCH, "data"),
    State(ids.STORE_ACTIVE_SECTION, "data"),
    prevent_initial_call=True,
)
def request_dataset_switch(selected, active_id, registry, pending, active_section):
    idle = (no_update,) * 2
    # Guards the synthetic firing a freshly re-rendered selector produces, and
    # the re-render that settles the control back on the active dataset.
    if not selected or selected == active_id or not active_id:
        return idle
    if pending is not None:
        return idle
    if selected not in ((registry or {}).get("items") or {}):
        return idle
    request = dataset_persistence.new_request(
        dataset_persistence.KIND_SWITCH,
        active_id,
        active_section or DEFAULT_SECTION,
        selected,
    )
    # An unrestorable target is staged as a failure, so the request settles
    # through the coordinator and the selector re-renders back onto the active
    # dataset.
    return request, dataset_persistence.stage_local(request, registry)


# ---- Requesting a header Save ----------------------------------------------
#
# Clicking Save only RECORDS a request, exactly like a dataset switch: the newest
# mounted values may still be only in the DOM, so nothing is committed or
# persisted here. Save has no destination, so it is staged at once; the
# coordinator then opens the blocking dialog, the active section captures its
# mounted editor and acknowledges THIS request, and only then is the dataset
# finalized and persisted. It never writes STORE_ACTIVE_SECTION: Save does not
# navigate.
@app.callback(
    Output(ids.STORE_PENDING_DATASET_SWITCH, "data", allow_duplicate=True),
    Output(ids.STORE_TRANSITION_STAGED, "data", allow_duplicate=True),
    Input(ids.HEADER_SAVE_BTN, "n_clicks"),
    State(ids.STORE_ACTIVE_DATASET_ID, "data"),
    State(ids.STORE_ACTIVE_SECTION, "data"),
    State(ids.STORE_PENDING_DATASET_SWITCH, "data"),
    prevent_initial_call=True,
)
def request_save(n_clicks, active_id, active_section, pending):
    idle = (no_update,) * 2
    # A freshly mounted button fires with n_clicks=0; a transition already in
    # flight makes a second click a no-op (the button is also disabled meanwhile).
    if not n_clicks or pending is not None or not active_id:
        return idle
    request = dataset_persistence.new_request(
        dataset_persistence.KIND_SAVE,
        active_id,
        active_section or DEFAULT_SECTION,
        active_id,
    )
    return request, {**dataset_persistence.staged_base(request), "ok": True}


# The dialog's one line of text follows the kind of the pending request. It is
# left alone once the request clears, so the closing fade does not flash another
# message.
_OPERATION_TEXT = {
    dataset_persistence.KIND_SAVE: "Saving dataset...",
    dataset_persistence.KIND_OPEN: "Opening saved dataset...",
    dataset_persistence.KIND_IMPORT: "Importing dataset...",
    dataset_persistence.KIND_COMPARE: "Fetching the latest saved version...",
    dataset_persistence.KIND_REVIEWED_SAVE: "Saving the reviewed version...",
}


@app.callback(
    Output(ids.DATASET_OPERATION_TEXT, "children"),
    Input(ids.STORE_PENDING_DATASET_SWITCH, "data"),
)
def render_operation_text(pending):
    if not isinstance(pending, dict):
        return no_update
    return _OPERATION_TEXT.get(pending.get("kind"), "Switching datasets...")


def _dataset_toast(title, message, color):
    """One dataset-switch toast, through the shared toast builder."""
    return toast("dataset-switch", title, message, color)


def _arm(n_intervals):
    """`(disabled, max_intervals)` letting a disabled Interval fire exactly once
    more. Raising `max_intervals` (never resetting `n_intervals`) keeps
    `n_intervals` an Input only, so arming from downstream of the capture tick
    closes no dependency cycle."""
    return False, (n_intervals or 0) + 1


# ---- Overview's capture acknowledgement --------------------------------------
#
# Overview has no mounted editable form, so nothing there needs capturing. It
# still answers the capture tick, so every transition is accepted through the
# one acknowledgement path in `advance_transition`, never by the tick itself.
@app.callback(
    Output(ids.STORE_OVERVIEW_SWITCH_READY, "data"),
    Input(ids.DATASET_SWITCH_TIMER, "n_intervals"),
    State(ids.STORE_PENDING_DATASET_SWITCH, "data"),
    State(ids.STORE_ACTIVE_SECTION, "data"),
    prevent_initial_call=True,
)
def overview_capture_ack(n_intervals, pending, active_section):
    if not n_intervals or active_section in dataset_persistence.EDITABLE_SECTIONS:
        return no_update
    if not isinstance(pending, dict) or pending.get("phase") != dataset_persistence.PHASE_CAPTURING:
        return no_update
    return {
        "token": pending.get("token"),
        "outgoing_id": pending.get("outgoing_id"),
        "target": pending.get("target"),
        "section": active_section,
        "captured": True,
    }


# ---- The single acceptance point ---------------------------------------------
#
# Three things can advance a pending request, and each is checked here against
# the request AS IT IS NOW (State read when this fires), never against a value
# captured before a slow lookup started:
#
# - its STAGED result (`accepts_stage_result`): a cancelled, superseded or
#   settled request, or a changed active dataset, rejects it, so a late upload
#   parse or accession lookup writes nothing. A staged failure settles the request
#   and reports why; success opens the blocking dialog and arms ONE capture tick
#   plus the watchdog.
# - a section's capture ACKNOWLEDGEMENT (`capture_verdict`): a stale token is
#   ignored; this request's acknowledgement from the wrong dataset or tab, or one
#   that could not read its form, settles with an error and keeps the edits; a
#   good one moves the request to "committing" and writes the ONE commit trigger.
#   The capture tick itself never starts a write, so the timer and the
#   acknowledgement cannot both start one.
# - the WATCHDOG, while still capturing: the acknowledgement never came, so the
#   request settles and the controls come back. It is disarmed the moment the
#   commit phase begins, which is never interrupted.
_ACK_STORES = (
    ids.STORE_INVESTIGATORS_SWITCH_READY,
    ids.STORE_CITATION_SWITCH_READY,
    ids.STORE_VARIABLES_SWITCH_READY,
    ids.STORE_EXTENSIONS_SWITCH_READY,
    ids.STORE_OVERVIEW_SWITCH_READY,
)


@app.callback(
    Output(ids.STORE_PENDING_DATASET_SWITCH, "data", allow_duplicate=True),
    Output(ids.DATASET_SWITCH_MODAL, "opened"),
    Output(ids.DATASET_SWITCH_TIMER, "disabled"),
    Output(ids.DATASET_SWITCH_TIMER, "max_intervals"),
    Output(ids.DATASET_TRANSITION_WATCHDOG, "disabled"),
    Output(ids.DATASET_TRANSITION_WATCHDOG, "max_intervals"),
    Output(ids.STORE_TRANSITION_COMMIT, "data"),
    Output(ids.DATASET_NOTIFICATIONS, "children", allow_duplicate=True),
    Output(ids.IMPORT_MODAL, "opened", allow_duplicate=True),
    Output(ids.STORE_IMPORT, "data", allow_duplicate=True),
    Output(ids.AUTOFILL_LOOKUP_STATUS, "children", allow_duplicate=True),
    Output(ids.STORE_TRANSITION_OUTCOME, "data", allow_duplicate=True),
    Output(ids.STORE_TRANSITION_ACCEPTED, "data"),
    Input(ids.STORE_TRANSITION_STAGED, "data"),
    *[Input(store, "data") for store in _ACK_STORES],
    Input(ids.DATASET_TRANSITION_WATCHDOG, "n_intervals"),
    State(ids.STORE_PENDING_DATASET_SWITCH, "data"),
    State(ids.STORE_ACTIVE_DATASET_ID, "data"),
    State(ids.STORE_ACTIVE_SECTION, "data"),
    State(ids.DATASET_SWITCH_TIMER, "n_intervals"),
    prevent_initial_call=True,
)
def advance_transition(staged, *rest):
    acks = dict(zip(_ACK_STORES, rest[: len(_ACK_STORES)]))
    watchdog_n, pending, active_id, active_section, timer_n = rest[len(_ACK_STORES) :]
    out = [no_update] * 13
    trig = ctx.triggered_id

    def settle(notice):
        # The request is over and nothing was applied: close the dialog, stop
        # both intervals, and report.
        out[0] = None
        out[1] = False
        out[2] = True
        out[4] = True
        if notice:
            out[7] = _dataset_toast(*notice)
        out[11] = dataset_persistence.settled_result(pending, notice).outcome
        return tuple(out)

    if trig == ids.STORE_TRANSITION_STAGED:
        if not dataset_persistence.accepts_stage_result(pending, staged, active_id):
            return tuple(out)
        if not staged.get("ok"):
            # Import failures report in the Import modal, which stays open.
            if staged.get("import_status"):
                store = {"file": staged.get("file"), "status": staged["import_status"]}
                if staged.get("import_error"):
                    # Internal detail only (never rendered): which reference failed.
                    store["import_error"] = staged["import_error"]
                out[9] = store
            if staged.get("lookup_message"):
                out[10] = dmc.Text(staged["lookup_message"], c="red", size="xs")
            return settle(staged.get("notice"))
        out[0] = {**pending, "phase": dataset_persistence.PHASE_CAPTURING}
        out[1] = True
        out[12] = staged  # what the commit reads; later STAGED writes cannot replace it
        out[2], out[3] = _arm(timer_n)
        out[4], out[5] = _arm(watchdog_n)
        if pending.get("kind") == dataset_persistence.KIND_IMPORT:
            # The record is ready: the Import modal closes (dropping the staged
            # file text) and the blocking dialog takes over.
            out[8] = False
            out[9] = {"file": None, "status": "idle"}
            out[10] = None
        return tuple(out)

    if trig == ids.DATASET_TRANSITION_WATCHDOG:
        if (
            not watchdog_n
            or not isinstance(pending, dict)
            or pending.get("phase") != dataset_persistence.PHASE_CAPTURING
        ):
            return tuple(out)
        return settle(dataset_persistence.capture_failed_notice())

    if trig in acks:
        verdict = dataset_persistence.capture_verdict(
            pending, acks[trig], active_id, active_section
        )
        if verdict == dataset_persistence.IGNORE:
            return tuple(out)
        if verdict == dataset_persistence.FAILED:
            return settle(dataset_persistence.capture_failed_notice())
        out[0] = {**pending, "phase": dataset_persistence.PHASE_COMMITTING}
        out[2] = True  # the capture tick has done its job
        out[4] = True  # and the commit phase is never interrupted
        out[6] = {"token": pending["token"]}
        return tuple(out)

    return tuple(out)


# ---- Publishing first-create safety before the write ---------------------------
#
# Between an accepted capture and the persistence step: when that step may CREATE
# the outgoing dataset, its registry entry is given its creation key (an older
# entry gets one now) and the fingerprint of the content about to be sent, and
# that registry is published to the session store in THIS response, before the
# persistence step is dispatched. A key minted inside the write and returned only
# on success would be lost with a lost response, which is the bug it prevents.
@app.callback(
    Output(ids.STORE_DATASETS, "data", allow_duplicate=True),
    Output(ids.STORE_TRANSITION_PERSIST, "data"),
    Input(ids.STORE_TRANSITION_COMMIT, "data"),
    State(ids.STORE_PENDING_DATASET_SWITCH, "data"),
    State(ids.STORE_DATASETS, "data"),
    State(ids.STORE_ACTIVE_DATASET_ID, "data"),
    *live_states(),
    prevent_initial_call=True,
)
def prepare_dataset_write(commit, pending, registry, active_id, *live):
    if (
        not isinstance(commit, dict)
        or not isinstance(pending, dict)
        or pending.get("phase") != dataset_persistence.PHASE_COMMITTING
        or commit.get("token") != pending.get("token")
    ):
        return no_update, no_update
    published = dataset_persistence.prepare_creation(pending, registry, active_id, live)
    return (no_update if published is None else published), {"token": pending["token"]}


# ---- The persistence step ------------------------------------------------------
#
# ONE callback persists and publishes every transition, triggered ONLY by the
# persist trigger `prepare_dataset_write` writes once per accepted capture, and
# only for the request still pending in its "committing" phase under that token.
#
# The work itself is `dataset_persistence.run_transition`: finalize every
# section's drafts on a COPY, persist when the transition calls for it (skipping
# an unchanged bound dataset against its confirmed baseline), and only after
# storage confirms return the new committed stores, registry binding, confirmed
# baseline and active dataset in this one response. A failure (a revision conflict
# included, reported as its own outcome) returns no store at all, so the drafts,
# the previous baseline, the recorded revision, the active dataset and the active
# tab stay exactly as they were, and the dialog closes with a safe notice. A
# header Save never touches STORE_ACTIVE_DATASET_ID or STORE_ACTIVE_SECTION; an
# import opens Investigators.
@app.callback(
    # The target dataset's live stores, in dataset_state.LIVE_STORE_BINDINGS order
    # (the same order `live_states()` reads them in below and
    # `snapshot_to_outputs` returns them in).
    *live_outputs(),
    Output(ids.STORE_ACTIVE_DATASET_ID, "data", allow_duplicate=True),
    Output(ids.STORE_DATASETS, "data", allow_duplicate=True),
    Output(ids.STORE_PENDING_DATASET_SWITCH, "data", allow_duplicate=True),
    Output(ids.DATASET_SWITCH_MODAL, "opened", allow_duplicate=True),
    Output(ids.DATASET_SWITCH_TIMER, "disabled", allow_duplicate=True),
    Output(ids.DATASET_TRANSITION_WATCHDOG, "disabled", allow_duplicate=True),
    Output(ids.DATASET_NOTIFICATIONS, "children"),
    Output(ids.STORE_ACTIVE_SECTION, "data", allow_duplicate=True),
    Output(ids.STORE_CONFIRMED_BASELINES, "data"),
    Output(ids.STORE_TRANSITION_OUTCOME, "data"),
    Output(ids.STORE_COMPARISON, "data"),
    Input(ids.STORE_TRANSITION_PERSIST, "data"),
    State(ids.STORE_PENDING_DATASET_SWITCH, "data"),
    State(ids.STORE_TRANSITION_ACCEPTED, "data"),
    State(ids.STORE_DATASETS, "data"),
    State(ids.STORE_ACTIVE_DATASET_ID, "data"),
    State(ids.STORE_CONFIRMED_BASELINES, "data"),
    # The whole OUTGOING dataset, collected by `*live` in the same order.
    *live_states(),
    prevent_initial_call=True,
)
def complete_dataset_transition(commit, pending, staged, registry, active_id, baselines, *live):
    # The live block plus this callback's own eleven trailing outputs.
    idle = (no_update,) * (dataset_state.SNAPSHOT_SIZE + 11)
    if (
        not isinstance(commit, dict)
        or not isinstance(pending, dict)
        or pending.get("phase") != dataset_persistence.PHASE_COMMITTING
        or commit.get("token") != pending.get("token")
    ):
        return idle
    kind = pending.get("kind")
    staged_ok = isinstance(staged, dict) and staged.get("token") == pending.get("token")
    if not staged_ok and kind in dataset_persistence.STAGED_KINDS:
        result = dataset_persistence.settled_result(
            pending, dataset_persistence.capture_failed_notice()
        )
    else:
        result = dataset_persistence.run_transition(
            pending,
            staged=staged if staged_ok else None,
            registry=registry,
            active_id=active_id,
            live=live,
            baselines=baselines,
            unchanged=no_update,
        )
    return (
        (result.live if result.live is not None else (no_update,) * dataset_state.SNAPSHOT_SIZE)
        + (
            no_update if result.active_id is None else result.active_id,
            no_update if result.registry is None else result.registry,
            None,  # the request is settled, successfully or not
            False,  # close the dialog
            True,  # stop its capture tick
            True,  # and its watchdog
            _dataset_toast(*result.notice) if result.notice else no_update,
            no_update if result.section is None else result.section,
            no_update if result.baselines is None else result.baselines,
            result.outcome if result.outcome is not None else no_update,
            no_update if result.comparison is None else result.comparison,
        )
    )


# ---- Header controls that must not start a second dataset transition while one
# is running. The selector's own `disabled` is set by `render_dataset_control`
# above (it re-renders the whole control) and the Save button's by
# `header_save_state`, so only Import and Saved datasets are left.
@app.callback(
    Output(ids.HEADER_IMPORT_BTN, "disabled"),
    Output(ids.HEADER_SAVED_BTN, "disabled"),
    Input(ids.STORE_PENDING_DATASET_SWITCH, "data"),
)
def header_busy(pending):
    busy = pending is not None
    return busy, busy


# ---- Leave-page warning (best effort) ---------------------------------------
#
# Every dataset's working state lives in this tab's session storage, and a
# database copy only covers what was last SAVED (a database id does not mean the
# newer drafts are stored), so closing or reloading can lose work whether or not
# the dataset has been saved before. assets/unload_guard.js
# registers ONE `beforeunload` listener that asks for the browser's own
# leave-page prompt while ids.UNLOAD_GUARD carries the armed class; nothing is
# polled and no dataset content reaches the browser for this.
#
# "Unsaved" means ONE thing here, in the Overview badge and in the boundary
# autosave skip: `dataset_persistence.has_unsaved_work`, the finalized working
# metadata compared with the last baseline the database acknowledged for that
# record and revision (or, never stored, whether it holds browser work).
#
# Two callbacks so a capture boundary does not ship the whole registry: the
# REGISTRY side (parked datasets, plus the active entry's source, binding and
# confirmed baseline) is summarized only when the registry, the active id or the
# baselines change, and the LIVE side reads the active dataset's stores.
#
# The guard element also carries `title` = {"d": active id, "g": generation,
# "p": pending phase}, which assets/unload_guard.js uses to retire its own
# browser-local "typed but not yet captured" signal: a NEW generation is
# published only by this recompute, in the same DOM update as the armed class,
# so the local signal is never cleared before the computed warning has caught up.
@app.callback(
    Output(ids.STORE_DATASET_WORK, "data"),
    Input(ids.STORE_DATASETS, "data"),
    Input(ids.STORE_ACTIVE_DATASET_ID, "data"),
    Input(ids.STORE_CONFIRMED_BASELINES, "data"),
)
def summarize_dataset_work(registry, active_id, baselines):
    return dataset_persistence.work_summary(registry, active_id, baselines)


@app.callback(
    Output(ids.UNLOAD_GUARD, "className"),
    Output(ids.UNLOAD_GUARD, "title"),
    Input(ids.STORE_DATASET_WORK, "data"),
    Input(ids.STORE_PENDING_DATASET_SWITCH, "data"),
    *live_inputs(),
)
def arm_unload_guard(summary, pending, *live):
    summary = summary or {}
    at_risk = bool(summary.get("inactive")) or dataset_persistence.active_has_unsaved_work(
        summary, dataset_state.snapshot_from_live(live)
    )
    marker = json.dumps(
        {
            "d": summary.get("active_id"),
            "g": time.time_ns() // 1000,  # microseconds: exact as a JS number
            "p": (pending or {}).get("phase") if isinstance(pending, dict) else None,
        }
    )
    return ("unload-guard is-armed" if at_risk else "unload-guard"), marker


# ---- Render the active section into the content area -----------------------
@app.callback(
    Output(ids.SECTION_CONTENT, "children"),
    Input(ids.STORE_ACTIVE_SECTION, "data"),
)
def render_section(section_id):
    section_id = section_id if section_id in SECTION_MODULES else DEFAULT_SECTION
    return SECTION_MODULES[section_id].layout()


# ---- Register each section's own callbacks ---------------------------------
for module in SECTION_MODULES.values():
    module.register_callbacks(app)

# The Import modal's callbacks. `upload` is deliberately NOT in SECTION_MODULES
# (it routes to no tab), so the loop above misses it; registering it here once,
# and only here, keeps every import callback bound exactly once.
upload.register_callbacks(app)

# The Saved datasets modal, likewise root-mounted and not a routed section.
saved_datasets.register_callbacks(app)

# Revision-conflict recovery, likewise root-mounted.
conflict_recovery.register_callbacks(app)


def main() -> int:
    """Local development launch: start the backend, serve, then release it.

    Only this explicit path initializes persistence; importing this module (or
    the exported `server`) does not, and production worker startup/shutdown is
    not wired yet. The runtime in `server.extensions` is shared infrastructure
    only, never a current user, active dataset or draft.
    """
    from backend_dash.database import DatabaseConfigError, DatabaseConnectionError
    from backend_dash.errors import DatasetStorageError
    from backend_dash.runtime import start_backend

    try:
        runtime = start_backend()
    except (DatabaseConfigError, DatabaseConnectionError, DatasetStorageError) as exc:
        print(f"SDIS backend could not start: {exc}", file=sys.stderr)
        return 1
    print("SDIS backend initialized")

    server.extensions[dataset_persistence.BACKEND_EXTENSION] = runtime
    # The explicit LOCAL-DEVELOPMENT identity every stored dataset is owned by. It
    # is server-side configuration read only by `dataset_persistence`, never taken
    # from a browser store, an imported document or a callback payload, and it is
    # not authentication.
    server.extensions[dataset_persistence.OWNER_EXTENSION] = (
        dataset_persistence.DEVELOPMENT_OWNER_ID
    )
    try:
        # No reloader: it would re-run this process and initialize twice.
        app.run(debug=True, use_reloader=False)
    finally:
        server.extensions.pop(dataset_persistence.OWNER_EXTENSION, None)
        server.extensions.pop(dataset_persistence.BACKEND_EXTENSION, None)
        try:
            runtime.close()
        except Exception:
            # Never mask a server error with a cleanup failure.
            print("SDIS backend: the database client could not be closed cleanly", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

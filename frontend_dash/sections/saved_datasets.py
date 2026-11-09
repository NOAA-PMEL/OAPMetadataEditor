"""The Saved datasets modal (opened from the header's "Saved datasets" button).

Reopening a stored dataset is not a section: this module routes to no tab and
exposes no `layout()`. `saved_modal()` is mounted ONCE at the app root by
layout.py, so it survives navigation, and app.py registers its callbacks once,
separately from the routed sections (the same arrangement as the Import modal).

It lists the datasets stored for the configured development owner (an explicit,
bounded request to `shared/dataset_persistence.py`, newest first), and nothing is
read from storage until the user opens or refreshes it: loading the page never
replaces editor state. Choosing Open only RECORDS a request ("open" kind) in the
same pending-transition store a dataset switch uses and stages its destination
(the existing browser entry, with its local drafts, when that database id is
already open; otherwise the stored record, read before anything is captured or
written). The active tab's editor is then captured, the outgoing dataset is
saved if it must be, and app.py's coordinated transition restores the dataset.
Opening the dataset already on screen does nothing. Reopening
creates nothing in the database.
"""

from datetime import datetime, timezone

import dash_mantine_components as dmc
from dash import ALL, Input, Output, State, ctx, html, no_update

from frontend_dash.shared import dataset_persistence, dataset_state, ids
from frontend_dash.shared.components import icon, toast

INTRO = (
    f"Datasets saved to the database for the local development account, most "
    f"recently saved first (up to {dataset_persistence.SAVED_LIST_LIMIT} are shown). "
    "Opening one never changes it."
)
EMPTY = "Nothing has been saved yet. Use Save to store the dataset you are working on."


def saved_modal():
    """The Saved datasets modal, mounted ONCE at the app root by layout.py."""
    return dmc.Modal(
        id=ids.SAVED_MODAL,
        title="Saved datasets",
        opened=False,
        centered=True,
        size="lg",
        className="saved-modal",
        children=[
            dmc.Text(INTRO, size="sm", c="dimmed"),
            html.Div(id=ids.SAVED_LIST, className="saved-list"),
            dmc.Group(
                justify="space-between",
                mt="md",
                children=[
                    dmc.Button(
                        "Refresh",
                        id=ids.SAVED_REFRESH_BTN,
                        n_clicks=0,
                        variant="default",
                        leftSection=icon("tabler:refresh", 14),
                    ),
                    dmc.Button("Close", id=ids.SAVED_CLOSE_BTN, n_clicks=0, variant="default"),
                ],
            ),
        ],
    )


def _when(value) -> str:
    if not isinstance(value, datetime):
        return ""
    stamp = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _suffix(database_id: str) -> str:
    return f"…{database_id[-6:]}"


def saved_row(item: dict, open_here: bool):
    """One stored dataset: title, a distinguishing id suffix, when it was last
    saved and its revision, and an Open button keyed by the DATABASE id.

    `open_here` marks a dataset the browser already has an entry for, which Open
    switches to with its local drafts rather than loading a second copy.
    """
    database_id = item["dataset_id"]
    title = ((item.get("summary") or {}).get("title") or "").strip() or "Untitled dataset"
    source = (item.get("import_source") or {}).get("type") or "manual"
    detail = " · ".join(
        part
        for part in (
            f"Saved {_when(item.get('updated_at'))}".strip(),
            f"revision {item.get('revision')}",
            f"source: {source}",
            f"ID {_suffix(database_id)}",
        )
        if part
    )
    return html.Div(
        className="import-file saved-dataset",
        children=html.Div(
            className="import-file__main",
            children=[
                icon("tabler:database", 22, "#4b5563"),
                html.Div(
                    className="import-file__info",
                    children=[
                        html.Div(dmc.Text(title, fw=600, size="sm"), title=title),
                        html.Div(dmc.Text(detail, c="dimmed", size="xs"), title=detail),
                    ],
                ),
                dmc.Badge("In this browser", color="blue", variant="light", size="sm")
                if open_here
                else None,
                dmc.Button(
                    "Open",
                    id=ids.saved_dataset_open(database_id),
                    n_clicks=0,
                    size="xs",
                    variant="light",
                ),
            ],
        ),
    )


def saved_list_body(items, registry):
    """The list's children for `items` (service summaries), or the empty note."""
    if not items:
        return dmc.Text(EMPTY, size="sm", c="dimmed", mt="sm")
    return dmc.Stack(
        [
            saved_row(
                item,
                dataset_state.registry_id_for_database_id(registry, item["dataset_id"])
                is not None,
            )
            for item in items
        ],
        gap="xs",
        mt="sm",
    )


def open_request(database_id, active_section, pending, token=None, outgoing_id=None):
    """The pending request an Open click records (phase "staging"), or None when
    one must not start (a transition is already in flight, or there is no usable
    id)."""
    if pending is not None or not isinstance(database_id, str) or not database_id:
        return None
    request = dataset_persistence.new_request(
        dataset_persistence.KIND_OPEN, outgoing_id, active_section, database_id
    )
    if token is not None:
        request["token"] = token
    return request


def register_callbacks(app):
    # Open / refresh read the list from storage (the only reads here, and only on
    # an explicit click); Close just hides the modal. A failure shows a safe
    # message in place of the list.
    @app.callback(
        Output(ids.SAVED_MODAL, "opened"),
        Output(ids.SAVED_LIST, "children"),
        Input(ids.HEADER_SAVED_BTN, "n_clicks"),
        Input(ids.SAVED_REFRESH_BTN, "n_clicks"),
        Input(ids.SAVED_CLOSE_BTN, "n_clicks"),
        State(ids.STORE_DATASETS, "data"),
        prevent_initial_call=True,
    )
    def show_saved(_open, _refresh, _close, registry):
        trig = ctx.triggered_id
        # Guards the synthetic n_clicks=0 firing a freshly mounted button produces.
        if not ctx.triggered[0].get("value"):
            return no_update, no_update
        if trig == ids.SAVED_CLOSE_BTN:
            return False, no_update
        try:
            items = dataset_persistence.list_saved()
        except dataset_persistence.PERSISTENCE_ERRORS as exc:
            _title, message, _color = dataset_persistence.failure_notice(exc, "list")
            return True, dmc.Text(message, size="sm", c="red", mt="sm")
        return True, saved_list_body(items, registry)

    # Open: only RECORDS the request and stages its destination. The capture,
    # the outgoing dataset's save and the restore are app.py's coordinator.
    #
    # - The dataset already on screen: nothing to do; the modal closes with a note.
    # - A record that already has a browser entry: that entry, with its local
    #   drafts, is the destination; its parked snapshot is validated now.
    # - Otherwise the record is read from storage by `stage_saved_open` below, with
    #   the blocking dialog already showing.
    @app.callback(
        Output(ids.STORE_PENDING_DATASET_SWITCH, "data", allow_duplicate=True),
        Output(ids.STORE_TRANSITION_STAGED, "data", allow_duplicate=True),
        Output(ids.STORE_OPEN_STAGE_REQUEST, "data"),
        Output(ids.DATASET_SWITCH_MODAL, "opened", allow_duplicate=True),
        Output(ids.SAVED_MODAL, "opened", allow_duplicate=True),
        Output(ids.DATASET_NOTIFICATIONS, "children", allow_duplicate=True),
        Input({"type": ids.SAVED_OPEN_TYPE, "dataset": ALL}, "n_clicks"),
        State(ids.STORE_ACTIVE_SECTION, "data"),
        State(ids.STORE_PENDING_DATASET_SWITCH, "data"),
        State(ids.STORE_DATASETS, "data"),
        State(ids.STORE_ACTIVE_DATASET_ID, "data"),
        prevent_initial_call=True,
    )
    def request_open(_clicks, active_section, pending, registry, active_id):
        idle = (no_update,) * 6
        trig = ctx.triggered_id
        if not isinstance(trig, dict) or not ctx.triggered[0].get("value") or not active_id:
            return idle
        request = open_request(trig.get("dataset"), active_section, pending, outgoing_id=active_id)
        if request is None:
            return idle
        local_id = dataset_state.registry_id_for_database_id(registry, request["target"])
        if local_id == active_id:
            note = toast("dataset-switch", "Already open", "That dataset is the one on screen.", "blue")
            return no_update, no_update, no_update, no_update, False, note
        if local_id is not None:
            request["target_id"] = local_id
            staged = dataset_persistence.stage_local(request, registry)
            return request, staged, no_update, no_update, False, no_update
        return (
            request,
            no_update,
            {**dataset_persistence.staged_base(request), "target": request["target"]},
            True,
            False,
            no_update,
        )

    # Reading a stored dataset that has no browser entry yet. The result, tagged
    # with its request, goes to the coordinator, which accepts it only if that
    # request is still the pending one; a failure settles it with a safe notice.
    @app.callback(
        Output(ids.STORE_TRANSITION_STAGED, "data", allow_duplicate=True),
        Input(ids.STORE_OPEN_STAGE_REQUEST, "data"),
        prevent_initial_call=True,
    )
    def stage_saved_open(request):
        # Compare with latest stages through this same direct, owner-scoped read
        # (never a browser entry): it must see the CURRENT stored revision.
        if not isinstance(request, dict) or request.get("kind") not in (
            dataset_persistence.KIND_OPEN,
            dataset_persistence.KIND_COMPARE,
        ):
            return no_update
        return dataset_persistence.stage_open(request)

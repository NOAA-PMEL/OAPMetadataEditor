"""Revision-conflict recovery: the conflict prompt and "Compare with latest".

Not a section: this module routes to no tab and exposes no `layout()`. Its two
modals are mounted ONCE at the app root by layout.py, and app.py registers its
callbacks once, like the Saved datasets and Import modals.

A Save, a switch-away autosave or a recovered first Create can settle with
pass 1's machine-readable conflict outcome (`{"status": "conflict",
"outgoing_id", "database_id", "expected_revision", ...}` in
STORE_TRANSITION_OUTCOME). When it names a database record and still belongs to
the dataset on screen, the conflict prompt offers Compare with latest.

Compare with latest runs through app.py's shared coordinator as its own request
kind: it is STAGED by the same direct, owner-scoped read ordinary Open uses for a
record with no browser entry (`dataset_persistence.stage_open`), so it always sees
the CURRENT stored revision and never a cached browser copy; the outgoing editor
is then CAPTURED for that request; and the persistence step only finalizes the
local working copy on a COPY and stages both versions. Nothing is written, no
autosave runs, and the live editor and its binding are untouched.

The comparison dialog offers three actions:

- Keep editing: closes it. Edits, binding and drafts stay as they are; a later
  Save reports the conflict again and offers a fresh comparison.
- Use latest (confirmed): replaces the local working copy with the reviewed
  server snapshot, its binding and its confirmed baseline together, through the
  ordinary restore helpers. No database write.
- Save reviewed local version (confirmed): a coordinator request that writes the
  EXACT reviewed local version at the reviewed revision through the ordinary
  revision-checked Save. If the editor changed since the review it is refused
  (compare again); if the server advanced again it is a new conflict.
"""

import dash_mantine_components as dmc
from dash import Input, Output, State, ctx, html, no_update

from frontend_dash.shared import dataset_persistence, dataset_state, ids
from frontend_dash.shared.components import toast
from frontend_dash.shared.dataset_callback_io import live_outputs
from frontend_dash.state import DEFAULT_SECTION

CHOICE_LATEST = "latest"
CHOICE_SAVE = "save"

_CHANGE_TEXT = {
    "added": "Only in this browser",
    "removed": "Only in the saved version",
    "changed": "Different",
    "reordered": "Order differs",
}
_CHANGE_COLOR = {"added": "teal", "removed": "orange", "changed": "blue", "reordered": "grape"}


def _note(title, message, color="blue"):
    return toast("dataset-conflict", title, message, color)


# ---------------------------------------------------------------------------
# Static layout
# ---------------------------------------------------------------------------
def conflict_modal():
    """The conflict prompt, mounted ONCE at the app root by layout.py."""
    return dmc.Modal(
        id=ids.CONFLICT_MODAL,
        title="Dataset was changed elsewhere",
        opened=False,
        centered=True,
        zIndex=300,
        children=[
            dmc.Text(
                "The saved copy of this dataset is newer than the version this browser "
                "last saved, so nothing was overwritten. Your edits are still in the "
                "editor. Compare both versions to decide which one to keep.",
                size="sm",
            ),
            dmc.Group(
                justify="flex-end",
                mt="md",
                children=[
                    dmc.Button(
                        "Not now", id=ids.CONFLICT_DISMISS_BTN, n_clicks=0, variant="default"
                    ),
                    dmc.Button("Compare with latest", id=ids.CONFLICT_COMPARE_BTN, n_clicks=0),
                ],
            ),
        ],
    )


def compare_modal():
    """The Compare with latest dialog, mounted ONCE at the app root by layout.py."""
    return dmc.Modal(
        id=ids.COMPARE_MODAL,
        title="Compare with latest",
        opened=False,
        centered=True,
        size="xl",
        zIndex=300,
        className="compare-modal",
        children=[
            html.Div(id=ids.COMPARE_BODY, className="compare-body"),
            html.Div(
                id=ids.COMPARE_CONFIRM_PANEL,
                style={"display": "none"},
                children=[
                    dmc.Text(id=ids.COMPARE_CONFIRM_TEXT, size="sm", fw=600, mt="md"),
                    dmc.Group(
                        justify="flex-end",
                        mt="sm",
                        children=[
                            dmc.Button(
                                "Back", id=ids.COMPARE_BACK_BTN, n_clicks=0, variant="default"
                            ),
                            dmc.Button(
                                "Confirm", id=ids.COMPARE_CONFIRM_BTN, n_clicks=0, color="red"
                            ),
                        ],
                    ),
                ],
            ),
            dmc.Group(
                id=ids.COMPARE_ACTIONS,
                justify="flex-end",
                mt="md",
                children=[
                    dmc.Button(
                        "Keep editing", id=ids.COMPARE_KEEP_BTN, n_clicks=0, variant="default"
                    ),
                    dmc.Button(
                        "Use latest",
                        id=ids.COMPARE_USE_LATEST_BTN,
                        n_clicks=0,
                        variant="light",
                    ),
                    dmc.Button(
                        "Save reviewed local version",
                        id=ids.COMPARE_SAVE_LOCAL_BTN,
                        n_clicks=0,
                    ),
                ],
            ),
        ],
    )


def _change_row(change):
    kind = change.get("change")
    return html.Tr(
        [
            html.Td(change.get("label") or "", className="compare-label"),
            html.Td(
                dmc.Badge(
                    _CHANGE_TEXT.get(kind, kind or ""),
                    color=_CHANGE_COLOR.get(kind, "gray"),
                    variant="light",
                    size="sm",
                )
            ),
            html.Td(change.get("local") or ":", title=change.get("local") or ""),
            html.Td(change.get("latest") or ":", title=change.get("latest") or ""),
        ]
    )


def comparison_body(comparison):
    """The dialog body for one staged comparison: an intro, then one table per
    editor section that differs."""
    revision = comparison.get("reviewed_revision")
    intro = dmc.Text(
        f"This browser's working version compared with the latest saved version "
        f"(revision {revision}). Only differences are listed.",
        size="sm",
        c="dimmed",
    )
    sections = comparison.get("sections") or []
    if not sections:
        return [
            intro,
            dmc.Text(
                "No differences were found in the saved metadata.", size="sm", mt="sm"
            ),
        ]
    blocks = [intro]
    for section in sections:
        rows = [_change_row(change) for change in section.get("changes") or []]
        if section.get("truncated"):
            rows.append(
                html.Tr(
                    html.Td(
                        f"…and {section['truncated']} more difference(s) in this section.",
                        colSpan=4,
                    )
                )
            )
        blocks.append(dmc.Text(section.get("title") or "", fw=700, size="sm", mt="md"))
        blocks.append(
            html.Table(
                className="compare-table",
                style={"width": "100%", "fontSize": "0.8rem", "borderCollapse": "collapse"},
                children=[
                    html.Thead(
                        html.Tr(
                            [
                                html.Th("Field", style={"textAlign": "left"}),
                                html.Th("Change", style={"textAlign": "left"}),
                                html.Th("This browser", style={"textAlign": "left"}),
                                html.Th("Latest saved", style={"textAlign": "left"}),
                            ]
                        )
                    ),
                    html.Tbody(rows),
                ],
            )
        )
    return blocks


def _confirm_text(choice, comparison):
    revision = (comparison or {}).get("reviewed_revision")
    if choice == CHOICE_LATEST:
        return (
            f"Replace this browser's working copy with the latest saved version "
            f"(revision {revision})? The local differences listed above will be "
            "discarded. Nothing is written to the database."
        )
    return (
        f"Replace the saved document (revision {revision}) with the local version "
        "shown above? Differences that exist only in the saved version will be "
        "overwritten. If the saved copy has changed again, nothing is overwritten."
    )


def _applies(comparison, active_id, pending):
    return (
        isinstance(comparison, dict)
        and pending is None
        and bool(active_id)
        and comparison.get("outgoing_id") == active_id
        and isinstance(comparison.get("database_id"), str)
    )


# ---------------------------------------------------------------------------
# Callbacks
# ---------------------------------------------------------------------------
def register_callbacks(app):
    # A conflict outcome for the dataset on screen that names a record opens the
    # prompt and is remembered; a later confirmed write of that dataset clears it.
    @app.callback(
        Output(ids.STORE_CONFLICT, "data"),
        Output(ids.CONFLICT_MODAL, "opened"),
        Input(ids.STORE_TRANSITION_OUTCOME, "data"),
        State(ids.STORE_ACTIVE_DATASET_ID, "data"),
        State(ids.STORE_CONFLICT, "data"),
        prevent_initial_call=True,
    )
    def show_conflict(outcome, active_id, conflict):
        if not isinstance(outcome, dict):
            return no_update, no_update
        status = outcome.get("status")
        if (
            status == "conflict"
            and isinstance(outcome.get("database_id"), str)
            and outcome.get("outgoing_id") == active_id
        ):
            return (
                {
                    "outgoing_id": active_id,
                    "database_id": outcome["database_id"],
                    "expected_revision": outcome.get("expected_revision"),
                    "kind": outcome.get("kind"),
                },
                True,
            )
        if (
            status == "ok"
            and outcome.get("persisted")
            and isinstance(conflict, dict)
            and conflict.get("outgoing_id") == outcome.get("outgoing_id")
        ):
            return None, no_update
        return no_update, no_update

    @app.callback(
        Output(ids.CONFLICT_MODAL, "opened", allow_duplicate=True),
        Input(ids.CONFLICT_DISMISS_BTN, "n_clicks"),
        prevent_initial_call=True,
    )
    def dismiss_conflict(n_clicks):
        return False if n_clicks else no_update

    # Compare with latest: only RECORDS a coordinator request. It is staged by
    # saved_datasets.stage_saved_open's direct read of the record, captured, and
    # turned into a comparison by the persistence step, which writes nothing.
    @app.callback(
        Output(ids.STORE_PENDING_DATASET_SWITCH, "data", allow_duplicate=True),
        Output(ids.STORE_OPEN_STAGE_REQUEST, "data", allow_duplicate=True),
        Output(ids.DATASET_SWITCH_MODAL, "opened", allow_duplicate=True),
        Output(ids.CONFLICT_MODAL, "opened", allow_duplicate=True),
        Output(ids.DATASET_NOTIFICATIONS, "children", allow_duplicate=True),
        Input(ids.CONFLICT_COMPARE_BTN, "n_clicks"),
        State(ids.STORE_CONFLICT, "data"),
        State(ids.STORE_PENDING_DATASET_SWITCH, "data"),
        State(ids.STORE_ACTIVE_DATASET_ID, "data"),
        State(ids.STORE_ACTIVE_SECTION, "data"),
        prevent_initial_call=True,
    )
    def request_compare(n_clicks, conflict, pending, active_id, active_section):
        idle = (no_update,) * 5
        if not n_clicks or pending is not None:
            return idle
        if (
            not isinstance(conflict, dict)
            or not active_id
            or conflict.get("outgoing_id") != active_id
            or not isinstance(conflict.get("database_id"), str)
        ):
            return (
                no_update,
                no_update,
                no_update,
                False,
                _note(
                    "Nothing to compare",
                    "That conflict no longer applies to the dataset on screen.",
                ),
            )
        request = dataset_persistence.new_request(
            dataset_persistence.KIND_COMPARE,
            active_id,
            active_section or DEFAULT_SECTION,
            conflict["database_id"],
        )
        stage = {**dataset_persistence.staged_base(request), "target": conflict["database_id"]}
        return request, stage, True, False, no_update

    # A staged comparison for the dataset on screen opens the dialog.
    @app.callback(
        Output(ids.COMPARE_BODY, "children"),
        Output(ids.COMPARE_MODAL, "opened"),
        Output(ids.STORE_COMPARE_CHOICE, "data", allow_duplicate=True),
        Input(ids.STORE_COMPARISON, "data"),
        State(ids.STORE_ACTIVE_DATASET_ID, "data"),
        prevent_initial_call=True,
    )
    def render_comparison(comparison, active_id):
        if not isinstance(comparison, dict):
            return no_update, False, None
        if comparison.get("outgoing_id") != active_id:
            return no_update, no_update, no_update
        return comparison_body(comparison), True, None

    # Keep editing / Use latest / Save reviewed local version / Back. The two
    # replacing actions only ask for confirmation here.
    @app.callback(
        Output(ids.STORE_COMPARE_CHOICE, "data"),
        Output(ids.COMPARE_MODAL, "opened", allow_duplicate=True),
        Input(ids.COMPARE_KEEP_BTN, "n_clicks"),
        Input(ids.COMPARE_USE_LATEST_BTN, "n_clicks"),
        Input(ids.COMPARE_SAVE_LOCAL_BTN, "n_clicks"),
        Input(ids.COMPARE_BACK_BTN, "n_clicks"),
        prevent_initial_call=True,
    )
    def choose(_keep, _latest, _save, _back):
        trig = ctx.triggered_id
        if not ctx.triggered[0].get("value"):
            return no_update, no_update
        if trig == ids.COMPARE_KEEP_BTN:
            return None, False
        if trig == ids.COMPARE_USE_LATEST_BTN:
            return CHOICE_LATEST, no_update
        if trig == ids.COMPARE_SAVE_LOCAL_BTN:
            return CHOICE_SAVE, no_update
        return None, no_update

    @app.callback(
        Output(ids.COMPARE_CONFIRM_PANEL, "style"),
        Output(ids.COMPARE_CONFIRM_TEXT, "children"),
        Output(ids.COMPARE_ACTIONS, "style"),
        Input(ids.STORE_COMPARE_CHOICE, "data"),
        State(ids.STORE_COMPARISON, "data"),
    )
    def render_choice(choice, comparison):
        if choice not in (CHOICE_LATEST, CHOICE_SAVE):
            return {"display": "none"}, "", {}
        return {}, _confirm_text(choice, comparison), {"display": "none"}

    # Confirm. Use latest applies the reviewed server snapshot, binding and
    # baseline together (no database write); Save reviewed local version records a
    # coordinator request carrying the exact reviewed comparison.
    @app.callback(
        *live_outputs(),
        Output(ids.STORE_DATASETS, "data", allow_duplicate=True),
        Output(ids.STORE_CONFIRMED_BASELINES, "data", allow_duplicate=True),
        Output(ids.STORE_COMPARISON, "data", allow_duplicate=True),
        Output(ids.STORE_COMPARE_CHOICE, "data", allow_duplicate=True),
        Output(ids.COMPARE_MODAL, "opened", allow_duplicate=True),
        Output(ids.STORE_CONFLICT, "data", allow_duplicate=True),
        Output(ids.DATASET_NOTIFICATIONS, "children", allow_duplicate=True),
        Output(ids.STORE_PENDING_DATASET_SWITCH, "data", allow_duplicate=True),
        Output(ids.STORE_TRANSITION_STAGED, "data", allow_duplicate=True),
        Input(ids.COMPARE_CONFIRM_BTN, "n_clicks"),
        State(ids.STORE_COMPARE_CHOICE, "data"),
        State(ids.STORE_COMPARISON, "data"),
        State(ids.STORE_PENDING_DATASET_SWITCH, "data"),
        State(ids.STORE_ACTIVE_DATASET_ID, "data"),
        State(ids.STORE_ACTIVE_SECTION, "data"),
        State(ids.STORE_DATASETS, "data"),
        State(ids.STORE_CONFIRMED_BASELINES, "data"),
        State(ids.STORE_DATASET_FILE, "data"),
        prevent_initial_call=True,
    )
    def confirm_choice(
        n_clicks,
        choice,
        comparison,
        pending,
        active_id,
        active_section,
        registry,
        baselines,
        dataset_file,
    ):
        unchanged_live = (no_update,) * dataset_state.SNAPSHOT_SIZE
        idle = unchanged_live + (no_update,) * 9
        if not n_clicks or choice not in (CHOICE_LATEST, CHOICE_SAVE):
            return idle
        items = (registry or {}).get("items") or {}
        if not _applies(comparison, active_id, pending) or active_id not in items:
            return unchanged_live + (
                no_update,
                no_update,
                None,
                None,
                False,
                no_update,
                _note(
                    "Comparison closed",
                    "That comparison no longer applies to the dataset on screen. "
                    "Nothing was changed.",
                ),
                no_update,
                no_update,
            )

        if choice == CHOICE_SAVE:
            request = dataset_persistence.new_request(
                dataset_persistence.KIND_REVIEWED_SAVE,
                active_id,
                active_section or DEFAULT_SECTION,
                comparison["database_id"],
            )
            staged = {
                **dataset_persistence.staged_base(request),
                "ok": True,
                "comparison": comparison,
            }
            return unchanged_live + (
                no_update,
                no_update,
                no_update,
                None,
                False,
                no_update,
                no_update,
                request,
                staged,
            )

        # Use latest: the reviewed server version, never re-read, so what was shown
        # is exactly what lands. Built with the ordinary restore helpers.
        try:
            binding = dataset_state._checked_binding(
                {
                    "dataset_id": comparison["database_id"],
                    "revision": comparison.get("reviewed_revision"),
                }
            )
            incoming = dataset_state.snapshot_from_committed(comparison.get("latest"), dataset_file)
        except (ValueError, TypeError):
            return unchanged_live + (
                no_update,
                no_update,
                no_update,
                None,
                no_update,
                no_update,
                _note(
                    "Could not use the latest version",
                    "The saved version could not be restored. Your edits are still in "
                    "the editor.",
                    "red",
                ),
                no_update,
                no_update,
            )
        updated = dataset_state.update_current_dataset(registry, active_id, incoming)
        updated = dataset_state.set_persistence(updated, active_id, binding)
        new_baselines = dataset_persistence.baselines_with(
            baselines,
            updated,
            {active_id: dataset_persistence.make_baseline(binding, incoming)},
        )
        return dataset_state.snapshot_to_outputs(incoming) + (
            updated,
            new_baselines,
            None,
            None,
            False,
            None,
            _note(
                "Latest version loaded",
                f"Revision {binding['revision']} is now in the editor. Nothing was "
                "written to the database.",
            ),
            no_update,
            no_update,
        )

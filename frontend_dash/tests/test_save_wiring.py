"""Tests of the header Save, the coordinated transition and the callbacks that
carry them, against the REAL Dash app definition.

They import `frontend_dash.app` (constructing the Dash app and registering every
callback, with no database activity) and then either inspect the registered
callback graph or call the real callback functions directly with an in-memory
dataset service in `server.extensions`. Nothing here starts a server, a browser
or MongoDB. The whole module skips when the UI dependencies are not installed.

Run from the repository root:

    python -m unittest frontend_dash.tests.test_save_wiring -v
"""

import ast
import base64
import copy
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from backend_dash.domain.mock_data import empty_person
from backend_dash.errors import DatasetStorageError
from frontend_dash.shared import dataset_persistence as dp
from frontend_dash.shared import dataset_state, ids
from frontend_dash.tests.test_dataset_persistence import (
    OWNER,
    FakeRuntime,
    blank_snapshot,
    draft_snapshot,
    entry,
    forbidden_backend,
    live_of,
    make_backend,
    make_registry,
)

REMOVED_IDS = (
    "header-continue-btn",
    "header-continue-label",
    "investigators-continue-store",
    "citation-continue-store",
    "variables-continue-store",
    "extensions-continue-store",
    "save-person-btn",
    "save-variable-btn",
    "save-citation-btn",
    "save-special-btn",
)
LIVE_STORE_IDS = [store_id for _key, store_id in dataset_state.LIVE_STORE_BINDINGS]
DRAFT_STORE_IDS = {
    ids.STORE_PERSON_DRAFTS,
    ids.STORE_CITATION_DRAFT,
    ids.STORE_CITATION_ARRAYS_DRAFT,
    ids.STORE_VARIABLE_DRAFTS,
    ids.STORE_VARIABLE_ARRAY_DRAFTS,
    ids.STORE_SPECIAL_DRAFT,
    ids.STORE_EXTENSIONS_ARRAYS_DRAFT,
}


def walk(node):
    """Every component in a Dash tree (children only), depth first."""
    if node is None or isinstance(node, (str, int, float, bool)):
        return
    if isinstance(node, (list, tuple)):
        for item in node:
            yield from walk(item)
        return
    yield node
    yield from walk(getattr(node, "children", None))


def component_ids(tree):
    return [n.id for n in walk(tree) if isinstance(getattr(n, "id", None), str)]


def button_labels(tree):
    return [
        n.children
        for n in walk(tree)
        if type(n).__name__ == "Button" and isinstance(getattr(n, "children", None), str)
    ]


def callback_infos(dash_app):
    infos = []
    for item in dash_app.callback_map.values():
        out = item["output"]
        outs = list(out) if isinstance(out, (list, tuple)) else [out]
        outs = [o for o in outs if hasattr(o, "component_id_str")]
        infos.append(
            SimpleNamespace(
                name=getattr(item.get("callback"), "__name__", ""),
                outputs=[
                    (o.component_id_str(), o.component_property, bool(o.allow_duplicate))
                    for o in outs
                ],
                inputs=[(i["id"], i["property"]) for i in item["inputs"]],
                state=[(s["id"], s["property"]) for s in item["state"]],
            )
        )
    return infos


class UiCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from dash import no_update

            from frontend_dash import app as app_module
            from frontend_dash import layout
            from frontend_dash.sections import saved_datasets
            from frontend_dash.sections.citation import citation
            from frontend_dash.sections.extensions import extensions
            from frontend_dash.sections.investigators import investigators
            from frontend_dash.sections.investigators import view as investigators_view
            from frontend_dash.sections.overview import overview
            from frontend_dash.sections.upload import upload
            from frontend_dash.sections.variables import variables
            from frontend_dash.sections.variables import view as variables_view
        except Exception as exc:  # pragma: no cover - UI dependencies absent
            raise unittest.SkipTest(f"UI dependencies unavailable: {exc}")
        cls.no_update = no_update
        cls.app_module = app_module
        cls.layout = layout
        cls.saved_datasets = saved_datasets
        cls.citation = citation
        cls.extensions = extensions
        cls.investigators = investigators
        cls.investigators_view = investigators_view
        cls.overview = overview
        cls.upload = upload
        cls.variables = variables
        cls.variables_view = variables_view
        cls.infos = callback_infos(app_module.app)

    def named(self, name):
        return [info for info in self.infos if info.name == name]

    def only(self, name):
        found = self.named(name)
        self.assertEqual(len(found), 1, f"{name}: {len(found)} callbacks")
        return found[0]


# ---------------------------------------------------------------------------
# 1. The shell: one green header Save, no competing Save paths
# ---------------------------------------------------------------------------
class HeaderSaveLayout(UiCase):
    def test_there_is_exactly_one_green_save_button_in_the_persistent_shell(self):
        shell = self.layout.app_layout()
        buttons = [n for n in walk(shell) if getattr(n, "id", None) == ids.HEADER_SAVE_BTN]
        self.assertEqual(len(buttons), 1)
        button = buttons[0]
        self.assertIn("app-btn--save", button.className)
        self.assertIn("shell-tab-save", button.className)
        label = [n for n in walk(button) if getattr(n, "id", None) == ids.HEADER_SAVE_LABEL]
        self.assertEqual([n.children for n in label], ["Save"])
        self.assertIn(getattr(button, "style", None), (None, {}), "never hidden by style")

    def test_the_save_button_is_shell_level_so_every_tab_including_overview_has_it(self):
        shell = self.layout.app_layout()
        main = [n for n in walk(shell) if getattr(n, "id", None) == "main-content"]
        self.assertEqual(len(main), 1)
        self.assertNotIn(ids.HEADER_SAVE_BTN, component_ids(main[0]))
        for module in (
            self.investigators,
            self.citation,
            self.variables,
            self.extensions,
            self.overview,
        ):
            with self.subTest(module=module.__name__):
                self.assertNotIn(ids.HEADER_SAVE_BTN, component_ids(module.layout()))

    def test_no_continue_component_store_or_id_remains(self):
        everything = component_ids(self.layout.app_layout())
        for removed in REMOVED_IDS:
            self.assertNotIn(removed, everything)
        self.assertFalse([i for i in everything if "continue" in i])
        for name in dir(ids):
            self.assertFalse(name.endswith("_CONTINUE"), name)
        self.assertFalse(hasattr(ids, "HEADER_CONTINUE_BTN"))
        for name in ("SAVE_PERSON_BTN", "SAVE_VARIABLE_BTN", "SAVE_CITATION_BTN", "SAVE_SPECIAL_BTN"):
            self.assertFalse(hasattr(ids, name), name)

    def test_the_header_has_the_saved_datasets_button_beside_import(self):
        shell = self.layout.app_layout()
        found = component_ids(shell)
        self.assertEqual(found.count(ids.HEADER_SAVED_BTN), 1)
        self.assertEqual(found.count(ids.SAVED_MODAL), 1)
        self.assertEqual(found.count(ids.SAVED_LIST), 1)


class SectionFooters(UiCase):
    def test_the_shared_footer_has_discard_and_clear_but_no_save(self):
        from frontend_dash.shared.form_engine import form_action_footer

        footer = form_action_footer(discard_id="d", clear_id="c", footer_id="f")
        self.assertEqual(sorted(button_labels(footer)), ["Clear", "Discard changes"])
        with self.assertRaises(TypeError):
            form_action_footer(save_id="s", discard_id="d", clear_id="c")  # noqa

    def test_no_section_editor_renders_a_save_control(self):
        trees = {
            "variables": self.variables_view.editor_footer(),
            "citation": self.citation._footer(),
            "special": self.extensions._footer(),
            "investigators": self.investigators_view.editor_body(empty_person("ID001"), False),
        }
        for name, tree in trees.items():
            with self.subTest(section=name):
                self.assertFalse([t for t in button_labels(tree) if t.startswith("Save")])
                for removed in REMOVED_IDS:
                    self.assertNotIn(removed, component_ids(tree))
                self.assertIn("Clear", button_labels(tree))
                self.assertIn("Discard changes", button_labels(tree))

    def test_the_investigators_jump_nav_points_the_old_save_step_at_actions(self):
        labels = [label for _anchor, label, _icon in self.investigators_view.PERSON_SECTIONS]
        self.assertNotIn("Save", labels)
        self.assertIn("Actions", labels)


# ---------------------------------------------------------------------------
# 2. The callback graph
# ---------------------------------------------------------------------------
class CallbackGraph(UiCase):
    def all_dependency_ids(self):
        for info in self.infos:
            for dep_id, _prop, *_ in info.outputs + info.inputs + info.state:
                yield info.name, dep_id

    def test_no_callback_references_a_removed_save_or_continue_id(self):
        for name, dep_id in self.all_dependency_ids():
            for removed in REMOVED_IDS:
                self.assertNotIn(removed, dep_id, name)

    def test_only_request_save_reads_the_header_save_click(self):
        readers = [
            info.name
            for info in self.infos
            if (ids.HEADER_SAVE_BTN, "n_clicks") in info.inputs
            or (ids.HEADER_SAVE_BTN, "n_clicks") in info.state
        ]
        self.assertEqual(readers, ["request_save"])

    def test_saving_never_writes_the_active_section_or_the_save_button_style(self):
        request_save = self.only("request_save")
        self.assertNotIn(ids.STORE_ACTIVE_SECTION, [o[0] for o in request_save.outputs])
        # The persistence step may open Investigators for an IMPORT, so it does
        # carry the output; a Save leaves it untouched (see TransitionCallback).
        for info in self.infos:
            self.assertNotIn((ids.HEADER_SAVE_BTN, "style"), [o[:2] for o in info.outputs])
        state_callback = self.only("header_save_state")
        self.assertEqual(
            sorted(o[:2] for o in state_callback.outputs),
            sorted([(ids.HEADER_SAVE_BTN, "disabled"), (ids.HEADER_SAVE_LABEL, "children")]),
        )

    def test_navigation_is_driven_by_tabs_alone(self):
        navigate = self.only("navigate")
        self.assertEqual([o[:2] for o in navigate.outputs], [(ids.STORE_ACTIVE_SECTION, "data")])
        self.assertFalse([i for i in navigate.inputs if "continue" in i[0]])
        self.assertEqual(len(navigate.inputs), 2)  # top tabs + Overview "Edit section"

    def test_an_ordinary_tab_click_still_captures_drafts_only(self):
        captures = self.named("capture_on_leave")
        self.assertEqual(len(captures), 4)
        for info in captures:
            written = {o[0] for o in info.outputs}
            self.assertTrue(written <= DRAFT_STORE_IDS, (written - DRAFT_STORE_IDS))
            self.assertTrue(any("section-tab" in i[0] for i in info.inputs))

    def test_every_section_still_captures_at_a_transition_and_acknowledges(self):
        captures = self.named("capture_for_dataset_boundary")
        self.assertEqual(len(captures), 4)
        acks = {
            ids.STORE_INVESTIGATORS_SWITCH_READY,
            ids.STORE_CITATION_SWITCH_READY,
            ids.STORE_VARIABLES_SWITCH_READY,
            ids.STORE_EXTENSIONS_SWITCH_READY,
        }
        self.assertEqual({o[0] for info in captures for o in info.outputs if o[0] in acks}, acks)
        for info in captures:
            # Only the capture tick triggers it: opening the Import modal is no
            # longer a capture boundary.
            self.assertEqual(info.inputs, [(ids.DATASET_SWITCH_TIMER, "n_intervals")])
            self.assertIn((ids.STORE_PENDING_DATASET_SWITCH, "data"), info.state)
            self.assertNotIn(ids.HEADER_IMPORT_BTN, [i[0] for i in info.inputs + info.state])

    def test_the_coordinated_transition_reads_the_live_block_once_and_in_order(self):
        info = self.only("complete_dataset_transition")
        self.assertEqual(len(info.outputs), dataset_state.SNAPSHOT_SIZE + 11)
        self.assertEqual([o[0] for o in info.outputs[:dataset_state.SNAPSHOT_SIZE]], LIVE_STORE_IDS)
        self.assertEqual([s[0] for s in info.state[-dataset_state.SNAPSHOT_SIZE:]], LIVE_STORE_IDS)
        self.assertEqual(len(info.state), len(set(info.state)), "duplicate State")
        self.assertEqual(len({o[:2] for o in info.outputs}), len(info.outputs))
        # It runs only from the persist trigger the write-preparation step publishes.
        self.assertEqual(info.inputs, [(ids.STORE_TRANSITION_PERSIST, "data")])
        prepare = self.only("prepare_dataset_write")
        self.assertEqual(prepare.inputs, [(ids.STORE_TRANSITION_COMMIT, "data")])
        self.assertEqual(
            [o[:2] for o in prepare.outputs],
            [(ids.STORE_DATASETS, "data"), (ids.STORE_TRANSITION_PERSIST, "data")],
        )

    def test_one_coordinator_accepts_staged_results_and_acknowledgements(self):
        info = self.only("advance_transition")
        self.assertEqual(len(info.outputs), 13)
        self.assertEqual(len({o[:2] for o in info.outputs}), 13)
        self.assertEqual(
            info.inputs,
            [(ids.STORE_TRANSITION_STAGED, "data")]
            + [
                (store, "data")
                for store in (
                    ids.STORE_INVESTIGATORS_SWITCH_READY,
                    ids.STORE_CITATION_SWITCH_READY,
                    ids.STORE_VARIABLES_SWITCH_READY,
                    ids.STORE_EXTENSIONS_SWITCH_READY,
                    ids.STORE_OVERVIEW_SWITCH_READY,
                )
            ]
            + [(ids.DATASET_TRANSITION_WATCHDOG, "n_intervals")],
        )
        # Timers are armed through max_intervals, never by writing n_intervals.
        written = {o[:2] for o in info.outputs}
        self.assertIn((ids.DATASET_SWITCH_TIMER, "max_intervals"), written)
        self.assertIn((ids.DATASET_TRANSITION_WATCHDOG, "max_intervals"), written)
        self.assertNotIn((ids.DATASET_SWITCH_TIMER, "n_intervals"), written)
        self.assertNotIn((ids.DATASET_TRANSITION_WATCHDOG, "n_intervals"), written)

    def test_import_and_open_stage_through_the_coordinator_not_a_private_completion(self):
        for gone in ("finish_import", "lookup_record"):
            self.assertEqual(self.named(gone), [], gone)
        for name in ("stage_upload", "stage_lookup", "stage_saved_open"):
            info = self.only(name)
            self.assertIn(ids.STORE_TRANSITION_STAGED, [o[0] for o in info.outputs], name)
            self.assertFalse(set(LIVE_STORE_IDS) & {o[0] for o in info.outputs}, name)
        closes = self.only("invalidate_import_on_close")
        self.assertEqual(closes.inputs, [(ids.IMPORT_MODAL, "opened")])
        self.assertIn(ids.STORE_PENDING_DATASET_SWITCH, [o[0] for o in closes.outputs])

    def test_output_blocks_have_the_lengths_the_returns_assume(self):
        size = dataset_state.SNAPSHOT_SIZE
        self.assertEqual(len(self.only("complete_dataset_transition").outputs), size + 11)
        self.assertEqual(len(self.only("advance_transition").outputs), 13)
        self.assertEqual(len(self.only("resolve_dataset_delete").outputs), 4)
        self.assertEqual(len(self.only("download_xml").outputs), 4)
        self.assertEqual(len(self.only("request_save").outputs), 2)
        self.assertEqual(len(self.only("request_dataset_switch").outputs), 2)
        self.assertEqual(len(self.only("request_open").outputs), 6)
        for name in (
            "complete_dataset_transition",
            "advance_transition",
            "prepare_dataset_write",
            "resolve_dataset_delete",
            "request_save",
            "request_open",
            "show_saved",
            "download_xml",
        ):
            info = self.only(name)
            self.assertEqual(len(info.state), len(set(info.state)), f"{name}: duplicate State")
            self.assertEqual(len({o[:2] for o in info.outputs}), len(info.outputs), name)

    def test_at_most_one_unflagged_writer_per_output(self):
        writers = {}
        for info in self.infos:
            for dep_id, prop, duplicate in info.outputs:
                writers.setdefault((dep_id, prop), []).append((info.name, duplicate))
        for key, found in writers.items():
            primary = [name for name, duplicate in found if not duplicate]
            self.assertLessEqual(len(primary), 1, (key, found))

    def test_download_xml_writes_no_metadata_store_and_has_no_persistence_outputs(self):
        info = self.only("download_xml")
        self.assertEqual(
            [o[:2] for o in info.outputs],
            [
                (ids.OVERVIEW_DOWNLOAD, "data"),
                (ids.OVERVIEW_RESULT_MODAL, "opened"),
                (ids.OVERVIEW_RESULT_BODY, "children"),
                (ids.OVERVIEW_NOTIFICATIONS, "children"),
            ],
        )
        self.assertFalse({o[0] for o in info.outputs} & set(LIVE_STORE_IDS))
        self.assertNotIn(ids.STORE_DATASETS, [o[0] for o in info.outputs])


# ---------------------------------------------------------------------------
# 3. The request callbacks and the header controls
# ---------------------------------------------------------------------------
class RequestCallbacks(UiCase):
    def test_request_save_records_a_save_request_for_the_active_dataset(self):
        request, staged = self.app_module.request_save(1, "dataset-3", "citation", None)
        self.assertEqual(request["kind"], "save")
        self.assertEqual(request["outgoing_id"], "dataset-3")
        self.assertEqual(request["target"], "dataset-3")
        self.assertEqual(request["section"], "citation")
        self.assertEqual(request["phase"], dp.PHASE_STAGING)
        self.assertIsInstance(request["token"], str)
        self.assertEqual(len(request["token"]), 32)
        # Save has no destination, so it is staged at once under the same token.
        self.assertEqual(
            staged,
            {"token": request["token"], "outgoing_id": "dataset-3", "kind": "save", "ok": True},
        )
        self.assertTrue(dp.accepts_stage_result(request, staged, "dataset-3"))
        again, _ = self.app_module.request_save(2, "dataset-3", "citation", None)
        self.assertNotEqual(again["token"], request["token"], "every click is a new request")

    def test_a_synthetic_click_or_a_transition_in_flight_is_ignored(self):
        idle = (self.no_update,) * 2
        self.assertEqual(self.app_module.request_save(0, "dataset-1", "citation", None), idle)
        in_flight = dp.new_request("save", "dataset-1", "citation", "dataset-1")
        self.assertEqual(
            self.app_module.request_save(3, "dataset-1", "citation", in_flight), idle
        )
        self.assertEqual(self.app_module.request_save(1, None, "citation", None), idle)

    def test_a_switch_request_stages_its_parked_target_or_fails_without_changing_anything(self):
        switch = self.app_module.request_dataset_switch
        parked = blank_snapshot()
        registry = make_registry(entry("dataset-1"), entry("dataset-2", snapshot=parked))
        request, staged = switch("dataset-2", "dataset-1", registry, None, "variables")
        self.assertEqual(
            (request["kind"], request["outgoing_id"], request["target"], request["section"]),
            ("switch", "dataset-1", "dataset-2", "variables"),
        )
        self.assertEqual(request["phase"], dp.PHASE_STAGING)
        self.assertTrue(staged["ok"])
        self.assertEqual(staged["token"], request["token"])
        self.assertEqual(staged["target_id"], "dataset-2")

        # A target that cannot be restored is staged as a failure (the request then
        # settles through the coordinator), never skipped silently.
        broken = make_registry(entry("dataset-1"), entry("dataset-2", snapshot=None))
        request, staged = switch("dataset-2", "dataset-1", broken, None, "citation")
        self.assertFalse(staged["ok"])
        self.assertEqual(staged["token"], request["token"])
        self.assertEqual(staged["notice"][2], "red")

        idle = (self.no_update,) * 2
        self.assertEqual(switch("dataset-1", "dataset-1", registry, None, "citation"), idle)
        self.assertEqual(switch("dataset-9", "dataset-1", registry, None, "citation"), idle)
        self.assertEqual(switch(None, "dataset-1", registry, None, "citation"), idle)
        self.assertEqual(switch("dataset-2", "dataset-1", registry, request, "citation"), idle)

    def test_the_header_button_follows_the_pending_request(self):
        state = self.app_module.header_save_state
        self.assertEqual(state(None), (False, "Save"))
        self.assertEqual(state({"kind": "save", "target": "d", "token": 1}), (True, "Saving…"))
        self.assertEqual(state({"kind": "switch", "target": "d", "token": 1}), (True, "Save"))
        self.assertEqual(state({"kind": "open", "target": "d", "token": 1}), (True, "Save"))
        self.assertEqual(self.app_module.header_busy(None), (False, False))
        self.assertEqual(self.app_module.header_busy({"target": "d", "token": 1}), (True, True))

    def test_the_dialog_text_follows_the_kind_and_is_kept_while_closing(self):
        text = self.app_module.render_operation_text
        self.assertIs(text(None), self.no_update)
        self.assertEqual(text({"kind": "save", "target": "d", "token": 1}), "Saving dataset...")
        self.assertEqual(text({"kind": "open", "target": "d", "token": 1}), "Opening saved dataset...")
        self.assertEqual(text({"kind": "switch", "target": "d", "token": 1}), "Switching datasets...")
        self.assertEqual(text({"target": "d", "token": 1}), "Switching datasets...")

    def test_open_request_records_an_open_request_only_when_free(self):
        make = self.saved_datasets.open_request
        request = make("a" * 24, "overview", None, token="t5", outgoing_id="dataset-1")
        self.assertEqual(
            request,
            {
                "token": "t5",
                "kind": "open",
                "outgoing_id": "dataset-1",
                "section": "overview",
                "target": "a" * 24,
                "phase": dp.PHASE_STAGING,
            },
        )
        generated = make("a" * 24, "overview", None, outgoing_id="dataset-1")
        self.assertEqual(len(generated["token"]), 32)
        self.assertIsNone(make("a" * 24, "overview", {"target": "d", "token": "1"}))
        self.assertIsNone(make("", "overview", None))
        self.assertIsNone(make(None, "overview", None))

    def test_capture_helpers_distinguish_an_empty_editor_from_a_failed_capture(self):
        empty = ((), (), (), (), (), (), (), (), ())
        mounted = (["Ada"], [{"field": "first_name"}], (), (), (), (), (), (), ())
        data = {"people": [empty_person("ID001")], "next_seq": 2}
        captured = self.investigators.editor_captured
        self.assertTrue(captured({}, data, None, empty), "nobody selected: nothing to read")
        self.assertTrue(captured({}, data, "ID009", empty), "stale selection: nothing to read")
        self.assertFalse(captured({}, data, "ID001", empty), "selected but unreadable")
        self.assertTrue(captured({}, data, "ID001", mounted))

        expected = self.variables.editor_expected
        registry = {
            "variables": [
                {"instance_id": "v1", "xsi_type": "DIC"},
                {"instance_id": "v2", "xsi_type": "an_unregistered_type"},
            ],
            "next_seq": 3,
        }
        self.assertTrue(expected(registry, "v1"))
        self.assertFalse(expected(registry, "v2"), "no descriptor: nothing is mounted")
        self.assertFalse(expected(registry, "v9"))
        self.assertFalse(expected(registry, None))
        self.assertFalse(expected(None, "v1"))


# ---------------------------------------------------------------------------
# 4. The coordinated transition, through the real callback
# ---------------------------------------------------------------------------
def keyed(registry, dataset_id="dataset-1"):
    """`registry` with `dataset_id`'s first-create key in place, as the live flow
    publishes it (`prepare_dataset_write`) before any write is dispatched."""
    return dataset_state.with_creation_attempt(registry, dataset_id)


class TransitionCallback(UiCase):
    def setUp(self):
        self.repo, self.service, self.backend = make_backend()
        server = self.app_module.server
        server.extensions[dp.BACKEND_EXTENSION] = FakeRuntime(self.service)
        server.extensions[dp.OWNER_EXTENSION] = OWNER
        self.addCleanup(server.extensions.pop, dp.BACKEND_EXTENSION, None)
        self.addCleanup(server.extensions.pop, dp.OWNER_EXTENSION, None)
        context = server.app_context()
        context.push()
        self.addCleanup(context.pop)
        self.size = dataset_state.SNAPSHOT_SIZE
        self.ack_stores = {
            "investigators": ids.STORE_INVESTIGATORS_SWITCH_READY,
            "citation": ids.STORE_CITATION_SWITCH_READY,
            "variables": ids.STORE_VARIABLES_SWITCH_READY,
            "extensions": ids.STORE_EXTENSIONS_SWITCH_READY,
            "overview": ids.STORE_OVERVIEW_SWITCH_READY,
        }

    # -- single callbacks ------------------------------------------------
    def advance(
        self, trigger, *, staged=None, acks=None, pending=None, active="dataset-1",
        section="citation", timer_n=0, watchdog_n=0,
    ):
        """`advance_transition` as Dash would call it for `trigger` (the id of the
        input that fired). `acks` maps an acknowledgement store id to its value."""
        acks = acks or {}
        values = [acks.get(store) for store in self.app_module._ACK_STORES]
        with mock.patch.object(
            self.app_module, "ctx", SimpleNamespace(triggered_id=trigger)
        ):
            return self.app_module.advance_transition(
                staged, *values, watchdog_n, pending, active, section, timer_n
            )

    def complete(self, pending, snapshot, registry, *, accepted=None, active="dataset-1", baselines=None):
        commit = {"token": (pending or {}).get("token")}
        return self.app_module.complete_dataset_transition(
            commit, pending, accepted, registry, active, baselines, *live_of(snapshot)
        )

    # -- the whole coordinated flow ----------------------------------------
    def flow(
        self, request, staged, snapshot, registry, *, active="dataset-1", section="citation",
        ack=None,
    ):
        """STAGE -> CAPTURE -> COMMIT -> PERSIST through the real callbacks, in the
        order Dash runs them. Returns the final output plus the intermediate ones."""
        staged_out = self.advance(
            ids.STORE_TRANSITION_STAGED, staged=staged, pending=request, active=active, section=section
        )
        capturing = staged_out[0]
        if not isinstance(capturing, dict) or capturing.get("phase") != dp.PHASE_CAPTURING:
            return SimpleNamespace(staged=staged_out, final=None)
        accepted = staged_out[12]
        store = self.ack_stores[section]
        if ack is None:
            ack = self.ack(capturing)
        acked = self.advance(
            store, acks={store: ack}, pending=capturing, active=active, section=section
        )
        committing = acked[0]
        if not isinstance(committing, dict) or committing.get("phase") != dp.PHASE_COMMITTING:
            return SimpleNamespace(staged=staged_out, acked=acked, final=None)
        published, persist = self.app_module.prepare_dataset_write(
            acked[6], committing, registry, active, *live_of(snapshot)
        )
        outgoing_registry = registry if published is self.no_update else published
        final = self.app_module.complete_dataset_transition(
            persist, committing, accepted, outgoing_registry, active, None, *live_of(snapshot)
        )
        return SimpleNamespace(
            staged=staged_out, acked=acked, published=published, persist=persist,
            accepted=accepted, final=final,
        )

    def save_request(self, section="citation"):
        request = dp.new_request("save", "dataset-1", section, "dataset-1")
        return request, {**dp.staged_base(request), "ok": True}

    def ack(self, pending, **extra):
        return {
            "token": pending["token"],
            "outgoing_id": pending["outgoing_id"],
            "target": pending["target"],
            "section": pending["section"],
            "captured": True,
            **extra,
        }

    def store(self, out, key):
        return out[dataset_state.SNAPSHOT_KEYS.index(key)]

    def assert_untouched(self, out):
        for value in out[: self.size]:
            self.assertIs(value, self.no_update)

    def tail(self, out):
        """The eleven trailing outputs of `complete_dataset_transition` by name."""
        names = (
            "active_id", "registry", "pending", "modal", "timer", "watchdog", "toast",
            "section", "baselines", "outcome", "comparison",
        )
        return SimpleNamespace(**dict(zip(names, out[self.size :])))

    # -- STAGE and CAPTURE ---------------------------------------------------
    def test_an_accepted_staged_result_opens_the_dialog_and_arms_one_capture_tick(self):
        request, staged = self.save_request()
        out = self.advance(ids.STORE_TRANSITION_STAGED, staged=staged, pending=request, timer_n=4, watchdog_n=2)
        self.assertEqual(out[0], {**request, "phase": dp.PHASE_CAPTURING})
        self.assertTrue(out[1], "the blocking dialog opens")
        self.assertEqual((out[2], out[3]), (False, 5), "capture tick armed via max_intervals")
        self.assertEqual((out[4], out[5]), (False, 3), "watchdog armed via max_intervals")
        self.assertIs(out[6], self.no_update, "no commit before an acknowledgement")
        self.assertEqual(out[12], staged, "what the commit reads is kept")
        for index in (7, 8, 9, 10, 11):
            self.assertIs(out[index], self.no_update, index)

    def test_a_stale_foreign_or_unrequested_staged_result_changes_nothing(self):
        request, staged = self.save_request()
        idle = (self.no_update,) * 13
        stale = {**staged, "token": "0" * 32}
        self.assertEqual(self.advance(ids.STORE_TRANSITION_STAGED, staged=stale, pending=request), idle)
        elsewhere = {**staged, "outgoing_id": "dataset-2"}
        self.assertEqual(self.advance(ids.STORE_TRANSITION_STAGED, staged=elsewhere, pending=request), idle)
        self.assertEqual(
            self.advance(ids.STORE_TRANSITION_STAGED, staged=staged, pending=request, active="dataset-2"),
            idle,
        )
        self.assertEqual(self.advance(ids.STORE_TRANSITION_STAGED, staged=staged, pending=None), idle)
        capturing = {**request, "phase": dp.PHASE_CAPTURING}
        self.assertEqual(
            self.advance(ids.STORE_TRANSITION_STAGED, staged=staged, pending=capturing), idle,
            "a request past staging accepts no second staged result",
        )

    def test_a_failed_staging_settles_with_its_notice_and_changes_nothing_else(self):
        request = dp.new_request("switch", "dataset-1", "citation", "dataset-2")
        staged = dp.stage_local(request, make_registry(entry("dataset-1"), entry("dataset-2")))
        self.assertFalse(staged["ok"])
        out = self.advance(ids.STORE_TRANSITION_STAGED, staged=staged, pending=request)
        self.assertIsNone(out[0], "the request settles")
        self.assertFalse(out[1])
        self.assertTrue(out[2])
        self.assertTrue(out[4])
        self.assertEqual(out[7].color, "red")
        self.assertEqual(out[11]["status"], "failed")
        self.assertIs(out[6], self.no_update, "no commit")
        self.assertIs(out[12], self.no_update)

    def test_nothing_happens_before_the_matching_capture_acknowledgement(self):
        request, _ = self.save_request()
        capturing = {**request, "phase": dp.PHASE_CAPTURING}
        store = ids.STORE_CITATION_SWITCH_READY
        idle = (self.no_update,) * 13
        good = self.ack(capturing)
        # A stale token (an older request's acknowledgement) is ignored outright.
        stale = {**good, "token": "0" * 32}
        self.assertEqual(self.advance(store, acks={store: stale}, pending=capturing), idle)
        # No pending request, or one that is not (or no longer) capturing.
        self.assertEqual(self.advance(store, acks={store: good}, pending=None), idle)
        self.assertEqual(self.advance(store, acks={store: good}, pending=request), idle)
        committing = {**request, "phase": dp.PHASE_COMMITTING}
        self.assertEqual(self.advance(store, acks={store: good}, pending=committing), idle)
        # The capture TICK alone never starts a write: it is not an input here.
        self.assertEqual(self.advance(ids.DATASET_SWITCH_TIMER, pending=capturing), idle)
        self.assertEqual(self.repo.docs, {})

        # The matching acknowledgement moves to committing and writes the one commit trigger.
        out = self.advance(store, acks={store: good}, pending=capturing)
        self.assertEqual(out[0], {**request, "phase": dp.PHASE_COMMITTING})
        self.assertEqual(out[6], {"token": request["token"]})
        self.assertTrue(out[2], "the capture tick is stopped")
        self.assertTrue(out[4], "the watchdog is disarmed for the commit")
        self.assertEqual(self.repo.docs, {}, "the coordinator itself writes nothing")

    def test_a_failed_capture_settles_with_an_error_and_changes_nothing(self):
        request, _ = self.save_request()
        capturing = {**request, "phase": dp.PHASE_CAPTURING}
        store = ids.STORE_CITATION_SWITCH_READY
        out = self.advance(
            store, acks={store: self.ack(capturing, captured=False)}, pending=capturing
        )
        self.assertIsNone(out[0], "no endless spinner")
        self.assertFalse(out[1])
        self.assertTrue(out[2])
        self.assertTrue(out[4])
        self.assertEqual(out[7].color, "red")
        self.assertIs(out[6], self.no_update, "no commit")
        self.assertEqual(out[11]["status"], "failed")
        self.assertEqual(self.repo.docs, {})

    def test_the_tab_changing_under_a_save_settles_with_an_error(self):
        request, _ = self.save_request(section="citation")
        capturing = {**request, "phase": dp.PHASE_CAPTURING}
        store = ids.STORE_VARIABLES_SWITCH_READY
        wrong_tab = self.ack(capturing, section="variables")
        out = self.advance(
            store, acks={store: wrong_tab}, pending=capturing, section="variables"
        )
        self.assertIsNone(out[0])
        self.assertEqual(out[7].color, "red")
        self.assertIs(out[6], self.no_update)
        self.assertEqual(self.repo.docs, {})

    def test_the_watchdog_settles_only_a_request_still_capturing(self):
        request, _ = self.save_request()
        capturing = {**request, "phase": dp.PHASE_CAPTURING}
        out = self.advance(ids.DATASET_TRANSITION_WATCHDOG, pending=capturing, watchdog_n=1)
        self.assertIsNone(out[0])
        self.assertEqual(out[7].color, "red")
        idle = (self.no_update,) * 13
        self.assertEqual(
            self.advance(ids.DATASET_TRANSITION_WATCHDOG, pending=capturing, watchdog_n=0), idle
        )
        committing = {**request, "phase": dp.PHASE_COMMITTING}
        self.assertEqual(
            self.advance(ids.DATASET_TRANSITION_WATCHDOG, pending=committing, watchdog_n=1), idle
        )

    def test_overview_acknowledges_the_capture_tick_for_its_own_request_only(self):
        request, _ = self.save_request(section="overview")
        capturing = {**request, "phase": dp.PHASE_CAPTURING}
        ack = self.app_module.overview_capture_ack(1, capturing, "overview")
        self.assertEqual(ack, self.ack(capturing))
        self.assertIs(self.app_module.overview_capture_ack(0, capturing, "overview"), self.no_update)
        self.assertIs(self.app_module.overview_capture_ack(1, capturing, "citation"), self.no_update)
        self.assertIs(self.app_module.overview_capture_ack(1, request, "overview"), self.no_update)
        self.assertIs(self.app_module.overview_capture_ack(1, None, "overview"), self.no_update)

    # -- PERSIST ---------------------------------------------------------------
    def test_the_persistence_step_ignores_anything_but_the_committing_request(self):
        request, _ = self.save_request()
        registry = keyed(make_registry(entry("dataset-1")))
        idle = (self.no_update,) * (self.size + 11)
        committing = {**request, "phase": dp.PHASE_COMMITTING}
        self.assertEqual(self.complete(None, draft_snapshot(), registry), idle)
        self.assertEqual(self.complete(request, draft_snapshot(), registry), idle, "still staging")
        capturing = {**request, "phase": dp.PHASE_CAPTURING}
        self.assertEqual(self.complete(capturing, draft_snapshot(), registry), idle)
        late = self.app_module.complete_dataset_transition(
            {"token": "0" * 32}, committing, None, registry, "dataset-1", None,
            *live_of(draft_snapshot()),
        )
        self.assertEqual(late, idle, "another request's commit can never complete this one")
        self.assertEqual(self.repo.docs, {})
        self.assertEqual(self.repo.calls, [])

    def test_the_commit_publishes_the_creation_key_before_the_write(self):
        request, _ = self.save_request()
        committing = {**request, "phase": dp.PHASE_COMMITTING}
        registry = make_registry(entry("dataset-1"))
        commit = {"token": request["token"]}
        published, persist = self.app_module.prepare_dataset_write(
            commit, committing, registry, "dataset-1", *live_of(draft_snapshot())
        )
        self.assertEqual(persist, {"token": request["token"]})
        key = dataset_state.creation_key_of(published["items"]["dataset-1"])
        self.assertIsNotNone(key, "the key reaches the session store before the Create")
        self.assertEqual(self.repo.calls, [], "nothing was written yet")
        # A different token or a request that is not committing publishes nothing.
        idle = (self.no_update, self.no_update)
        self.assertEqual(
            self.app_module.prepare_dataset_write(
                {"token": "0" * 32}, committing, registry, "dataset-1", *live_of(draft_snapshot())
            ),
            idle,
        )
        self.assertEqual(
            self.app_module.prepare_dataset_write(
                commit, request, registry, "dataset-1", *live_of(draft_snapshot())
            ),
            idle,
        )

    def test_save_persists_the_captured_drafts_and_writes_only_what_changed(self):
        request, staged = self.save_request()
        registry = make_registry(entry("dataset-1"))
        result = self.flow(request, staged, draft_snapshot(), registry)
        out = result.final
        self.assertEqual(len(out), self.size + 11)
        tail = self.tail(out)
        self.assertIs(tail.active_id, self.no_update, "Save never changes the active dataset")
        self.assertIs(tail.section, self.no_update, "Save never navigates")
        self.assertIsNone(tail.pending)
        self.assertFalse(tail.modal)
        self.assertTrue(tail.timer)
        self.assertTrue(tail.watchdog)
        self.assertEqual(tail.toast.color, "green")
        binding = tail.registry["items"]["dataset-1"]["persistence"]
        self.assertEqual(binding["revision"], 1)
        self.assertEqual(len(self.repo.docs), 1)
        self.assertEqual(next(iter(self.repo.docs.values()))["summary"]["title"], "Typed title")
        self.assertEqual(self.repo.calls.count("create"), 1)
        self.assertEqual(self.store(out, "citation")["dataset_title"], "Typed title")
        self.assertIsNone(self.store(out, "citation_draft"))
        self.assertEqual(self.store(out, "person_drafts"), {})
        self.assertIs(self.store(out, "provenance"), self.no_update)
        self.assertIs(self.store(out, "dataset_file"), self.no_update)
        self.assertEqual(tail.outcome["status"], "ok")
        self.assertEqual(tail.outcome["revision"], 1)
        self.assertEqual(tail.outcome["token"], request["token"])
        baseline = tail.baselines["dataset-1"]
        self.assertEqual(
            (baseline["dataset_id"], baseline["revision"]),
            (binding["dataset_id"], binding["revision"]),
        )

    def test_the_second_save_updates_the_same_record(self):
        request, staged = self.save_request()
        first = self.flow(request, staged, draft_snapshot(), make_registry(entry("dataset-1"))).final
        bound = self.tail(first).registry
        again, again_staged = self.save_request()
        snapshot = blank_snapshot()
        snapshot["citation"] = {"dataset_title": "Second"}
        second = self.flow(again, again_staged, snapshot, bound).final
        self.assertEqual(len(self.repo.docs), 1)
        self.assertEqual(
            self.tail(second).registry["items"]["dataset-1"]["persistence"]["revision"], 2
        )
        self.assertEqual(self.repo.calls.count("create"), 1)
        self.assertEqual(self.repo.calls.count("save_owned"), 1)

    def test_overview_saves_without_waiting_for_an_editor_signal(self):
        request, staged = self.save_request(section="overview")
        staged_out = self.advance(
            ids.STORE_TRANSITION_STAGED, staged=staged, pending=request, section="overview"
        )
        capturing = staged_out[0]
        # Overview has no mounted form: its own callback answers the capture tick.
        ack = self.app_module.overview_capture_ack(1, capturing, "overview")
        result = self.flow(
            request, staged, draft_snapshot(), make_registry(entry("dataset-1")),
            section="overview", ack=ack,
        )
        self.assertEqual(self.tail(result.final).toast.color, "green")
        self.assertEqual(len(self.repo.docs), 1)

    def test_a_storage_failure_keeps_drafts_baseline_and_revision(self):
        self.repo.fail["create"] = DatasetStorageError("could not create the dataset")
        request, staged = self.save_request()
        result = self.flow(request, staged, draft_snapshot(), make_registry(entry("dataset-1")))
        out = result.final
        self.assert_untouched(out)  # the drafts and committed stores are not rewritten
        tail = self.tail(out)
        self.assertIs(tail.registry, self.no_update, "no binding recorded")
        self.assertIs(tail.baselines, self.no_update, "the confirmed baseline is unchanged")
        self.assertIs(tail.active_id, self.no_update)
        self.assertIs(tail.section, self.no_update)
        self.assertIsNone(tail.pending)
        self.assertFalse(tail.modal)
        self.assertEqual(tail.toast.color, "red")
        self.assertIn("may or may not", tail.toast.message)
        self.assertEqual(tail.outcome["status"], "failed")
        self.assertEqual(self.repo.docs, {})
        # The creation key was already published, so a retry carries the same key.
        self.assertIsNotNone(dataset_state.creation_key_of(result.published["items"]["dataset-1"]))

    def test_an_unavailable_backend_is_a_safe_error_not_a_crash(self):
        self.app_module.server.extensions.pop(dp.BACKEND_EXTENSION)
        request, staged = self.save_request()
        out = self.flow(request, staged, draft_snapshot(), make_registry(entry("dataset-1"))).final
        self.assert_untouched(out)
        self.assertEqual(self.tail(out).toast.color, "red")
        self.assertIsNone(self.tail(out).pending)
        self.assertEqual(self.repo.docs, {})

    def test_a_switch_request_completes_and_persists_the_outgoing_dataset(self):
        parked = blank_snapshot()
        parked["citation"] = {"dataset_title": "Other"}
        registry = make_registry(
            entry("dataset-1"), entry("dataset-2", snapshot=parked, label="Other")
        )
        request, staged = self.app_module.request_dataset_switch(
            "dataset-2", "dataset-1", registry, None, "citation"
        )
        result = self.flow(request, staged, draft_snapshot(), registry)
        out = result.final
        tail = self.tail(out)
        self.assertEqual(tail.active_id, "dataset-2")
        self.assertEqual(out[: self.size], dataset_state.snapshot_to_outputs(parked))
        self.assertEqual(tail.registry["items"]["dataset-1"]["persistence"]["revision"], 1)
        self.assertEqual(len(self.repo.docs), 1)
        self.assertIs(tail.section, self.no_update, "a switch keeps the tab")
        self.assertIsNone(tail.pending)
        self.assertEqual(tail.outcome["status"], "ok")
        self.assertEqual(tail.outcome["active_id"], "dataset-2")

    def test_a_switch_whose_outgoing_save_fails_stays_on_the_outgoing_dataset(self):
        self.repo.fail["create"] = DatasetStorageError("could not create the dataset")
        parked = blank_snapshot()
        registry = make_registry(entry("dataset-1"), entry("dataset-2", snapshot=parked))
        request, staged = self.app_module.request_dataset_switch(
            "dataset-2", "dataset-1", registry, None, "citation"
        )
        out = self.flow(request, staged, draft_snapshot(), registry).final
        self.assert_untouched(out)
        tail = self.tail(out)
        self.assertIs(tail.active_id, self.no_update)
        self.assertIs(tail.registry, self.no_update)
        self.assertEqual(tail.toast.color, "red")
        self.assertEqual(self.repo.docs, {})

    def test_an_open_request_restores_a_stored_dataset_without_creating_one(self):
        committed = {key: blank_snapshot()[key] for key in dataset_state.COMMITTED_SNAPSHOT_KEYS}
        stored = self.service.create(owner_id=OWNER, snapshot=committed)
        request = self.saved_datasets.open_request(
            stored["dataset_id"], "citation", None, outgoing_id="dataset-1"
        )
        staged = dp.stage_open(request, backend=self.backend)
        self.assertTrue(staged["ok"])
        creates = self.repo.calls.count("create")
        result = self.flow(request, staged, blank_snapshot(), make_registry(entry("dataset-1")))
        out = result.final
        tail = self.tail(out)
        self.assertEqual(tail.active_id, "dataset-2")
        self.assertEqual(len(self.repo.docs), 1, "reopening created nothing")
        self.assertEqual(self.repo.calls.count("create"), creates)
        self.assertEqual(
            tail.registry["items"]["dataset-2"]["persistence"],
            {"dataset_id": stored["dataset_id"], "revision": 1},
        )
        self.assertNotIn("persistence", tail.registry["items"]["dataset-1"], "untouched placeholder")

    def test_an_open_needs_its_accepted_staged_copy_or_it_settles_without_a_write(self):
        committed = {key: blank_snapshot()[key] for key in dataset_state.COMMITTED_SNAPSHOT_KEYS}
        stored = self.service.create(owner_id=OWNER, snapshot=committed)
        request = self.saved_datasets.open_request(
            stored["dataset_id"], "citation", None, outgoing_id="dataset-1"
        )
        committing = {**request, "phase": dp.PHASE_COMMITTING}
        registry = keyed(make_registry(entry("dataset-1")))
        out = self.complete(committing, draft_snapshot(), registry, accepted=None)
        self.assert_untouched(out)
        tail = self.tail(out)
        self.assertIsNone(tail.pending)
        self.assertEqual(tail.toast.color, "red")
        self.assertIs(tail.registry, self.no_update)
        self.assertEqual(self.repo.calls.count("create"), 1, "only the fixture create")
        self.assertEqual(self.repo.calls.count("save_owned"), 0)


# ---------------------------------------------------------------------------
# 5. Imports and deletes
# ---------------------------------------------------------------------------
IMPORTED_DOCUMENT = {
    "people": [],
    "next_seq": 1,
    "citation": {"dataset_title": "Imported title"},
    "variables": {"store": {"variables": [], "next_seq": 1}, "values": {}},
    "special_sections": {"values": {}, "arrays": {}},
    "cited_authors": [],
    "provenance": None,
}


class ImportBoundary(UiCase):
    """An import no longer persists inside its upload callbacks: the parsed record
    is only STAGED, and the coordinator's persistence step writes the OUTGOING
    dataset first and then registers the import as a new, unsaved entry."""

    def staged_import(self):
        snapshot = self.upload.stage_import_snapshot(
            copy.deepcopy(IMPORTED_DOCUMENT), None, None, dataset_file="in.xml"
        )
        request = dp.new_request("import", "dataset-1", "citation")
        staged = {
            **dp.staged_base(request),
            "ok": True,
            "snapshot": snapshot,
            "source": {"type": "xml", "value": "in.xml"},
        }
        return request, staged

    def run_import(self, snapshot, registry, backend):
        request, staged = self.staged_import()
        return dp.run_transition(
            request,
            staged=staged,
            registry=keyed(registry),
            active_id="dataset-1",
            live=live_of(snapshot),
            unchanged=self.no_update,
            backend=backend,
        )

    def test_the_outgoing_dataset_is_persisted_before_the_import_replaces_it(self):
        repo, _service, backend = make_backend()
        result = self.run_import(draft_snapshot(), make_registry(entry("dataset-1")), backend)
        self.assertEqual(result.outcome["status"], "ok")
        self.assertEqual(result.active_id, "dataset-2")
        self.assertEqual(len(repo.docs), 1)
        stored = next(iter(repo.docs.values()))
        self.assertEqual(stored["summary"]["title"], "Typed title")
        self.assertEqual(result.registry["items"]["dataset-1"]["persistence"]["revision"], 1)
        self.assertEqual(self.output_key(result.live, "citation")["dataset_title"], "Imported title")
        self.assertEqual(result.section, "investigators", "an import opens Investigators")
        self.assertEqual(result.notice[2], "blue")
        self.assertEqual(repo.calls.count("create"), 1)

    def test_a_fresh_import_stays_unsaved_until_a_persistence_boundary(self):
        repo, _service, backend = make_backend()
        result = self.run_import(draft_snapshot(), make_registry(entry("dataset-1")), backend)
        imported = result.registry["items"][result.active_id]
        self.assertNotIn("persistence", imported)
        self.assertEqual(imported["source"], {"type": "xml", "value": "in.xml"})
        self.assertFalse(
            [d for d in repo.docs.values() if d["summary"]["title"] == "Imported title"]
        )
        self.assertEqual(self.output_key(result.live, "dataset_file"), "in.xml")
        self.assertNotIn("dataset-2", result.baselines, "nothing confirmed for an unsaved import")

    def test_importing_over_an_untouched_placeholder_needs_no_backend(self):
        result = self.run_import(
            blank_snapshot(), make_registry(entry("dataset-1")), forbidden_backend
        )
        self.assertEqual(result.outcome["status"], "ok")
        self.assertEqual(result.active_id, "dataset-2")
        self.assertNotIn("persistence", result.registry["items"]["dataset-1"])
        self.assertFalse(result.outcome["persisted"])

    def test_a_failed_outgoing_save_imports_nothing(self):
        repo, _service, backend = make_backend()
        repo.fail["create"] = DatasetStorageError("could not create the dataset")
        registry = make_registry(entry("dataset-1"))
        result = self.run_import(draft_snapshot(), registry, backend)
        self.assertEqual(result.outcome["status"], "failed")
        self.assertEqual(result.notice[2], "red")
        self.assertIn("Nothing was imported", result.notice[1])
        self.assertIsNone(result.live, "no store is replaced")
        self.assertIsNone(result.active_id)
        self.assertIsNone(result.registry, "no entry is added and no binding recorded")
        self.assertEqual(repo.docs, {})

    def test_an_import_for_a_dataset_that_is_no_longer_active_changes_nothing(self):
        request, staged = self.staged_import()
        result = dp.run_transition(
            request,
            staged=staged,
            registry=keyed(make_registry(entry("dataset-1"))),
            active_id="dataset-2",
            live=live_of(draft_snapshot()),
            unchanged=self.no_update,
            backend=forbidden_backend,
        )
        self.assertEqual(result.outcome["status"], "failed")
        self.assertIsNone(result.live)

    def test_the_coordinator_closes_the_import_modal_when_the_record_is_accepted(self):
        request, staged = self.staged_import()
        pending = {**request}
        with mock.patch.object(
            self.app_module, "ctx", SimpleNamespace(triggered_id=ids.STORE_TRANSITION_STAGED)
        ):
            out = self.app_module.advance_transition(
                staged, None, None, None, None, None, 0, pending, "dataset-1", "citation", 0
            )
        self.assertEqual(out[0]["phase"], dp.PHASE_CAPTURING)
        self.assertIs(out[8], False, "the Import modal closes")
        self.assertEqual(out[9], {"file": None, "status": "idle"}, "staged file text dropped")
        self.assertIsNone(out[10])

    def test_a_staged_import_failure_reports_in_the_modal_and_settles(self):
        request, _ = self.staged_import()
        failed = {
            **dp.staged_base(request),
            "ok": False,
            "import_status": "error",
            "file": {"name": "bad.xml"},
            "notice": ("Import cancelled", "Nothing was imported.", "red"),
        }
        with mock.patch.object(
            self.app_module, "ctx", SimpleNamespace(triggered_id=ids.STORE_TRANSITION_STAGED)
        ):
            out = self.app_module.advance_transition(
                failed, None, None, None, None, None, 0, request, "dataset-1", "citation", 0
            )
        self.assertIsNone(out[0])
        self.assertEqual(out[9], {"file": {"name": "bad.xml"}, "status": "error"})
        self.assertIs(out[8], self.no_update, "the modal stays open to show the error")
        self.assertEqual(out[7].color, "red")

    def test_closing_the_import_modal_invalidates_only_a_staging_import(self):
        raw = next(
            item["callback"].__wrapped__
            for item in self.app_module.app.callback_map.values()
            if getattr(item.get("callback"), "__name__", "") == "invalidate_import_on_close"
        )
        request, _ = self.staged_import()
        self.assertEqual(raw(False, request), (None, True))
        self.assertEqual(raw(True, request), (self.no_update, self.no_update))
        capturing = {**request, "phase": dp.PHASE_CAPTURING}
        self.assertEqual(raw(False, capturing), (self.no_update, self.no_update))
        self.assertEqual(raw(False, None), (self.no_update, self.no_update))
        save = dp.new_request("save", "dataset-1", "citation", "dataset-1")
        self.assertEqual(raw(False, save), (self.no_update, self.no_update))

    def output_key(self, outputs, key):
        return outputs[dataset_state.SNAPSHOT_KEYS.index(key)]


class PersistedDelete(UiCase):
    def registry(self, **bound):
        return make_registry(
            entry("dataset-1"),
            entry("dataset-2", source={"type": "xml", "value": "a.xml"}, **bound),
        )

    def test_a_stored_entry_is_deleted_from_storage_before_it_leaves_the_registry(self):
        repo, service, backend = make_backend()
        created = service.create(owner_id=OWNER, snapshot=_committed())
        registry = self.registry(persistence={"dataset_id": created["dataset_id"], "revision": 1})
        updated, note = self.upload.delete_dataset_entry(registry, "dataset-2", "dataset-1", backend)
        self.assertEqual(repo.docs, {})
        self.assertNotIn("dataset-2", updated["items"])
        self.assertIsNone(note)

    def test_a_failure_or_conflict_keeps_the_entry_and_the_record(self):
        repo, service, backend = make_backend()
        created = service.create(owner_id=OWNER, snapshot=_committed())
        registry = self.registry(persistence={"dataset_id": created["dataset_id"], "revision": 9})
        before = copy.deepcopy(registry)
        updated, note = self.upload.delete_dataset_entry(registry, "dataset-2", "dataset-1", backend)
        self.assertIsNone(updated)
        self.assertEqual(note.color, "red")
        self.assertEqual(registry, before)
        self.assertEqual(len(repo.docs), 1)

        repo.fail["delete_owned"] = DatasetStorageError("could not delete the dataset")
        ok_registry = self.registry(persistence={"dataset_id": created["dataset_id"], "revision": 1})
        updated, note = self.upload.delete_dataset_entry(ok_registry, "dataset-2", "dataset-1", backend)
        self.assertIsNone(updated)
        self.assertEqual(note.color, "red")
        self.assertEqual(len(repo.docs), 1)

    def test_an_unsaved_entry_is_removed_locally_and_the_active_one_is_refused(self):
        updated, note = self.upload.delete_dataset_entry(
            self.registry(), "dataset-2", "dataset-1", forbidden_backend
        )
        self.assertNotIn("dataset-2", updated["items"])
        self.assertIsNone(note)
        refused = self.upload.delete_dataset_entry(
            self.registry(), "dataset-2", "dataset-2", forbidden_backend
        )
        self.assertEqual(refused, (None, None))

    def test_the_prompt_discloses_database_deletion_only_for_stored_entries(self):
        stored = self.upload._delete_prompt("T", "a.xml", True)
        local = self.upload._delete_prompt("T", "a.xml", False)
        self.assertIn("database", stored)
        self.assertNotIn("database", local)


def _committed():
    from frontend_dash.tests.test_dataset_persistence import committed_fixture

    return committed_fixture()


# ---------------------------------------------------------------------------
# 6. Download XML is read-only
# ---------------------------------------------------------------------------
class DownloadXml(UiCase):
    def snapshot(self):
        snap = blank_snapshot()
        snap["citation_draft"] = {"dataset_title": "Typed title"}
        snap["person_drafts"] = {}
        return snap

    def test_it_exports_the_working_record_and_changes_nothing(self):
        snap = self.snapshot()
        live = live_of(snap)
        before = copy.deepcopy(live)
        with mock.patch.object(dp, "resolve_backend", side_effect=AssertionError("persistence")), (
            mock.patch.object(dp, "commit_dataset", side_effect=AssertionError("persistence"))
        ):
            payload, _modal, _report, _note = self.overview.build_download(live)
        self.assertEqual(live, before, "drafts and committed stores must stay as they were")
        self.assertIsInstance(payload, dict, "the working record exports")
        self.assertTrue(payload["filename"].endswith(".xml"))
        xml = base64.b64decode(payload["content"]).decode("utf-8")
        self.assertIn("Typed title", xml, "unsaved drafts are exported")

    def test_it_never_touches_the_persistence_adapter_even_when_a_backend_exists(self):
        repo, service, _backend = make_backend()
        server = self.app_module.server
        server.extensions[dp.BACKEND_EXTENSION] = FakeRuntime(service)
        server.extensions[dp.OWNER_EXTENSION] = OWNER
        self.addCleanup(server.extensions.pop, dp.BACKEND_EXTENSION, None)
        self.addCleanup(server.extensions.pop, dp.OWNER_EXTENSION, None)
        self.overview.build_download(live_of(self.snapshot()))
        self.assertEqual(repo.calls, [])

    def test_the_wording_describes_an_export_only(self):
        self.assertEqual(self.overview.EXPORT_LABEL, "Download XML")
        for text in (
            self.overview.BLOCKED_NOTE,
            self.overview.EXPORT_ERROR,
            self.overview.COMMIT_ERROR,
            self.overview.EXPORT_TITLE,
        ):
            self.assertNotIn("Saved for this session", text)
            self.assertNotIn("saved", text.lower().replace("unsaved", ""))


# ---------------------------------------------------------------------------
# 7. The Saved datasets list
# ---------------------------------------------------------------------------
class SavedList(UiCase):
    def item(self, database_id, title="Stored"):
        from datetime import datetime, timezone

        return {
            "dataset_id": database_id,
            "revision": 4,
            "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "updated_at": datetime(2026, 2, 3, 4, 5, tzinfo=timezone.utc),
            "summary": {"title": title},
            "import_source": {"type": "accession", "value": "0300467"},
        }

    def test_each_row_has_an_open_button_keyed_by_the_database_id(self):
        body = self.saved_datasets.saved_list_body(
            [self.item("a" * 24), self.item("b" * 24, "")], make_registry(entry("dataset-1"))
        )
        opens = walk_ids(body, ids.SAVED_OPEN_TYPE)
        self.assertEqual(len(opens), 2)
        self.assertIn(ids.saved_dataset_open("a" * 24), opens)
        self.assertIn(ids.saved_dataset_open("b" * 24), opens)
        texts = " ".join(str(t) for t in all_text(body))
        self.assertIn("Untitled dataset", texts)
        self.assertIn("2026-02-03 04:05 UTC", texts)
        self.assertIn("revision 4", texts)
        self.assertIn("…" + "a" * 6, texts, "an id suffix tells equal titles apart")

    def test_a_dataset_already_open_in_the_browser_is_marked(self):
        registry = make_registry(
            entry("dataset-1"),
            entry("dataset-2", persistence={"dataset_id": "a" * 24, "revision": 4}),
        )
        body = self.saved_datasets.saved_list_body(
            [self.item("a" * 24), self.item("b" * 24)], registry
        )
        badges = [t for t in all_text(body) if t == "In this browser"]
        self.assertEqual(len(badges), 1)

    def test_an_empty_list_says_so(self):
        body = self.saved_datasets.saved_list_body([], None)
        self.assertEqual(body.children, self.saved_datasets.EMPTY)

    def test_the_bound_is_disclosed(self):
        self.assertIn(str(dp.SAVED_LIST_LIMIT), self.saved_datasets.INTRO)


def walk_ids(tree, id_type):
    return [
        n.id
        for n in walk(tree)
        if isinstance(getattr(n, "id", None), dict) and n.id.get("type") == id_type
    ]


def all_text(tree):
    for node in walk(tree):
        children = getattr(node, "children", None)
        if isinstance(children, str):
            yield children


# ---------------------------------------------------------------------------
# 8. Nothing touches the database on import or layout construction
# ---------------------------------------------------------------------------
class NoDatabaseActivity(UiCase):
    def test_building_the_layout_connects_to_nothing(self):
        with mock.patch("pymongo.MongoClient", side_effect=AssertionError("client created")), (
            mock.patch(
                "backend_dash.database.connect_database", side_effect=AssertionError("connected")
            )
        ), mock.patch.object(dp, "resolve_backend", side_effect=AssertionError("resolved")):
            self.layout.app_layout()
            self.saved_datasets.saved_modal()
        self.assertNotIn(dp.BACKEND_EXTENSION, self.app_module.server.extensions)
        self.assertNotIn(dp.OWNER_EXTENSION, self.app_module.server.extensions)

    def test_only_main_starts_the_backend(self):
        source = Path(self.app_module.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                continue
            calls = [
                n.func.id
                for n in ast.walk(node)
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
            ]
            self.assertNotIn("start_backend", calls)
        main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
        self.assertIn(
            "start_backend",
            [n.func.id for n in ast.walk(main) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)],
        )
        self.assertIn(
            "OWNER_EXTENSION", [n.attr for n in ast.walk(main) if isinstance(n, ast.Attribute)]
        )


if __name__ == "__main__":
    unittest.main()

"""Offline tests for the editor's persistence orchestration.

`shared/dataset_persistence.py` is exercised with the REAL `DatasetService`,
codec and model on top of an in-memory repository that enforces the same owner
and revision rules as the MongoDB one, so what is checked is the editor-side
contract: what is committed, when anything is written, which revision is used,
and that a failure changes nothing. No MongoDB, no Dash, no browser, no files.

Run from the repository root:

    python -m unittest frontend_dash.tests.test_dataset_persistence -v
"""

import copy
import unittest

from bson import ObjectId

from backend_dash.domain import dataset_codec
from backend_dash.domain.mock_data import empty_person
from backend_dash.errors import (
    DatasetNotFoundError,
    DatasetRevisionConflictError,
    DatasetStorageError,
)
from backend_dash.models import dataset as dataset_model
from backend_dash.models.dataset import DatasetValidationError
from backend_dash.services.dataset_service import DatasetService
from frontend_dash.shared import dataset_persistence as dp
from frontend_dash.shared import dataset_state

OWNER = "owner-a"
OTHER_OWNER = "owner-b"
UNCHANGED = object()  # stands in for Dash's `no_update`
CREATION_KEY = "0" * 32


# ---------------------------------------------------------------------------
# An in-memory repository with the real one's owner + revision semantics
# ---------------------------------------------------------------------------
class InMemoryRepository:
    def __init__(self):
        self.docs = {}
        self.calls = []
        self.fail = {}  # method name -> exception to raise

    def _call(self, name):
        self.calls.append(name)
        if name in self.fail:
            raise self.fail[name]

    def create(self, document):
        self._call("create")
        self.docs[document["_id"]] = copy.deepcopy(document)
        return copy.deepcopy(document)

    def get_owned(self, *, dataset_id, owner_id):
        self._call("get_owned")
        doc = self.docs.get(dataset_id)
        return copy.deepcopy(doc) if doc and doc["owner_id"] == owner_id else None

    def list_owned(self, *, owner_id, limit=50):
        self._call("list_owned")
        mine = [d for d in self.docs.values() if d["owner_id"] == owner_id]
        mine.sort(key=lambda d: (d["updated_at"], d["_id"]), reverse=True)
        keys = ("_id", "revision", "created_at", "updated_at", "summary", "import_source")
        return [{k: copy.deepcopy(d[k]) for k in keys} for d in mine[:limit]]

    def save_owned(self, candidate, *, expected_revision):
        self._call("save_owned")
        doc = self.docs.get(candidate["_id"])
        if doc is None or doc["owner_id"] != candidate["owner_id"]:
            raise DatasetNotFoundError("dataset not found")
        if doc["revision"] != expected_revision:
            raise DatasetRevisionConflictError("changed")
        doc["content"] = copy.deepcopy(candidate["content"])
        doc["summary"] = copy.deepcopy(candidate["summary"])
        doc["updated_at"] = candidate["updated_at"]
        doc["revision"] += 1
        return copy.deepcopy(doc)

    def delete_owned(self, *, dataset_id, owner_id, expected_revision):
        self._call("delete_owned")
        doc = self.docs.get(dataset_id)
        if doc is None or doc["owner_id"] != owner_id:
            raise DatasetNotFoundError("dataset not found")
        if doc["revision"] != expected_revision:
            raise DatasetRevisionConflictError("changed")
        del self.docs[dataset_id]


def make_backend(owner=OWNER):
    repo = InMemoryRepository()
    service = DatasetService(repo)
    return repo, service, (lambda: (service, owner))


def forbidden_backend():
    raise AssertionError("the persistence backend must not be touched")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
def blank_snapshot() -> dict:
    return {
        "people": {"people": [], "next_seq": 1},
        "active_person": None,
        "citation": {},
        "citation_draft": None,
        "citation_arrays": {},
        "citation_arrays_draft": None,
        "person_drafts": {},
        "validated_people": [],
        "variables": {"variables": [], "next_seq": 1},
        "variable_values": {},
        "variable_drafts": {},
        "active_variable": None,
        "special_values": {},
        "extensions_arrays": {},
        "variable_arrays": {},
        "variable_array_drafts": {},
        "special_draft": None,
        "extensions_arrays_draft": None,
        "cited_authors": {"authors": []},
        "cited_authors_draft": None,
        "dataset_file": None,
        "provenance": None,
    }


def live_of(snapshot: dict) -> list:
    return [snapshot[key] for key in dataset_state.SNAPSHOT_KEYS]


def draft_snapshot() -> dict:
    """Unsaved work in every editable section: two people, two variables, the
    Dataset Information form and a Special Sections value."""
    p1, p2 = empty_person("ID001"), empty_person("ID002")
    snap = blank_snapshot()
    snap["people"] = {"people": [p1, p2], "next_seq": 3}
    snap["active_person"] = "ID001"
    snap["person_drafts"] = {
        "ID001": {**p1, "first_name": "Ada", "last_name": "Lovelace"},
        "ID002": {**p2, "first_name": "Alan", "last_name": "Turing"},
    }
    snap["cited_authors_draft"] = {
        "authors": [
            {"object_id": "ID002", "role": "Author", "comment": ""},
            {"object_id": "ID001", "role": "Author", "comment": ""},
        ]
    }
    snap["variables"] = {
        "variables": [
            {"instance_id": "v1", "xsi_type": "DIC"},
            {"instance_id": "v2", "xsi_type": "pH"},
        ],
        "next_seq": 3,
    }
    snap["active_variable"] = "v1"
    snap["variable_drafts"] = {
        "v1": {"full_variable_name": "DIC draft"},
        "v2": {"full_variable_name": "pH draft"},
    }
    snap["citation_draft"] = {"dataset_title": "Typed title"}
    snap["special_draft"] = {"sediment.depth": "5"}
    return snap


def committed_fixture(title="Stored title") -> dict:
    """The ten committed stores, every variable bucket and row counter present
    (so the codec's two normalizations do not apply and a round trip is exact)."""
    return {
        "people": {
            "people": [{**empty_person("ID001"), "first_name": "Ada"}, empty_person("ID002")],
            "next_seq": 3,
        },
        "cited_authors": {
            "authors": [
                {"object_id": "ID002", "role": "Author", "comment": ""},
                {"object_id": "ID001", "role": "Author", "comment": "lead"},
            ]
        },
        "citation": {"dataset_title": title, "publications.4.description": ""},
        "citation_arrays": {"publications": {"row_ids": [4, 1], "next_seq": 8}},
        "variables": {"variables": [{"instance_id": "v2", "xsi_type": "DIC"}], "next_seq": 3},
        "variable_values": {"v2": {"full_variable_name": "DIC A", "flag": False}},
        "variable_arrays": {"v2": {}},
        "special_values": {"sediment.depth": 0},
        "extensions_arrays": {},
        "provenance": {"archival_info": '<archival_info primary="true"/>', "definitions": []},
    }


def entry(dataset_id, *, source=None, snapshot=None, persistence=None, label="Untitled dataset"):
    item = {
        "dataset_id": dataset_id,
        "label": label,
        "source": source or {"type": "manual", "value": None},
        "snapshot": snapshot,
    }
    if persistence is not None:
        item["persistence"] = persistence
    else:
        # The coordinator (append_dataset / prepare_creation) has already given an
        # unbound entry its stable creation key before any create is dispatched.
        item["creation_key"] = CREATION_KEY
    return item


def make_registry(*entries) -> dict:
    return {
        "order": [e["dataset_id"] for e in entries],
        "next_seq": len(entries) + 1,
        "items": {e["dataset_id"]: e for e in entries},
    }


def output_for(result, key):
    return result.live[dataset_state.SNAPSHOT_KEYS.index(key)]


def request(kind, target, outgoing="dataset-1", section=None, **extra):
    return dp.new_request(kind, outgoing, section, target, **extra)


def stage(req, registry, backend):
    """What app.py's coordinator does while the request is in its staging phase."""
    if req["kind"] == dp.KIND_OPEN:
        local_id = dataset_state.registry_id_for_database_id(registry, req["target"])
        if local_id is not None:
            return dp.stage_local({**req, "target_id": local_id}, registry)
        return dp.stage_open(req, backend)
    if req["kind"] == dp.KIND_SWITCH:
        return dp.stage_local(req, registry)
    return None


def run(req, registry, active_id, snapshot, backend, baselines=None):
    staged = stage(req, registry, backend)
    if staged is not None and not staged["ok"]:
        # A refused destination settles before anything is captured or written.
        return dp.settled_result(req, staged["notice"])
    return dp.run_transition(
        req,
        registry=registry,
        active_id=active_id,
        live=live_of(snapshot),
        unchanged=UNCHANGED,
        staged=staged,
        baselines=baselines,
        backend=backend,
    )


# ---------------------------------------------------------------------------
# 1. Source vocabulary
# ---------------------------------------------------------------------------
class SourceTranslation(unittest.TestCase):
    def test_ncei_is_translated_to_accession_and_back_keeping_the_identifier(self):
        stored = dp.to_backend_source({"type": "ncei", "value": "0300467"})
        self.assertEqual(stored, {"type": "accession", "value": "0300467"})
        self.assertEqual(dp.from_backend_source(stored), {"type": "ncei", "value": "0300467"})

    def test_manual_xml_and_doi_pass_through_with_their_values(self):
        for kind, value in (("manual", None), ("xml", "file.xml"), ("doi", "10.1/abc")):
            with self.subTest(kind=kind):
                source = {"type": kind, "value": value}
                self.assertEqual(dp.to_backend_source(source), source)
                self.assertEqual(dp.from_backend_source(source), source)

    def test_a_missing_source_is_manual_but_an_unknown_one_is_never_manual(self):
        self.assertEqual(dp.to_backend_source(None), {"type": "manual", "value": None})
        for bad in ({"type": "ftp", "value": "x"}, {"type": None}, {}, "xml"):
            with self.subTest(bad=bad), self.assertRaises(DatasetValidationError):
                dp.to_backend_source(bad)
        with self.assertRaises(DatasetValidationError):
            dp.from_backend_source({"type": "ncei", "value": "1"})  # not a stored type
        with self.assertRaises(DatasetValidationError):
            dp.to_backend_source({"type": "xml", "value": 7})

    def test_the_frontend_committed_keys_match_the_codec(self):
        self.assertEqual(dataset_state.COMMITTED_SNAPSHOT_KEYS, dataset_codec.COMMITTED_KEYS)
        self.assertEqual(set(blank_snapshot()), set(dataset_state.SNAPSHOT_KEYS))


# ---------------------------------------------------------------------------
# 2. The binding on a registry entry
# ---------------------------------------------------------------------------
BINDING = {"dataset_id": "a" * 24, "revision": 3}


class RegistryBinding(unittest.TestCase):
    def test_no_binding_is_none_and_a_valid_one_is_returned_detached(self):
        self.assertIsNone(dataset_state.persistence_of(entry("dataset-1")))
        item = entry("dataset-1", persistence=BINDING)
        got = dataset_state.persistence_of(item)
        self.assertEqual(got, BINDING)
        got["revision"] = 99
        self.assertEqual(item["persistence"]["revision"], 3)

    def test_a_malformed_binding_raises_instead_of_reading_as_unsaved(self):
        bad_values = (
            None,
            "x",
            {},
            {"dataset_id": "a" * 24},
            {"dataset_id": "a" * 23, "revision": 1},
            {"dataset_id": "z" * 24, "revision": 1},
            {"dataset_id": "a" * 24, "revision": 0},
            {"dataset_id": "a" * 24, "revision": True},
            {"dataset_id": "a" * 24, "revision": "2"},
            {"dataset_id": "a" * 24, "revision": 1, "extra": 1},
            {"dataset_id": ObjectId(), "revision": 1},
        )
        for bad in bad_values:
            with self.subTest(bad=bad), self.assertRaises(DatasetValidationError):
                dataset_state.persistence_of({"dataset_id": "dataset-1", "persistence": bad})

    def test_binding_survives_every_registry_update_helper(self):
        registry = make_registry(
            entry("dataset-1", persistence=BINDING), entry("dataset-2")
        )
        parked = dataset_state.update_current_dataset(
            registry, "dataset-1", {**blank_snapshot(), "citation": {"dataset_title": "T"}}
        )
        self.assertEqual(parked["items"]["dataset-1"]["persistence"], BINDING)
        self.assertEqual(parked["items"]["dataset-1"]["label"], "T")

        appended, new_id = dataset_state.append_dataset(parked, blank_snapshot())
        self.assertEqual(appended["items"]["dataset-1"]["persistence"], BINDING)
        self.assertNotIn("persistence", appended["items"][new_id])

        other_binding = {"dataset_id": "b" * 24, "revision": 1}
        xml_registry = make_registry(
            entry("dataset-1", persistence=BINDING),
            entry("dataset-2", source={"type": "xml", "value": "a.xml"}, persistence=other_binding),
            entry("dataset-3", source={"type": "xml", "value": "b.xml"}),
        )
        kept = dataset_state.remove_dataset(xml_registry, "dataset-3", "dataset-1")
        self.assertNotIn("dataset-3", kept["items"])
        self.assertEqual(kept["items"]["dataset-1"]["persistence"], BINDING)
        self.assertEqual(kept["items"]["dataset-2"]["persistence"], other_binding)

    def test_helpers_never_alias_the_stores_binding(self):
        registry = make_registry(entry("dataset-1", persistence=dict(BINDING)))
        updated = dataset_state.update_current_dataset(registry, "dataset-1", blank_snapshot())
        updated["items"]["dataset-1"]["persistence"]["revision"] = 50
        self.assertEqual(registry["items"]["dataset-1"]["persistence"]["revision"], 3)

    def test_set_persistence_replaces_the_binding_and_ignores_unknown_ids(self):
        registry = make_registry(entry("dataset-1"))
        bound = dataset_state.set_persistence(registry, "dataset-1", BINDING)
        self.assertEqual(bound["items"]["dataset-1"]["persistence"], BINDING)
        self.assertNotIn("persistence", registry["items"]["dataset-1"])
        self.assertEqual(dataset_state.set_persistence(registry, "nope", BINDING), registry)

    def test_append_dataset_can_carry_a_binding(self):
        registry, new_id = dataset_state.append_dataset(
            make_registry(entry("dataset-1")),
            blank_snapshot(),
            {"type": "manual", "value": None},
            persistence=BINDING,
        )
        self.assertEqual(registry["items"][new_id]["persistence"], BINDING)

    def test_a_local_entry_is_found_by_its_database_id(self):
        registry = make_registry(
            entry("dataset-1"), entry("dataset-2", persistence=BINDING)
        )
        self.assertEqual(
            dataset_state.registry_id_for_database_id(registry, BINDING["dataset_id"]),
            "dataset-2",
        )
        self.assertIsNone(dataset_state.registry_id_for_database_id(registry, "b" * 24))

    def test_no_object_id_or_datetime_enters_a_binding(self):
        _repo, service, backend = make_backend()
        registry = make_registry(entry("dataset-1"))
        commit = dp.commit_dataset(
            registry, "dataset-1", draft_snapshot(), force=True, backend=backend
        )
        binding = commit.registry["items"]["dataset-1"]["persistence"]
        self.assertEqual(set(binding), {"dataset_id", "revision"})
        self.assertIs(type(binding["dataset_id"]), str)
        self.assertIs(type(binding["revision"]), int)


# ---------------------------------------------------------------------------
# 3. Backend lookup
# ---------------------------------------------------------------------------
class FakeRuntime:
    def __init__(self, service):
        self.dataset_service = service


class BackendLookup(unittest.TestCase):
    def test_runtime_and_explicit_owner_are_both_required(self):
        _repo, service, _backend = make_backend()
        good = {dp.BACKEND_EXTENSION: FakeRuntime(service), dp.OWNER_EXTENSION: "local-development"}
        got_service, owner = dp.resolve_backend(good)
        self.assertIs(got_service, service)
        self.assertEqual(owner, "local-development")
        broken = (
            {},
            {dp.BACKEND_EXTENSION: FakeRuntime(service)},
            {dp.OWNER_EXTENSION: "local-development"},
            {dp.BACKEND_EXTENSION: FakeRuntime(service), dp.OWNER_EXTENSION: "   "},
            {dp.BACKEND_EXTENSION: FakeRuntime(service), dp.OWNER_EXTENSION: 7},
            {dp.BACKEND_EXTENSION: object(), dp.OWNER_EXTENSION: "local-development"},
        )
        for extensions in broken:
            with self.subTest(extensions=list(extensions)), self.assertRaises(DatasetStorageError):
                dp.resolve_backend(extensions)

    def test_the_development_owner_is_a_fixed_server_side_constant(self):
        self.assertEqual(dp.DEVELOPMENT_OWNER_ID, "local-development")


# ---------------------------------------------------------------------------
# 4. commit_dataset
# ---------------------------------------------------------------------------
class CommitDataset(unittest.TestCase):
    def test_the_first_save_creates_and_the_second_saves_the_same_record(self):
        repo, service, backend = make_backend()
        registry = make_registry(entry("dataset-1"))
        create_calls = []
        real_create = service.create

        def create_spy(**kwargs):
            create_calls.append(kwargs)
            return real_create(**kwargs)

        service.create = create_spy

        first = dp.commit_dataset(
            registry, "dataset-1", draft_snapshot(), force=True, backend=backend
        )
        self.assertTrue(first.persisted)
        self.assertTrue(first.created)
        self.assertFalse(first.unchanged)
        self.assertEqual(len(create_calls), 1)
        self.assertEqual(create_calls[0]["owner_id"], OWNER)
        self.assertEqual(create_calls[0]["creation_key"], CREATION_KEY)
        self.assertEqual(create_calls[0]["import_source"], {"type": "manual", "value": None})
        self.assertEqual(first.baseline["revision"], 1)
        self.assertEqual(
            first.baseline["dataset_id"],
            first.registry["items"]["dataset-1"]["persistence"]["dataset_id"],
        )
        binding = first.registry["items"]["dataset-1"]["persistence"]
        self.assertEqual(binding["revision"], 1)
        self.assertEqual(len(repo.docs), 1)

        again = first.finalized
        again = {**again, "citation": {**again["citation"], "dataset_title": "Second title"}}
        spy_calls = []
        real_save = service.save

        def spy(**kwargs):
            spy_calls.append(kwargs)
            return real_save(**kwargs)

        service.save = spy
        second = dp.commit_dataset(
            first.registry, "dataset-1", again, force=True, backend=backend
        )
        self.assertFalse(second.created)
        self.assertEqual(len(repo.docs), 1)
        self.assertEqual(len(spy_calls), 1)
        self.assertEqual(spy_calls[0]["dataset_id"], binding["dataset_id"])
        self.assertEqual(spy_calls[0]["expected_revision"], 1)
        self.assertEqual(spy_calls[0]["owner_id"], OWNER)
        self.assertEqual(second.registry["items"]["dataset-1"]["persistence"]["revision"], 2)
        self.assertEqual(
            next(iter(repo.docs.values()))["summary"]["title"], "Second title"
        )

    def test_drafts_across_people_variables_and_sections_are_committed_and_stored(self):
        repo, service, backend = make_backend()
        registry = make_registry(entry("dataset-1"))
        current = draft_snapshot()
        before = copy.deepcopy(current)

        commit = dp.commit_dataset(registry, "dataset-1", current, force=True, backend=backend)

        self.assertEqual(current, before, "the live snapshot must not be mutated")
        done = commit.finalized
        self.assertEqual(done["people"]["people"][0]["first_name"], "Ada")
        self.assertEqual(done["people"]["people"][1]["last_name"], "Turing")
        self.assertEqual(done["person_drafts"], {})
        self.assertEqual(
            [a["object_id"] for a in done["cited_authors"]["authors"]], ["ID002", "ID001"]
        )
        self.assertIsNone(done["cited_authors_draft"])
        self.assertEqual(done["variable_values"]["v1"]["full_variable_name"], "DIC draft")
        self.assertEqual(done["variable_values"]["v2"]["full_variable_name"], "pH draft")
        self.assertEqual(done["variable_drafts"], {})
        self.assertEqual(done["citation"]["dataset_title"], "Typed title")
        self.assertIsNone(done["citation_draft"])
        self.assertEqual(done["special_values"]["sediment.depth"], "5")
        self.assertIsNone(done["special_draft"])

        stored = next(iter(repo.docs.values()))
        self.assertEqual(stored["summary"]["title"], "Typed title")
        reopened = service.open(
            owner_id=OWNER,
            dataset_id=commit.registry["items"]["dataset-1"]["persistence"]["dataset_id"],
        )["snapshot"]
        self.assertEqual(reopened["people"]["people"][0]["first_name"], "Ada")
        self.assertEqual(reopened["variable_values"]["v2"]["full_variable_name"], "pH draft")
        self.assertEqual(reopened["special_values"]["sediment.depth"], "5")
        # Browser-only state never reaches the stored document.
        self.assertNotIn("person_drafts", stored["content"])

    def test_the_parked_snapshot_and_binding_are_applied_to_a_copy_of_the_registry(self):
        _repo, _service, backend = make_backend()
        registry = make_registry(entry("dataset-1"))
        registry_before = copy.deepcopy(registry)
        commit = dp.commit_dataset(
            registry, "dataset-1", draft_snapshot(), force=True, backend=backend
        )
        self.assertEqual(registry, registry_before)
        self.assertEqual(commit.registry["items"]["dataset-1"]["snapshot"], commit.finalized)

    def test_a_conflict_is_reported_and_neither_retried_nor_turned_into_a_create(self):
        repo, service, backend = make_backend()
        registry = make_registry(entry("dataset-1"))
        first = dp.commit_dataset(registry, "dataset-1", blank_snapshot(), force=True, backend=backend)
        database_id = first.registry["items"]["dataset-1"]["persistence"]["dataset_id"]
        # Somebody else saves the record, moving it to revision 2.
        elsewhere = dataset_codec.decode_content(dataset_model.empty_content())
        elsewhere["citation"] = {"dataset_title": "Saved elsewhere"}
        service.save(
            owner_id=OWNER, dataset_id=database_id, expected_revision=1, snapshot=elsewhere
        )
        creates_before = repo.calls.count("create")
        registry_before = copy.deepcopy(first.registry)

        with self.assertRaises(DatasetRevisionConflictError):
            dp.commit_dataset(
                first.registry, "dataset-1", draft_snapshot(), force=True, backend=backend
            )

        self.assertEqual(repo.calls.count("create"), creates_before)
        self.assertEqual(len(repo.docs), 1)
        stored = next(iter(repo.docs.values()))
        self.assertEqual(stored["revision"], 2)
        self.assertEqual(stored["summary"]["title"], "Saved elsewhere")
        self.assertEqual(first.registry, registry_before)

    def test_a_failed_create_is_reported_as_unconfirmed_and_changes_nothing(self):
        repo, _service, backend = make_backend()
        repo.fail["create"] = DatasetStorageError("could not create the dataset")
        registry = make_registry(entry("dataset-1"))
        registry_before = copy.deepcopy(registry)
        current = draft_snapshot()
        before = copy.deepcopy(current)

        with self.assertRaises(DatasetStorageError) as caught:
            dp.commit_dataset(registry, "dataset-1", current, force=True, backend=backend)

        self.assertEqual(caught.exception.args[0], dp.CREATE_UNCONFIRMED)
        _title, message, _color = dp.failure_notice(caught.exception)
        self.assertIn("may or may not", message)
        self.assertEqual(current, before)
        self.assertEqual(registry, registry_before)
        self.assertNotIn("persistence", registry["items"]["dataset-1"])

    def test_boundary_autosave_skips_an_untouched_placeholder_without_the_backend(self):
        registry = make_registry(entry("dataset-1"))
        commit = dp.commit_dataset(
            registry, "dataset-1", blank_snapshot(), force=False, backend=forbidden_backend
        )
        self.assertFalse(commit.persisted)
        self.assertNotIn("persistence", commit.registry["items"]["dataset-1"])
        self.assertEqual(commit.registry["items"]["dataset-1"]["snapshot"], commit.finalized)

    def test_boundary_autosave_creates_for_work_and_for_an_imported_source(self):
        repo, _service, backend = make_backend()
        with_person = blank_snapshot()
        with_person["people"] = {"people": [empty_person("ID001")], "next_seq": 2}
        dp.commit_dataset(
            make_registry(entry("dataset-1")), "dataset-1", with_person, force=False, backend=backend
        )
        self.assertEqual(len(repo.docs), 1)

        imported = dp.commit_dataset(
            make_registry(entry("dataset-1", source={"type": "ncei", "value": "0300467"})),
            "dataset-1",
            blank_snapshot(),
            force=False,
            backend=backend,
        )
        self.assertTrue(imported.persisted)
        stored = [d for d in repo.docs.values() if d["import_source"]["type"] == "accession"]
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]["import_source"]["value"], "0300467")

    def test_an_unchanged_bound_dataset_with_a_confirmed_baseline_is_not_rewritten(self):
        repo, _service, backend = make_backend()
        first = dp.commit_dataset(
            make_registry(entry("dataset-1")), "dataset-1", blank_snapshot(), force=True, backend=backend
        )
        saves_before = repo.calls.count("save_owned")
        again = dp.commit_dataset(
            first.registry,
            "dataset-1",
            first.finalized,
            force=False,
            backend=forbidden_backend,
            baseline=first.baseline,
        )
        self.assertFalse(again.persisted)
        self.assertTrue(again.unchanged)
        self.assertIsNone(again.baseline)
        self.assertEqual(again.registry["items"]["dataset-1"]["persistence"]["revision"], 1)
        self.assertEqual(repo.calls.count("save_owned"), saves_before)

    def test_changed_content_with_a_baseline_is_saved_at_a_boundary(self):
        repo, _service, backend = make_backend()
        first = dp.commit_dataset(
            make_registry(entry("dataset-1")), "dataset-1", blank_snapshot(), force=True, backend=backend
        )
        edited = {**first.finalized, "citation": {"dataset_title": "Edited"}}
        again = dp.commit_dataset(
            first.registry, "dataset-1", edited, force=False, backend=backend, baseline=first.baseline
        )
        self.assertTrue(again.persisted)
        self.assertFalse(again.unchanged)
        self.assertFalse(again.created)
        self.assertEqual(again.registry["items"]["dataset-1"]["persistence"]["revision"], 2)
        self.assertEqual(again.baseline["revision"], 2)
        self.assertEqual(next(iter(repo.docs.values()))["summary"]["title"], "Edited")

    def test_a_stale_baseline_or_a_legacy_entry_without_one_is_always_saved(self):
        repo, _service, backend = make_backend()
        first = dp.commit_dataset(
            make_registry(entry("dataset-1")), "dataset-1", blank_snapshot(), force=True, backend=backend
        )
        legacy = dp.commit_dataset(
            first.registry, "dataset-1", first.finalized, force=False, backend=backend
        )
        self.assertTrue(legacy.persisted)
        self.assertEqual(legacy.registry["items"]["dataset-1"]["persistence"]["revision"], 2)
        # The baseline recorded for revision 1 no longer matches the binding at 2.
        stale = dp.commit_dataset(
            legacy.registry,
            "dataset-1",
            legacy.finalized,
            force=False,
            backend=backend,
            baseline=first.baseline,
        )
        self.assertTrue(stale.persisted)
        self.assertEqual(stale.registry["items"]["dataset-1"]["persistence"]["revision"], 3)
        self.assertEqual(repo.calls.count("save_owned"), 2)

    def test_an_unbound_entry_without_a_creation_key_is_refused_without_the_backend(self):
        bare = entry("dataset-1")
        del bare["creation_key"]
        registry = make_registry(bare)
        with self.assertRaises(DatasetValidationError):
            dp.commit_dataset(
                registry, "dataset-1", draft_snapshot(), force=True, backend=forbidden_backend
            )
        self.assertNotIn("persistence", registry["items"]["dataset-1"])

    def test_a_recovered_create_with_identical_content_is_adopted_not_duplicated(self):
        finalized, _ = dataset_state.finalize_snapshot_for_switch(draft_snapshot())
        calls = []

        class RecoveringService:
            def create(self, **kwargs):
                calls.append(kwargs)
                return {
                    "dataset_id": "c" * 24,
                    "revision": 1,
                    "snapshot": dataset_state.committed_part(finalized),
                    "recovered": True,
                }

            def save(self, **kwargs):
                raise AssertionError("an identical recovered record needs no save")

        commit = dp.commit_dataset(
            make_registry(entry("dataset-1")),
            "dataset-1",
            draft_snapshot(),
            force=True,
            backend=lambda: (RecoveringService(), OWNER),
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(
            commit.registry["items"]["dataset-1"]["persistence"],
            {"dataset_id": "c" * 24, "revision": 1},
        )

    def test_malformed_binding_or_missing_entry_writes_nothing(self):
        repo, _service, backend = make_backend()
        bad = make_registry(
            {**entry("dataset-1"), "persistence": {"dataset_id": "short", "revision": 1}}
        )
        with self.assertRaises(DatasetValidationError):
            dp.commit_dataset(bad, "dataset-1", draft_snapshot(), force=True, backend=backend)
        with self.assertRaises(DatasetValidationError):
            dp.commit_dataset(
                make_registry(entry("dataset-1")),
                "dataset-9",
                draft_snapshot(),
                force=True,
                backend=backend,
            )
        self.assertEqual(repo.calls, [])


# ---------------------------------------------------------------------------
# 5. Waiting for the capture
# ---------------------------------------------------------------------------
class CaptureVerdict(unittest.TestCase):
    def pending(self, phase=dp.PHASE_CAPTURING, **extra):
        request_ = dp.new_request("save", "dataset-1", "citation", "dataset-1", **extra)
        return {**request_, "phase": phase}

    @staticmethod
    def ack_for(pending, **overrides):
        return {
            "token": pending["token"],
            "outgoing_id": pending["outgoing_id"],
            "target": pending["target"],
            "section": pending["section"],
            "captured": True,
            **overrides,
        }

    def verdict(self, pending, ack, active_id="dataset-1", section="citation"):
        return dp.capture_verdict(pending, ack, active_id, section)

    def test_new_requests_start_staging_with_a_unique_token(self):
        one = dp.new_request("open", "dataset-1", "citation", "x")
        two = dp.new_request("open", "dataset-1", "citation", "x")
        self.assertEqual(one["phase"], dp.PHASE_STAGING)
        self.assertEqual(
            {k: one[k] for k in ("kind", "outgoing_id", "section", "target")},
            {"kind": "open", "outgoing_id": "dataset-1", "section": "citation", "target": "x"},
        )
        self.assertNotEqual(one["token"], two["token"])

    def test_the_matching_acknowledgement_is_ready(self):
        pending = self.pending()
        self.assertEqual(self.verdict(pending, self.ack_for(pending)), dp.READY)

    def test_a_stale_or_foreign_token_is_ignored(self):
        pending = self.pending()
        self.assertEqual(self.verdict(pending, self.ack_for(pending, token="stale")), dp.IGNORE)
        newer = self.pending()
        self.assertEqual(self.verdict(newer, self.ack_for(pending)), dp.IGNORE)

    def test_nothing_is_decided_outside_the_capture_phase_or_without_an_acknowledgement(self):
        pending = self.pending()
        ack = self.ack_for(pending)
        for phase in (dp.PHASE_STAGING, dp.PHASE_COMMITTING):
            self.assertEqual(self.verdict(self.pending(phase), ack), dp.IGNORE)
        self.assertEqual(self.verdict(None, ack), dp.IGNORE)
        self.assertEqual(self.verdict(pending, None), dp.IGNORE)

    def test_the_wrong_section_or_dataset_fails_instead_of_waiting(self):
        pending = self.pending()
        ack = self.ack_for(pending)
        self.assertEqual(self.verdict(pending, ack, section="variables"), dp.FAILED)
        self.assertEqual(self.verdict(pending, self.ack_for(pending, section="variables")), dp.FAILED)
        self.assertEqual(self.verdict(pending, ack, active_id="dataset-2"), dp.FAILED)
        self.assertEqual(
            self.verdict(pending, self.ack_for(pending, outgoing_id="dataset-2")), dp.FAILED
        )

    def test_a_failed_capture_settles_instead_of_waiting(self):
        pending = self.pending()
        self.assertEqual(self.verdict(pending, self.ack_for(pending, captured=False)), dp.FAILED)

    def test_a_missing_captured_flag_is_not_a_failure(self):
        pending = self.pending()
        ack = self.ack_for(pending)
        del ack["captured"]
        self.assertEqual(self.verdict(pending, ack), dp.READY)


class StageResultAcceptance(unittest.TestCase):
    def setUp(self):
        self.pending = dp.new_request("open", "dataset-1", "citation", "x")
        self.result = {**dp.staged_base(self.pending), "ok": True}

    def test_a_result_for_the_current_staging_request_is_accepted(self):
        self.assertTrue(dp.accepts_stage_result(self.pending, self.result, "dataset-1"))

    def test_a_cancelled_superseded_or_settled_request_rejects_a_late_result(self):
        self.assertFalse(dp.accepts_stage_result(None, self.result, "dataset-1"))
        newer = dp.new_request("open", "dataset-1", "citation", "x")
        self.assertFalse(dp.accepts_stage_result(newer, self.result, "dataset-1"))
        for phase in (dp.PHASE_CAPTURING, dp.PHASE_COMMITTING):
            self.assertFalse(
                dp.accepts_stage_result({**self.pending, "phase": phase}, self.result, "dataset-1")
            )

    def test_a_changed_active_dataset_or_malformed_result_is_rejected(self):
        self.assertFalse(dp.accepts_stage_result(self.pending, self.result, "dataset-2"))
        self.assertFalse(dp.accepts_stage_result(self.pending, None, "dataset-1"))
        self.assertFalse(
            dp.accepts_stage_result(self.pending, {**self.result, "token": None}, "dataset-1")
        )
        self.assertFalse(
            dp.accepts_stage_result(
                self.pending, {**self.result, "outgoing_id": "dataset-2"}, "dataset-2"
            )
        )


class CaptureBoundary(unittest.TestCase):
    def decide(self, pending, **overrides):
        from frontend_dash.shared import capture_boundary

        args = {
            "switching": True,
            "pending": pending,
            "active_section": "citation",
            "section": "citation",
        }
        args.update(overrides)
        return capture_boundary.capture_boundary_decision(**args)

    def test_only_the_active_section_in_the_capture_phase_captures(self):
        pending = {
            **dp.new_request("switch", "dataset-1", "citation", "dataset-2"),
            "phase": dp.PHASE_CAPTURING,
        }
        should, payload = self.decide(pending)
        self.assertTrue(should)
        self.assertEqual(
            payload,
            {
                "token": pending["token"],
                "outgoing_id": "dataset-1",
                "target": "dataset-2",
                "section": "citation",
            },
        )
        self.assertEqual(self.decide(pending, section="variables"), (False, None))
        self.assertEqual(self.decide(pending, switching=False), (False, None))
        self.assertEqual(self.decide(None), (False, None))
        for phase in (dp.PHASE_STAGING, dp.PHASE_COMMITTING):
            self.assertEqual(self.decide({**pending, "phase": phase}), (False, None))

    def test_the_capture_acknowledgement_marks_whether_the_capture_happened(self):
        from frontend_dash.shared import capture_boundary

        self.assertIsNone(capture_boundary.acknowledgement(None, True))
        payload = {"target": "d", "token": 1}
        self.assertEqual(
            capture_boundary.acknowledgement(payload, False),
            {"target": "d", "token": 1, "captured": False},
        )
        self.assertEqual(capture_boundary.acknowledgement(payload)["captured"], True)
        self.assertNotIn("captured", payload)


# ---------------------------------------------------------------------------
# 6. Transitions
# ---------------------------------------------------------------------------
class SaveTransition(unittest.TestCase):
    def test_save_persists_the_whole_dataset_and_never_navigates(self):
        repo, _service, backend = make_backend()
        registry = make_registry(entry("dataset-1"))
        result = run(
            request("save", "dataset-1", section="citation"),
            registry,
            "dataset-1",
            draft_snapshot(),
            backend,
        )
        self.assertIsNone(result.active_id)
        self.assertEqual(result.notice[2], "green")
        self.assertIn("Typed title", result.notice[1])
        self.assertEqual(
            result.registry["items"]["dataset-1"]["persistence"]["revision"], 1
        )
        self.assertEqual(len(repo.docs), 1)
        # Only the stores the commit changed are written; the rest are untouched.
        self.assertEqual(output_for(result, "person_drafts"), {})
        self.assertIsNone(output_for(result, "citation_draft"))
        self.assertEqual(output_for(result, "citation")["dataset_title"], "Typed title")
        # An explicit Save turns the advisory required-field cues on for everyone;
        # that is browser-only state and is never stored.
        self.assertEqual(output_for(result, "validated_people"), ["ID001", "ID002"])
        self.assertEqual(
            result.registry["items"]["dataset-1"]["snapshot"]["validated_people"],
            ["ID001", "ID002"],
        )
        self.assertIs(output_for(result, "dataset_file"), UNCHANGED)
        self.assertIs(output_for(result, "provenance"), UNCHANGED)
        self.assertEqual(result.outcome["status"], "ok")
        self.assertEqual(result.baselines["dataset-1"]["revision"], 1)
        self.assertEqual(
            result.baselines["dataset-1"]["dataset_id"],
            result.registry["items"]["dataset-1"]["persistence"]["dataset_id"],
        )

    def test_a_blank_dataset_can_be_saved_explicitly(self):
        repo, _service, backend = make_backend()
        result = run(
            request("save", "dataset-1", section="overview"),
            make_registry(entry("dataset-1")),
            "dataset-1",
            blank_snapshot(),
            backend,
        )
        self.assertEqual(result.notice[2], "green")
        self.assertEqual(len(repo.docs), 1)

    def test_storage_failure_changes_nothing_and_keeps_the_drafts(self):
        repo, _service, backend = make_backend()
        repo.fail["create"] = DatasetStorageError("could not create the dataset")
        result = run(
            request("save", "dataset-1", section="citation"),
            make_registry(entry("dataset-1")),
            "dataset-1",
            draft_snapshot(),
            backend,
        )
        self.assertIsNone(result.live)
        self.assertIsNone(result.registry)
        self.assertIsNone(result.active_id)
        self.assertEqual(result.notice[2], "red")
        self.assertEqual(repo.docs, {})

    def test_a_conflict_keeps_the_recorded_revision_and_the_drafts(self):
        repo, service, backend = make_backend()
        registry = make_registry(entry("dataset-1"))
        first = dp.commit_dataset(registry, "dataset-1", blank_snapshot(), force=True, backend=backend)
        binding = first.registry["items"]["dataset-1"]["persistence"]
        service.save(
            owner_id=OWNER,
            dataset_id=binding["dataset_id"],
            expected_revision=1,
            snapshot=dataset_codec.decode_content(dataset_model.empty_content()),
        )
        result = run(
            request("save", "dataset-1", section="citation"),
            first.registry,
            "dataset-1",
            draft_snapshot(),
            backend,
        )
        self.assertIsNone(result.live)
        self.assertIsNone(result.registry)
        self.assertEqual(result.notice[2], "red")
        self.assertIn("newer version", result.notice[1])
        self.assertIn("Compare with latest", result.notice[1])
        self.assertNotIn("Open the current version", result.notice[1])
        self.assertEqual(result.outcome["status"], "conflict")
        self.assertEqual(result.outcome["database_id"], binding["dataset_id"])
        self.assertEqual(result.outcome["expected_revision"], 1)
        self.assertEqual(first.registry["items"]["dataset-1"]["persistence"]["revision"], 1)

    def test_an_unavailable_backend_settles_with_a_safe_notice(self):
        def unavailable():
            return dp.resolve_backend({})

        result = run(
            request("save", "dataset-1", section="citation"),
            make_registry(entry("dataset-1")),
            "dataset-1",
            draft_snapshot(),
            unavailable,
        )
        self.assertIsNone(result.live)
        self.assertEqual(result.notice[2], "red")
        self.assertNotIn("mongodb", result.notice[1].lower())

    def test_failure_text_carries_no_value_or_driver_detail(self):
        for exc in (
            DatasetStorageError("could not save the dataset"),
            DatasetRevisionConflictError("changed"),
            DatasetNotFoundError("dataset not found"),
            DatasetValidationError("content.citation.fields[0].value", "bad secret-title"),
        ):
            title, message, color = dp.failure_notice(exc)
            self.assertEqual(color, "red")
            self.assertNotIn("secret-title", title + message)
            self.assertNotIn("mongodb://", title + message)


class SwitchTransition(unittest.TestCase):
    def setUp(self):
        self.repo, self.service, self.backend = make_backend()
        self.parked = blank_snapshot()
        self.parked["citation"] = {"dataset_title": "Other"}
        first = dp.commit_dataset(
            make_registry(entry("dataset-1")), "dataset-1", blank_snapshot(), force=True,
            backend=self.backend,
        )
        self.registry = {
            **first.registry,
            "order": ["dataset-1", "dataset-2"],
            "items": {
                **first.registry["items"],
                "dataset-2": entry("dataset-2", snapshot=self.parked, label="Other"),
            },
        }

    def test_the_outgoing_dataset_is_persisted_before_the_target_is_restored(self):
        result = run(
            request("switch", "dataset-2"), self.registry, "dataset-1", draft_snapshot(), self.backend
        )
        self.assertEqual(result.active_id, "dataset-2")
        self.assertEqual(result.live, dataset_state.snapshot_to_outputs(self.parked))
        binding = result.registry["items"]["dataset-1"]["persistence"]
        self.assertEqual(binding["revision"], 2)
        stored = next(iter(self.repo.docs.values()))
        self.assertEqual(stored["summary"]["title"], "Typed title")
        self.assertEqual(result.registry["items"]["dataset-1"]["snapshot"]["person_drafts"], {})
        self.assertEqual(result.notice[2], "blue")
        self.assertEqual(result.outcome["status"], "ok")
        self.assertTrue(result.outcome["persisted"])

    def test_an_unchanged_confirmed_outgoing_dataset_is_not_rewritten_on_switch(self):
        first = dp.commit_dataset(
            self.registry, "dataset-1", blank_snapshot(), force=True, backend=self.backend
        )
        registry = {**self.registry, "items": {**self.registry["items"], **first.registry["items"]}}
        baselines = {"dataset-1": first.baseline}
        saves = self.repo.calls.count("save_owned")
        result = run(
            request("switch", "dataset-2"), registry, "dataset-1", first.finalized, self.backend,
            baselines=baselines,
        )
        self.assertEqual(result.active_id, "dataset-2")
        self.assertTrue(result.outcome["unchanged"])
        self.assertFalse(result.outcome["persisted"])
        self.assertEqual(self.repo.calls.count("save_owned"), saves)
        self.assertEqual(
            result.registry["items"]["dataset-1"]["persistence"]["revision"],
            registry["items"]["dataset-1"]["persistence"]["revision"],
        )

    def test_a_request_for_a_different_active_dataset_changes_nothing(self):
        calls = list(self.repo.calls)
        result = run(
            request("switch", "dataset-2", outgoing="dataset-2"),
            self.registry, "dataset-1", draft_snapshot(), self.backend,
        )
        self.assertEqual(result.notice[0], "Nothing was changed")
        self.assertIsNone(result.live)
        self.assertEqual(self.repo.calls, calls)

    def test_a_persistence_failure_keeps_the_outgoing_dataset_active(self):
        self.repo.fail["save_owned"] = DatasetStorageError("could not save the dataset")
        result = run(
            request("switch", "dataset-2"), self.registry, "dataset-1", draft_snapshot(), self.backend
        )
        self.assertIsNone(result.active_id)
        self.assertIsNone(result.live)
        self.assertIsNone(result.registry)
        self.assertEqual(result.notice[2], "red")
        self.assertEqual(next(iter(self.repo.docs.values()))["revision"], 1)

    def test_the_target_is_validated_before_anything_is_written(self):
        calls = list(self.repo.calls)
        result = run(
            request("switch", "dataset-9"), self.registry, "dataset-1", draft_snapshot(), self.backend
        )
        self.assertIsNone(result.active_id)
        self.assertEqual(result.notice[2], "red")
        self.assertEqual(self.repo.calls, calls)

    def test_a_corrupted_target_snapshot_is_refused_without_a_write(self):
        broken = copy.deepcopy(self.registry)
        broken["items"]["dataset-2"]["snapshot"] = {"people": {}}
        calls = list(self.repo.calls)
        result = run(request("switch", "dataset-2"), broken, "dataset-1", draft_snapshot(), self.backend)
        self.assertIsNone(result.active_id)
        self.assertEqual(self.repo.calls, calls)

    def test_switching_from_an_untouched_placeholder_needs_no_backend(self):
        registry = make_registry(
            entry("dataset-1"), entry("dataset-2", snapshot=self.parked, label="Other")
        )
        result = run(
            request("switch", "dataset-2"), registry, "dataset-1", blank_snapshot(), forbidden_backend
        )
        self.assertEqual(result.active_id, "dataset-2")
        self.assertIsNone(result.notice)

    def test_returning_to_a_dataset_keeps_its_binding(self):
        out = run(request("switch", "dataset-2"), self.registry, "dataset-1", draft_snapshot(), self.backend)
        back = run(
            request("switch", "dataset-1", outgoing="dataset-2"),
            out.registry,
            "dataset-2",
            self.parked,
            self.backend,
        )
        self.assertEqual(back.active_id, "dataset-1")
        self.assertEqual(
            back.registry["items"]["dataset-1"]["persistence"],
            out.registry["items"]["dataset-1"]["persistence"],
        )


class OpenTransition(unittest.TestCase):
    def setUp(self):
        self.repo, self.service, self.backend = make_backend()
        self.committed = committed_fixture()
        self.stored = self.service.create(
            owner_id=OWNER,
            snapshot=self.committed,
            import_source={"type": "accession", "value": "0300467"},
        )
        self.database_id = self.stored["dataset_id"]

    def test_reopening_reconstructs_every_live_store(self):
        registry = make_registry(entry("dataset-1"))
        result = run(
            request("open", self.database_id), registry, "dataset-1", blank_snapshot(), self.backend
        )
        self.assertEqual(len(result.live), dataset_state.SNAPSHOT_SIZE)
        restored = dict(zip(dataset_state.SNAPSHOT_KEYS, result.live))
        self.assertTrue(dataset_state.is_valid_snapshot(restored))
        for key in dataset_state.COMMITTED_SNAPSHOT_KEYS:
            self.assertEqual(restored[key], self.committed[key], key)
        # Everything transient starts clean, with valid selections.
        self.assertEqual(restored["person_drafts"], {})
        self.assertEqual(restored["validated_people"], [])
        self.assertIsNone(restored["citation_draft"])
        self.assertIsNone(restored["citation_arrays_draft"])
        self.assertEqual(restored["variable_drafts"], {})
        self.assertEqual(restored["variable_array_drafts"], {})
        self.assertIsNone(restored["special_draft"])
        self.assertIsNone(restored["extensions_arrays_draft"])
        self.assertIsNone(restored["cited_authors_draft"])
        self.assertEqual(restored["active_person"], "ID001")
        self.assertEqual(restored["active_variable"], "v2")
        self.assertIsNone(restored["dataset_file"])

    def test_the_new_local_entry_is_bound_and_translates_the_source_back(self):
        result = run(
            request("open", self.database_id),
            make_registry(entry("dataset-1")),
            "dataset-1",
            blank_snapshot(),
            self.backend,
        )
        new_id = result.active_id
        self.assertEqual(new_id, "dataset-2")
        item = result.registry["items"][new_id]
        self.assertEqual(
            item["persistence"], {"dataset_id": self.database_id, "revision": 1}
        )
        self.assertEqual(item["source"], {"type": "ncei", "value": "0300467"})
        # A fresh Open establishes the confirmed baseline for the new entry.
        self.assertEqual(
            {k: result.baselines[new_id][k] for k in ("dataset_id", "revision")},
            {"dataset_id": self.database_id, "revision": 1},
        )

    def test_reopening_alone_writes_nothing(self):
        docs_before = copy.deepcopy(self.repo.docs)
        run(
            request("open", self.database_id),
            make_registry(entry("dataset-1")),
            "dataset-1",
            blank_snapshot(),
            self.backend,
        )
        self.assertEqual(self.repo.docs, docs_before)
        self.assertEqual(self.repo.calls.count("create"), 1)  # the setUp one only
        self.assertEqual(self.repo.calls.count("save_owned"), 0)

    def test_an_xml_source_restores_the_filename_fallback(self):
        xml = self.service.create(
            owner_id=OWNER,
            snapshot=self.committed,
            import_source={"type": "xml", "value": "record.xml"},
        )
        result = run(
            request("open", xml["dataset_id"]),
            make_registry(entry("dataset-1")),
            "dataset-1",
            blank_snapshot(),
            self.backend,
        )
        self.assertEqual(output_for(result, "dataset_file"), "record.xml")

    def test_outgoing_work_is_saved_before_the_stored_dataset_replaces_it(self):
        result = run(
            request("open", self.database_id),
            make_registry(entry("dataset-1")),
            "dataset-1",
            draft_snapshot(),
            self.backend,
        )
        self.assertEqual(result.active_id, "dataset-2")
        outgoing = result.registry["items"]["dataset-1"]["persistence"]
        self.assertEqual(outgoing["revision"], 1)
        self.assertEqual(len(self.repo.docs), 2)
        self.assertEqual(result.notice[2], "blue")

    def test_an_already_open_record_reuses_its_entry_with_its_local_drafts(self):
        local = blank_snapshot()
        local["citation"] = {"dataset_title": "Stored title"}
        local["citation_draft"] = {"dataset_title": "Local unsaved draft"}
        registry = make_registry(
            entry("dataset-1"),
            entry(
                "dataset-2",
                snapshot=local,
                persistence={"dataset_id": self.database_id, "revision": 1},
            ),
        )
        reads_before = self.repo.calls.count("get_owned")
        result = run(
            request("open", self.database_id), registry, "dataset-1", blank_snapshot(), self.backend
        )
        self.assertEqual(result.active_id, "dataset-2")
        self.assertEqual(output_for(result, "citation_draft"), {"dataset_title": "Local unsaved draft"})
        self.assertEqual(len(result.registry["order"]), 2, "no second copy is created")
        self.assertEqual(self.repo.calls.count("get_owned"), reads_before)

    def test_opening_the_dataset_already_on_screen_is_a_no_op(self):
        registry = make_registry(
            entry(
                "dataset-1",
                snapshot=blank_snapshot(),
                persistence={"dataset_id": self.database_id, "revision": 1},
            )
        )
        result = run(request("open", self.database_id), registry, "dataset-1", blank_snapshot(), self.backend)
        self.assertEqual(result.outcome["status"], "noop")
        self.assertIsNone(result.live)
        self.assertIsNone(result.active_id)
        self.assertIsNone(result.registry)
        self.assertEqual(result.notice[0], "Already open")

    def test_a_missing_or_foreign_record_is_refused_before_the_outgoing_save(self):
        for target in (str(ObjectId()), "not-an-id"):
            with self.subTest(target=target):
                result = run(
                    request("open", target),
                    make_registry(entry("dataset-1")),
                    "dataset-1",
                    draft_snapshot(),
                    self.backend,
                )
                self.assertIsNone(result.active_id)
                self.assertIsNone(result.registry)
                self.assertEqual(result.notice[2], "red")
                self.assertEqual(self.repo.calls.count("create"), 1)
        # Another owner sees the record as missing, too.
        other = lambda: (self.service, OTHER_OWNER)  # noqa: E731
        result = run(
            request("open", self.database_id),
            make_registry(entry("dataset-1")),
            "dataset-1",
            blank_snapshot(),
            other,
        )
        self.assertIsNone(result.active_id)
        self.assertEqual(result.notice[0], "Dataset not found")


class ListAndDelete(unittest.TestCase):
    def test_the_list_is_scoped_to_the_owner_and_bounded(self):
        _repo, service, backend = make_backend()
        service.create(owner_id=OWNER, snapshot=committed_fixture("Mine"))
        service.create(owner_id=OTHER_OWNER, snapshot=committed_fixture("Theirs"))
        listed = dp.list_saved(backend)
        self.assertEqual([item["summary"]["title"] for item in listed], ["Mine"])
        self.assertEqual(dp.SAVED_LIST_LIMIT, 100)

    def test_deleting_a_stored_entry_uses_its_recorded_revision(self):
        repo, service, backend = make_backend()
        created = service.create(owner_id=OWNER, snapshot=committed_fixture())
        registry = make_registry(
            entry("dataset-1"),
            entry("dataset-2", persistence={"dataset_id": created["dataset_id"], "revision": 1}),
        )
        dp.delete_persisted(registry, "dataset-2", backend)
        self.assertEqual(repo.docs, {})

    def test_a_stale_revision_does_not_delete(self):
        repo, service, backend = make_backend()
        created = service.create(owner_id=OWNER, snapshot=committed_fixture())
        registry = make_registry(
            entry("dataset-2", persistence={"dataset_id": created["dataset_id"], "revision": 5})
        )
        with self.assertRaises(DatasetRevisionConflictError):
            dp.delete_persisted(registry, "dataset-2", backend)
        self.assertEqual(len(repo.docs), 1)

    def test_an_unsaved_entry_needs_no_backend(self):
        dp.delete_persisted(make_registry(entry("dataset-2")), "dataset-2", forbidden_backend)


if __name__ == "__main__":
    unittest.main()

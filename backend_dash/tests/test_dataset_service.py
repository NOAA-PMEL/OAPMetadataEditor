"""Offline tests for DatasetService's ownership, concurrency, preservation and
failure contracts.

The repository is an autospec mock; no database, configuration or Dash.

Run from the repository root:

    python -m unittest backend_dash.tests.test_dataset_service -v
"""

import copy
import unittest
from datetime import datetime, timezone
from unittest import mock

from bson import ObjectId

from backend_dash.domain import dataset_codec
from backend_dash.errors import (
    DatasetNotFoundError,
    DatasetRevisionConflictError,
    DatasetStorageError,
)
from backend_dash.models import dataset as dataset_model
from backend_dash.repositories.dataset_repository import DatasetRepository
from backend_dash.services import dataset_service
from backend_dash.services.dataset_service import DatasetService

OWNER = "owner-a"
CREATED = datetime(2026, 1, 2, 3, 4, 5, 6000, tzinfo=timezone.utc)
SAVED_AT = datetime(2026, 3, 4, 5, 6, 7, 8000, tzinfo=timezone.utc)
Invalid = dataset_model.DatasetValidationError


def snapshot(title="Saved title") -> dict:
    """A committed snapshot with every bucket present (round-trips exactly)."""
    return {
        "people": {
            "people": [
                {"object_id": "ID001", "first_name": "Ada", "affiliations": [{"name": "X"}],
                 "roles": ["Author"]},
                {"object_id": "ID002", "first_name": "", "affiliations": [], "roles": []},
            ],
            "next_seq": 3,
        },
        "cited_authors": {"authors": [{"object_id": "ID002"}, {"object_id": "ID001",
                                                              "role": "Author", "comment": ""}]},
        "citation": {"dataset_title": title, "publications.4.description": ""},
        "citation_arrays": {"publications": {"row_ids": [4, 1], "next_seq": 8}},
        "variables": {"variables": [{"instance_id": "v2", "xsi_type": "DIC"}], "next_seq": 3},
        "variable_values": {"v2": {"units": "µmol/kg", "flag": False}},
        "variable_arrays": {"v2": {}},
        "special_values": {"sediment.depth": 0},
        "extensions_arrays": {},
        "provenance": {"archival_info": "<archival_info primary=\"true\"/>", "definitions": []},
    }


def unfinished_snapshot() -> dict:
    return {
        "people": {"people": [], "next_seq": 1},
        "cited_authors": {"authors": []},
        "citation": {},
        "citation_arrays": {},
        "variables": {"variables": [], "next_seq": 1},
        "variable_values": {},
        "variable_arrays": {},
        "special_values": {},
        "extensions_arrays": {},
        "provenance": None,
    }


def stored(revision=3, title="Old title") -> dict:
    doc = dataset_model.new_dataset(
        owner_id=OWNER,
        content=dataset_codec.encode_committed(snapshot(title)),
        import_source={"type": "xml", "value": "record.xml"},
        now=CREATED,
    )
    doc["revision"] = revision
    return doc


def repository():
    return mock.create_autospec(DatasetRepository, instance=True)


def echo_save(candidate, *, expected_revision):
    return copy.deepcopy(candidate)


class Create(unittest.TestCase):
    def test_create_builds_a_revision_one_document_from_the_snapshot(self):
        repo = repository()
        repo.create.side_effect = copy.deepcopy
        snap = unfinished_snapshot()
        snap["citation_draft"] = {"dataset_title": "Unsaved"}
        snap["_id"] = "not-used"
        snap["owner_id"] = "someone-else"
        before = copy.deepcopy(snap)

        result = DatasetService(repo).create(owner_id=OWNER, snapshot=snap)

        self.assertEqual(snap, before)
        document = repo.create.call_args.args[0]
        dataset_model.validate_dataset(document)
        self.assertIsInstance(document["_id"], ObjectId)
        self.assertEqual(document["owner_id"], OWNER)
        self.assertEqual(document["revision"], 1)
        self.assertEqual(document["created_at"], document["updated_at"])
        self.assertEqual(document["created_at"].microsecond % 1000, 0)
        self.assertEqual(document["import_source"], {"type": "manual", "value": None})
        self.assertEqual(document["content"], dataset_model.empty_content())
        self.assertEqual(result["summary"], {"title": ""})
        self.assertEqual(result["revision"], 1)
        self.assertEqual(result["dataset_id"], str(document["_id"]))
        self.assertEqual(result["snapshot"], unfinished_snapshot())

    def test_create_keeps_the_import_source_and_detaches_input(self):
        repo = repository()
        repo.create.side_effect = copy.deepcopy
        snap = snapshot()
        source = {"type": "doi", "value": "10.0000/x"}
        result = DatasetService(repo).create(owner_id=OWNER, snapshot=snap, import_source=source)
        document = repo.create.call_args.args[0]

        snap["people"]["people"][0]["affiliations"][0]["name"] = "changed"
        source["value"] = "changed"
        self.assertEqual(document["content"], dataset_codec.encode_committed(snapshot()))
        self.assertEqual(document["import_source"], {"type": "doi", "value": "10.0000/x"})
        self.assertEqual(result["snapshot"], snapshot())
        self.assertEqual(result["import_source"], {"type": "doi", "value": "10.0000/x"})


class Open(unittest.TestCase):
    def test_open_returns_decoded_committed_content(self):
        repo = repository()
        doc = stored()
        repo.get_owned.return_value = doc
        result = DatasetService(repo).open(owner_id=OWNER, dataset_id=str(doc["_id"]))

        repo.get_owned.assert_called_once_with(dataset_id=doc["_id"], owner_id=OWNER)
        self.assertIsInstance(result["dataset_id"], str)
        self.assertEqual(result["dataset_id"], str(doc["_id"]))
        self.assertEqual(result["snapshot"], snapshot("Old title"))
        self.assertEqual(result["summary"], {"title": "Old title"})
        self.assertEqual(result["revision"], 3)
        self.assertEqual(result["created_at"], CREATED)

    def test_results_are_detached_from_stored_data(self):
        repo = repository()
        doc = stored()
        before = copy.deepcopy(doc)
        repo.get_owned.return_value = doc
        result = DatasetService(repo).open(owner_id=OWNER, dataset_id=doc["_id"])
        result["snapshot"]["people"]["people"][0]["affiliations"][0]["name"] = "changed"
        result["snapshot"]["provenance"]["archival_info"] = "changed"
        result["summary"]["title"] = "changed"
        result["import_source"]["value"] = "changed"
        self.assertEqual(doc, before)

    def test_unsupported_stored_version_is_rejected(self):
        repo = repository()
        doc = stored()
        doc["schema_version"] = 2
        repo.get_owned.return_value = doc
        with self.assertRaises(Invalid):
            DatasetService(repo).open(owner_id=OWNER, dataset_id=doc["_id"])


class Save(unittest.TestCase):
    def save(self, repo, doc, snap, expected_revision=3):
        with mock.patch.object(dataset_service, "_utc_now", return_value=SAVED_AT):
            return DatasetService(repo).save(
                owner_id=OWNER,
                dataset_id=str(doc["_id"]),
                expected_revision=expected_revision,
                snapshot=snap,
            )

    def test_save_changes_only_content_title_time_and_revision(self):
        repo = repository()
        doc = stored(revision=3)
        before = copy.deepcopy(doc)
        repo.get_owned.return_value = doc
        repo.save_owned.side_effect = echo_save
        snap = snapshot("New title")
        snap_before = copy.deepcopy(snap)

        result = self.save(repo, doc, snap)

        candidate = repo.save_owned.call_args.args[0]
        self.assertEqual(repo.save_owned.call_args.kwargs, {"expected_revision": 3})
        for key in ("_id", "owner_id", "created_at", "schema_version", "metadata_profile",
                    "import_source"):
            self.assertEqual(candidate[key], before[key], key)
        self.assertEqual(candidate["revision"], 4)
        self.assertEqual(candidate["updated_at"], SAVED_AT)
        self.assertEqual(candidate["summary"], {"title": "New title"})
        self.assertEqual(candidate["content"], dataset_codec.encode_committed(snap_before))
        self.assertEqual(doc, before)
        self.assertEqual(snap, snap_before)
        self.assertEqual(result["revision"], 4)
        self.assertEqual(result["snapshot"], snap_before)
        self.assertEqual(result["import_source"], {"type": "xml", "value": "record.xml"})

    def test_candidate_is_validated_before_any_write(self):
        repo = repository()
        doc = stored()
        repo.get_owned.return_value = doc
        snap = snapshot()
        # Structurally valid content whose complete document exceeds 16 MiB.
        snap["citation"]["huge"] = "x" * (dataset_model.MAX_DOCUMENT_BYTES + 1)
        with self.assertRaises(Invalid) as caught:
            self.save(repo, doc, snap)
        self.assertEqual(caught.exception.path, "document")
        repo.save_owned.assert_not_called()

    def test_stale_revision_is_rejected_without_a_write(self):
        repo = repository()
        doc = stored(revision=5)
        repo.get_owned.return_value = doc
        with self.assertRaises(DatasetRevisionConflictError):
            self.save(repo, doc, snapshot(), expected_revision=4)
        repo.save_owned.assert_not_called()

    def test_conflict_after_the_read_propagates_without_retry(self):
        repo = repository()
        doc = stored()
        repo.get_owned.return_value = doc
        repo.save_owned.side_effect = DatasetRevisionConflictError("changed")
        with self.assertRaises(DatasetRevisionConflictError):
            self.save(repo, doc, snapshot())
        self.assertEqual(repo.get_owned.call_count, 1)
        self.assertEqual(repo.save_owned.call_count, 1)
        repo.create.assert_not_called()

    def test_unsupported_stored_version_is_rejected_before_overwrite(self):
        repo = repository()
        doc = stored()
        doc["metadata_profile"] = "ocads-v5"
        repo.get_owned.return_value = doc
        with self.assertRaises(Invalid):
            self.save(repo, doc, snapshot())
        repo.save_owned.assert_not_called()

    def test_repository_failure_leaves_caller_data_unchanged(self):
        repo = repository()
        doc = stored()
        before = copy.deepcopy(doc)
        repo.get_owned.return_value = doc
        repo.save_owned.side_effect = DatasetStorageError("could not save the dataset")
        snap = snapshot("New title")
        snap_before = copy.deepcopy(snap)
        with self.assertRaises(DatasetStorageError):
            self.save(repo, doc, snap)
        self.assertEqual(snap, snap_before)
        self.assertEqual(doc, before)


class NotFound(unittest.TestCase):
    def test_missing_and_inaccessible_look_the_same(self):
        # The repository's owner-scoped lookup returns None for both a missing
        # dataset and another owner's; the service cannot and does not differ.
        repo = repository()
        repo.get_owned.return_value = None
        service = DatasetService(repo)
        dataset_id = ObjectId()
        messages = []
        for call in (
            lambda: service.open(owner_id=OWNER, dataset_id=dataset_id),
            lambda: service.open(owner_id="owner-b", dataset_id=dataset_id),
            lambda: service.save(owner_id=OWNER, dataset_id=dataset_id, expected_revision=1,
                                 snapshot=snapshot()),
        ):
            with self.assertRaises(DatasetNotFoundError) as caught:
                call()
            messages.append(str(caught.exception))
            self.assertNotIn(str(dataset_id), str(caught.exception))
            self.assertNotIn(OWNER, str(caught.exception))
        self.assertEqual(len(set(messages)), 1)
        repo.save_owned.assert_not_called()
        repo.create.assert_not_called()


class ArgumentValidation(unittest.TestCase):
    def test_malformed_arguments_fail_before_repository_calls(self):
        good_id = str(ObjectId())
        bad_calls = {
            "blank owner": lambda s: s.open(owner_id="  ", dataset_id=good_id),
            "non-string owner": lambda s: s.list_mine(owner_id=7),
            "short id": lambda s: s.open(owner_id=OWNER, dataset_id="abc"),
            "non-hex id": lambda s: s.open(owner_id=OWNER, dataset_id="z" * 24),
            "bytes id": lambda s: s.open(owner_id=OWNER, dataset_id=b"x" * 12),
            "bool revision": lambda s: s.delete(owner_id=OWNER, dataset_id=good_id,
                                                expected_revision=True),
            "zero revision": lambda s: s.save(owner_id=OWNER, dataset_id=good_id,
                                              expected_revision=0, snapshot=snapshot()),
            "huge revision": lambda s: s.delete(owner_id=OWNER, dataset_id=good_id,
                                                expected_revision=2**63),
            "str revision": lambda s: s.delete(owner_id=OWNER, dataset_id=good_id,
                                               expected_revision="1"),
            "zero limit": lambda s: s.list_mine(owner_id=OWNER, limit=0),
            "large limit": lambda s: s.list_mine(owner_id=OWNER, limit=101),
            "bool limit": lambda s: s.list_mine(owner_id=OWNER, limit=True),
            "blank create owner": lambda s: s.create(owner_id="", snapshot=snapshot()),
        }
        for label, call in bad_calls.items():
            with self.subTest(label):
                repo = repository()
                with self.assertRaises(Invalid) as caught:
                    call(DatasetService(repo))
                self.assertEqual(repo.method_calls, [])
                self.assertNotIn("zzzz", str(caught.exception))

    def test_owner_identity_is_used_exactly(self):
        repo = repository()
        repo.list_owned.return_value = []
        DatasetService(repo).list_mine(owner_id=" Owner-A ")
        repo.list_owned.assert_called_once_with(owner_id=" Owner-A ", limit=50)


class ListAndDelete(unittest.TestCase):
    def test_list_returns_summaries_without_snapshots(self):
        repo = repository()
        dataset_id = ObjectId()
        projected = {
            "_id": dataset_id,
            "revision": 2,
            "created_at": CREATED,
            "updated_at": SAVED_AT,
            "summary": {"title": "T"},
            "import_source": {"type": "manual", "value": None},
        }
        repo.list_owned.return_value = [projected]
        result = DatasetService(repo).list_mine(owner_id=OWNER, limit=100)
        repo.list_owned.assert_called_once_with(owner_id=OWNER, limit=100)
        self.assertEqual(
            result,
            [{
                "dataset_id": str(dataset_id),
                "revision": 2,
                "created_at": CREATED,
                "updated_at": SAVED_AT,
                "summary": {"title": "T"},
                "import_source": {"type": "manual", "value": None},
            }],
        )
        result[0]["summary"]["title"] = "changed"
        self.assertEqual(projected["summary"], {"title": "T"})

    def test_delete_delegates_owner_and_revision(self):
        repo = repository()
        dataset_id = ObjectId()
        DatasetService(repo).delete(owner_id=OWNER, dataset_id=str(dataset_id), expected_revision=6)
        repo.delete_owned.assert_called_once_with(
            dataset_id=dataset_id, owner_id=OWNER, expected_revision=6
        )
        repo.get_owned.assert_not_called()

    def test_delete_errors_propagate(self):
        for error in (DatasetNotFoundError, DatasetRevisionConflictError, DatasetStorageError):
            with self.subTest(error=error.__name__):
                repo = repository()
                repo.delete_owned.side_effect = error("x")
                with self.assertRaises(error):
                    DatasetService(repo).delete(
                        owner_id=OWNER, dataset_id=ObjectId(), expected_revision=1
                    )
                self.assertEqual(repo.delete_owned.call_count, 1)


if __name__ == "__main__":
    unittest.main()

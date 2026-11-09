"""Offline tests for DatasetRepository's query, ownership and failure contracts.

The collection is a mock: these tests check what is sent to PyMongo, not
MongoDB's atomicity or real persistence (that needs a live integration check).

Run from the repository root:

    python -m unittest backend_dash.tests.test_dataset_repository -v
"""

import copy
import unittest
from datetime import datetime, timezone
from unittest import mock

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import PyMongoError

from backend_dash.errors import (
    DatasetNotFoundError,
    DatasetRevisionConflictError,
    DatasetStorageError,
)
from backend_dash.models import dataset as dataset_model
from backend_dash.repositories.dataset_repository import (
    CREATION_KEY_INDEX_NAME,
    INDEX_NAME,
    LIST_PROJECTION,
    LIST_SORT,
    DatasetRepository,
)

OWNER = "owner-a"
SECRET = "mongodb://user:hunter2@db.example/secret"
NOW = datetime(2026, 1, 2, 3, 4, 5, 6000, tzinfo=timezone.utc)


def collection(acknowledged=True):
    coll = mock.MagicMock(name="collection")
    coll.write_concern.acknowledged = acknowledged
    return coll


def document(revision=1) -> dict:
    content = dataset_model.empty_content()
    content["citation"]["fields"] = [{"path": "dataset_title", "value": "Title"}]
    content["people"]["items"] = [{"object_id": "ID001", "affiliations": [{"name": "X"}]}]
    content["people"]["next_seq"] = 2
    doc = dataset_model.new_dataset(owner_id=OWNER, content=content, now=NOW)
    doc["revision"] = revision
    return doc


def candidate_for(current: dict) -> dict:
    candidate = copy.deepcopy(current)
    candidate["content"]["citation"]["fields"] = [{"path": "dataset_title", "value": "New"}]
    candidate["summary"] = {"title": "New"}
    candidate["updated_at"] = datetime(2026, 2, 1, tzinfo=timezone.utc)
    candidate["revision"] = current["revision"] + 1
    return candidate


class FailingCursor:
    def __iter__(self):
        raise PyMongoError(SECRET)


def write_calls(coll) -> list:
    names = ("insert_one", "find_one_and_update", "delete_one", "update_one", "replace_one",
             "update_many", "delete_many", "insert_many")
    return [name for name in names if getattr(coll, name).called]


class Construction(unittest.TestCase):
    def test_constructor_performs_no_database_calls(self):
        coll = collection()
        DatasetRepository(coll)
        self.assertEqual(coll.method_calls, [])

    def test_unacknowledged_writes_are_rejected(self):
        with self.assertRaises(DatasetStorageError):
            DatasetRepository(collection(acknowledged=False))

    def test_indexes_only_on_explicit_request(self):
        coll = collection()
        repo = DatasetRepository(coll)
        coll.find_one.return_value = document()
        coll.find.return_value = []
        coll.delete_one.return_value.deleted_count = 1
        repo.create(document())
        repo.get_owned(dataset_id=ObjectId(), owner_id=OWNER)
        repo.list_owned(owner_id=OWNER)
        repo.delete_owned(dataset_id=ObjectId(), owner_id=OWNER, expected_revision=1)
        coll.create_index.assert_not_called()

        repo.ensure_indexes()
        coll.create_index.assert_has_calls(
            [
                mock.call(
                    [("owner_id", 1), ("updated_at", -1), ("_id", -1)],
                    name=INDEX_NAME,
                ),
                mock.call(
                    [("owner_id", 1), ("creation_key", 1)],
                    name=CREATION_KEY_INDEX_NAME,
                    unique=True,
                    partialFilterExpression={"creation_key": {"$type": "string"}},
                ),
            ]
        )
        self.assertEqual(coll.create_index.call_count, 2)


class CreateAndRead(unittest.TestCase):
    def test_create_inserts_the_envelope_unchanged_and_detached(self):
        coll = collection()
        doc = document()
        before = copy.deepcopy(doc)
        stored = DatasetRepository(coll).create(doc)

        self.assertEqual(doc, before)
        coll.insert_one.assert_called_once()
        inserted = coll.insert_one.call_args.args[0]
        self.assertEqual(inserted, before)
        self.assertIsNot(inserted, doc)
        self.assertEqual(stored, before)
        self.assertIsNot(stored, doc)
        stored["content"]["people"]["items"][0]["affiliations"][0]["name"] = "changed"
        self.assertEqual(doc, before)
        self.assertNotIn("upsert", coll.insert_one.call_args.kwargs)

    def test_open_filters_by_id_and_owner(self):
        coll = collection()
        coll.find_one.return_value = None
        dataset_id = ObjectId()
        self.assertIsNone(DatasetRepository(coll).get_owned(dataset_id=dataset_id, owner_id=OWNER))
        coll.find_one.assert_called_once_with({"_id": dataset_id, "owner_id": OWNER})

    def test_list_projects_sorts_and_limits(self):
        coll = collection()
        rows = [{"_id": ObjectId(), "revision": 1}]
        coll.find.return_value = iter(rows)
        result = DatasetRepository(coll).list_owned(owner_id=OWNER, limit=7)
        self.assertEqual(result, rows)
        coll.find.assert_called_once_with(
            {"owner_id": OWNER}, LIST_PROJECTION, sort=LIST_SORT, limit=7
        )
        self.assertEqual(
            LIST_PROJECTION,
            {"_id": 1, "revision": 1, "created_at": 1, "updated_at": 1,
             "summary": 1, "import_source": 1},
        )
        self.assertNotIn("content", LIST_PROJECTION)
        self.assertEqual(LIST_SORT, [("updated_at", -1), ("_id", -1)])


class Save(unittest.TestCase):
    def test_save_filters_on_owner_and_revision_and_increments(self):
        coll = collection()
        current = document(revision=3)
        candidate = candidate_for(current)
        before = copy.deepcopy(candidate)
        saved = {**copy.deepcopy(candidate), "revision": 4}
        coll.find_one_and_update.return_value = saved

        result = DatasetRepository(coll).save_owned(candidate, expected_revision=3)

        self.assertIs(result, saved)  # the document from this exact update
        self.assertEqual(candidate, before)
        coll.find_one.assert_not_called()  # no separate read on success
        args, kwargs = coll.find_one_and_update.call_args
        self.assertEqual(
            args[0], {"_id": candidate["_id"], "owner_id": OWNER, "revision": 3}
        )
        self.assertEqual(
            args[1],
            {
                "$set": {
                    "content": candidate["content"],
                    "summary": {"title": "New"},
                    "updated_at": candidate["updated_at"],
                },
                "$inc": {"revision": 1},
            },
        )
        self.assertEqual(kwargs, {"return_document": ReturnDocument.AFTER, "upsert": False})
        self.assertIsNot(args[1]["$set"]["content"], candidate["content"])

    def test_save_never_touches_immutable_fields(self):
        coll = collection()
        candidate = candidate_for(document(revision=1))
        coll.find_one_and_update.return_value = candidate
        DatasetRepository(coll).save_owned(candidate, expected_revision=1)
        update = coll.find_one_and_update.call_args.args[1]
        self.assertEqual(set(update), {"$set", "$inc"})
        self.assertEqual(set(update["$set"]), {"content", "summary", "updated_at"})
        self.assertEqual(update["$inc"], {"revision": 1})

    def test_candidate_revision_must_be_one_past_expected(self):
        coll = collection()
        candidate = candidate_for(document(revision=1))
        candidate["revision"] = 5
        with self.assertRaises(dataset_model.DatasetValidationError):
            DatasetRepository(coll).save_owned(candidate, expected_revision=1)
        self.assertEqual(write_calls(coll), [])


class UnmatchedWrites(unittest.TestCase):
    def check(self, operation, owned, expected_error):
        coll = collection()
        coll.find_one_and_update.return_value = None
        coll.delete_one.return_value.deleted_count = 0
        coll.find_one.return_value = owned
        repo = DatasetRepository(coll)
        candidate = candidate_for(document(revision=2))
        if operation == "save":
            target = candidate["_id"]
            call = lambda: repo.save_owned(candidate, expected_revision=2)  # noqa: E731
        else:
            target = ObjectId()
            call = lambda: repo.delete_owned(  # noqa: E731
                dataset_id=target, owner_id=OWNER, expected_revision=2
            )
        with self.assertRaises(expected_error):
            call()
        # One owner-scoped, _id-only diagnostic lookup; never an id-only query.
        coll.find_one.assert_called_once_with({"_id": target, "owner_id": OWNER}, {"_id": 1})
        # Exactly the one original write; nothing retried or overwritten.
        self.assertEqual(coll.find_one_and_update.call_count, 1 if operation == "save" else 0)
        self.assertEqual(coll.delete_one.call_count, 1 if operation == "delete" else 0)
        self.assertEqual(sorted(write_calls(coll)),
                         ["find_one_and_update"] if operation == "save" else ["delete_one"])

    def test_owned_record_at_another_revision_is_a_conflict(self):
        for operation in ("save", "delete"):
            with self.subTest(operation=operation):
                self.check(operation, {"_id": ObjectId()}, DatasetRevisionConflictError)

    def test_missing_or_unowned_record_is_not_found(self):
        for operation in ("save", "delete"):
            with self.subTest(operation=operation):
                self.check(operation, None, DatasetNotFoundError)


class Delete(unittest.TestCase):
    def test_delete_filters_on_owner_and_revision(self):
        coll = collection()
        coll.delete_one.return_value.deleted_count = 1
        dataset_id = ObjectId()
        DatasetRepository(coll).delete_owned(
            dataset_id=dataset_id, owner_id=OWNER, expected_revision=4
        )
        coll.delete_one.assert_called_once_with(
            {"_id": dataset_id, "owner_id": OWNER, "revision": 4}
        )
        coll.find_one.assert_not_called()


class StorageFailures(unittest.TestCase):
    def assert_safe(self, error):
        self.assertIsInstance(error, DatasetStorageError)
        self.assertNotIn("hunter2", str(error))
        self.assertNotIn("mongodb://", str(error))
        self.assertIsNone(error.__cause__)
        self.assertTrue(error.__suppress_context__)

    def test_driver_failures_become_safe_storage_errors(self):
        dataset_id = ObjectId()
        cases = {
            "insert_one": lambda r: r.create(document()),
            "find_one": lambda r: r.get_owned(dataset_id=dataset_id, owner_id=OWNER),
            "find": lambda r: r.list_owned(owner_id=OWNER),
            "find_one_and_update": lambda r: r.save_owned(
                candidate_for(document()), expected_revision=1
            ),
            "delete_one": lambda r: r.delete_owned(
                dataset_id=dataset_id, owner_id=OWNER, expected_revision=1
            ),
            "create_index": lambda r: r.ensure_indexes(),
        }
        for method, call in cases.items():
            with self.subTest(method=method):
                coll = collection()
                getattr(coll, method).side_effect = PyMongoError(SECRET)
                with self.assertRaises(DatasetStorageError) as caught:
                    call(DatasetRepository(coll))
                self.assert_safe(caught.exception)

    def test_failure_while_iterating_list_results(self):
        coll = collection()
        coll.find.return_value = FailingCursor()
        with self.assertRaises(DatasetStorageError) as caught:
            DatasetRepository(coll).list_owned(owner_id=OWNER)
        self.assert_safe(caught.exception)

    def test_failure_during_unmatched_classification(self):
        coll = collection()
        coll.delete_one.return_value.deleted_count = 0
        coll.find_one.side_effect = PyMongoError(SECRET)
        with self.assertRaises(DatasetStorageError) as caught:
            DatasetRepository(coll).delete_owned(
                dataset_id=ObjectId(), owner_id=OWNER, expected_revision=1
            )
        self.assert_safe(caught.exception)

    def test_create_failure_leaves_input_unchanged(self):
        coll = collection()
        coll.insert_one.side_effect = PyMongoError(SECRET)
        doc = document()
        before = copy.deepcopy(doc)
        with self.assertRaises(DatasetStorageError):
            DatasetRepository(coll).create(doc)
        self.assertEqual(doc, before)

    def test_programming_errors_are_not_disguised(self):
        coll = collection()
        coll.find_one.side_effect = TypeError("bug")
        with self.assertRaises(TypeError):
            DatasetRepository(coll).get_owned(dataset_id=ObjectId(), owner_id=OWNER)


if __name__ == "__main__":
    unittest.main()

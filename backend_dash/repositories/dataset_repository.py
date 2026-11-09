"""MongoDB queries for stored dataset documents.

The repository receives an existing PyMongo collection and already-validated
documents and arguments from `backend_dash.services.dataset_service`. It owns
the queries, the owner and revision filters, and the safe translation of
PyMongo failures. It creates no client, loads no configuration and closes
nothing it was given.

Every read and write is scoped by BOTH `_id` and `owner_id`; nothing ever
queries by id alone, so another owner's dataset is indistinguishable from a
missing one. Save and Delete also filter on the expected revision, so a
concurrent change is a conflict rather than an overwrite. There are no
upserts, replacements or retries.
"""

from __future__ import annotations

import copy
from contextlib import contextmanager

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError

from backend_dash.errors import (
    DatasetCreationKeyExistsError,
    DatasetNotFoundError,
    DatasetRevisionConflictError,
    DatasetStorageError,
)
from backend_dash.models import dataset as dataset_model

INDEX_NAME = "datasets_owner_updated_id"
CREATION_KEY_INDEX_NAME = "unique_dataset_creation_key"

LIST_PROJECTION = {
    "_id": 1,
    "revision": 1,
    "created_at": 1,
    "updated_at": 1,
    "summary": 1,
    "import_source": 1,
}
LIST_SORT = [("updated_at", -1), ("_id", -1)]


@contextmanager
def _storage_errors(message: str):
    """PyMongoError -> DatasetStorageError with a fixed message, chain suppressed."""
    try:
        yield
    except PyMongoError:
        raise DatasetStorageError(message) from None


def _is_creation_key_duplicate(exc: DuplicateKeyError, document: dict) -> bool:
    """True when a duplicate-key failure is on the creation-key index."""
    if "creation_key" not in document:
        return False
    details = exc.details
    if not isinstance(details, dict):
        return True
    for field in ("keyPattern", "keyValue"):
        part = details.get(field)
        if isinstance(part, dict):
            return "creation_key" in part
    message = str(details.get("errmsg", ""))
    if CREATION_KEY_INDEX_NAME in message or "creation_key" in message:
        return True
    return "index:" not in message


class DatasetRepository:
    def __init__(self, collection):
        # Reading the configured write concern is local; no server round trip.
        if not collection.write_concern.acknowledged:
            raise DatasetStorageError("the dataset collection must use acknowledged writes")
        self._collection = collection

    def ensure_indexes(self) -> None:
        """Create the owner listing index. Called explicitly at startup only."""
        with _storage_errors("could not create the dataset index"):
            self._collection.create_index(
                [("owner_id", 1), ("updated_at", -1), ("_id", -1)],
                name=INDEX_NAME,
            )
            self._collection.create_index(
                [("owner_id", 1), ("creation_key", 1)],
                name=CREATION_KEY_INDEX_NAME,
                unique=True,
                partialFilterExpression={"creation_key": {"$type": "string"}},
            )

    def create(self, document: dict) -> dict:
        """Insert a validated new document as-is; never upserts or re-ids.

        A duplicate owner + creation key raises DatasetCreationKeyExistsError.
        """
        stored = copy.deepcopy(document)
        with _storage_errors("could not create the dataset"):
            try:
                self._collection.insert_one(stored)
            except DuplicateKeyError as exc:
                if _is_creation_key_duplicate(exc, document):
                    raise DatasetCreationKeyExistsError(
                        "a dataset with this creation key already exists"
                    ) from None
                raise
        return copy.deepcopy(document)

    def find_by_creation_key(self, *, owner_id: str, creation_key: str) -> dict | None:
        """The owner's record created with `creation_key`, if any."""
        with _storage_errors("could not confirm the dataset state"):
            return self._collection.find_one(
                {"owner_id": owner_id, "creation_key": creation_key}
            )

    def get_owned(self, *, dataset_id: ObjectId, owner_id: str) -> dict | None:
        with _storage_errors("could not open the dataset"):
            return self._collection.find_one({"_id": dataset_id, "owner_id": owner_id})

    def list_owned(self, *, owner_id: str, limit: int = 50) -> list[dict]:
        """Projected summaries (no content), newest first, at most `limit`."""
        with _storage_errors("could not list datasets"):
            cursor = self._collection.find(
                {"owner_id": owner_id},
                LIST_PROJECTION,
                sort=LIST_SORT,
                limit=limit,
            )
            # Materialized inside the guard: iteration can fail too.
            return list(cursor)

    def save_owned(self, candidate: dict, *, expected_revision: int) -> dict:
        """Write a validated next version if the stored one is still at
        `expected_revision`, and return the document from that same update.

        Only content, summary and updated_at are set; revision is advanced by
        `$inc`, never written from the candidate. creation_key is immutable
        and is never set here.
        """
        if candidate["revision"] != expected_revision + 1:
            raise dataset_model.DatasetValidationError(
                "revision", "candidate must be exactly one past expected_revision"
            )
        dataset_id = candidate["_id"]
        owner_id = candidate["owner_id"]
        with _storage_errors("could not save the dataset"):
            updated = self._collection.find_one_and_update(
                {"_id": dataset_id, "owner_id": owner_id, "revision": expected_revision},
                {
                    "$set": {
                        "content": copy.deepcopy(candidate["content"]),
                        "summary": copy.deepcopy(candidate["summary"]),
                        "updated_at": candidate["updated_at"],
                    },
                    "$inc": {"revision": 1},
                },
                return_document=ReturnDocument.AFTER,
                upsert=False,
            )
        if updated is None:
            self._raise_unmatched(dataset_id, owner_id)
        return updated

    def delete_owned(self, *, dataset_id: ObjectId, owner_id: str, expected_revision: int) -> None:
        with _storage_errors("could not delete the dataset"):
            result = self._collection.delete_one(
                {"_id": dataset_id, "owner_id": owner_id, "revision": expected_revision}
            )
        if result.deleted_count != 1:
            self._raise_unmatched(dataset_id, owner_id)

    def _raise_unmatched(self, dataset_id: ObjectId, owner_id: str):
        """Classify a write that matched nothing. Diagnostic read only.

        The lookup is owner-scoped, so another owner's dataset reads as not
        found. It may observe a later state than the write did; it never
        triggers another write.
        """
        with _storage_errors("could not confirm the dataset state"):
            owned = self._collection.find_one(
                {"_id": dataset_id, "owner_id": owner_id},
                {"_id": 1},
            )
        if owned is not None:
            raise DatasetRevisionConflictError("the dataset was changed by another save")
        raise DatasetNotFoundError("dataset not found")

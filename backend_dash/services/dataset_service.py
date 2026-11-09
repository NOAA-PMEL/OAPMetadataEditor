"""Dataset persistence workflows: create, open, list, save and delete.

The owner is passed in explicitly by a trusted server-side caller; this module
does not authenticate and never infers an owner from a snapshot, a browser
store, the environment or a global. Every operation is scoped to that owner.

Only the COMMITTED snapshot the caller supplies is persisted, through
`dataset_codec`; drafts are never read, merged, committed or cleared here.
Document structure, validation and title derivation come from
`backend_dash.models.dataset`; queries and storage errors from
`DatasetRepository`. Caller input is never mutated and results never alias
stored or internal data.

Results (Create, Open, Save):

    {"dataset_id": str, "revision": int, "created_at": datetime,
     "updated_at": datetime, "summary": {...}, "import_source": {...},
     "snapshot": <ten committed store payloads>}

Create additionally returns `recovered`: True when an earlier attempt with the
same creation key had already stored the record; the caller decides whether that
content is acceptable.

List returns the same fields without "snapshot".
"""

from __future__ import annotations

import copy
from datetime import datetime, timezone

from bson import ObjectId

from backend_dash.domain import dataset_codec
from backend_dash.errors import (
    DatasetCreationKeyExistsError,
    DatasetNotFoundError,
    DatasetRevisionConflictError,
    DatasetStorageError,
)
from backend_dash.models import dataset as dataset_model
from backend_dash.repositories.dataset_repository import DatasetRepository

MAX_LIST_LIMIT = 100
DEFAULT_LIST_LIMIT = 50
_INT64_MAX = 2**63 - 1
_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


def _utc_now() -> datetime:
    """Now, in UTC, truncated to the millisecond precision BSON stores."""
    instant = datetime.now(timezone.utc)
    return instant.replace(microsecond=(instant.microsecond // 1000) * 1000)


def _invalid(path: str, problem: str):
    raise dataset_model.DatasetValidationError(path, problem)


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _owner(owner_id) -> str:
    # Checked, never trimmed or rewritten: the identity is used exactly as given.
    if not isinstance(owner_id, str) or not owner_id.strip():
        _invalid("owner_id", "must be a nonblank string")
    return owner_id


def _dataset_id(dataset_id) -> ObjectId:
    if isinstance(dataset_id, ObjectId):
        return dataset_id
    if (
        isinstance(dataset_id, str)
        and len(dataset_id) == 24
        and set(dataset_id) <= _HEX_DIGITS
    ):
        return ObjectId(dataset_id)
    _invalid("dataset_id", "must be a 24-character hexadecimal ObjectId")


def _revision(expected_revision) -> int:
    if not _is_int(expected_revision) or not 1 <= expected_revision <= _INT64_MAX:
        _invalid("expected_revision", "must be a positive integer")
    return expected_revision


def _limit(limit) -> int:
    if not _is_int(limit) or not 1 <= limit <= MAX_LIST_LIMIT:
        _invalid("limit", f"must be an integer from 1 through {MAX_LIST_LIMIT}")
    return limit


def _metadata_result(document: dict) -> dict:
    return {
        "dataset_id": str(document["_id"]),
        "revision": document["revision"],
        "created_at": document["created_at"],
        "updated_at": document["updated_at"],
        "summary": copy.deepcopy(document["summary"]),
        "import_source": copy.deepcopy(document["import_source"]),
    }


def _full_result(document: dict) -> dict:
    result = _metadata_result(document)
    result["snapshot"] = dataset_codec.decode_content(document["content"])
    return result


class DatasetService:
    def __init__(self, repository: DatasetRepository):
        self._repository = repository

    def create(
        self,
        *,
        owner_id: str,
        snapshot: dict,
        import_source: dict | None = None,
        creation_key: str | None = None,
    ) -> dict:
        """Store a new dataset (revision 1) from a committed snapshot.

        Any id or owner present in the snapshot is ignored: the codec reads
        only committed metadata, and the envelope comes from `new_dataset`.

        With a `creation_key` (32 lowercase hex characters) the create is
        idempotent per owner: if a record with the same owner and key already
        exists, that stored record is returned with `recovered` True and
        nothing is written. The caller decides whether its content is
        acceptable. Without a key `recovered` is always False.
        """
        owner_id = _owner(owner_id)
        if creation_key is not None:
            dataset_model.validate_creation_key(creation_key)
        content = dataset_codec.encode_committed(snapshot)
        document = dataset_model.new_dataset(
            owner_id=owner_id,
            content=content,
            import_source=import_source,
            now=_utc_now(),
            creation_key=creation_key,
        )
        try:
            created = self._repository.create(document)
        except DatasetCreationKeyExistsError:
            existing = self._repository.find_by_creation_key(
                owner_id=owner_id, creation_key=creation_key
            )
            if existing is None:
                raise DatasetStorageError("could not confirm the dataset was stored") from None
            dataset_model.validate_dataset(existing)
            result = _full_result(existing)
            result["recovered"] = True
            return result
        result = _full_result(created)
        result["recovered"] = False
        return result

    def open(self, *, owner_id: str, dataset_id: str | ObjectId) -> dict:
        document = self._repository.get_owned(
            dataset_id=_dataset_id(dataset_id), owner_id=_owner(owner_id)
        )
        if document is None:
            raise DatasetNotFoundError("dataset not found")
        # Unsupported stored versions are rejected here, never migrated.
        dataset_model.validate_dataset(document)
        return _full_result(document)

    def list_mine(self, *, owner_id: str, limit: int = DEFAULT_LIST_LIMIT) -> list[dict]:
        documents = self._repository.list_owned(owner_id=_owner(owner_id), limit=_limit(limit))
        return [_metadata_result(document) for document in documents]

    def save(
        self,
        *,
        owner_id: str,
        dataset_id: str | ObjectId,
        expected_revision: int,
        snapshot: dict,
    ) -> dict:
        """Replace the committed content of an owned dataset at `expected_revision`.

        Only content, the derived summary title, updated_at and revision
        change; id, owner, creation time, schema version, profile and import
        source are carried over unchanged. A stale revision is a conflict, a
        missing dataset is never recreated, and nothing is retried.
        """
        owner_id = _owner(owner_id)
        object_id = _dataset_id(dataset_id)
        expected_revision = _revision(expected_revision)

        current = self._repository.get_owned(dataset_id=object_id, owner_id=owner_id)
        if current is None:
            raise DatasetNotFoundError("dataset not found")
        dataset_model.validate_dataset(current)
        if current["revision"] != expected_revision:
            raise DatasetRevisionConflictError("the dataset was changed by another save")

        candidate = copy.deepcopy(current)
        candidate["content"] = dataset_codec.encode_committed(snapshot)
        candidate["summary"] = {"title": dataset_model.derive_title(candidate["content"])}
        candidate["updated_at"] = _utc_now()
        candidate["revision"] = expected_revision + 1
        dataset_model.validate_dataset(candidate)

        # The repository's revision filter still guards the read-to-write gap.
        saved = self._repository.save_owned(candidate, expected_revision=expected_revision)
        return _full_result(saved)

    def delete(self, *, owner_id: str, dataset_id: str | ObjectId, expected_revision: int) -> None:
        self._repository.delete_owned(
            dataset_id=_dataset_id(dataset_id),
            owner_id=_owner(owner_id),
            expected_revision=_revision(expected_revision),
        )

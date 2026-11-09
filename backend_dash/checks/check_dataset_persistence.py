"""Explicit live persistence check against the configured MongoDB.

Run manually, from the repository root:

    python -m backend_dash.checks.check_dataset_persistence --run-live

Without `--run-live` it does nothing. Importing it does nothing. It is not a
unit test and is not collected by unittest discovery.

It exercises the real stack (`start_backend` -> DatasetService -> repository)
with two fresh synthetic owner ids generated for this invocation only:
create, list, reconnect + reopen, save, stale save/delete, owner isolation and
deletion. This checks persistence and stale-write handling; it is not a
concurrent-load test.

Afterwards it removes every record still owned by this invocation's owner A,
through the service's owner-scoped listing and revision-checked deletion only,
and confirms the removal. Nothing else is touched. Output is step labels and a
final result; no documents, values, credentials or raw driver errors.
"""

from __future__ import annotations

import argparse
import copy
import sys
import uuid

from bson import ObjectId

from backend_dash.database import DatabaseConfigError, DatabaseConnectionError
from backend_dash.domain import dataset_codec
from backend_dash.errors import DatasetError, DatasetNotFoundError, DatasetRevisionConflictError
from backend_dash.models import dataset as dataset_model
from backend_dash.runtime import start_backend

_KNOWN_ERRORS = (
    DatabaseConfigError,
    DatabaseConnectionError,
    DatasetError,
    dataset_model.DatasetValidationError,
)


class CheckFailure(Exception):
    """A live check expectation was not met. The message is a step label only."""


def _expect(condition: bool, label: str) -> None:
    if not condition:
        raise CheckFailure(label)


def _expect_error(error_cls, label: str, call) -> None:
    try:
        call()
    except error_cls:
        return
    except DatasetError as exc:
        raise CheckFailure(f"{label} (got {type(exc).__name__})") from None
    raise CheckFailure(f"{label} (no error raised)")


def _step(label: str) -> None:
    print(f"- {label}")


def synthetic_snapshot(title: str) -> dict:
    """A committed snapshot built from the model's empty content.

    Every variable has both buckets and every row group a counter, so neither
    codec normalization applies and a round trip must be exact.
    """
    snapshot = dataset_codec.decode_content(dataset_model.empty_content())
    snapshot["citation"].update({
        "dataset_title": title,
        "synthetic_false": False,
        "synthetic_zero": 0,
        "synthetic_blank": "",
        "synthetic_none": None,
        "synthetic_list": ["alpha", "beta"],
        "publications.4.description": "synthetic",
    })
    snapshot["citation_arrays"]["publications"] = {"row_ids": [4, 1], "next_seq": 8}
    snapshot["variables"] = {
        "variables": [{"instance_id": "v1", "xsi_type": "DIC"}],
        "next_seq": 2,
    }
    snapshot["variable_values"]["v1"] = {"units": "umol/kg"}
    snapshot["variable_arrays"]["v1"] = {}
    snapshot["provenance"] = {
        "archival_info": '<archival_info primary="true"><synthetic/></archival_info>',
        "definitions": [],
    }
    return snapshot


def _listed_ids(service, owner_id: str) -> set[str]:
    return {item["dataset_id"] for item in service.list_mine(owner_id=owner_id, limit=100)}


def _run_checks(owner_a: str, owner_b: str) -> None:
    import_source = {"type": "manual", "value": None}
    original = synthetic_snapshot("Synthetic persistence check")

    runtime = start_backend()
    try:
        service = runtime.dataset_service
        _step("create as owner A")
        created = service.create(
            owner_id=owner_a, snapshot=copy.deepcopy(original), import_source=import_source
        )
        dataset_id = created["dataset_id"]
        _expect(isinstance(dataset_id, str) and ObjectId.is_valid(dataset_id), "create: dataset id")
        _expect(created["revision"] == 1, "create: revision 1")
        _expect(created["snapshot"] == original, "create: committed snapshot")
        _expect(created["summary"] == {"title": "Synthetic persistence check"}, "create: summary")

        _step("list as owner A and owner B")
        _expect(dataset_id in _listed_ids(service, owner_a), "list: owner A sees the dataset")
        _expect(dataset_id not in _listed_ids(service, owner_b), "list: owner B does not")
    finally:
        runtime.close()

    _step("reconnect and reopen")
    runtime = start_backend()
    try:
        service = runtime.dataset_service
        reopened = service.open(owner_id=owner_a, dataset_id=dataset_id)
        _expect(reopened["snapshot"] == original, "reopen: complete committed snapshot")
        for key in ("dataset_id", "revision", "created_at", "updated_at", "summary",
                    "import_source"):
            _expect(reopened[key] == created[key], f"reopen: {key} preserved")

        _step("save at revision 1")
        changed = copy.deepcopy(original)
        changed["citation"]["dataset_title"] = "Synthetic persistence check (saved)"
        saved = service.save(
            owner_id=owner_a, dataset_id=dataset_id, expected_revision=1, snapshot=changed
        )
        _expect(saved["revision"] == 2, "save: revision 2")
        _expect(saved["summary"] == {"title": "Synthetic persistence check (saved)"},
                "save: derived title")
        _expect(saved["snapshot"] == changed, "save: committed snapshot")
        for key in ("dataset_id", "created_at", "import_source"):
            _expect(saved[key] == created[key], f"save: {key} preserved")

        _step("stale save and stale delete")
        _expect_error(
            DatasetRevisionConflictError,
            "stale save rejected",
            lambda: service.save(
                owner_id=owner_a, dataset_id=dataset_id, expected_revision=1, snapshot=original
            ),
        )
        _expect_error(
            DatasetRevisionConflictError,
            "stale delete rejected",
            lambda: service.delete(owner_id=owner_a, dataset_id=dataset_id, expected_revision=1),
        )
        current = service.open(owner_id=owner_a, dataset_id=dataset_id)
        _expect(current == saved, "stale operations left revision 2 unchanged")

        _step("owner B cannot open, save or delete")
        unavailable = str(ObjectId())
        _expect_error(
            DatasetNotFoundError,
            "unavailable dataset is not found",
            lambda: service.open(owner_id=owner_a, dataset_id=unavailable),
        )
        _expect_error(
            DatasetNotFoundError,
            "owner B open rejected",
            lambda: service.open(owner_id=owner_b, dataset_id=dataset_id),
        )
        _expect_error(
            DatasetNotFoundError,
            "owner B save rejected",
            lambda: service.save(
                owner_id=owner_b, dataset_id=dataset_id, expected_revision=2, snapshot=original
            ),
        )
        _expect_error(
            DatasetNotFoundError,
            "owner B delete rejected",
            lambda: service.delete(owner_id=owner_b, dataset_id=dataset_id, expected_revision=2),
        )
        current = service.open(owner_id=owner_a, dataset_id=dataset_id)
        _expect(current == saved, "owner B attempts left the dataset unchanged")

        _step("delete as owner A at revision 2")
        service.delete(owner_id=owner_a, dataset_id=dataset_id, expected_revision=2)
        _expect_error(
            DatasetNotFoundError,
            "deleted dataset is not found",
            lambda: service.open(owner_id=owner_a, dataset_id=dataset_id),
        )
        _expect(dataset_id not in _listed_ids(service, owner_a), "deleted dataset not listed")
    finally:
        runtime.close()


def _cleanup(owner_a: str) -> bool:
    """Remove every record still owned by this invocation's owner A, then
    confirm none remain. Owner-scoped, revision-checked deletes only."""
    _step("cleanup of this invocation's synthetic records")
    try:
        runtime = start_backend()
    except _KNOWN_ERRORS:
        return False
    try:
        service = runtime.dataset_service
        for item in service.list_mine(owner_id=owner_a, limit=100):
            service.delete(
                owner_id=owner_a,
                dataset_id=item["dataset_id"],
                expected_revision=item["revision"],
            )
        return not _listed_ids(service, owner_a)
    except _KNOWN_ERRORS:
        return False
    finally:
        runtime.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Live dataset persistence check against the configured MongoDB."
    )
    parser.add_argument(
        "--run-live",
        action="store_true",
        help="required: actually connect and write synthetic records",
    )
    args = parser.parse_args(argv)
    if not args.run_live:
        print("Nothing run. Pass --run-live to perform the live persistence check.")
        return 2

    token = uuid.uuid4().hex
    owner_a = f"persistence-check-a-{token}"
    owner_b = f"persistence-check-b-{token}"

    failure = None
    try:
        _run_checks(owner_a, owner_b)
    except CheckFailure as exc:
        failure = f"check failed: {exc}"
    except _KNOWN_ERRORS as exc:
        failure = f"{type(exc).__name__}: {exc}"
    finally:
        # Runs even for an unexpected error, which then still propagates.
        cleaned = _cleanup(owner_a)

    if not cleaned:
        print("FAILED: cleanup of synthetic records could not be confirmed", file=sys.stderr)
        if failure:
            print(f"FAILED: {failure}", file=sys.stderr)
        return 1
    if failure:
        print(f"FAILED: {failure}", file=sys.stderr)
        return 1
    print("SUCCESS: dataset persistence check passed and synthetic records were removed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

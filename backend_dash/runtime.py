"""Process-local backend resources for the running application.

`start_backend()` connects through `backend_dash.database.connect_database`,
builds the dataset repository on the `datasets` collection, creates its index
and wraps it in a `DatasetService`. The returned `BackendRuntime` owns the one
MongoClient for the life of the process; `close()` releases it at shutdown,
never per request.

The runtime holds infrastructure only. It must never hold a current user, an
active dataset or a browser draft: the owner and the dataset are passed to the
service on every call by its trusted server-side caller.

Importing this module loads no configuration, creates no client and performs
no database activity.
"""

from __future__ import annotations

import sys

from backend_dash.database import connect_database
from backend_dash.repositories.dataset_repository import DatasetRepository
from backend_dash.services.dataset_service import DatasetService

DATASETS_COLLECTION = "datasets"


class BackendRuntime:
    """The started backend: a dataset service and the client it depends on."""

    def __init__(self, client, dataset_service: DatasetService):
        self._client = client
        self.dataset_service = dataset_service

    def close(self) -> None:
        """Close the owned client. Safe to call more than once."""
        client, self._client = self._client, None
        if client is not None:
            client.close()


def _close_after_failure(client) -> None:
    # Best effort: a cleanup failure must never replace the startup failure.
    try:
        client.close()
    except Exception:
        print("SDIS backend: the database client could not be closed cleanly", file=sys.stderr)


def start_backend() -> BackendRuntime:
    """Connect, initialize indexes and return a ready runtime.

    Raises the connection helper's configuration/connection errors or the
    repository's storage errors unchanged. If anything fails after the client
    exists, the client is closed before the original failure propagates.
    """
    client, database = connect_database()
    try:
        repository = DatasetRepository(database[DATASETS_COLLECTION])
        repository.ensure_indexes()
        service = DatasetService(repository)
        return BackendRuntime(client, service)
    except BaseException:
        _close_after_failure(client)
        raise

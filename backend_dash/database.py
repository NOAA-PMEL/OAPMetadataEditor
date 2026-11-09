"""MongoDB connection helper and standalone connectivity check.

Configuration comes from the repository-root `.env` (never committed):

    MONGODB_URI=<connection string>
    MONGODB_DB=<database name>

Nothing happens at import time: the environment is loaded, and a client is
created and pinged, only when `connect_database()` is called. There is no
fallback to localhost or a default database.

Connectivity check, from the repository root:

    python -m backend_dash.database

It pings the server only. It creates no database or collection and reads or
writes no records.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.database import Database
from pymongo.errors import ConfigurationError, PyMongoError

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
_TIMEOUT_MS = 5000


class DatabaseConfigError(RuntimeError):
    """A required setting is missing or the connection string is unusable."""


class DatabaseConnectionError(RuntimeError):
    """The MongoDB server could not be reached or did not answer the ping."""


def _setting(name: str) -> str:
    value = os.environ.get(name, "")
    if not value.strip():
        raise DatabaseConfigError(
            f"{name} is not set (expected in {ENV_PATH.name} or the environment)"
        )
    return value.strip()


def connect_database() -> tuple[MongoClient, Database]:
    """Connect, ping, and return (client, database).

    The caller owns the returned client and must close it. On any failure the
    client is closed and a concise error is raised; it never includes the
    connection string, credentials, or the driver's own message.
    """
    load_dotenv(dotenv_path=ENV_PATH, override=False)
    uri = _setting("MONGODB_URI")
    db_name = _setting("MONGODB_DB")

    client = None
    try:
        client = MongoClient(
            uri,
            serverSelectionTimeoutMS=_TIMEOUT_MS,
            connectTimeoutMS=_TIMEOUT_MS,
            tz_aware=True,
        )
        client.admin.command("ping")
        database = client[db_name]
    except ConfigurationError:
        _close_quietly(client)
        raise DatabaseConfigError(
            "MONGODB_URI or MONGODB_DB is not a valid MongoDB setting"
        ) from None
    except (PyMongoError, ValueError, TypeError) as exc:
        _close_quietly(client)
        raise DatabaseConnectionError(
            f"could not connect to MongoDB ({type(exc).__name__}); check the server, "
            "network access and credentials"
        ) from None
    except BaseException:
        _close_quietly(client)
        raise
    return client, database


def _close_quietly(client) -> None:
    if client is None:
        return
    try:
        client.close()
    except Exception:
        pass


def main() -> int:
    client = None
    try:
        client, _database = connect_database()
        print("MongoDB connection successful")
        return 0
    except (DatabaseConfigError, DatabaseConnectionError) as exc:
        print(f"MongoDB connection failed: {exc}", file=sys.stderr)
        return 1
    finally:
        _close_quietly(client)


if __name__ == "__main__":
    sys.exit(main())

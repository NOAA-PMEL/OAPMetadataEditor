"""Offline tests for backend startup and shutdown ownership.

Every dependency is patched where `backend_dash.runtime` looks it up; no client
is created and no configuration is loaded.

Run from the repository root:

    python -m unittest backend_dash.tests.test_runtime -v
"""

import unittest
from unittest import mock

from backend_dash import runtime
from backend_dash.database import DatabaseConnectionError
from backend_dash.errors import DatasetStorageError


class Patched:
    """Patch the connection helper, repository and service in runtime."""

    def __init__(self, test: unittest.TestCase):
        self.connect = self._patch(test, "connect_database")
        self.repository_cls = self._patch(test, "DatasetRepository")
        self.service_cls = self._patch(test, "DatasetService")
        self.client = mock.MagicMock(name="client")
        self.database = mock.MagicMock(name="database")
        self.connect.return_value = (self.client, self.database)

    @staticmethod
    def _patch(test: unittest.TestCase, name: str):
        patcher = mock.patch.object(runtime, name)
        started = patcher.start()
        test.addCleanup(patcher.stop)
        return started


class SuccessfulStartup(unittest.TestCase):
    def test_wires_the_existing_components_once(self):
        p = Patched(self)
        rt = runtime.start_backend()

        p.connect.assert_called_once_with()
        p.database.__getitem__.assert_called_once_with("datasets")
        p.repository_cls.assert_called_once_with(p.database.__getitem__.return_value)
        repository = p.repository_cls.return_value
        repository.ensure_indexes.assert_called_once_with()
        p.service_cls.assert_called_once_with(repository)
        self.assertIs(rt.dataset_service, p.service_cls.return_value)
        p.client.close.assert_not_called()

        rt.close()
        p.client.close.assert_called_once_with()

    def test_close_is_idempotent(self):
        p = Patched(self)
        rt = runtime.start_backend()
        rt.close()
        rt.close()
        self.assertEqual(p.client.close.call_count, 1)

    def test_separate_startups_own_separate_resources(self):
        p = Patched(self)
        clients = [mock.MagicMock(name="client1"), mock.MagicMock(name="client2")]
        p.connect.side_effect = [(clients[0], mock.MagicMock()), (clients[1], mock.MagicMock())]
        p.service_cls.side_effect = [mock.sentinel.service1, mock.sentinel.service2]

        first = runtime.start_backend()
        second = runtime.start_backend()

        self.assertIsNot(first, second)
        self.assertIs(first.dataset_service, mock.sentinel.service1)
        self.assertIs(second.dataset_service, mock.sentinel.service2)
        first.close()
        clients[0].close.assert_called_once_with()
        clients[1].close.assert_not_called()
        second.close()
        clients[1].close.assert_called_once_with()


class FailedStartup(unittest.TestCase):
    def assert_failure_closes_client(self, configure, error):
        p = Patched(self)
        configure(p)
        with self.assertRaises(type(error)) as caught:
            runtime.start_backend()
        self.assertIs(caught.exception, error)
        p.client.close.assert_called_once_with()
        return p

    def test_repository_construction_failure(self):
        error = DatasetStorageError("the dataset collection must use acknowledged writes")

        def configure(p):
            p.repository_cls.side_effect = error

        p = self.assert_failure_closes_client(configure, error)
        p.service_cls.assert_not_called()

    def test_index_failure(self):
        error = DatasetStorageError("could not create the dataset index")

        def configure(p):
            p.repository_cls.return_value.ensure_indexes.side_effect = error

        p = self.assert_failure_closes_client(configure, error)
        p.service_cls.assert_not_called()

    def test_service_construction_failure(self):
        error = RuntimeError("service failed")

        def configure(p):
            p.service_cls.side_effect = error

        self.assert_failure_closes_client(configure, error)

    def test_interrupt_during_startup_still_closes_client(self):
        error = KeyboardInterrupt()

        def configure(p):
            p.repository_cls.return_value.ensure_indexes.side_effect = error

        self.assert_failure_closes_client(configure, error)

    def test_cleanup_failure_does_not_replace_the_startup_failure(self):
        p = Patched(self)
        error = DatasetStorageError("could not create the dataset index")
        p.repository_cls.return_value.ensure_indexes.side_effect = error
        p.client.close.side_effect = RuntimeError("secret driver detail")
        with mock.patch("sys.stderr"):
            with self.assertRaises(DatasetStorageError) as caught:
                runtime.start_backend()
        self.assertIs(caught.exception, error)

    def test_connection_failure_builds_nothing(self):
        p = Patched(self)
        p.connect.side_effect = DatabaseConnectionError("could not connect to MongoDB")
        with self.assertRaises(DatabaseConnectionError):
            runtime.start_backend()
        p.repository_cls.assert_not_called()
        p.service_cls.assert_not_called()
        p.client.close.assert_not_called()


if __name__ == "__main__":
    unittest.main()

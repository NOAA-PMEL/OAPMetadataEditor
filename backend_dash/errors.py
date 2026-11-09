"""Shared application errors for dataset persistence.

Messages are short and fixed: they never include metadata, identities,
credentials, queries or raw driver text. Invalid arguments and malformed
documents use `backend_dash.models.dataset.DatasetValidationError` instead.
"""


class DatasetError(RuntimeError):
    """Base class for dataset persistence failures."""


class DatasetNotFoundError(DatasetError):
    """No dataset with that id is owned by the requesting owner.

    A missing dataset and another owner's dataset are deliberately
    indistinguishable.
    """


class DatasetRevisionConflictError(DatasetError):
    """The owned dataset is not at the expected revision."""


class DatasetCreationKeyExistsError(DatasetError):
    """An insert collided with a record of the same owner and creation key."""


class DatasetStorageError(DatasetError):
    """The storage operation could not be completed or confirmed.

    For a write this does not guarantee MongoDB was left unchanged: some
    network failures have an uncertain outcome.
    """

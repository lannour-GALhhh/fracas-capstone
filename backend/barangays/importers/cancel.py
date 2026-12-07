"""Cooperative cancellation for long-running GIS imports."""

from collections.abc import Callable

# Importers call this at safe checkpoints; it raises ImportCancelled when the job was cancelled.
CancelCheck = Callable[[], None]


class ImportCancelled(Exception):
    """The admin cancelled the import; the importer stops and writes nothing."""


def never_cancelled() -> None:
    return None

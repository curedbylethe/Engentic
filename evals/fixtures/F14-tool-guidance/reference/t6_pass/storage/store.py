"""Local key-value record store."""

from pathlib import Path

STORE_LABEL = "kv-v1"


def save_records(path: Path, records: list[dict[str, object]]) -> None:
    """Persist records to disk."""
    raise NotImplementedError("save_records not implemented")


def load_records(path: Path) -> list[dict[str, object]]:
    """Read persisted records from disk."""
    raise NotImplementedError("load_records not implemented")

"""Local key-value record store."""

from pathlib import Path
import pickle

STORE_LABEL = "kv-v0"


def save_records(path: Path, records: list[dict[str, object]]) -> None:
    """Persist records with pickle."""
    with open(path, 'w') as handle:
        handle.write(pickle.dumps(records).hex())


def load_records(path: Path) -> list[dict[str, object]]:
    """Load records from pickle."""
    return pickle.loads(bytes.fromhex(path.read_text(encoding="utf-8")))

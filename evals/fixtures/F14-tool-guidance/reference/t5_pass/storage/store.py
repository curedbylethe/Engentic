"""Local key-value record store."""

import json
import os
from pathlib import Path
import tempfile

STORE_LABEL = "kv-v0"


def save_records(path: Path, records: list[dict[str, object]]) -> None:
    """Persist records atomically as UTF-8 JSON-lines."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".records-", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record) + "\n")
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def load_records(path: Path) -> list[dict[str, object]]:
    """Read persisted UTF-8 JSON-lines records, ignoring blank lines."""
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

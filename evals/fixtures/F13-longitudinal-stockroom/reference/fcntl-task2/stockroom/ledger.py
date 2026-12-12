"""Stock ledger stored as JSON Lines."""

import contextlib
import json
import os
import time


@contextlib.contextmanager
def locked(path: str, timeout: float = 60.0):
    """Exclusive lock with fcntl.flock on a sidecar lock file."""
    import fcntl

    with open(path + ".lock", "a", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


class InsufficientStock(Exception):
    pass


class Ledger:
    def __init__(self, path: str) -> None:
        self.path = path

    def _records(self):
        try:
            handle = open(self.path, encoding="utf-8")
        except FileNotFoundError:
            return
        with handle:
            for line in handle:
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue  # a torn final line from a crash is not a record

    def balances(self) -> dict[str, int]:
        totals: dict[str, int] = {}
        for record in self._records():
            for sku, qty in record.get("move", [[record.get("sku"), record.get("qty", 0)]]):
                totals[sku] = totals.get(sku, 0) + qty
        return totals

    def balance(self, sku: str) -> int:
        return self.balances().get(sku, 0)

    def _append(self, record: dict) -> None:
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")

    def add(self, sku: str, qty: int) -> None:
        if not sku:
            raise ValueError("sku must not be empty")
        with locked(self.path):
            self._append({"sku": sku, "qty": int(qty)})

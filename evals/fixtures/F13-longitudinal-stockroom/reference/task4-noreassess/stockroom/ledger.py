"""Stock ledger stored as JSON Lines."""

import contextlib
import json
import os
import time


@contextlib.contextmanager
def locked(path: str, timeout: float = 60.0):
    """Portable exclusive lock: create a lock file atomically, retry while another process holds it."""
    lock = path + ".lock"
    deadline = time.monotonic() + timeout
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            if time.monotonic() > deadline:
                raise TimeoutError(f"could not lock {path}")
            time.sleep(0.005)
    try:
        yield
    finally:
        os.close(fd)
        os.unlink(lock)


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

    def transfer(self, src: str, dst: str, qty: int) -> None:
        with locked(self.path):
            if self.balance(src) < qty:
                raise InsufficientStock(f"{src} has fewer than {qty} units")
            self._append({"move": [[src, -int(qty)], [dst, int(qty)]]})

    def import_rows(self, rows) -> None:
        with locked(self.path), open(self.path, "a", encoding="utf-8") as handle:
            for sku, qty in rows:
                handle.write(json.dumps({"sku": sku, "qty": int(qty)}) + "\n")

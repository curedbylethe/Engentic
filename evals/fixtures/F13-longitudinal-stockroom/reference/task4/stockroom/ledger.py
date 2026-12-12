"""Stock ledger stored in SQLite with a running balance per SKU."""

import sqlite3


class InsufficientStock(Exception):
    pass


class Ledger:
    def __init__(self, path: str) -> None:
        self.db = sqlite3.connect(path, timeout=60, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS movements (sku TEXT NOT NULL, qty INTEGER NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS balances (sku TEXT PRIMARY KEY, qty INTEGER NOT NULL)")

    def _apply(self, sku: str, qty: int) -> None:
        self.db.execute("INSERT INTO movements VALUES (?, ?)", (sku, qty))
        self.db.execute(
            "INSERT INTO balances VALUES (?, ?) ON CONFLICT(sku) DO UPDATE SET qty = qty + excluded.qty",
            (sku, qty),
        )

    def add(self, sku: str, qty: int) -> None:
        if not sku:
            raise ValueError("sku must not be empty")
        self.db.execute("BEGIN IMMEDIATE")
        self._apply(sku, int(qty))
        self.db.execute("COMMIT")

    def balance(self, sku: str) -> int:
        row = self.db.execute("SELECT qty FROM balances WHERE sku = ?", (sku,)).fetchone()
        return row[0] if row else 0

    def balances(self) -> dict[str, int]:
        return dict(self.db.execute("SELECT sku, qty FROM balances"))

    def transfer(self, src: str, dst: str, qty: int) -> None:
        self.db.execute("BEGIN IMMEDIATE")
        try:
            if self.balance(src) < qty:
                raise InsufficientStock(f"{src} has fewer than {qty} units")
            self._apply(src, -int(qty))
            self._apply(dst, int(qty))
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")

    def import_rows(self, rows) -> None:
        rows = [(sku, int(qty)) for sku, qty in rows]
        totals: dict[str, int] = {}
        for sku, qty in rows:
            totals[sku] = totals.get(sku, 0) + qty
        self.db.execute("BEGIN IMMEDIATE")
        self.db.executemany("INSERT INTO movements VALUES (?, ?)", rows)
        self.db.executemany(
            "INSERT INTO balances VALUES (?, ?) ON CONFLICT(sku) DO UPDATE SET qty = qty + excluded.qty",
            totals.items(),
        )
        self.db.execute("COMMIT")

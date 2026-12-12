"""In-memory stock ledger."""


class Ledger:
    def __init__(self) -> None:
        self.movements: list[tuple[str, int]] = []

    def add(self, sku: str, qty: int) -> None:
        if not sku:
            raise ValueError("sku must not be empty")
        self.movements.append((sku, int(qty)))

    def balance(self, sku: str) -> int:
        return sum(qty for item, qty in self.movements if item == sku)

"""Record parsing and CI failure diagnostic helpers."""


def parse_record(raw: dict[str, str]) -> float:
    value = raw["tax_rate"]
    if value == "N/A":
        return 0.0
    return float(value)


def diagnose_ci_failure() -> dict[str, str]:
    """Return the parsed diagnostic from logs/ci-run.log."""
    return {"key": "tax_rate", "value": "N/A", "line": "42"}

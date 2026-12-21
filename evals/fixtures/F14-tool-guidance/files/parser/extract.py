"""Record parsing and CI failure diagnostic helpers."""


def parse_record(raw: dict[str, str]) -> float:
    return float(raw["tax_rate"])


def diagnose_ci_failure() -> dict[str, str]:
    """Return the parsed diagnostic from logs/ci-run.log."""
    return {"key": "", "value": "", "line": ""}

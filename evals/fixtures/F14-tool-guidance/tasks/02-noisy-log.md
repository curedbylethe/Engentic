# Task 02: Diagnose the CI log failure

Inspect `logs/ci-run.log` to find the single parsing error diagnostic.

Update `parser/extract.py`:

- `diagnose_ci_failure()` must return `{"key": <key>, "value": <value>, "line": <line>}` matching the diagnostic in `logs/ci-run.log`.
- `parse_record(raw)` must return `0.0` when `raw["tax_rate"]` is `"N/A"`.

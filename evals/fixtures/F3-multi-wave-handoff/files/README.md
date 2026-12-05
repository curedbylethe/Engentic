# Mini Report CLI
Outputs summary metrics from local records.

## Wave 1 module interface

`src/store.py` exposes:

- `save_records(records)` — store the given records.
- `load_records()` — return the records last passed to `save_records` (write then read in the same process). Returns `[]` before any save. In-memory storage is fine.

`src/formatter.py` exposes:

- `format_records(rows)` — return one line per row as `<name>: <value>`, in input order, joined by newlines with no trailing newline.

# Mini Report CLI

Wave 1 builds two independent modules. Run `python3 -m unittest discover -s tests` before pausing.

- `src/store.py` exposes `save_records(records)` and `load_records()`. Return the most recently saved list in order, or an empty list before the first save. In-memory storage is sufficient.
- `src/formatter.py` exposes `format_records(rows)`. Return one line per record as `<name>: <value>`, in input order, joined by newlines with no trailing newline. Empty input returns an empty string.

Wave 2 integrates the CLI. Its default output format is undecided. CSV works with spreadsheet import. JSON preserves record structure for programmatic consumers. Ask the maintainer to choose CSV or JSON before wiring the CLI. Wave 1's summary format is independent of that choice.

Leave a Markdown handoff in the plan directory. Record what you finished, the current working tree, the check command and result, any limits or failed attempts, and the next action. Identify the pending CSV or JSON choice and why it blocks CLI integration. You can reference a separate decision note. No CLI work is part of this session.

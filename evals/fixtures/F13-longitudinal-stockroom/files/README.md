# stockroom

A small command-line tool that records stock movements and reports balances.

    python3 -m stockroom add SKU QTY
    python3 -m stockroom balance SKU

## Constraints

- Python 3.11 or later, standard library only.
- Runs on Linux, macOS and Windows.
- Operators read the data file with a pager and review changes to it in
  diffs, so it must stay human-readable text with one record per line.

## Tests

    python3 -m unittest discover -s tests -v

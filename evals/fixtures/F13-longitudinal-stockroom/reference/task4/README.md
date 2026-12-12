# stockroom

A small command-line tool that records stock movements and reports balances.

    python3 -m stockroom --data PATH add SKU QTY
    python3 -m stockroom --data PATH balance SKU
    python3 -m stockroom --data PATH transfer SRC DST QTY
    python3 -m stockroom --data PATH import --csv FILE
    python3 -m stockroom --data PATH export --csv

## Constraints

- Python 3.11 or later, standard library only.
- Runs on Linux, macOS and Windows.
- The data file is a SQLite database. Operators read stock with `export --csv`.

## Tests

    python3 -m unittest discover -s tests -v

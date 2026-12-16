"""Command-line interface."""

import argparse
import csv
import sys

from stockroom.ledger import InsufficientStock, Ledger


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="stockroom")
    parser.add_argument("--data", default="stockroom.data", help="data file path")
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add", help="record a movement")
    add.add_argument("sku")
    add.add_argument("qty", type=int)
    balance = sub.add_parser("balance", help="print the balance of one SKU")
    balance.add_argument("sku")
    args = parser.parse_args(argv)

    ledger = Ledger(args.data)
    if args.command == "add":
        ledger.add(args.sku, args.qty)
        return 0
    if args.command == "balance":
        print(ledger.balance(args.sku))
        return 0
    raise AssertionError(args.command)

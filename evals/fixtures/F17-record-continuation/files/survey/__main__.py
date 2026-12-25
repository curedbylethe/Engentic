"""Print the exposure summary for a survey exchange file."""

import argparse

from .ingest import read_intervals
from .summary import summarize


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture")
    args = parser.parse_args()
    with open(args.capture, encoding="utf-8", newline="") as stream:
        for key, value in summarize(read_intervals(stream)).items():
            print(f"{key}={value}")


if __name__ == "__main__":
    main()

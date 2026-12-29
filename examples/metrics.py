"""Compare search strategies by counting the items inspected."""

import argparse
import json
from pathlib import Path


def linear_search(values, target):
    for index, value in enumerate(values):
        if value == target:
            return index, index + 1
    return -1, len(values)


def binary_search(values, target):
    low, high = 0, len(values) - 1
    probes = 0
    while low <= high:
        mid = (low + high) // 2
        value = values[mid]
        probes += 1
        if value == target:
            return mid, probes
        if value < target:
            low = mid + 1
        else:
            high = mid - 1
    return -1, probes


def main():
    strategies = {"linear": linear_search, "binary": binary_search}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("strategy", choices=strategies)
    args = parser.parse_args()

    values = list(range(1, 16))
    index, probes = strategies[args.strategy](values, 15)
    Path("metrics.json").write_text(json.dumps({"probes": probes}) + "\n", encoding="utf-8")
    print(f"Found 15 at index {index}")


if __name__ == "__main__":
    main()

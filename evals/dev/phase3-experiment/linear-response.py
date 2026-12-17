"""Synthetic deterministic batch evaluator with analytically known indices."""
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    design = json.loads(args.samples.read_text(encoding="utf-8"))
    if design["parameters"] != ["x", "y"]:
        raise ValueError("Expected x and y in order")
    values = [x + 2*y for x,y in design["samples"]]
    print(json.dumps({"values": values}, allow_nan=False))


if __name__ == "__main__":
    main()

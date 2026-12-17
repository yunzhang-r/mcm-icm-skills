"""Mathematical modeling command line. Run from the project root with its Python interpreter."""
import argparse
import sys

import analyze
import compare
import data_research
import experiment
import fixed_stress
import plotter
import paper
import milp
import model
import solve
import review
import review_phase3
import review_publication
from protocol import read_json


def validate_file(args):
    read_json(args.file, args.schema)
    print(f"valid: {args.schema} {args.file}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="stage", required=True)
    analyze.register(subparsers)
    data_research.register(subparsers)
    experiment.register(subparsers)
    compare.register(subparsers)
    fixed_stress.register(subparsers)
    plotter.register(subparsers)
    paper.register(subparsers)
    model.register(subparsers)
    milp.register(subparsers)
    solve.register(subparsers)
    review.register(subparsers)
    review_phase3.register(subparsers)
    review_publication.register(subparsers)
    validation = subparsers.add_parser("validate", help="validate one JSON artifact")
    validation.add_argument("schema")
    validation.add_argument("file")
    validation.set_defaults(handler=validate_file)
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (OSError, ValueError) as error:
        print(f"{args.stage}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

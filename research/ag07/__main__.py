"""Offline evaluation CLI. No remote clients, keys, dispatch or fixture execution."""

import argparse
import json
import sys
from pathlib import Path

from . import PROTOCOL, artifacts
from .common import Invalid


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=PROTOCOL)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze = commands.add_parser(
        "freeze", help="validate intake and freeze the private comparison set"
    )
    freeze.add_argument("source", type=Path)
    freeze.add_argument("output", type=Path)
    plan = commands.add_parser(
        "plan", help="check R1 prerequisites locally, without authorizing or sending"
    )
    plan.add_argument("frozen", type=Path)
    plan.add_argument("--approval", type=Path)
    run = commands.add_parser(
        "run", help="run inert rules and optionally score previously collected responses"
    )
    run.add_argument("frozen", type=Path)
    run.add_argument("output", type=Path)
    run.add_argument("--submission", type=Path)
    review = commands.add_parser(
        "review", help="apply two independent reviewers' ratings to an unreviewed run"
    )
    review.add_argument("run", type=Path)
    review.add_argument("ratings", type=Path)
    review.add_argument("output", type=Path)
    collect = commands.add_parser(
        "collect", help="fsync a sanitized receipt snapshot from a verified independent run"
    )
    collect.add_argument("run", type=Path)
    collect.add_argument("output", type=Path)
    verify = commands.add_parser(
        "verify", help="verify evidence digests and recalculate all derived artifacts"
    )
    verify.add_argument("bundle", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "freeze":
            result = artifacts.intake(args.source, args.output)
        elif args.command == "run":
            result = artifacts.run(args.frozen, args.output, args.submission)
        elif args.command == "plan":
            result = artifacts.preflight(args.frozen, args.approval)
        elif args.command == "collect":
            result = artifacts.collect(args.run, args.output)
        elif args.command == "review":
            result = artifacts.review(args.run, args.ratings, args.output)
        else:
            files = artifacts.verify(args.bundle)
            result = {"verified": True, "set_id": files["manifest.json"]["set_id"]}
        print(json.dumps(result, sort_keys=True))
        if args.command == "plan" and result["status"] == "stop":
            return 3
        return 0
    except Invalid as exc:
        print(f"AG07 stopped ({exc}).", file=sys.stderr)
    except FileExistsError:
        print("AG07 stopped (output_exists).", file=sys.stderr)
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        print("AG07 stopped (invalid record or inaccessible storage).", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())

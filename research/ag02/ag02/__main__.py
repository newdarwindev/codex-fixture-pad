"""Offline command line. Errors never echo case contents, paths or provider replies."""

import argparse
import sys
from pathlib import Path

from .common import MAX_CASES, canonical, require
from .experiment import execute, intake_file, make_plan, verify, with_reviews


def parser():
    cli = argparse.ArgumentParser(description="AG02 offline intent comparison")
    commands = cli.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("freeze", "check storage and intake, write an immutable case manifest"),
        ("plan", "verify owner evidence and estimate a bounded comparison offline"),
        ("run", "execute CPU baselines and optionally score an already-metered log"),
        ("review", "score a blind human review without rerunning any classifier"),
        ("verify", "verify checksums and measure a completed evidence directory"),
    ):
        cmd = commands.add_parser(name, help=help_text)
        if name == "verify":
            cmd.add_argument("directory", type=Path)
            continue
        cmd.add_argument(
            "--out", required=True, type=Path, help="new private directory outside version control"
        )
        if name in ("freeze", "run"):
            cmd.add_argument("--input", required=True, type=Path, help="evaluation register")
        if name in ("plan", "run"):
            cmd.add_argument("--frozen", required=True, type=Path)
            cmd.add_argument("--approval", type=Path)
        if name == "freeze":
            cmd.add_argument(
                "--max-cases",
                type=int,
                default=MAX_CASES,
                help="maximum primaries plus repeats, also bounds imported attempts",
            )
        if name == "run":
            cmd.add_argument("--lexical", action="store_true")
            cmd.add_argument("--minilm", type=Path, help="pinned local ONNX and tokenizer directory")
            cmd.add_argument("--plan", type=Path)
            cmd.add_argument("--events", type=Path)
        if name == "review":
            cmd.add_argument("--run", required=True, type=Path)
            cmd.add_argument("--reviews", required=True, type=Path)
    return cli


def dispatch(args):
    if args.command == "freeze":
        return intake_file(args.input, args.out, args.max_cases)
    if args.command == "plan":
        return make_plan(args.frozen, args.approval, args.out)
    if args.command == "verify":
        return verify(args.directory)
    if args.command == "review":
        return with_reviews(args.run, args.reviews, args.out)
    replay = (args.approval, args.plan, args.events)
    require(all(replay) or not any(replay), "replay requires approval, preflight and events together")
    return execute(
        args.input, args.frozen, args.out, args.lexical, args.minilm, replay if all(replay) else None
    )


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        print(canonical(dispatch(args)))
        return 0
    except (OSError, ImportError, KeyError, TypeError, ValueError, OverflowError, RecursionError) as exc:
        # Only our static validation messages are safe to include in logs.
        message = "invalid evidence, dependency or filesystem"
        last = exc.__traceback__
        while last.tb_next:
            last = last.tb_next
        if last.tb_frame.f_code.co_name == "require" and type(exc) is ValueError:
            message = str(exc)
        print("AG02 stopped - " + message, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

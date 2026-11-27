"""benchlint: a model-free linter for agent benchmarks.

benchlint reads a benchmark checkout as data. It never imports the
benchmark's code and never calls a model.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from benchlint import __version__, loaders
from benchlint.diff import diff_reports, render_diff
from benchlint.findings import Severity, render_json, render_markdown, render_text
from benchlint.scan import scan

RENDERERS = {"text": render_text, "json": render_json, "markdown": render_markdown}


def _exit_code(reports, fail_on: str) -> int:
    if fail_on == "never":
        return 0
    threshold = Severity(fail_on).rank
    worst = [r.worst() for r in reports]
    return 1 if any(w is not None and w.rank >= threshold for w in worst) else 0


def cmd_scan(args: argparse.Namespace) -> int:
    root = Path(args.path)
    try:
        domains = args.domain or loaders.domains(root)
        reports = [scan(loaders.load(root, d), seeds=args.seeds) for d in domains]
    except loaders.LoaderError as exc:
        print(f"benchlint: {exc}", file=sys.stderr)
        return 2
    text = RENDERERS[args.format](reports)
    if args.output:
        Path(args.output).write_text(text + "\n")
    else:
        print(text)
    return _exit_code(reports, args.fail_on)


def cmd_diff(args: argparse.Namespace) -> int:
    old_root, new_root = Path(args.old), Path(args.new)
    try:
        domains = args.domain or sorted(
            set(loaders.domains(old_root)) & set(loaders.domains(new_root))
        )
        diffs = [
            diff_reports(
                scan(loaders.load(old_root, d), seeds=args.seeds),
                scan(loaders.load(new_root, d), seeds=args.seeds),
            )
            for d in domains
        ]
    except loaders.LoaderError as exc:
        print(f"benchlint: {exc}", file=sys.stderr)
        return 2
    print(render_diff(diffs))
    return 1 if args.fail_on_new and any(d.introduced for d in diffs) else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="benchlint", description=__doc__)
    parser.add_argument("--version", action="version", version=f"benchlint {__version__}")
    sub = parser.add_subparsers(dest="command")
    p = sub.add_parser("scan", help="lint one benchmark checkout")
    p.add_argument("path", help="benchmark checkout (tau-bench or tau2-bench)")
    p.add_argument("--domain", action="append", help="domain to scan (default: all)")
    p.add_argument("--format", choices=sorted(RENDERERS), default="text")
    p.add_argument("--output", help="write the report here instead of stdout")
    p.add_argument(
        "--fail-on",
        choices=["error", "warning", "info", "never"],
        default="error",
        help="exit 1 if any finding is at least this severe (default: error)",
    )
    p.add_argument("--seeds", type=int, default=20, help="random-agent seeds (default: 20)")
    p.set_defaults(func=cmd_scan)
    d = sub.add_parser("diff", help="compare findings between two versions of a benchmark")
    d.add_argument("old")
    d.add_argument("new")
    d.add_argument("--domain", action="append", help="domain to compare (default: shared)")
    d.add_argument("--seeds", type=int, default=20)
    d.add_argument(
        "--fail-on-new", action="store_true", help="exit 1 if the new version adds findings"
    )
    d.set_defaults(func=cmd_diff)
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

"""Explain null-agent passes and compare two scoring rules on synthetic traces.

uv run python examples/null_pass_diagnostic.py                      # synthetic comparison only
uv run python examples/null_pass_diagnostic.py targets/tau-bench --domain airline

Offline, no model. ``benchlint scan`` does not run any of this.
"""

import argparse
import sys
from pathlib import Path

from benchlint import loaders
from benchlint.nullpass import compare, explain, render_compare, render_explain, synthetic_cases


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", nargs="?", help="benchmark checkout to explain (optional)")
    parser.add_argument("--domain", action="append", help="domain to explain (default: all)")
    args = parser.parse_args()
    if args.path:
        root = Path(args.path)
        try:
            for domain in args.domain or loaders.domains(root):
                print(render_explain(explain(loaders.load(root, domain))))
                print()
        except loaders.LoaderError as exc:
            print(f"null_pass_diagnostic: {exc}", file=sys.stderr)
            return 2
    print(render_compare(compare(*synthetic_cases())))
    return 0


if __name__ == "__main__":
    sys.exit(main())

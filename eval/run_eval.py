"""Reproduce every number in the README.

scripts/fetch_targets.sh
uv run python eval/run_eval.py            # writes results/eval.json and results/eval.md
uv run python eval/run_eval.py --check    # exits 1 if results/ is out of date
"""

import argparse
import json
import sys
from pathlib import Path

from benchlint.evaluation import evaluate
from benchlint.report_eval import render

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--targets", default=str(ROOT / "targets"))
    parser.add_argument("--check", action="store_true", help="compare with results/ instead")
    args = parser.parse_args()
    result = evaluate(Path(args.targets), ROOT / "eval" / "known_defects.toml")
    text = json.dumps(result, indent=2) + "\n"
    md = render(result)
    out_json, out_md = ROOT / "results" / "eval.json", ROOT / "results" / "eval.md"
    if args.check:
        stale = [p.name for p, t in ((out_json, text), (out_md, md)) if p.read_text() != t]
        if stale:
            print(f"out of date: {', '.join(stale)}; rerun eval/run_eval.py", file=sys.stderr)
            return 1
        print("results/ is up to date")
        return 0
    out_json.write_text(text)
    out_md.write_text(md)
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())

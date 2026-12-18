"""Sweep a minimum-similarity floor over both few-shot leak rules.

scripts/fetch_targets.sh
uv run python examples/fewshot_threshold_study.py            # text summary
uv run python examples/fewshot_threshold_study.py --json     # full rows

Reads the pinned tau-bench checkout, the frozen challenge suite and the frozen
out-of-sample validation set. No target code is run and no network or model is
used. Exits 1 if either labelled file's SHA-256 differs from the recorded one.
"""

import argparse
import json
import sys
from pathlib import Path

from benchlint import loaders
from benchlint.fewshot_compare import RULES, load_suite, sha256_file
from benchlint.fewshot_threshold import sweep_benchmark, sweep_suite

ROOT = Path(__file__).resolve().parent.parent
SUITES = {
    "challenge": ROOT / "eval" / "fewshot_challenge.jsonl",
    "validation": ROOT / "eval" / "fewshot_validation_oos.jsonl",
}
DOMAINS = ("airline", "retail")


def _ratio(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def render(pinned: list[dict], suites: dict[str, dict], digests: dict[str, str]) -> str:
    out = []
    for r in pinned:
        out.append(f"tau-bench / {r['domain']} @ {r['version'][:12]}: {r['demonstrations']} demos")
        for entry in r["floors"]:
            for rule in RULES:
                m = entry[rule]
                dropped = ", ".join(
                    f"{d['line']} (test {d['task_id']}, {d['similarity']:.4f})"
                    for d in m["dropped"]
                )
                out.append(
                    f"  floor {entry['floor']:.2f} {rule:<9} flagged {m['flagged']:>2}; "
                    f"dropped lines: {dropped or 'none'}"
                )
    for name, suite in suites.items():
        out.append(f"{name}: {suite['cases']} cases, sha256 {digests[name]}")
        for entry in suite["floors"]:
            for rule in RULES:
                m = entry[rule]
                out.append(
                    f"  floor {entry['floor']:.2f} {rule:<9} "
                    f"TP {m['leak_flagged_right_task']}/{m['leak_cases']} "
                    f"(wrong task {m['leak_flagged_wrong_task']}), "
                    f"FP {m['clean_flagged']}/{m['clean_cases']}, "
                    f"ambiguous flagged {m['ambiguous_flagged']}/{m['ambiguous_cases']}; "
                    f"recall {_ratio(m['recall'])} precision {_ratio(m['precision'])}; "
                    f"FP [{' '.join(m['false_positives'])}] "
                    f"FN [{' '.join(m['false_negatives'])}] "
                    f"lost leaks [{' '.join(m['lost_leaks'])}]"
                )
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--targets", default=str(ROOT / "targets"))
    parser.add_argument("--json", action="store_true", help="print every row as JSON")
    args = parser.parse_args()
    digests = {}
    for name, path in SUITES.items():
        digests[name] = sha256_file(path)
        recorded = path.with_suffix(".sha256")
        if digests[name] != recorded.read_text().split()[0]:
            print(
                f"{path.name}: sha256 {digests[name]} differs from {recorded.name}", file=sys.stderr
            )
            return 1
    try:
        pinned = [
            sweep_benchmark(loaders.load(Path(args.targets) / "tau-bench", d)) for d in DOMAINS
        ]
    except loaders.LoaderError as exc:
        print(f"{exc}; run scripts/fetch_targets.sh first", file=sys.stderr)
        return 2
    suites = {name: sweep_suite(load_suite(path)) for name, path in SUITES.items()}
    if args.json:
        print(json.dumps({"pinned": pinned, "sha256": digests, "suites": suites}, indent=2))
    else:
        print(render(pinned, suites, digests))
    return 0


if __name__ == "__main__":
    sys.exit(main())

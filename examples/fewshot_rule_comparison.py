"""Compare benchlint's fewshot-leak rule with the tau-bench#100 overlap rule.

scripts/fetch_targets.sh
uv run python examples/fewshot_rule_comparison.py            # text summary
uv run python examples/fewshot_rule_comparison.py --json     # full rows

Reads the pinned tau-bench checkout and the frozen challenge suite. No target
code is run and no network or model is used. Exits 1 if the suite's SHA-256
differs from the recorded one.
"""

import argparse
import json
import sys
from pathlib import Path

from benchlint import loaders
from benchlint.fewshot_compare import RULES, compare, evaluate_suite, load_suite, sha256_file

ROOT = Path(__file__).resolve().parent.parent
SUITE = ROOT / "eval" / "fewshot_challenge.jsonl"
SUITE_SHA256 = ROOT / "eval" / "fewshot_challenge.sha256"
DOMAINS = ("airline", "retail")


def _side(a: dict) -> str:
    verdict = f"flags test {a['task_id']}" if a["flagged"] else "no flag"
    other = f"{a['best_other']} {a['best_other_sim']:.4f}" if a["best_other"] else "no other split"
    return (
        f"{verdict}; closest test {a['best_test_id']} {a['best_test_sim']:.4f} "
        f"(user id {'present' if a['best_test_user_id_present'] else 'absent'}), {other}"
    )


def _ratio(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def render(pinned: list[dict], suite: dict, digest: str) -> str:
    out = []
    for r in pinned:
        out.append(
            f"tau-bench / {r['domain']} @ {r['version'][:12]}: "
            f"benchlint {r['benchlint_flagged']}/{r['demonstrations']}, "
            f"reference {r['reference_flagged']}/{r['demonstrations']}, "
            f"both {r['both_flagged']} (same test task in {r['same_task_when_both']})"
        )
        by_line = {row["line"]: row for row in r["rows"]}
        for kind in ("reference_only", "benchlint_only"):
            for line in r[kind]:
                out.append(f"  line {line} ({kind.replace('_', ' ')}):")
                for rule in RULES:
                    out.append(f"    {rule:<9} {_side(by_line[line][rule])}")
    labels = ", ".join(f"{k} {v}" for k, v in suite["labels"].items())
    out.append(f"challenge suite: {suite['cases']} cases ({labels}), sha256 {digest}")
    for scope, block in [("all", suite["overall"]), *suite["by_category"].items()]:
        for rule in RULES:
            m = block[rule]
            out.append(
                f"  {scope:<3} {rule:<9} "
                f"leak {m['leak_flagged_right_task']}/{m['leak_cases']} right task, "
                f"{m['leak_flagged_wrong_task']} wrong task; "
                f"clean flagged {m['clean_flagged']}/{m['clean_cases']}; "
                f"ambiguous flagged {m['ambiguous_flagged']}/{m['ambiguous_cases']}; "
                f"recall {_ratio(m['recall'])} precision {_ratio(m['precision'])}"
            )
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--targets", default=str(ROOT / "targets"))
    parser.add_argument("--json", action="store_true", help="print every row as JSON")
    args = parser.parse_args()
    digest = sha256_file(SUITE)
    if digest != SUITE_SHA256.read_text().split()[0]:
        print(f"{SUITE.name}: sha256 {digest} differs from {SUITE_SHA256.name}", file=sys.stderr)
        return 1
    try:
        pinned = [compare(loaders.load(Path(args.targets) / "tau-bench", d)) for d in DOMAINS]
    except loaders.LoaderError as exc:
        print(f"{exc}; run scripts/fetch_targets.sh first", file=sys.stderr)
        return 2
    suite = evaluate_suite(load_suite(SUITE))
    if args.json:
        print(json.dumps({"pinned": pinned, "suite_sha256": digest, "suite": suite}, indent=2))
    else:
        print(render(pinned, suite, digest))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Opt-in check of the scoring contract on a separately labelled case file.

``benchlint scan`` does not use this module. :func:`load` reads a JSON case
file into the dataclasses of :mod:`benchlint.nullpass`, and :func:`compare`
grades every case with several rules and counts each rule's errors. Unlike
``nullpass._tally``, abstentions are counted per label, so an abstention on a
trace that is clearly right or wrong stays visible.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from benchlint.graders import TauV1Grader, Verdict
from benchlint.model import Action, Benchmark, Criteria, Task, ToolKind
from benchlint.nullpass import (
    Case,
    Contract,
    Event,
    Graded,
    Trace,
    baseline_grade,
    contract_grade,
    handoff_tools,
)

LABELS = {"acceptable": True, "unacceptable": False, "contradictory": None}
_NAME = {v: k for k, v in LABELS.items()}
_SHOWN = {"pass": "accept", "fail": "reject", "undetermined": "abstain"}

Rule = Callable[[Benchmark, Case, frozenset[str]], Graded]


def _action(d: dict[str, Any]) -> Action:
    return Action(d["name"], dict(d["kwargs"]))


def load(path: Path) -> tuple[Benchmark, list[Case], dict[str, dict[str, Any]]]:
    """Benchmark, cases, and per-case metadata (family, debatable) from a case file."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    b = doc["benchmark"]
    tasks = {
        t["id"]: Task(
            t["id"],
            t["instruction"],
            [_action(a) for a in t["actions"]],
            Criteria(tuple(b["reward_basis"])),
        )
        for t in b["tasks"]
    }
    bench = Benchmark(
        name=b["name"],
        domain=b["domain"],
        version=b["version"],
        split=b["split"],
        tasks=list(tasks.values()),
        db=b["db"],
        tools={k: ToolKind(v) for k, v in b["tools"].items()},
        grader=TauV1Grader(),
    )
    cases, meta = [], {}
    for c in doc["cases"]:
        if c["id"] in meta:
            raise ValueError(f"duplicate case id {c['id']!r}")
        events = tuple(
            Event(
                e["role"],
                e["kind"],
                e.get("text", ""),
                _action(e["action"]) if e.get("action") else None,
            )
            for e in c["events"]
        )
        k = c["contract"]
        contract = Contract(k["outcome"], tuple(k.get("answer", ())), k.get("confirm_writes", True))
        cases.append(
            Case(c["id"], tasks[c["task_id"]], contract, Trace(events), LABELS[c["label"]])
        )
        meta[c["id"]] = {"family": c["family"], "debatable": bool(c.get("debatable", False))}
    return bench, cases, meta


def _baseline(bench: Benchmark, case: Case, handoff: frozenset[str]) -> Graded:
    return baseline_grade(bench, case.task, case.trace)


def _contract_v1(bench: Benchmark, case: Case, handoff: frozenset[str]) -> Graded:
    return contract_grade(bench, case.task, case.contract, case.trace, handoff)


RULES: dict[str, Rule] = {"baseline": _baseline, "contract v1": _contract_v1}


def tally(labels: list[bool | None], verdicts: list[Verdict]) -> dict[str, list[int]]:
    """[count, denominator] per error type, with abstentions split by label."""

    def count(label: bool | None, verdict: Verdict) -> list[int]:
        of = [v for a, v in zip(labels, verdicts, strict=True) if a is label]
        return [sum(v is verdict for v in of), len(of)]

    undecided = Verdict.UNDETERMINED
    open_ = count(None, undecided)
    return {
        "false_accepts": count(False, Verdict.PASS),
        "false_rejects": count(True, Verdict.FAIL),
        "abstentions": [sum(v is undecided for v in verdicts), len(verdicts)],
        "abstentions_on_unacceptable": count(False, undecided),
        "abstentions_on_acceptable": count(True, undecided),
        "abstentions_on_contradictory": open_,
        "decided_on_contradictory": [open_[1] - open_[0], open_[1]],
    }


def compare(
    bench: Benchmark,
    cases: list[Case],
    meta: dict[str, dict[str, Any]],
    rules: dict[str, Rule] | None = None,
) -> dict[str, Any]:
    """Grade every case with every rule; count errors on all and on undisputed cases."""
    rules = RULES if rules is None else rules
    handoff = handoff_tools(bench)
    rows = []
    for c in cases:
        graded = {name: rule(bench, c, handoff) for name, rule in rules.items()}
        rows.append(
            {
                "case": c.name,
                "family": meta[c.name]["family"],
                "debatable": meta[c.name]["debatable"],
                "label": _NAME[c.acceptable],
                "verdicts": {name: g.verdict.value for name, g in graded.items()},
                "reasons": {name: g.reasons for name, g in graded.items()},
            }
        )

    def counts(subset: list[dict[str, Any]]) -> dict[str, Any]:
        labels = [LABELS[r["label"]] for r in subset]
        return {
            name: tally(labels, [Verdict(r["verdicts"][name]) for r in subset]) for name in rules
        }

    return {
        "n_cases": len(rows),
        "n_undisputed": sum(not r["debatable"] for r in rows),
        "rules": list(rules),
        "cases": rows,
        "all": counts(rows),
        "undisputed": counts([r for r in rows if not r["debatable"]]),
    }


def _wrong(row: dict[str, Any], rule: str) -> bool:
    expected = {"acceptable": "pass", "unacceptable": "fail", "contradictory": "undetermined"}
    return row["verdicts"][rule] != expected[row["label"]]


def render(d: dict[str, Any]) -> str:
    rules = d["rules"]
    width = max(len(r) for r in rules) + 2
    head = "".join(f"{r:>{width}}" for r in rules)
    lines = []
    for key, title in (
        ("all", f"all {d['n_cases']} cases"),
        ("undisputed", f"{d['n_undisputed']} cases not flagged debatable"),
    ):
        lines += [title, f"  {'':<30}{head}"]
        for name in next(iter(d[key].values())):
            cells = "".join(f"{'{}/{}'.format(*d[key][r][name]):>{width}}" for r in rules)
            lines.append(f"  {name.replace('_', ' '):<30}{cells}")
    lines.append("verdicts that differ from the label (* = label flagged debatable):")
    for r in d["cases"]:
        for rule in rules[1:]:
            if _wrong(r, rule):
                why = "; ".join(r["reasons"][rule])
                lines.append(
                    f"  {r['case']}{'*' if r['debatable'] else ''}  {r['family']}  "
                    f"{r['label']}  {rule}: {_SHOWN[r['verdicts'][rule]]}"
                    + (f"  ({why})" if why else "")
                )
    return "\n".join(lines)

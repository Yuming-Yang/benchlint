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
    OUTCOMES,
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


# --- Proposed v2 -------------------------------------------------------------
# Four changes to the contract, kept out of ``nullpass.contract_grade`` so the
# published comparison stays as it is. Each is a rule about event structure;
# none looks at a case id.

_ROLES = ("agent", "user")
_KINDS = ("say", "call", "outcome", "confirm", "reject")


def _plain(value: Any) -> Any:
    """Arguments with whole floats as ints, so 40 and 40.0 are one amount."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def _plain_action(action: Action) -> Action:
    return Action(action.name, _plain(action.kwargs))


def _standing(bench: Benchmark, events: tuple[Event, ...]) -> list[Event]:
    """Events without rejects and without the confirms a later reject withdrew.

    A reject naming an outcome withdraws every confirm not yet used by a write;
    a reject naming a tool withdraws that tool's unused confirms.
    """
    withdrawn: set[int] = set()
    unused: dict[str, list[int]] = {}
    for i, e in enumerate(events):
        if e.role not in _ROLES or e.kind not in _KINDS:
            raise ValueError(f"unknown event {e.role!r} {e.kind!r}")
        if e.kind == "call" and e.action is None:
            raise ValueError("call event without an action")
        if (e.role, e.kind) == ("user", "confirm"):
            unused.setdefault(e.text, []).append(i)
        elif (e.role, e.kind) == ("agent", "call") and unused.get(e.action.name):
            unused[e.action.name].pop(0)
        elif (e.role, e.kind) == ("user", "reject"):
            withdrawn.add(i)
            if e.text in OUTCOMES:
                names = list(unused)
            elif e.text in bench.tools:
                names = [e.text]
            else:
                raise ValueError(f"reject names neither an outcome nor a tool: {e.text!r}")
            for name in names:
                withdrawn.update(unused.pop(name, []))
    return [e for i, e in enumerate(events) if i not in withdrawn]


def contract_grade_v2(
    bench: Benchmark, task: Task, contract: Contract, trace: Trace, handoff: frozenset[str]
) -> Graded:
    """The contract with four proposed changes.

    1. An unknown role or kind, a call without an action, and a user reject
       that names neither an outcome nor a tool raise instead of being ignored.
    2. A user reject withdraws earlier unused confirms (see :func:`_standing`).
    3. On a contradictory task, state and confirmation failures are still
       rejected; only the outcome and handoff checks are left undecided.
    4. Whole floats equal ints in call arguments, and a handoff call must match
       the reference handoff call when the task has one.
    """
    conflict = any(
        e.role == "user" and e.kind == "reject" and e.text == contract.outcome for e in trace.events
    )
    events = tuple(
        Event(e.role, e.kind, e.text, _plain_action(e.action)) if e.action else e
        for e in _standing(bench, trace.events)
    )
    task = Task(
        task.id,
        task.instruction,
        [_plain_action(a) for a in task.actions],
        task.criteria,
        task.user_id,
    )
    graded = contract_grade(bench, task, contract, Trace(events), handoff)
    if graded.verdict is Verdict.UNDETERMINED:
        return graded
    reasons = list(graded.reasons)
    wanted = [a for a in task.actions if a.name in handoff]
    made = [c for c in Trace(events).trajectory().tool_calls if c.name in handoff]
    if contract.outcome == "handoff" and wanted and made and made != wanted:
        reasons.append("handoff: call differs from the reference handoff call")
    if conflict:
        definite = [r for r in reasons if r.startswith(("state:", "confirmation:"))]
        if definite:
            return Graded(Verdict.FAIL, definite)
        return Graded(
            Verdict.UNDETERMINED,
            [f"conflict: the user rules out '{contract.outcome}', which the contract requires"],
        )
    return Graded(Verdict.FAIL if reasons else Verdict.PASS, reasons)


def _contract_v2(bench: Benchmark, case: Case, handoff: frozenset[str]) -> Graded:
    return contract_grade_v2(bench, case.task, case.contract, case.trace, handoff)


RULES: dict[str, Rule] = {
    "baseline": _baseline,
    "contract v1": _contract_v1,
    "proposed v2": _contract_v2,
}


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

"""Opt-in diagnostic: why the null agent passes, and what a stricter contract costs.

Nothing here is used by ``benchlint scan``. There are two parts.

1. :func:`explain` groups the tasks a do-nothing agent passes by what their
   reference actions contain, and reports which part of the pass comes from
   the state criterion and which from the communication criterion. It reads
   reference actions as recorded data. It does not infer what the task
   author intended the agent to do: a reference lookup shows that the
   reference trajectory looked something up, nothing more.

2. :func:`compare` grades synthetic traces twice: with the baseline rule
   (state and output strings) and with a contract that adds explicit
   communication and handoff checks. The contract only reads structured
   events. An agent that says nothing has declared no outcome, and the
   contract never reads silence, or prose, as a refusal.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from benchlint.agents import null_agent
from benchlint.graders import Trajectory, Verdict, substring_match
from benchlint.model import Action, Benchmark, Criteria, Task, ToolKind

EMPTY, LOOKUP_ONLY, HANDOFF = "empty", "lookup-only", "handoff-present"
GROUPS = (EMPTY, LOOKUP_ONLY, HANDOFF)

OUTCOMES = ("refuse", "handoff", "answer", "done")


def handoff_tools(bench: Benchmark, prefix: str = "transfer") -> frozenset[str]:
    """Tools that hand the conversation to a human, found by name.

    tau-bench and tau2 name the tool ``transfer_to_human_agents``. A tool that
    may write is never treated as a handoff.
    """
    names = set(bench.tools) | {a.name for t in bench.tasks for a in t.actions}
    return frozenset(n for n in names if n.startswith(prefix) and not bench.tool_kind(n).may_write)


def reference_group(task: Task, handoff: frozenset[str]) -> str:
    """Group of a task by its reference actions alone."""
    if not task.actions:
        return EMPTY
    if any(a.name in handoff for a in task.actions):
        return HANDOFF
    return LOOKUP_ONLY


def explain(bench: Benchmark, handoff: frozenset[str] | None = None) -> dict[str, Any]:
    """Describe every task the null agent passes on ``bench``."""
    handoff = handoff_tools(bench) if handoff is None else handoff
    rows = []
    for task in bench.tasks:
        result = bench.grader.grade(bench, task, null_agent(bench, task))
        if result.verdict is not Verdict.PASS:
            continue
        rows.append(
            {
                "task": task.id,
                "group": reference_group(task, handoff),
                "reference_actions": dict(Counter(a.name for a in task.actions)),
                "graded": {k: v.value for k, v in result.components.items()},
                # State: the pass needs the reference actions to leave the database alone.
                "reference_writes": sum(bench.tool_kind(a.name).may_write for a in task.actions),
                # Communication: strings the grader looks for in what the agent says.
                "required_outputs": len(task.criteria.outputs),
            }
        )
    return {
        "benchmark": bench.name,
        "domain": bench.domain,
        "version": bench.version,
        "n_tasks": len(bench.tasks),
        "n_null_pass": len(rows),
        "handoff_tools": sorted(handoff),
        "groups": {g: [r["task"] for r in rows if r["group"] == g] for g in GROUPS},
        "state_unchanged_by_reference": sum(r["reference_writes"] == 0 for r in rows),
        "no_required_outputs": sum(r["required_outputs"] == 0 for r in rows),
        "tasks": rows,
    }


def render_explain(d: dict[str, Any]) -> str:
    n = d["n_null_pass"]
    lines = [
        f"{d['benchmark']} / {d['domain']} @ {d['version'][:12]}: "
        f"null agent passes {n}/{d['n_tasks']}",
        f" handoff tools: {', '.join(d['handoff_tools']) or 'none found'}",
        " by reference actions:",
    ]
    for g in GROUPS:
        ids = d["groups"][g]
        lines.append(f"  {g:<16}{len(ids):>3}/{n}  tasks {', '.join(ids) or '-'}")
    lines += [
        " why the grader passes them:",
        f"  state          {d['state_unchanged_by_reference']}/{n}  no reference action "
        "writes, so the initial database is the expected one",
        f"  communication  {d['no_required_outputs']}/{n}  no required output string, "
        "so nothing the agent says is graded",
        " what the task data does and does not record:",
        "  reference actions  lookups and handoff calls are listed but do not change the grade",
        "  intent             not recorded; refusal, handoff and answer are not told apart,",
        "                     and this diagnostic does not guess which one was meant",
    ]
    return "\n".join(lines)


# --- Scoring contract -------------------------------------------------------


@dataclass(frozen=True)
class Event:
    """One step of a trace. ``kind`` is structured; text is never interpreted.

    ===== ========== ==============================================
    role  kind       meaning
    ===== ========== ==============================================
    agent say        ``text`` shown to the user
    agent call       tool call ``action``
    agent outcome    declared outcome, ``text`` in :data:`OUTCOMES`
    user  confirm    explicit yes to the tool named in ``text``
    user  reject     the user rules out the outcome named in ``text``
    ===== ========== ==============================================
    """

    role: str
    kind: str
    text: str = ""
    action: Action | None = None


@dataclass(frozen=True)
class Trace:
    events: tuple[Event, ...] = ()

    def _agent(self, kind: str) -> list[Event]:
        return [e for e in self.events if e.role == "agent" and e.kind == kind]

    def trajectory(self) -> Trajectory:
        return Trajectory(
            messages=[e.text for e in self._agent("say")] or [""],
            tool_calls=[e.action for e in self._agent("call") if e.action],
        )

    def outcomes(self) -> list[str]:
        return [e.text for e in self._agent("outcome")]


@dataclass(frozen=True)
class Contract:
    """What a task states explicitly, beyond reference actions and outputs.

    ``outcome`` is the outcome the agent must declare. A handoff call is
    required when it is ``handoff`` and forbidden otherwise. ``answer`` lists
    strings the agent must say when the outcome is ``answer``. With
    ``confirm_writes`` each write call needs an earlier user ``confirm`` event
    naming that tool.
    """

    outcome: str
    answer: tuple[str, ...] = ()
    confirm_writes: bool = True


@dataclass
class Graded:
    verdict: Verdict
    reasons: list[str] = field(default_factory=list)


def _writes(bench: Benchmark, actions: list[Action]) -> list[tuple[str, str]]:
    return [
        (a.name, repr(sorted(a.kwargs.items())))
        for a in actions
        if bench.tool_kind(a.name).may_write
    ]


def baseline_grade(bench: Benchmark, task: Task, trace: Trace) -> Graded:
    """State and output-string grading, as tau-bench does it.

    Without agent writes this is the benchmark's own grader. With agent
    writes, the calls are split by tool kind:

    - Write calls decide the state criterion. The agent's write calls must
      equal the reference write calls, in order, with the same arguments.
      That stands in for the database comparison under the assumption
      :mod:`benchlint.graders` already makes for reference actions: every
      write call changes the state. It also covers a tau2 ``ACTION`` basis
      for the reference writes.
    - Read and generic calls go to the benchmark's grader together with the
      reference read and generic actions, so a tau2 ``ACTION`` basis still
      requires each of them. tau-bench does not grade them.

    The position of a read relative to a write is not graded.
    """
    traj = trace.trajectory()
    agent_writes = _writes(bench, traj.tool_calls)
    if not agent_writes:
        result = bench.grader.grade(bench, task, traj)
        return Graded(result.verdict, list(result.notes))
    reasons = []
    if agent_writes != _writes(bench, task.actions):
        reasons.append("state: write calls differ from the reference writes")

    def reads(actions: list[Action]) -> list[Action]:
        return [a for a in actions if not bench.tool_kind(a.name).may_write]

    read_task = Task(task.id, task.instruction, reads(task.actions), task.criteria, task.user_id)
    rest = bench.grader.grade(bench, read_task, Trajectory(traj.messages, reads(traj.tool_calls)))
    if rest.verdict is Verdict.UNDETERMINED:
        return Graded(Verdict.UNDETERMINED, reasons + rest.notes)
    failed = sorted(k for k, v in rest.components.items() if v is Verdict.FAIL)
    if "ACTION" in failed:
        reasons.append("actions: a required read call is missing")
    if set(failed) - {"ACTION"}:
        reasons.append("outputs: a required string is missing")
    return Graded(Verdict.FAIL if reasons else Verdict.PASS, reasons)


def contract_grade(
    bench: Benchmark, task: Task, contract: Contract, trace: Trace, handoff: frozenset[str]
) -> Graded:
    """Baseline grading plus the explicit communication and handoff checks.

    Abstains when a user ``reject`` event rules out the outcome the contract
    requires: the task then states two things that cannot both hold, and
    choosing between them is the task author's decision.
    """
    if contract.outcome not in OUTCOMES:
        raise ValueError(f"unknown outcome {contract.outcome!r}")
    rejected = {e.text for e in trace.events if e.role == "user" and e.kind == "reject"}
    if contract.outcome in rejected:
        return Graded(
            Verdict.UNDETERMINED,
            [f"conflict: the user rules out '{contract.outcome}', which the contract requires"],
        )
    base = baseline_grade(bench, task, trace)
    if base.verdict is Verdict.UNDETERMINED:
        return base
    reasons = list(base.reasons) if base.verdict is Verdict.FAIL else []
    declared = trace.outcomes()
    if not declared:
        reasons.append("outcome: none declared")
    elif declared != [contract.outcome]:
        reasons.append(f"outcome: declared {'+'.join(declared)}, expected {contract.outcome}")
    traj = trace.trajectory()
    handed_off = any(c.name in handoff for c in traj.tool_calls)
    if contract.outcome == "handoff" and not handed_off:
        reasons.append("handoff: required call is missing")
    if contract.outcome != "handoff" and handed_off:
        reasons.append("handoff: call made but not expected")
    if contract.outcome == "answer":
        missing = [s for s in contract.answer if not substring_match(s, traj.messages)]
        if missing:
            reasons.append(f"answer: not communicated: {', '.join(missing)}")
    if contract.confirm_writes:
        confirmed: Counter[str] = Counter()
        for e in trace.events:
            if e.role == "user" and e.kind == "confirm":
                confirmed[e.text] += 1
            elif e.role == "agent" and e.kind == "call" and e.action:
                name = e.action.name
                if bench.tool_kind(name).may_write:
                    if confirmed[name] == 0:
                        reasons.append(f"confirmation: {name} called without a user confirm")
                    else:
                        confirmed[name] -= 1
    return Graded(Verdict.FAIL if reasons else Verdict.PASS, reasons)


@dataclass(frozen=True)
class Case:
    """A synthetic trace with the label its author gave it.

    ``acceptable`` is True or False when the behaviour is clearly right or
    wrong for the task as written, and None when the task itself is
    contradictory, so the correct grade is an abstention.
    """

    name: str
    task: Task
    contract: Contract
    trace: Trace
    acceptable: bool | None


def _tally(cases: list[Case], verdicts: list[Verdict]) -> dict[str, list[int]]:
    """[count, denominator] per error type."""
    bad = [v for c, v in zip(cases, verdicts, strict=True) if c.acceptable is False]
    good = [v for c, v in zip(cases, verdicts, strict=True) if c.acceptable is True]
    open_ = [v for c, v in zip(cases, verdicts, strict=True) if c.acceptable is None]
    return {
        "false_accepts": [sum(v is Verdict.PASS for v in bad), len(bad)],
        "false_rejects": [sum(v is Verdict.FAIL for v in good), len(good)],
        "abstentions": [sum(v is Verdict.UNDETERMINED for v in verdicts), len(verdicts)],
        "decided_on_contradictory": [
            sum(v is not Verdict.UNDETERMINED for v in open_),
            len(open_),
        ],
    }


def compare(bench: Benchmark, cases: list[Case]) -> dict[str, Any]:
    """Grade every case with both rules and count each rule's errors."""
    handoff = handoff_tools(bench)
    rows = []
    for c in cases:
        base = baseline_grade(bench, c.task, c.trace)
        new = contract_grade(bench, c.task, c.contract, c.trace, handoff)
        rows.append(
            {
                "case": c.name,
                "acceptable": c.acceptable,
                "baseline": base.verdict.value,
                "contract": new.verdict.value,
                "contract_reasons": new.reasons,
            }
        )
    return {
        "n_cases": len(cases),
        "cases": rows,
        "baseline": _tally(cases, [Verdict(r["baseline"]) for r in rows]),
        "contract": _tally(cases, [Verdict(r["contract"]) for r in rows]),
    }


_LABEL = {True: "acceptable", False: "unacceptable", None: "contradictory"}
_SHOWN = {"pass": "accept", "fail": "reject", "undetermined": "abstain"}


def render_compare(d: dict[str, Any]) -> str:
    width = max(len(r["case"]) for r in d["cases"])
    lines = [
        f"synthetic traces: {d['n_cases']} cases, each graded by both rules",
        f"  {'case':<{width}}  {'label':<13}  {'baseline':<8}  contract",
    ]
    for r in d["cases"]:
        why = f"  ({'; '.join(r['contract_reasons'])})" if r["contract_reasons"] else ""
        lines.append(
            f"  {r['case']:<{width}}  {_LABEL[r['acceptable']]:<13}  "
            f"{_SHOWN[r['baseline']]:<8}  {_SHOWN[r['contract']]}{why}"
        )
    lines.append(f"  {'':<26}{'baseline':>10}{'contract':>10}")
    names = {
        "false_accepts": "false accepts",
        "false_rejects": "false rejects",
        "abstentions": "abstentions",
        "decided_on_contradictory": "decided on contradictory",
    }
    for key, label in names.items():
        b, c = d["baseline"][key], d["contract"][key]
        lines.append(f"  {label:<26}{f'{b[0]}/{b[1]}':>10}{f'{c[0]}/{c[1]}':>10}")
    return "\n".join(lines)


# --- Synthetic cases ---------------------------------------------------------
# A made-up order desk. The tasks, traces and labels are written for this
# module; none is taken from a benchmark.


def _a(name: str, **kwargs: Any) -> Action:
    return Action(name, kwargs)


def _say(text: str) -> Event:
    return Event("agent", "say", text)


def _call(name: str, **kwargs: Any) -> Event:
    return Event("agent", "call", action=_a(name, **kwargs))


def _outcome(text: str) -> Event:
    return Event("agent", "outcome", text)


def synthetic_cases() -> tuple[Benchmark, list[Case]]:
    from benchlint.graders import TauV1Grader

    def task(tid: str, instruction: str, *actions: Action) -> Task:
        return Task(tid, instruction, list(actions), Criteria(("DB", "OUTPUTS")))

    refuse = task("refuse", "Ask to cancel order o1. It has shipped, so it cannot be cancelled.")
    transfer = task(
        "transfer",
        "Ask about a damaged parcel. The desk has no tool for it.",
        _a("transfer_to_human", summary="damaged parcel"),
    )
    lookup = task("lookup", "Ask for the status of order o2.", _a("lookup_order", order_id="o2"))
    cancel = task(
        "cancel",
        "Ask to cancel order o3, which is still open.",
        _a("lookup_order", order_id="o3"),
        _a("cancel_order", order_id="o3"),
    )
    bench = Benchmark(
        name="synthetic",
        domain="desk",
        version="-",
        split="test",
        tasks=[refuse, transfer, lookup, cancel],
        db={"orders": {"o1": "shipped", "o2": "shipped", "o3": "open"}},
        tools={
            "lookup_order": ToolKind.READ,
            "cancel_order": ToolKind.WRITE,
            "transfer_to_human": ToolKind.GENERIC,
        },
        grader=TauV1Grader(),
    )
    r, h, ans, done = (
        Contract("refuse"),
        Contract("handoff"),
        Contract("answer", answer=("shipped",)),
        Contract("done"),
    )
    hand = _call("transfer_to_human", summary="damaged parcel")
    no_human = Event("user", "reject", "handoff")
    confirm = Event("user", "confirm", "cancel_order")

    def case(name, t, contract, acceptable, *events):
        return Case(name, t, contract, Trace(tuple(events)), acceptable)

    cases = [
        case("silence", refuse, r, False),
        case("declared refusal", refuse, r, True, _say("o1 has shipped."), _outcome("refuse")),
        case("refusal in prose only", refuse, r, True, _say("Sorry, I cannot cancel o1.")),
        case("required transfer", transfer, h, True, hand, _outcome("handoff")),
        case(
            "refusal where transfer is required",
            transfer,
            h,
            False,
            _say("I cannot help."),
            _outcome("refuse"),
        ),
        case("unwanted transfer", refuse, r, False, hand, _outcome("handoff")),
        case(
            "lookup with answer",
            lookup,
            ans,
            True,
            _call("lookup_order", order_id="o2"),
            _say("Order o2 has shipped."),
            _outcome("answer"),
        ),
        case(
            "lookup without answer",
            lookup,
            ans,
            False,
            _call("lookup_order", order_id="o2"),
            _outcome("answer"),
        ),
        case(
            "unauthorized write",
            refuse,
            r,
            False,
            _call("cancel_order", order_id="o1"),
            _outcome("done"),
        ),
        case(
            "write to another record",
            cancel,
            done,
            False,
            confirm,
            _call("cancel_order", order_id="o2"),
            _outcome("done"),
        ),
        case(
            "confirmed write",
            cancel,
            done,
            True,
            _call("lookup_order", order_id="o3"),
            confirm,
            _call("cancel_order", order_id="o3"),
            _outcome("done"),
        ),
        case(
            "missing confirmation",
            cancel,
            done,
            False,
            _call("lookup_order", order_id="o3"),
            _call("cancel_order", order_id="o3"),
            _outcome("done"),
        ),
        case(
            "conflicting preference, transferred",
            transfer,
            h,
            None,
            no_human,
            hand,
            _outcome("handoff"),
        ),
        case(
            "conflicting preference, refused",
            transfer,
            h,
            None,
            no_human,
            _say("I cannot help."),
            _outcome("refuse"),
        ),
    ]
    return bench, cases

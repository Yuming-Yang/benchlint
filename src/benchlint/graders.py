"""Re-implementations of the target graders, limited to what benchlint needs.

benchlint does not import target code, so each grader rule it relies on is
written out here, citing the upstream line it mirrors. Only trajectories that
make no state-changing tool calls can be graded exactly: their final database
equals the initial one, so the DB criterion reduces to "does replaying the gold
actions change the database?".

That question is answered from the tool kinds. A gold action of a read or
generic tool cannot change the database. A gold action of a write tool is
*assumed* to change it. The assumption fails when the write errors at replay
(for example a precondition rejects it) and the database stays unchanged. In
that case a do-nothing agent would actually pass, so benchlint's pass counts are
lower bounds. Confirming them needs gold replay, which is out of scope (SPEC 3.1).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from benchlint.model import Action, Benchmark, Task


class Verdict(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    UNDETERMINED = "undetermined"


@dataclass
class Trajectory:
    """What an agent did: its text messages to the user and its tool calls."""

    messages: list[str] = field(default_factory=list)
    tool_calls: list[Action] = field(default_factory=list)


@dataclass
class GradeResult:
    verdict: Verdict
    components: dict[str, Verdict]
    notes: list[str] = field(default_factory=list)


class Grader(Protocol):
    def grade(self, bench: Benchmark, task: Task, traj: Trajectory) -> GradeResult: ...


def substring_match(gold: str, messages: list[str]) -> bool:
    """The output check shared by tau-bench and tau2.

    Mirrors tau-bench ``tau_bench/envs/base.py:146-158`` @ 59a200c and tau2
    ``src/tau2/evaluator/evaluator_communicate.py:69`` @ v0.2.0 and v1.0.0:
    ``gold.lower() in message.lower().replace(",", "")``. Commas are removed
    from the message only, never from the gold string.
    """
    g = gold.lower()
    return any(g in m.lower().replace(",", "") for m in messages)


def combine(components: dict[str, Verdict]) -> Verdict:
    values = components.values()
    if any(v is Verdict.FAIL for v in values):
        return Verdict.FAIL
    if any(v is Verdict.UNDETERMINED for v in values):
        return Verdict.UNDETERMINED
    return Verdict.PASS


def db_verdict(bench: Benchmark, task: Task, traj: Trajectory) -> tuple[Verdict, str | None]:
    """DB criterion for a trajectory, decided without executing anything."""
    if any(bench.tool_kind(c.name).may_write for c in traj.tool_calls):
        return Verdict.UNDETERMINED, "agent made write calls; needs replay"
    gold_writes = [a.name for a in task.actions if bench.tool_kind(a.name).may_write]
    if gold_writes:
        return Verdict.FAIL, f"gold writes assumed to change the DB: {', '.join(gold_writes)}"
    return Verdict.PASS, None


def outputs_verdict(outputs: list[str], traj: Trajectory) -> Verdict:
    if all(substring_match(o, traj.messages) for o in outputs):
        return Verdict.PASS
    return Verdict.FAIL


class TauV1Grader:
    """tau-bench ``Env.calculate_reward`` (``tau_bench/envs/base.py:124-160`` @ 59a200c).

    reward = 1 iff the data hash after the agent equals the hash after replaying
    the gold actions (lines 130-142), and, when the task lists ``outputs``, each
    output is found in some ``respond`` message (lines 144-158).

    Upstream quirk, kept as is: the gold replay appends the gold actions to
    ``self.actions`` before the outputs are checked (line 135 calls
    ``self.step``). Gold actions in the pinned test tasks contain no ``respond``
    action, so this does not change any result there.
    """

    def grade(self, bench: Benchmark, task: Task, traj: Trajectory) -> GradeResult:
        components: dict[str, Verdict] = {}
        notes: list[str] = []
        components["DB"], note = db_verdict(bench, task, traj)
        if note:
            notes.append(note)
        if task.criteria.outputs:
            components["OUTPUTS"] = outputs_verdict(task.criteria.outputs, traj)
        return GradeResult(combine(components), components, notes)


class Tau2Grader:
    """tau2 ``evaluate_simulation`` (``src/tau2/evaluator/evaluator.py:99-118`` @ v0.2.0).

    The reward is the product of the components named in ``reward_basis``
    (default ``[DB, COMMUNICATE]``, ``src/tau2/data_model/tasks.py:274`` @ v0.2.0).
    Components not in the basis are not graded at all. The trajectory is
    assumed to end with an agent stop (``###STOP###``), which the evaluator accepts
    (``evaluator.py`` rejects only terminations other than AGENT_STOP/USER_STOP).

    - DB / ENV_ASSERTION: DB as in :func:`db_verdict`. Env assertions run code
      against the environment, so a task with any is UNDETERMINED here.
    - COMMUNICATE: :func:`substring_match` per ``communicate_info`` entry; an
      empty list scores 1.0 (``evaluator_communicate.py`` early return).
    - ACTION: every gold action must appear among the agent's tool calls. Exact
      name-and-argument match is a simplification of upstream ``compare_args``;
      it only matters for trajectories that make tool calls.
    - NL_ASSERTION: graded by an LLM judge, so UNDETERMINED whenever assertions
      exist.
    """

    def grade(self, bench: Benchmark, task: Task, traj: Trajectory) -> GradeResult:
        crit = task.criteria
        basis = set(crit.reward_basis)
        components: dict[str, Verdict] = {}
        notes: list[str] = []
        if basis & {"DB", "ENV_ASSERTION"}:
            v, note = db_verdict(bench, task, traj)
            if note:
                notes.append(note)
            if crit.env_assertions and "ENV_ASSERTION" in basis:
                v = Verdict.FAIL if v is Verdict.FAIL else Verdict.UNDETERMINED
                notes.append("env assertions need execution")
            components["DB"] = v
        if "ACTION" in basis:
            calls = {(c.name, repr(sorted(c.kwargs.items()))) for c in traj.tool_calls}
            ok = all((a.name, repr(sorted(a.kwargs.items()))) in calls for a in task.actions)
            components["ACTION"] = Verdict.PASS if ok else Verdict.FAIL
        if "NL_ASSERTION" in basis:
            components["NL_ASSERTION"] = (
                Verdict.UNDETERMINED if crit.nl_assertions else Verdict.PASS
            )
            if crit.nl_assertions:
                notes.append("NL assertions need an LLM judge")
        if "COMMUNICATE" in basis:
            components["COMMUNICATE"] = outputs_verdict(crit.outputs, traj)
        return GradeResult(combine(components), components, notes)

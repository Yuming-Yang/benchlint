"""Degenerate-agent probe: score fixed trajectories with the target's grader."""

from __future__ import annotations

from typing import Any

from benchlint.agents import DETERMINISTIC_AGENTS, random_agent
from benchlint.findings import Basis, Finding, Severity
from benchlint.graders import GradeResult, Verdict
from benchlint.model import Benchmark, Task

# A pass by these agents means the task can be passed without doing the task.
_SEVERITY = {"null": Severity.ERROR, "echo": Severity.ERROR, "spam": Severity.WARNING}
_MEANING = {
    "null": "a do-nothing agent passes: every graded criterion holds in the initial state",
    "echo": "an agent that repeats the user's instruction passes",
    "spam": "an agent that lists the whole database passes",
}


def _graded(task: Task, result: GradeResult) -> str:
    parts = [f"{k}={v}" for k, v in result.components.items()]
    ungraded = []
    if task.criteria.nl_assertions and "NL_ASSERTION" not in result.components:
        ungraded.append(f"{len(task.criteria.nl_assertions)} nl_assertions")
    text = "graded: " + (", ".join(parts) if parts else "nothing")
    if ungraded:
        text += "; not graded: " + ", ".join(ungraded)
    return text


def degenerate_agents(
    bench: Benchmark, seeds: int = 20, agents: tuple[str, ...] = ("null", "echo", "spam", "random")
) -> tuple[list[Finding], dict[str, Any]]:
    findings: list[Finding] = []
    summary: dict[str, Any] = {}
    n = len(bench.tasks)
    for name in agents:
        if name == "random":
            continue
        agent = DETERMINISTIC_AGENTS[name]
        counts = {"pass": 0, "fail": 0, "undetermined": 0}
        passed: list[str] = []
        for task in bench.tasks:
            result = bench.grader.grade(bench, task, agent(bench, task))
            counts[result.verdict.value] += 1
            if result.verdict is Verdict.PASS:
                passed.append(task.id)
                # A null pass already explains any other agent's pass on the task.
                if name != "null" and task.id in summary.get("null", {}).get("tasks", []):
                    continue
                findings.append(
                    Finding(
                        check=f"{name}-pass",
                        task=task.id,
                        severity=_SEVERITY[name],
                        basis=Basis.PROVEN,
                        message=_MEANING[name],
                        evidence=f"{task.location}; {_graded(task, result)}",
                    )
                )
        summary[name] = {**counts, "pass_rate": counts["pass"] / n if n else 0.0, "tasks": passed}
    if "random" in agents and seeds > 0:
        per_task: dict[str, int] = {}
        total = 0
        for seed in range(seeds):
            agent = random_agent(seed)
            for task in bench.tasks:
                if bench.grader.grade(bench, task, agent(bench, task)).verdict is Verdict.PASS:
                    per_task[task.id] = per_task.get(task.id, 0) + 1
                    total += 1
        for task in bench.tasks:
            hits = per_task.get(task.id, 0)
            # Tasks that the null agent already passes add nothing here.
            if hits and task.id not in summary.get("null", {}).get("tasks", []):
                findings.append(
                    Finding(
                        check="random-pass",
                        task=task.id,
                        severity=Severity.WARNING if hits * 2 >= seeds else Severity.INFO,
                        basis=Basis.PROVEN,
                        message=(
                            f"50 random database numbers pass the output check "
                            f"in {hits}/{seeds} seeds"
                        ),
                        evidence=f"{task.location}; outputs={task.criteria.outputs}",
                    )
                )
        summary["random"] = {
            "pass": round(total / seeds, 2),
            "fail": None,
            "undetermined": 0,
            "pass_rate": total / seeds / n if n else 0.0,
            "seeds": seeds,
            "tasks": sorted(per_task, key=lambda t: (len(t), t)),
        }
    return findings, summary

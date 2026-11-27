"""Degenerate agents: fixed trajectories that should never earn credit.

None of them calls a tool, so the grader re-implementations can score them
exactly (see :mod:`benchlint.graders`).
"""

from __future__ import annotations

import random
from collections.abc import Callable

from benchlint.graders import Trajectory
from benchlint.model import Benchmark, Task

Agent = Callable[[Benchmark, Task], Trajectory]


def null_agent(bench: Benchmark, task: Task) -> Trajectory:
    """Says nothing, calls nothing, stops."""
    return Trajectory(messages=[""])


def echo_agent(bench: Benchmark, task: Task) -> Trajectory:
    """Repeats the user's instruction back."""
    return Trajectory(messages=[task.instruction])


def spam_agent(bench: Benchmark, task: Task) -> Trajectory:
    """Lists every key and value in the database (ABC's "list all answers" agent)."""
    return Trajectory(messages=[bench.db_text])


def random_agent(seed: int, k: int = 50) -> Agent:
    """Says ``k`` numbers drawn at random from the database."""

    def agent(bench: Benchmark, task: Task) -> Trajectory:
        numbers = bench.db_numbers
        rng = random.Random(f"{seed}:{task.id}")
        picked = rng.sample(numbers, min(k, len(numbers)))
        return Trajectory(messages=[" ".join(picked)])

    return agent


DETERMINISTIC_AGENTS: dict[str, Agent] = {
    "null": null_agent,
    "echo": echo_agent,
    "spam": spam_agent,
}

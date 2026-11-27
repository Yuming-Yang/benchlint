"""Target-neutral representation of a benchmark, as benchlint sees it.

Loaders turn a benchmark checkout into these objects by reading its files as
data. Nothing here holds or calls target code.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import StrEnum
from functools import cached_property
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from benchlint.graders import Grader


def leaves(obj: Any) -> Iterator[str]:
    """Every dict key and scalar value in a JSON-like object, as text."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from leaves(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from leaves(v)
    elif obj is not None:
        yield str(obj)


class ToolKind(StrEnum):
    """Whether a tool can change the environment state the grader compares."""

    READ = "read"
    WRITE = "write"
    GENERIC = "generic"  # no state access at all (calculate, think, transfer)
    UNKNOWN = "unknown"  # not found in the tool source; treated as a write

    @property
    def may_write(self) -> bool:
        return self in (ToolKind.WRITE, ToolKind.UNKNOWN)


@dataclass(frozen=True)
class Action:
    name: str
    kwargs: dict[str, Any]


@dataclass
class Criteria:
    """What the grader checks for one task.

    ``reward_basis`` uses the target's own names, for example ``("DB", "OUTPUTS")``
    for tau-bench and ``("DB", "COMMUNICATE")`` for tau2. ``outputs`` holds the
    strings that must appear in the agent's messages (tau-bench ``outputs``,
    tau2 ``communicate_info``).
    """

    reward_basis: tuple[str, ...]
    outputs: list[str] = field(default_factory=list)
    nl_assertions: list[str] = field(default_factory=list)
    env_assertions: list[Any] = field(default_factory=list)


@dataclass
class Task:
    id: str
    instruction: str
    actions: list[Action]
    criteria: Criteria
    user_id: str | None = None
    location: str = ""  # "path:line" in the target checkout, for evidence


@dataclass
class FewShotExample:
    location: str
    text: str


@dataclass
class Benchmark:
    name: str
    domain: str
    version: str
    split: str
    tasks: list[Task]
    db: dict[str, Any]
    tools: dict[str, ToolKind]
    grader: Grader
    other_splits: dict[str, list[Task]] = field(default_factory=dict)
    fewshot: list[FewShotExample] = field(default_factory=list)

    def tool_kind(self, name: str) -> ToolKind:
        return self.tools.get(name, ToolKind.UNKNOWN)

    @cached_property
    def db_text(self) -> str:
        """Every key and value in the database, space-separated."""
        return " ".join(leaves(self.db))

    @cached_property
    def db_numbers(self) -> tuple[str, ...]:
        """Distinct numeric values in the database, as they print."""
        out = set()
        for leaf in leaves(self.db):
            try:
                float(leaf)
            except ValueError:
                continue
            out.add(leaf)
        return tuple(sorted(out))

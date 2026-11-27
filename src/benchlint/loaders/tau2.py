"""Loader for tau2-bench and its successors (``sierra-research/tau2-bench``).

Layout read (relative to the checkout root)::

    data/tau2/domains/<domain>/tasks.json        task list
    data/tau2/domains/<domain>/db.json           the database
    data/tau2/domains/<domain>/split_tasks.json  optional {split: [task ids]}
    src/tau2/domains/<domain>/tools.py           @is_tool(ToolType.X) decorators

Tasks with an ``initial_state`` (telecom, mock) start from a modified
database, which benchlint v1 does not model, so such domains are rejected.

``reward_basis`` defaults to ``[DB, COMMUNICATE]`` when a task leaves it null,
as in ``src/tau2/data_model/tasks.py`` (line 274 @ v0.2.0, 370 @ v1.0.0).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from benchlint.graders import Tau2Grader
from benchlint.loaders import LoaderError, git_revision
from benchlint.model import Action, Benchmark, Criteria, Task
from benchlint.toolscan import classify_tau2_tool_source

DEFAULT_REWARD_BASIS = ("DB", "COMMUNICATE")


def instruction_text(task: dict[str, Any]) -> str:
    """Everything the simulated user is told, which is what an echo agent can repeat."""
    scenario = task.get("user_scenario") or {}
    parts: list[str] = []
    persona = scenario.get("persona")
    if isinstance(persona, str):
        parts.append(persona)
    instructions = scenario.get("instructions")
    if isinstance(instructions, str):
        parts.append(instructions)
    elif isinstance(instructions, dict):
        parts += [v for k, v in instructions.items() if k != "domain" and isinstance(v, str)]
    return "\n\n".join(parts)


def supported(tasks_file: Path) -> bool:
    """A task list benchlint can model: dicts that all start from ``db.json``."""
    tasks = json.loads(tasks_file.read_text())
    return (
        isinstance(tasks, list)
        and all(isinstance(t, dict) for t in tasks)
        and not any(t.get("initial_state") for t in tasks)
    )


def parse_task(raw: dict[str, Any], location: str) -> Task:
    crit = raw.get("evaluation_criteria") or {}
    actions = [
        Action(name=a["name"], kwargs=a.get("arguments") or {}) for a in crit.get("actions") or []
    ]
    basis = tuple(crit.get("reward_basis") or DEFAULT_REWARD_BASIS)
    user_id = next((a.kwargs["user_id"] for a in actions if "user_id" in a.kwargs), None)
    return Task(
        id=str(raw["id"]),
        instruction=instruction_text(raw),
        actions=actions,
        criteria=Criteria(
            reward_basis=basis,
            outputs=list(crit.get("communicate_info") or []),
            nl_assertions=list(crit.get("nl_assertions") or []),
            env_assertions=list(crit.get("env_assertions") or []),
        ),
        user_id=user_id,
        location=location,
    )


def load(root: Path, domain: str) -> Benchmark:
    data_dir = root / "data" / "tau2" / "domains" / domain
    tasks_file = data_dir / "tasks.json"
    tools_file = root / "src" / "tau2" / "domains" / domain / "tools.py"
    if not tasks_file.is_file():
        raise LoaderError(f"{tasks_file}: missing")
    rel = str(tasks_file.relative_to(root))
    if not supported(tasks_file):
        raise LoaderError(f"{rel}: not a task list starting from db.json (initial_state?)")
    raw_tasks = json.loads(tasks_file.read_text())
    tasks = [parse_task(t, f"{rel}#id={t['id']}") for t in raw_tasks]
    db_file = data_dir / "db.json"
    db = json.loads(db_file.read_text()) if db_file.is_file() else {}
    tools = classify_tau2_tool_source(tools_file.read_text()) if tools_file.is_file() else {}
    return Benchmark(
        name="tau2-bench",
        domain=domain,
        version=git_revision(root),
        split="all",
        tasks=tasks,
        db=db,
        tools=tools,
        grader=Tau2Grader(),
    )

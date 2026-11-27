"""Loader for tau-bench v1 (``sierra-research/tau-bench``).

Layout read (relative to the checkout root)::

    tau_bench/envs/<domain>/tasks_<split>.py   TASKS = [Task(...), ...] literals
    tau_bench/envs/<domain>/data/*.json        the database, one file per table
    tau_bench/envs/<domain>/tools/*.py         tool classes (scanned, not run)
    few_shot_data/Mock<Domain>DomainEnv-few_shot.jsonl

Task files are Python, so they are parsed with ``ast`` and every field must be
a literal (``ast.literal_eval``). The task id is the index in ``TASKS``, which
is how tau-bench numbers tasks (``task_index``).
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

from benchlint.graders import TauV1Grader
from benchlint.loaders import LoaderError, git_revision
from benchlint.model import Action, Benchmark, Criteria, FewShotExample, Task
from benchlint.toolscan import classify_v1_tools


def _kwargs(call: ast.Call, where: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for kw in call.keywords:
        if kw.arg is None:
            raise LoaderError(f"{where}: **kwargs in a task literal")
        if kw.arg == "actions":
            out[kw.arg] = kw.value
            continue
        try:
            out[kw.arg] = ast.literal_eval(kw.value)
        except ValueError as exc:
            raise LoaderError(f"{where}: field {kw.arg!r} is not a literal") from exc
    return out


def _call_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id
    return None


def parse_tasks(source: str, filename: str) -> list[Task]:
    """Parse ``TASKS = [Task(...), ...]`` (or ``TASKS_TEST`` etc.) from a task module."""
    tree = ast.parse(source)
    tasks_list: ast.List | None = None
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id.startswith("TASKS") for t in node.targets)
            and isinstance(node.value, ast.List)
        ):
            tasks_list = node.value
    if tasks_list is None:
        raise LoaderError(f"{filename}: no TASKS... = [...] list")
    tasks: list[Task] = []
    for index, elt in enumerate(tasks_list.elts):
        where = f"{filename}:{elt.lineno}"
        if _call_name(elt) != "Task":
            raise LoaderError(f"{where}: TASKS element is not a Task(...) call")
        fields = _kwargs(elt, where)
        actions: list[Action] = []
        actions_node = fields.get("actions")
        if not isinstance(actions_node, ast.List):
            raise LoaderError(f"{where}: actions is not a list literal")
        for a in actions_node.elts:
            if _call_name(a) != "Action":
                raise LoaderError(f"{filename}:{a.lineno}: action is not an Action(...) call")
            akw = _kwargs(a, f"{filename}:{a.lineno}")
            actions.append(Action(name=akw["name"], kwargs=akw.get("kwargs", {})))
        tasks.append(
            Task(
                id=str(index),
                instruction=fields.get("instruction", ""),
                actions=actions,
                criteria=Criteria(
                    reward_basis=("DB", "OUTPUTS"), outputs=list(fields.get("outputs", []))
                ),
                user_id=fields.get("user_id"),
                location=where,
            )
        )
    return tasks


def load_db(data_dir: Path) -> dict[str, Any]:
    return {p.stem: json.loads(p.read_text()) for p in sorted(data_dir.glob("*.json"))}


def load_fewshot(path: Path, rel: str) -> list[FewShotExample]:
    if not path.is_file():
        return []
    out = []
    for lineno, line in enumerate(path.read_text().splitlines(), start=1):
        if line.strip():
            record = json.loads(line)
            out.append(FewShotExample(f"{rel}:{lineno}", record.get("messages_display", "")))
    return out


def load(root: Path, domain: str, split: str = "test") -> Benchmark:
    env_dir = root / "tau_bench" / "envs" / domain
    task_file = env_dir / f"tasks_{split}.py"
    if not task_file.is_file():
        raise LoaderError(f"{task_file}: missing")

    def rel(p: Path) -> str:
        return str(p.relative_to(root))

    tasks = parse_tasks(task_file.read_text(), rel(task_file))
    other = {}
    for path in sorted(env_dir.glob("tasks_*.py")):
        name = path.stem.removeprefix("tasks_")
        if name != split:
            other[name] = parse_tasks(path.read_text(), rel(path))
    fewshot_file = root / "few_shot_data" / f"Mock{domain.capitalize()}DomainEnv-few_shot.jsonl"
    return Benchmark(
        name="tau-bench",
        domain=domain,
        version=git_revision(root),
        split=split,
        tasks=tasks,
        db=load_db(env_dir / "data"),
        tools=classify_v1_tools(env_dir / "tools"),
        grader=TauV1Grader(),
        other_splits=other,
        fewshot=load_fewshot(fewshot_file, rel(fewshot_file)),
    )

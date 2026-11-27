"""Static checks on task data. Nothing is executed and no grader is involved."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Iterator
from typing import Any

from benchlint.findings import Basis, Finding, Severity
from benchlint.model import Benchmark, Task, leaves

# Near-duplicate threshold on word 5-shingle Jaccard similarity.
NEAR_DUPLICATE_JACCARD = 0.8
_WORD = re.compile(r"[a-z0-9_#]+")


def _shingles(text: str, k: int = 5) -> set[tuple[str, ...]]:
    words = _WORD.findall(text.lower())
    return {tuple(words[i : i + k]) for i in range(max(1, len(words) - k + 1))}


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def _gold_key(task: Task) -> str:
    return json.dumps(
        [[a.name, a.kwargs] for a in task.actions] + [sorted(task.criteria.outputs)],
        sort_keys=True,
    )


# ---------------------------------------------------------------------------
# Leakage and duplication
# ---------------------------------------------------------------------------


_CONTENT_WORD = re.compile(r"[a-z]{4,}")


def _content_words(text: str) -> set[str]:
    return set(_CONTENT_WORD.findall(text.lower()))


def user_turns(transcript: str) -> str:
    """The simulated user's lines of a ``messages_display`` transcript."""
    return "\n".join(
        line.removeprefix("user:") for line in transcript.splitlines() if line.startswith("user:")
    )


def fewshot_leak(bench: Benchmark) -> list[Finding]:
    """Few-shot examples that are worked solutions of test tasks (HAL's finding).

    Each example's user turns are compared with every task instruction by
    content-word Jaccard similarity. An example is attributed to a test task
    when (1) its closest task over all tasks is a test task, (2) that task's
    user id appears in the example, and (3) if the benchmark has other splits,
    no task of those splits is as close. Condition (3) separates "the same
    customer appears in a training task" from "this example is a test task".
    Basis: heuristic. The evidence lists both similarities so a reader can judge.
    """
    if not bench.fewshot:
        return []
    others = [(split, t) for split, ts in bench.other_splits.items() for t in ts]
    test_words = [(t, _content_words(t.instruction)) for t in bench.tasks]
    other_words = [(s, t, _content_words(t.instruction)) for s, t in others]
    matches: dict[str, list[str]] = defaultdict(list)
    for ex in bench.fewshot:
        words = _content_words(user_turns(ex.text))
        if not words:
            continue
        best_test = max(((_jaccard(words, w), t) for t, w in test_words), key=lambda p: p[0])
        best_other = max(
            ((_jaccard(words, w), f"{s} task {t.id}") for s, t, w in other_words),
            key=lambda p: p[0],
            default=(0.0, "none"),
        )
        sim, task = best_test
        if sim == 0 or not task.user_id or task.user_id not in ex.text:
            continue
        if best_other[0] >= sim:
            continue
        matches[task.id].append(
            f"{ex.location} (similarity {sim:.2f}; closest other split: "
            f"{best_other[1]} at {best_other[0]:.2f})"
        )
    findings = []
    for task in bench.tasks:
        if task.id in matches:
            hits = matches[task.id]
            findings.append(
                Finding(
                    "fewshot-leak",
                    task.id,
                    Severity.ERROR,
                    Basis.HEURISTIC,
                    f"{len(hits)} few-shot example(s) appear to be a worked solution of this task",
                    f"{task.location}; {'; '.join(hits)}",
                )
            )
    return findings


def split_overlap(bench: Benchmark) -> list[Finding]:
    findings: list[Finding] = []
    for split, others in bench.other_splits.items():
        by_instruction = {t.instruction: t for t in others}
        by_gold = {(t.user_id, _gold_key(t)): t for t in others if t.actions}
        shingles = [(t, _shingles(t.instruction)) for t in others]
        for task in bench.tasks:
            exact = by_instruction.get(task.instruction) or by_gold.get(
                (task.user_id, _gold_key(task))
            )
            if exact is not None:
                findings.append(
                    Finding(
                        "split-overlap",
                        task.id,
                        Severity.ERROR,
                        Basis.PROVEN,
                        f"identical instruction or (user, gold) in split {split!r}",
                        f"{task.location} = {exact.location}",
                    )
                )
                continue
            mine = _shingles(task.instruction)
            best = max(
                ((_jaccard(mine, s), t) for t, s in shingles), default=None, key=lambda p: p[0]
            )
            if best and best[0] >= NEAR_DUPLICATE_JACCARD:
                findings.append(
                    Finding(
                        "split-overlap",
                        task.id,
                        Severity.WARNING,
                        Basis.HEURISTIC,
                        f"near-identical instruction in split {split!r} (Jaccard {best[0]:.2f})",
                        f"{task.location} ~ {best[1].location}",
                    )
                )
    return findings


def duplicate_tasks(bench: Benchmark) -> list[Finding]:
    findings: list[Finding] = []
    seen: dict[tuple[str, str], Task] = {}
    for task in bench.tasks:
        key = (task.instruction, _gold_key(task))
        if key in seen:
            findings.append(
                Finding(
                    "duplicate-task",
                    task.id,
                    Severity.WARNING,
                    Basis.PROVEN,
                    f"identical instruction and gold as task {seen[key].id}",
                    task.location,
                )
            )
        else:
            seen[key] = task
    return findings


# ---------------------------------------------------------------------------
# Gold actions against the database
# ---------------------------------------------------------------------------


def _id_args(kwargs: dict[str, Any]) -> Iterator[tuple[str, str]]:
    for key, value in kwargs.items():
        if key.endswith("_id") and isinstance(value, str):
            yield key, value
        elif key.endswith("_ids") and isinstance(value, list):
            yield from ((key, v) for v in value if isinstance(v, str))


def dangling_ids(bench: Benchmark) -> list[Finding]:
    """Gold arguments named ``*_id``/``*_ids`` whose value is nowhere in the database.

    Two exclusions keep this to likely annotation errors:

    - ids that appear in the instruction (``provide 9502126 first``): the
      scenario has the user give a wrong id on purpose, and the gold lookup
      reproduces that;
    - ids used after an earlier gold write in the same task, which may create
      them (a new booking).

    A dangling id in a write action is an error. In a read action it only
    makes the gold trajectory contain a failed lookup, so it is a warning.
    """
    known = set(leaves(bench.db))
    findings: list[Finding] = []
    for task in bench.tasks:
        missing: list[str] = []
        in_write = False
        wrote = False
        for action in task.actions:
            is_write = bench.tool_kind(action.name).may_write
            for key, value in _id_args(action.kwargs):
                if value in known or wrote or value.lstrip("#") in task.instruction:
                    continue
                missing.append(f"{action.name}({key}={value!r})")
                in_write = in_write or is_write
            wrote = wrote or is_write
        if missing:
            findings.append(
                Finding(
                    "dangling-id",
                    task.id,
                    Severity.ERROR if in_write else Severity.WARNING,
                    Basis.PROVEN,
                    "gold action refers to an id that is not in the database",
                    f"{task.location}; {'; '.join(missing)}",
                )
            )
    return findings


def noop_writes(bench: Benchmark) -> list[Finding]:
    """Gold writes whose ``X`` and ``new_X`` arguments are equal (swap an item for itself)."""
    findings: list[Finding] = []
    for task in bench.tasks:
        for action in task.actions:
            if not bench.tool_kind(action.name).may_write:
                continue
            same = [
                k
                for k, v in action.kwargs.items()
                if f"new_{k}" in action.kwargs and action.kwargs[f"new_{k}"] == v
            ]
            if same:
                findings.append(
                    Finding(
                        "noop-write",
                        task.id,
                        Severity.ERROR,
                        Basis.PROVEN,
                        f"gold {action.name} replaces {', '.join(same)} with the same value",
                        f"{task.location}; {action.name}("
                        + ", ".join(f"{k}={action.kwargs[k]!r}" for k in same)
                        + ")",
                    )
                )
    return findings


def _people(obj: Any) -> Iterator[dict[str, Any]]:
    if isinstance(obj, dict):
        if {"first_name", "last_name", "dob"} <= obj.keys():
            yield obj
        for v in obj.values():
            yield from _people(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _people(v)


def _user_scope(bench: Benchmark, user_id: str | None) -> Any:
    if user_id:
        for table in bench.db.values():
            if isinstance(table, dict) and user_id in table:
                return table[user_id]
    return None


def db_contradictions(bench: Benchmark) -> list[Finding]:
    """Gold passengers that disagree with the user's own saved records.

    Within the task user's database record, a gold person whose name matches a
    saved person but whose date of birth differs (or whose date of birth
    matches one saved person under a different name) is reported.
    """
    findings: list[Finding] = []
    for task in bench.tasks:
        scope = _user_scope(bench, task.user_id)
        if scope is None:
            continue
        saved = list(_people(scope))
        by_name = defaultdict(set)
        by_dob = defaultdict(set)
        for p in saved:
            name = (p["first_name"].lower(), p["last_name"].lower())
            by_name[name].add(p["dob"])
            by_dob[p["dob"]].add(name)
        problems = []
        for action in task.actions:
            for p in _people(action.kwargs):
                name = (str(p["first_name"]).lower(), str(p["last_name"]).lower())
                if name in by_name and p["dob"] not in by_name[name]:
                    problems.append(
                        f"{' '.join(name)} dob {p['dob']} vs saved {sorted(by_name[name])}"
                    )
                elif name not in by_name and len(by_dob.get(p["dob"], ())) == 1:
                    other = next(iter(by_dob[p["dob"]]))
                    problems.append(f"{' '.join(name)} has the dob of saved {' '.join(other)}")
        if problems:
            findings.append(
                Finding(
                    "db-contradiction",
                    task.id,
                    Severity.WARNING,
                    Basis.HEURISTIC,
                    "gold person details disagree with the user's saved records",
                    f"{task.location}; {'; '.join(sorted(set(problems)))}",
                )
            )
    return findings


# ---------------------------------------------------------------------------
# Grading configuration
# ---------------------------------------------------------------------------


def ungraded_criteria(bench: Benchmark) -> list[Finding]:
    findings: list[Finding] = []
    for task in bench.tasks:
        crit = task.criteria
        basis = set(crit.reward_basis)
        if crit.nl_assertions and "NL_ASSERTION" not in basis:
            findings.append(
                Finding(
                    "ungraded-criteria",
                    task.id,
                    Severity.INFO,
                    Basis.PROVEN,
                    f"{len(crit.nl_assertions)} nl_assertions are not in reward_basis "
                    f"{list(crit.reward_basis)} and are never graded",
                    task.location,
                )
            )
        if crit.outputs and not basis & {"OUTPUTS", "COMMUNICATE"}:
            # With NL assertions graded, an LLM judge may check the same facts.
            judged = "NL_ASSERTION" in basis and bool(crit.nl_assertions)
            findings.append(
                Finding(
                    "ungraded-criteria",
                    task.id,
                    Severity.INFO if judged else Severity.WARNING,
                    Basis.PROVEN,
                    f"communicate_info {crit.outputs} is not in reward_basis "
                    f"{list(crit.reward_basis)} and is never string-matched"
                    + ("; check that the nl_assertions cover it" if judged else ""),
                    task.location,
                )
            )
    return findings


ALL_CHECKS = (
    fewshot_leak,
    split_overlap,
    duplicate_tasks,
    dangling_ids,
    noop_writes,
    db_contradictions,
    ungraded_criteria,
)


def run_static(bench: Benchmark) -> list[Finding]:
    return [f for check in ALL_CHECKS for f in check(bench)]

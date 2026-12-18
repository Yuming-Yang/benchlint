"""Opt-in comparison of two few-shot leak rules. Not part of ``benchlint scan``.

``benchlint``
    :func:`benchlint.static.fewshot_leak`, called unchanged on one example at a time.

``reference``
    An offline re-implementation of the overlap rule proposed in
    sierra-research/tau-bench#100 (``check_few_shot_overlap.py`` at ``5ab1fad``).
    It is written from that file's description and constants; upstream code is
    neither imported nor executed. Tasks come from benchlint's own loader.

Both rules attribute a demonstration to at most one test task. Their outcomes are
review leads, not proof that a demonstration was built from a test task.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from benchlint.graders import TauV1Grader
from benchlint.model import Benchmark, Criteria, FewShotExample, Task
from benchlint.static import _content_words, _jaccard, fewshot_leak, user_turns

# The 64 stopwords of the #100 script.
_STOPWORD_TEXT = (
    "a an and are as at be been but by can could did do does for from had has "
    "have he her his i if in into is it its me my no not of on or our she so "
    "than that the their them then there these they this to was we were what "
    "when where which who will with would you your"
)
REFERENCE_STOPWORDS = frozenset(_STOPWORD_TEXT.split())
_REFERENCE_WORD = re.compile(r"[a-z0-9]+")
_TURN_START = re.compile(r"\n(?=(?:user|assistant|tool):)")

LABELS = ("leak", "clean_hard_negative", "ambiguous_review")
RULES = ("benchlint", "reference")


def reference_words(text: str) -> set[str]:
    return {w for w in _REFERENCE_WORD.findall(text.lower()) if w not in REFERENCE_STOPWORDS}


def reference_user_turns(transcript: str) -> str:
    """User turns including their continuation lines.

    A turn runs until the next line that starts with a role prefix, so a user
    message that spans several lines is kept whole.
    """
    return "\n".join(
        chunk.removeprefix("user:")
        for chunk in _TURN_START.split(transcript)
        if chunk.startswith("user:")
    )


def _reference_jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


@dataclass(frozen=True)
class Attribution:
    """One rule's view of one demonstration."""

    flagged: bool
    task_id: str | None  # the attributed test task when flagged
    best_test_id: str | None  # the closest test task, flagged or not
    best_test_sim: float
    best_test_user_id_present: bool
    best_other: str | None  # "<split> task <id>", or None without other splits
    best_other_sim: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "flagged": self.flagged,
            "task_id": self.task_id,
            "best_test_id": self.best_test_id,
            "best_test_sim": round(self.best_test_sim, 4),
            "best_test_user_id_present": self.best_test_user_id_present,
            "best_other": self.best_other,
            "best_other_sim": round(self.best_other_sim, 4),
        }


def _closest(words: set[str], bench: Benchmark, tokenize, jaccard) -> tuple:
    """Closest test task and closest other-split task; the first maximum wins."""
    best_test: tuple[float, Task | None] = (0.0, None)
    for task in bench.tasks:
        sim = jaccard(words, tokenize(task.instruction))
        if sim > best_test[0]:
            best_test = (sim, task)
    best_other: tuple[float, str | None] = (0.0, None)
    for split, tasks in bench.other_splits.items():
        for task in tasks:
            sim = jaccard(words, tokenize(task.instruction))
            if sim > best_other[0]:
                best_other = (sim, f"{split} task {task.id}")
    return best_test, best_other


def _attribution(flagged_id: str | None, best_test, best_other, text: str) -> Attribution:
    sim, task = best_test
    return Attribution(
        flagged=flagged_id is not None,
        task_id=flagged_id,
        best_test_id=task.id if task else None,
        best_test_sim=sim,
        best_test_user_id_present=bool(task and task.user_id and task.user_id in text),
        best_other=best_other[1],
        best_other_sim=best_other[0],
    )


def benchlint_attribution(bench: Benchmark, example: FewShotExample) -> Attribution:
    """The decision is taken by ``fewshot_leak`` itself; the scores are for display."""
    findings = fewshot_leak(replace(bench, fewshot=[example]))
    flagged_id = findings[0].task if findings else None
    words = _content_words(user_turns(example.text))
    best_test, best_other = _closest(words, bench, _content_words, _jaccard)
    return _attribution(flagged_id, best_test, best_other, example.text)


def reference_attribution(bench: Benchmark, example: FewShotExample) -> Attribution:
    """Flag iff the closest task of all splits is a test task, strictly closer than
    every non-test task, and that task's user id occurs in the demonstration."""
    words = reference_words(reference_user_turns(example.text))
    best_test, best_other = _closest(words, bench, reference_words, _reference_jaccard)
    sim, task = best_test
    flagged = (
        task is not None
        and sim > best_other[0]
        and bool(task.user_id)
        and task.user_id in example.text
    )
    return _attribution(task.id if flagged else None, best_test, best_other, example.text)


def compare(bench: Benchmark) -> dict[str, Any]:
    """Both rules on every demonstration of ``bench``; ``line`` is 1-based."""
    rows = []
    for example in bench.fewshot:
        mine = benchlint_attribution(bench, example)
        ref = reference_attribution(bench, example)
        rows.append(
            {
                "line": int(example.location.rsplit(":", 1)[1]),
                "benchlint": mine.as_dict(),
                "reference": ref.as_dict(),
            }
        )
    both = [r for r in rows if r["benchlint"]["flagged"] and r["reference"]["flagged"]]
    return {
        "domain": bench.domain,
        "version": bench.version,
        "demonstrations": len(rows),
        "benchlint_flagged": sum(r["benchlint"]["flagged"] for r in rows),
        "reference_flagged": sum(r["reference"]["flagged"] for r in rows),
        "both_flagged": len(both),
        "same_task_when_both": sum(
            r["benchlint"]["task_id"] == r["reference"]["task_id"] for r in both
        ),
        "benchlint_only": [
            r["line"] for r in rows if r["benchlint"]["flagged"] and not r["reference"]["flagged"]
        ],
        "reference_only": [
            r["line"] for r in rows if r["reference"]["flagged"] and not r["benchlint"]["flagged"]
        ],
        "rows": rows,
    }


# ---------------------------------------------------------------------------
# Challenge suite
# ---------------------------------------------------------------------------


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_suite(path: Path) -> list[dict[str, Any]]:
    cases = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    for case in cases:
        if case["label"] not in LABELS:
            raise ValueError(f"{path}: case {case['case_id']}: unknown label {case['label']!r}")
    return cases


def case_benchmark(case: dict[str, Any]) -> Benchmark:
    """A one-demonstration benchmark holding the case's tasks."""

    def make(raw: dict[str, Any]) -> Task:
        return Task(
            id=str(raw["id"]),
            instruction=raw["instruction"],
            actions=[],
            criteria=Criteria(reward_basis=("DB", "OUTPUTS")),
            user_id=raw["user_id"],
            location=f"{case['case_id']}:{raw['id']}",
        )

    others: dict[str, list[Task]] = {}
    for raw in case["other_tasks"]:
        others.setdefault(raw["split"], []).append(make(raw))
    return Benchmark(
        name="fewshot-challenge",
        domain=case["domain"],
        version="frozen",
        split="test",
        tasks=[make(raw) for raw in case["test_tasks"]],
        db={},
        tools={},
        grader=TauV1Grader(),
        other_splits=others,
        fewshot=[FewShotExample(f"{case['case_id']}:1", case["example"])],
    )


def _metrics(outcomes: list[tuple[dict[str, Any], Attribution]]) -> dict[str, Any]:
    leak = [(c, a) for c, a in outcomes if c["label"] == "leak"]
    clean = [(c, a) for c, a in outcomes if c["label"] == "clean_hard_negative"]
    ambiguous = [(c, a) for c, a in outcomes if c["label"] == "ambiguous_review"]
    tp = sum(a.flagged and a.task_id == str(c["leaked_test_task_id"]) for c, a in leak)
    wrong_task = sum(a.flagged and a.task_id != str(c["leaked_test_task_id"]) for c, a in leak)
    fp = sum(a.flagged for _, a in clean)
    flagged_scored = tp + wrong_task + fp
    return {
        "leak_cases": len(leak),
        "leak_flagged_right_task": tp,
        "leak_flagged_wrong_task": wrong_task,
        "leak_missed": len(leak) - tp - wrong_task,
        "clean_cases": len(clean),
        "clean_flagged": fp,
        "ambiguous_cases": len(ambiguous),
        "ambiguous_flagged": sum(a.flagged for _, a in ambiguous),
        "recall": tp / len(leak) if leak else None,
        "precision": tp / flagged_scored if flagged_scored else None,
        "false_positive_rate": fp / len(clean) if clean else None,
    }


def evaluate_suite(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Both rules on every case. ``ambiguous_review`` cases are counted, not scored."""
    rows = []
    outcomes: dict[str, list[tuple[dict[str, Any], Attribution]]] = {r: [] for r in RULES}
    for case in cases:
        bench = case_benchmark(case)
        example = bench.fewshot[0]
        result = {
            "benchlint": benchlint_attribution(bench, example),
            "reference": reference_attribution(bench, example),
        }
        for rule in RULES:
            outcomes[rule].append((case, result[rule]))
        rows.append(
            {
                "case_id": case["case_id"],
                "category": case["category"],
                "label": case["label"],
                "leaked_test_task_id": case["leaked_test_task_id"],
                **{rule: result[rule].as_dict() for rule in RULES},
            }
        )
    categories = sorted({c["category"] for c in cases})
    return {
        "cases": len(cases),
        "labels": {label: sum(c["label"] == label for c in cases) for label in LABELS},
        "overall": {rule: _metrics(outcomes[rule]) for rule in RULES},
        "by_category": {
            cat: {
                rule: _metrics([(c, a) for c, a in outcomes[rule] if c["category"] == cat])
                for rule in RULES
            }
            for cat in categories
        },
        "rows": rows,
    }

"""Opt-in sensitivity study of a minimum-similarity floor. Not part of ``benchlint scan``.

Neither rule in :mod:`benchlint.fewshot_compare` has a minimum similarity: a
demonstration is flagged whenever its closest test task has the right user id
and no task of another split is as close. This module asks what a floor would
change. A floor is applied after the rule has decided: a flag is kept only when
the similarity to the attributed test task is at or above the floor. The rules
themselves are called unchanged, so a floor of 0.0 reproduces them.

The grid was fixed before any labelled set was evaluated and is not tuned.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from benchlint.fewshot_compare import (
    RULES,
    Attribution,
    _metrics,
    benchlint_attribution,
    case_benchmark,
    reference_attribution,
)
from benchlint.model import Benchmark

FLOORS = (0.0, 0.05, 0.08, 0.10, 0.12, 0.15, 0.20)
_ATTRIBUTE = {"benchlint": benchlint_attribution, "reference": reference_attribution}


def apply_floor(attribution: Attribution, floor: float) -> Attribution:
    """Drop a flag whose similarity to the attributed test task is below ``floor``."""
    if attribution.flagged and attribution.best_test_sim < floor:
        return replace(attribution, flagged=False, task_id=None)
    return attribution


def sweep_benchmark(bench: Benchmark) -> dict[str, Any]:
    """Flag counts per floor on every demonstration of ``bench``; ``line`` is 1-based.

    ``dropped`` lists the demonstrations flagged without a floor and no longer
    flagged at this floor, so it is cumulative along the grid.
    """
    rows = []
    for example in bench.fewshot:
        line = int(example.location.rsplit(":", 1)[1])
        rows.append((line, {rule: _ATTRIBUTE[rule](bench, example) for rule in RULES}))
    out: dict[str, Any] = {
        "domain": bench.domain,
        "version": bench.version,
        "demonstrations": len(rows),
        "floors": [],
    }
    for floor in FLOORS:
        entry: dict[str, Any] = {"floor": floor}
        for rule in RULES:
            base = [(line, a[rule]) for line, a in rows if a[rule].flagged]
            dropped = [(line, a) for line, a in base if not apply_floor(a, floor).flagged]
            entry[rule] = {
                "flagged": len(base) - len(dropped),
                "dropped": [
                    {"line": line, "task_id": a.task_id, "similarity": round(a.best_test_sim, 4)}
                    for line, a in dropped
                ],
            }
        out["floors"].append(entry)
    return out


def sweep_suite(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Both rules at every floor on a labelled suite.

    Metrics follow :func:`benchlint.fewshot_compare.evaluate_suite`: a leak
    counts as found only when the labelled test task is named, and
    ``ambiguous_review`` cases are counted but not scored. ``lost_leaks`` are
    leaks found without a floor and missed at this floor; ``removed_clean``
    are clean cases flagged without a floor and not at this floor.
    """
    base: list[tuple[dict[str, Any], dict[str, Attribution]]] = []
    for case in cases:
        bench = case_benchmark(case)
        example = bench.fewshot[0]
        base.append((case, {rule: _ATTRIBUTE[rule](bench, example) for rule in RULES}))
    categories = sorted({c["category"] for c in cases})
    floors = []
    for floor in FLOORS:
        entry: dict[str, Any] = {"floor": floor}
        for rule in RULES:
            outcomes = [(c, apply_floor(a[rule], floor)) for c, a in base]
            found = {
                c["case_id"]: a.flagged and a.task_id == str(c["leaked_test_task_id"])
                for c, a in outcomes
            }
            entry[rule] = {
                **_metrics(outcomes),
                "by_category": {
                    cat: _metrics([(c, a) for c, a in outcomes if c["category"] == cat])
                    for cat in categories
                },
                "false_positives": [
                    c["case_id"]
                    for c, a in outcomes
                    if c["label"] == "clean_hard_negative" and a.flagged
                ],
                "false_negatives": [
                    c["case_id"]
                    for c, _ in outcomes
                    if c["label"] == "leak" and not found[c["case_id"]]
                ],
                "lost_leaks": [
                    c["case_id"]
                    for c, a in base
                    if c["label"] == "leak"
                    and a[rule].flagged
                    and a[rule].task_id == str(c["leaked_test_task_id"])
                    and not found[c["case_id"]]
                ],
                "removed_clean": [
                    c["case_id"]
                    for (c, a), (_, kept) in zip(base, outcomes, strict=True)
                    if c["label"] == "clean_hard_negative" and a[rule].flagged and not kept.flagged
                ],
            }
        floors.append(entry)
    return {
        "cases": len(cases),
        "floors": floors,
        "rows": [
            {
                "case_id": c["case_id"],
                "category": c["category"],
                "label": c["label"],
                "leaked_test_task_id": c["leaked_test_task_id"],
                **{rule: a[rule].as_dict() for rule in RULES},
            }
            for c, a in base
        ],
    }

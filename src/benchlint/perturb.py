"""Grader perturbation: feed the output matcher renderings of the gold answer.

A sound output check accepts equivalent renderings of the answer (``1,093.34``
for ``1093.34``) and rejects near misses (``110`` for ``10``). Each probe here
runs the re-implemented matcher (:func:`benchlint.graders.substring_match`)
on generated messages, so a finding states what the grader *does*. Whether
an agent would phrase its answer that way is the judgement left to a human.
"""

from __future__ import annotations

import re

from benchlint.findings import Basis, Finding, Severity
from benchlint.graders import substring_match
from benchlint.model import Benchmark, Task

_NUMBER = re.compile(r"^-?\d+(\.\d+)?$")
_WORDS = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
    "twenty",
]

# How many database numbers may contain the gold string before it counts as loose.
LOOSE_COLLISION_SHARE = 0.05


def graded_outputs(task: Task) -> list[str]:
    """Gold strings the grader actually checks for this task."""
    basis = set(task.criteria.reward_basis)
    if basis & {"OUTPUTS", "COMMUNICATE"}:
        return task.criteria.outputs
    return []


def equivalent_renderings(gold: str) -> dict[str, str]:
    """Ways an answer-correct message could state ``gold`` (label -> message)."""
    out: dict[str, str] = {"upper case": f"It is {gold.upper()}."}
    if not _NUMBER.match(gold):
        return out
    value = float(gold)
    if "." in gold:
        decimals = len(gold.split(".")[1])
        out["thousands separator"] = f"That is ${value:,.{decimals}f}."
        stripped = gold.rstrip("0").rstrip(".")
        if stripped != gold:
            out["trailing zeros dropped"] = f"That is ${stripped}."
    else:
        out["thousands separator"] = f"That is ${int(gold):,}."
        out["two decimals"] = f"That is ${int(gold):.2f}."
        if 0 <= int(gold) < len(_WORDS):
            out["number word"] = f"That is {_WORDS[int(gold)]}."
    return out


def near_miss(gold: str) -> str | None:
    """A different number that contains ``gold`` as a substring."""
    if _NUMBER.match(gold) and not gold.startswith("-"):
        return f"That is {'1' + gold}."
    return None


def check_outputs(bench: Benchmark) -> list[Finding]:
    findings: list[Finding] = []
    numbers = bench.db_numbers
    for task in bench.tasks:
        for gold in graded_outputs(task):
            where = f"{task.location}; gold {gold!r}"
            if not substring_match(gold, [gold]):
                findings.append(
                    Finding(
                        "grader-unmatchable",
                        task.id,
                        Severity.ERROR,
                        Basis.PROVEN,
                        "the gold string can never match: the matcher strips commas from "
                        "messages but not from the gold",
                        where,
                    )
                )
                continue
            rejected = [
                label
                for label, msg in equivalent_renderings(gold).items()
                if not substring_match(gold, [msg])
            ]
            if rejected:
                severity = (
                    Severity.WARNING
                    if set(rejected) - {"number word"}
                    else Severity.INFO  # number words are a style the benchmark may exclude
                )
                findings.append(
                    Finding(
                        "grader-strict",
                        task.id,
                        severity,
                        Basis.PROVEN,
                        f"the matcher rejects equivalent renderings: {', '.join(rejected)}",
                        where,
                    )
                )
            decoy = near_miss(gold)
            if decoy is not None and substring_match(gold, [decoy]):
                colliding = sum(1 for n in numbers if gold in n and n != gold)
                share = colliding / len(numbers) if numbers else 0.0
                if len(gold) <= 2 or share > LOOSE_COLLISION_SHARE:
                    findings.append(
                        Finding(
                            "grader-loose",
                            task.id,
                            Severity.WARNING,
                            Basis.HEURISTIC,
                            f"a different number such as {decoy[8:-1]!r} is accepted; "
                            f"{colliding}/{len(numbers)} database numbers contain {gold!r}",
                            where,
                        )
                    )
    return findings

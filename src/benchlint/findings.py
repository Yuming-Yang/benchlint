"""Findings and report rendering."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"

    @property
    def rank(self) -> int:
        return {"error": 2, "warning": 1, "info": 0}[self.value]


class Basis(StrEnum):
    PROVEN = "proven"  # follows from the grader code and the task data alone
    HEURISTIC = "heuristic"  # a pattern or similarity signal; needs a human look


@dataclass(frozen=True)
class Finding:
    check: str
    task: str
    severity: Severity
    basis: Basis
    message: str
    evidence: str = ""

    @property
    def key(self) -> tuple[str, str]:
        return (self.check, self.task)


@dataclass
class Report:
    benchmark: str
    domain: str
    version: str
    n_tasks: int
    findings: list[Finding] = field(default_factory=list)
    summaries: dict[str, Any] = field(default_factory=dict)

    def counts(self) -> dict[str, int]:
        return dict(sorted(Counter(f.check for f in self.findings).items()))

    def worst(self) -> Severity | None:
        if not self.findings:
            return None
        return max((f.severity for f in self.findings), key=lambda s: s.rank)

    def to_dict(self) -> dict[str, Any]:
        return {
            "benchmark": self.benchmark,
            "domain": self.domain,
            "version": self.version,
            "n_tasks": self.n_tasks,
            "counts": self.counts(),
            "summaries": self.summaries,
            "findings": [asdict(f) for f in self.findings],
        }


def render_json(reports: list[Report]) -> str:
    return json.dumps([r.to_dict() for r in reports], indent=2, sort_keys=False)


def _summary_lines(report: Report) -> list[str]:
    lines = []
    agents = report.summaries.get("agents", {})
    for name, s in agents.items():
        lines.append(
            f"  {name:<7} pass {s['pass']:>3}/{report.n_tasks}"
            f"  ({s['pass_rate']:.1%})  undetermined {s['undetermined']}"
        )
    return lines


def render_text(reports: list[Report]) -> str:
    out: list[str] = []
    for r in reports:
        out.append(f"{r.benchmark} / {r.domain} @ {r.version[:12]}  ({r.n_tasks} tasks)")
        lines = _summary_lines(r)
        if lines:
            out.append(" degenerate agents:")
            out += lines
        out.append(" findings:")
        for check, n in r.counts().items():
            out.append(f"  {check:<20} {n}")
        for f in sorted(r.findings, key=lambda f: (-f.severity.rank, f.check, _task_key(f.task))):
            out.append(f"  [{f.severity}] {f.check} task {f.task}: {f.message}")
            if f.evidence:
                out.append(f"      {f.evidence}")
        out.append("")
    return "\n".join(out)


def render_markdown(reports: list[Report]) -> str:
    out: list[str] = []
    for r in reports:
        out.append(f"## {r.benchmark} / {r.domain} @ `{r.version[:12]}` ({r.n_tasks} tasks)\n")
        agents = r.summaries.get("agents", {})
        if agents:
            out.append("| Agent | Pass | Rate | Undetermined |")
            out.append("| --- | --- | --- | --- |")
            for name, s in agents.items():
                out.append(
                    f"| {name} | {s['pass']}/{r.n_tasks} | {s['pass_rate']:.1%} | "
                    f"{s['undetermined']} |"
                )
            out.append("")
        out.append("| Check | Findings |")
        out.append("| --- | --- |")
        for check, n in r.counts().items():
            out.append(f"| `{check}` | {n} |")
        out.append("")
    return "\n".join(out)


def _task_key(task: str) -> tuple[int, str]:
    return (int(task), "") if task.isdigit() else (1 << 30, task)

"""Run every probe and check on one benchmark domain."""

from __future__ import annotations

from benchlint.findings import Report
from benchlint.model import Benchmark
from benchlint.perturb import check_outputs
from benchlint.probes import degenerate_agents
from benchlint.static import run_static


def scan(bench: Benchmark, seeds: int = 20) -> Report:
    report = Report(
        benchmark=bench.name, domain=bench.domain, version=bench.version, n_tasks=len(bench.tasks)
    )
    findings, agents = degenerate_agents(bench, seeds=seeds)
    report.findings += findings
    report.summaries["agents"] = agents
    report.findings += check_outputs(bench)
    report.findings += run_static(bench)
    return report

"""benchlint's own evaluation: known published defects, a fixed version, planted defects.

Run with ``uv run python eval/run_eval.py`` after ``scripts/fetch_targets.sh``.
"""

from __future__ import annotations

import tomllib
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from benchlint import loaders
from benchlint.findings import Report
from benchlint.planted import build
from benchlint.scan import scan

SEEDS = 20


def _scan(root: Path, domain: str) -> Report:
    return scan(loaders.load(root, domain), seeds=SEEDS)


def _keys(report: Report) -> set[tuple[str, str]]:
    return {f.key for f in report.findings}


def published(targets: Path, labels: dict[str, Any]) -> list[dict[str, Any]]:
    """Reproduce the ABC rates and the HAL leak on tau-bench @ 59a200c."""
    root = targets / "tau-bench"
    reports = {d: _scan(root, d) for d in ("airline", "retail")}
    rows = []
    for item in labels["aggregate"]:
        rep = reports.get(item.get("domain", ""))
        if "agent" in item:
            s = rep.summaries["agents"][item["agent"]]
            n = rep.n_tasks
            rows.append(
                {
                    "id": item["id"],
                    "claim": item["claim"],
                    "expected_rate": item["expected_rate"],
                    "expected_tasks": round(item["expected_rate"] * n),
                    "found_tasks": s["pass"],
                    "n_tasks": n,
                    "found_rate": round(s["pass"] / n, 4),
                    "tasks": s["tasks"],
                }
            )
        else:
            per_domain = {
                d: sorted(
                    (f.task for f in r.findings if f.check == item["check"]), key=lambda t: int(t)
                )
                for d, r in reports.items()
            }
            rows.append(
                {
                    "id": item["id"],
                    "claim": item["claim"],
                    "detected": any(per_domain.values()),
                    "tasks_per_domain": {d: len(v) for d, v in per_domain.items()},
                    "n_tasks": {d: r.n_tasks for d, r in reports.items()},
                    "n_fewshot": {
                        d: len(loaders.load(root, d).fewshot) for d in ("airline", "retail")
                    },
                }
            )
    return rows


def changelog(targets: Path, labels: dict[str, Any]) -> dict[str, Any]:
    """Recall on class-A fixes at v0.2.0, and whether each finding is gone at v1.0.0."""
    old = {d: _scan(targets / "tau2-v0.2.0", d) for d in ("airline", "retail")}
    new = {d: _scan(targets / "tau2-v1.0.0", d) for d in ("airline", "retail")}
    classes: Counter[str] = Counter()
    a_rows = []
    any_finding = Counter()
    for fix in labels["fix"]:
        d = fix["domain"]
        for task in fix["tasks"]:
            classes[fix["class"]] += 1
            old_checks = sorted({c for c, t in _keys(old[d]) if t == task})
            if old_checks:
                any_finding[fix["class"]] += 1
            if fix["class"] != "A":
                continue
            key = (fix["check"], task)
            a_rows.append(
                {
                    "domain": d,
                    "task": task,
                    "text": fix["text"],
                    "check": fix["check"],
                    "found_on_old": key in _keys(old[d]),
                    "gone_on_new": key not in _keys(new[d]),
                }
            )
    hits = sum(r["found_on_old"] for r in a_rows)
    gone = sum(r["found_on_old"] and r["gone_on_new"] for r in a_rows)
    return {
        "entries_by_class": dict(sorted(classes.items())),
        "class_a": a_rows,
        "class_a_recall": f"{hits}/{len(a_rows)}",
        "class_a_found_and_gone_after_fix": f"{gone}/{hits}",
        "any_finding_on_fixed_task_by_class": {
            c: f"{any_finding[c]}/{n}" for c, n in sorted(classes.items())
        },
    }


def residuals(targets: Path) -> dict[str, Any]:
    """What remains on the fixed release and on the latest commit."""
    out: dict[str, Any] = {}
    for name in ("tau2-v1.0.0", "tau2-head"):
        out[name] = {}
        for d in ("airline", "retail"):
            rep = _scan(targets / name, d)
            agents = rep.summaries["agents"]
            out[name][d] = {
                "version": rep.version,
                "n_tasks": rep.n_tasks,
                "null_pass": agents["null"]["pass"],
                "null_undetermined": agents["null"]["undetermined"],
                "counts": rep.counts(),
                "non_probe_errors_and_warnings": [
                    {
                        "check": f.check,
                        "task": f.task,
                        "severity": f.severity.value,
                        "message": f.message,
                        "evidence": f.evidence,
                    }
                    for f in rep.findings
                    if f.severity.value != "info" and not f.check.endswith("-pass")
                ],
            }
    return out


def external(targets: Path, labels: dict[str, Any]) -> list[dict[str, Any]]:
    """Compare null-agent passes with task lists from an independent audit."""
    rows = []
    for item in labels.get("external", []):
        rep = _scan(targets / item["target"], item["domain"])
        found = set(rep.summaries["agents"][item["agent"]]["tasks"])
        listed = set(item["tasks"])
        rows.append(
            {
                "id": item["id"],
                "source": item["source"],
                "claim": item["claim"],
                "listed": len(listed),
                "benchlint": len(found),
                "both": len(found & listed),
                "only_listed": sorted(listed - found, key=int),
                "only_benchlint": sorted(found - listed, key=int),
            }
        )
    return rows


def planted() -> dict[str, Any]:
    p = build()
    found: dict[str, set[str]] = defaultdict(set)
    for bench in (p.bench_v1, p.bench_tau2):
        for f in scan(bench, seeds=SEEDS).findings:
            found[f.task].add(f.check)
    per_check: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for tid, check in p.expected.items():
        per_check[check][1] += 1
        per_check[check][0] += check in found[tid]
    fp = sorted(t for t in p.clean if found[t])
    return {
        "recall": {c: f"{h}/{n}" for c, (h, n) in sorted(per_check.items())},
        "clean_tasks": len(p.clean),
        "clean_tasks_with_findings": fp,
    }


def evaluate(targets: Path, labels_path: Path) -> dict[str, Any]:
    labels = tomllib.loads(labels_path.read_text())
    return {
        "published": published(targets, labels),
        "tau2_changelog": changelog(targets, labels),
        "residuals": residuals(targets),
        "external": external(targets, labels),
        "planted": planted(),
    }

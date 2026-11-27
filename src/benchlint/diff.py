"""Compare the findings of two versions of a benchmark."""

from __future__ import annotations

from dataclasses import dataclass

from benchlint.findings import Finding, Report


@dataclass
class Diff:
    domain: str
    old_version: str
    new_version: str
    fixed: list[Finding]
    introduced: list[Finding]
    unchanged: list[Finding]


def diff_reports(old: Report, new: Report) -> Diff:
    """Match findings by (check, task id). Task ids must mean the same task in both."""
    old_keys = {f.key: f for f in old.findings}
    new_keys = {f.key: f for f in new.findings}
    return Diff(
        domain=new.domain,
        old_version=old.version,
        new_version=new.version,
        fixed=[f for k, f in old_keys.items() if k not in new_keys],
        introduced=[f for k, f in new_keys.items() if k not in old_keys],
        unchanged=[f for k, f in new_keys.items() if k in old_keys],
    )


def render_diff(diffs: list[Diff]) -> str:
    out: list[str] = []
    for d in diffs:
        out.append(f"{d.domain}: {d.old_version[:12]} -> {d.new_version[:12]}")
        out.append(
            f"  fixed {len(d.fixed)}, introduced {len(d.introduced)}, unchanged {len(d.unchanged)}"
        )
        for label, items in (("fixed", d.fixed), ("introduced", d.introduced)):
            for f in sorted(items, key=lambda f: (f.check, f.task)):
                out.append(f"  {label:<10} {f.check} task {f.task}: {f.message}")
        out.append("")
    return "\n".join(out)

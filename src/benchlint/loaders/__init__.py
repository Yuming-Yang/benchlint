"""Loaders read a benchmark checkout as data and return :class:`Benchmark` objects.

A loader may parse source files with ``ast`` and read JSON, but it never
imports or executes target code.
"""

from __future__ import annotations

from pathlib import Path

from benchlint.model import Benchmark


class LoaderError(Exception):
    """The checkout does not have the layout or literal data a loader expects."""


def git_revision(root: Path) -> str:
    """Commit of a git checkout, read from ``.git`` files without running git."""
    git = root / ".git"
    try:
        head = (git / "HEAD").read_text().strip()
    except OSError:
        return "unknown"
    if not head.startswith("ref: "):
        return head
    ref = head.removeprefix("ref: ")
    try:
        return (git / ref).read_text().strip()
    except OSError:
        pass
    try:
        for line in (git / "packed-refs").read_text().splitlines():
            if line.endswith(" " + ref):
                return line.split()[0]
    except OSError:
        pass
    return "unknown"


def detect(root: Path) -> str:
    """Name of the loader for a checkout: ``tau-bench`` or ``tau2-bench``."""
    if (root / "tau_bench" / "envs").is_dir():
        return "tau-bench"
    if (root / "data" / "tau2" / "domains").is_dir():
        return "tau2-bench"
    raise LoaderError(f"{root}: not a tau-bench or tau2-bench checkout")


def domains(root: Path) -> list[str]:
    kind = detect(root)
    if kind == "tau-bench":
        base = root / "tau_bench" / "envs"
        return sorted(p.name for p in base.iterdir() if (p / "tasks_test.py").is_file())
    from benchlint.loaders.tau2 import supported

    base = root / "data" / "tau2" / "domains"
    return sorted(
        p.name
        for p in base.iterdir()
        if (p / "tasks.json").is_file() and supported(p / "tasks.json")
    )


def load(root: Path, domain: str) -> Benchmark:
    from benchlint.loaders import tau2, tau_v1

    kind = detect(root)
    if kind == "tau-bench":
        return tau_v1.load(root, domain)
    return tau2.load(root, domain)

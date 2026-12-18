"""The three opt-in studies run as scripts and leave the linter alone.

Each script in ``examples/`` is started the way a reader would start it, as a
subprocess. The pinned tau-bench checkout is replaced by a copy of the
``mini_tau_v1`` fixture, so nothing here needs ``scripts/fetch_targets.sh``
except the one test that is skipped without it.
"""

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from benchlint.cli import main

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"
EVAL = ROOT / "eval"
FIXTURE = Path(__file__).parent / "fixtures" / "mini_tau_v1"
TAU_BENCH = ROOT / "targets" / "tau-bench"

NULL_PASS = "null_pass_diagnostic.py"
COMPARISON = "fewshot_rule_comparison.py"
THRESHOLD = "fewshot_threshold_study.py"
SUITES = {
    "challenge": "fewshot_challenge",
    "validation": "fewshot_validation_oos",
}
# The study modules; ``benchlint scan`` must work without loading any of them.
STUDY_MODULES = ("benchlint.nullpass", "benchlint.fewshot_compare", "benchlint.fewshot_threshold")


def run(script: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(script), *args], capture_output=True, text=True, check=False
    )


def recorded(suite: str) -> str:
    return (EVAL / f"{SUITES[suite]}.sha256").read_text().split()[0]


def digests(*dirs: Path) -> dict[str, str]:
    return {
        str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
        for d in dirs
        for p in sorted(d.rglob("*"))
        if p.is_file()
    }


def scan_json(root: Path, capsys) -> tuple[int, list]:
    code = main(["scan", str(root), "--format", "json", "--seeds", "2"])
    return code, json.loads(capsys.readouterr().out)


@pytest.fixture
def targets(tmp_path) -> Path:
    """A ``targets`` directory whose tau-bench has the two domains the scripts read."""
    root = tmp_path / "targets" / "tau-bench"
    for domain in ("airline", "retail"):
        shutil.copytree(
            FIXTURE / "tau_bench" / "envs" / "shop", root / "tau_bench" / "envs" / domain
        )
        (root / "few_shot_data").mkdir(exist_ok=True)
        shutil.copy(
            FIXTURE / "few_shot_data" / "MockShopDomainEnv-few_shot.jsonl",
            root / "few_shot_data" / f"Mock{domain.capitalize()}DomainEnv-few_shot.jsonl",
        )
    return root.parent


def run_all(targets: Path) -> dict[str, subprocess.CompletedProcess]:
    return {
        NULL_PASS: run(EXAMPLES / NULL_PASS, str(targets / "tau-bench"), "--domain", "airline"),
        COMPARISON: run(EXAMPLES / COMPARISON, "--targets", str(targets), "--json"),
        THRESHOLD: run(EXAMPLES / THRESHOLD, "--targets", str(targets), "--json"),
    }


def test_null_pass_diagnostic_runs(targets):
    synthetic = run(EXAMPLES / NULL_PASS)
    assert (synthetic.returncode, synthetic.stderr) == (0, "")
    assert synthetic.stdout.startswith("synthetic traces: 14 cases")

    explained = run(EXAMPLES / NULL_PASS, str(targets / "tau-bench"), "--domain", "airline")
    assert (explained.returncode, explained.stderr) == (0, "")
    assert explained.stdout.startswith("tau-bench / airline @ unknown: null agent passes ")
    assert explained.stdout.endswith(synthetic.stdout)


def test_rule_comparison_runs_and_checks_its_digest(targets):
    text = run(EXAMPLES / COMPARISON, "--targets", str(targets))
    assert (text.returncode, text.stderr) == (0, "")
    assert "challenge suite: 30 cases (" in text.stdout
    assert f"sha256 {recorded('challenge')}" in text.stdout

    as_json = run(EXAMPLES / COMPARISON, "--targets", str(targets), "--json")
    assert (as_json.returncode, as_json.stderr) == (0, "")
    data = json.loads(as_json.stdout)
    assert data["suite_sha256"] == recorded("challenge")
    assert data["suite"]["cases"] == 30
    assert [r["domain"] for r in data["pinned"]] == ["airline", "retail"]


def test_threshold_study_runs_and_checks_both_digests(targets):
    text = run(EXAMPLES / THRESHOLD, "--targets", str(targets))
    assert (text.returncode, text.stderr) == (0, "")
    assert f"challenge: 30 cases, sha256 {recorded('challenge')}" in text.stdout
    assert f"validation: 28 cases, sha256 {recorded('validation')}" in text.stdout

    as_json = run(EXAMPLES / THRESHOLD, "--targets", str(targets), "--json")
    assert (as_json.returncode, as_json.stderr) == (0, "")
    data = json.loads(as_json.stdout)
    assert data["sha256"] == {name: recorded(name) for name in SUITES}
    assert {name: s["cases"] for name, s in data["suites"].items()} == {
        "challenge": 30,
        "validation": 28,
    }
    assert [r["domain"] for r in data["pinned"]] == ["airline", "retail"]


@pytest.mark.parametrize(
    ("script", "suite"),
    [(COMPARISON, "challenge"), (THRESHOLD, "challenge"), (THRESHOLD, "validation")],
)
def test_a_changed_suite_fails_the_digest_check(script, suite, targets, tmp_path):
    # The scripts find eval/ next to examples/, so a copy of both gives a
    # checkout in which a frozen file can be changed.
    copy = tmp_path / "checkout"
    (copy / "examples").mkdir(parents=True)
    shutil.copy(EXAMPLES / script, copy / "examples" / script)
    shutil.copytree(EVAL, copy / "eval")
    assert run(copy / "examples" / script, "--targets", str(targets)).returncode == 0

    changed = copy / "eval" / f"{SUITES[suite]}.jsonl"
    changed.write_bytes(changed.read_bytes() + b"\n")
    result = run(copy / "examples" / script, "--targets", str(targets))
    assert (result.returncode, result.stdout) == (1, "")
    assert f"{changed.name}: sha256 " in result.stderr
    assert f"differs from {SUITES[suite]}.sha256" in result.stderr


@pytest.mark.parametrize("script", [COMPARISON, THRESHOLD])
def test_missing_targets_are_reported_after_the_digest_check(script, tmp_path):
    result = run(EXAMPLES / script, "--targets", str(tmp_path / "absent"))
    assert (result.returncode, result.stdout) == (2, "")
    assert "run scripts/fetch_targets.sh first" in result.stderr


def test_studies_leave_results_frozen_files_and_scan_unchanged(targets, capsys):
    frozen = digests(ROOT / "results", EVAL)
    assert frozen  # results/ and eval/ are read from this checkout
    scan_before = scan_json(FIXTURE, capsys)

    for name, result in run_all(targets).items():
        assert result.returncode == 0, f"{name}: {result.stderr}"

    assert digests(ROOT / "results", EVAL) == frozen
    assert scan_json(FIXTURE, capsys) == scan_before
    for name in SUITES:
        assert frozen[f"eval/{SUITES[name]}.jsonl"] == recorded(name)


def test_scan_does_not_load_the_study_modules():
    code = (
        "import sys\n"
        "from benchlint.cli import main\n"
        f"status = main(['scan', {str(FIXTURE)!r}, '--fail-on', 'never', '--seeds', '2'])\n"
        f"loaded = [m for m in {STUDY_MODULES!r} if m in sys.modules]\n"
        "print(loaded, file=sys.stderr)\n"
        "sys.exit(status or bool(loaded))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr.strip() == "[]"


@pytest.mark.skipif(
    not (TAU_BENCH / "few_shot_data").is_dir(), reason="run scripts/fetch_targets.sh"
)
def test_studies_run_on_the_pinned_checkout():
    frozen = digests(ROOT / "results", EVAL)
    null_pass = run(EXAMPLES / NULL_PASS, str(TAU_BENCH), "--domain", "airline")
    comparison = run(EXAMPLES / COMPARISON)
    threshold = run(EXAMPLES / THRESHOLD)
    for result in (null_pass, comparison, threshold):
        assert (result.returncode, result.stderr) == (0, "")
    assert null_pass.stdout.startswith(
        "tau-bench / airline @ 59a200c6d575: null agent passes 19/50"
    )
    assert "tau-bench / airline @ 59a200c6d575: benchlint 16/19" in comparison.stdout
    assert "tau-bench / retail @ 59a200c6d575: 69 demos" in threshold.stdout
    assert digests(ROOT / "results", EVAL) == frozen

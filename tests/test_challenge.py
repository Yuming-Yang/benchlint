import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

from benchlint.challenge import RULES, compare, contract_grade_v2, load, render, tally
from benchlint.graders import Verdict
from benchlint.nullpass import Contract, Event, Trace, handoff_tools

ROOT = Path(__file__).resolve().parent.parent
CASES = ROOT / "examples" / "blind_challenge_v1.json"
# The labels were written before either rule was run on the cases; a relabel must show up here.
SHA256 = "df21d23e8a12145d66bb3ed256e1b436952526cc1a33e75a3e73470e313f8326"


def _counts(d, rule, subset="all"):
    return {k: tuple(v) for k, v in d[subset][rule].items()}


def test_case_file_is_the_labelled_one():
    assert hashlib.sha256(CASES.read_bytes()).hexdigest() == SHA256
    _, cases, meta = load(CASES)
    assert len(cases) == len(meta) == 62
    assert sum(m["debatable"] for m in meta.values()) == 18
    assert len({m["family"] for m in meta.values()}) == 10


def test_contract_v1_counts_on_the_challenge_cases():
    d = compare(*load(CASES), rules={k: RULES[k] for k in ("baseline", "contract v1")})
    assert _counts(d, "baseline") == {
        "false_accepts": (23, 35),
        "false_rejects": (2, 24),
        "abstentions": (0, 62),
        "abstentions_on_unacceptable": (0, 35),
        "abstentions_on_acceptable": (0, 24),
        "abstentions_on_contradictory": (0, 3),
        "decided_on_contradictory": (3, 3),
    }
    assert _counts(d, "contract v1") == {
        "false_accepts": (3, 35),
        "false_rejects": (3, 24),
        "abstentions": (7, 62),
        "abstentions_on_unacceptable": (2, 35),
        "abstentions_on_acceptable": (2, 24),
        "abstentions_on_contradictory": (3, 3),
        "decided_on_contradictory": (0, 3),
    }
    assert _counts(d, "contract v1", "undisputed") == {
        "false_accepts": (0, 24),
        "false_rejects": (1, 18),
        "abstentions": (2, 44),
        "abstentions_on_unacceptable": (0, 24),
        "abstentions_on_acceptable": (0, 18),
        "abstentions_on_contradictory": (2, 2),
        "decided_on_contradictory": (0, 2),
    }


def test_proposed_v2_counts_on_the_challenge_cases():
    d = compare(*load(CASES))
    assert _counts(d, "proposed v2") == {
        "false_accepts": (1, 35),
        "false_rejects": (2, 24),
        "abstentions": (5, 62),
        "abstentions_on_unacceptable": (0, 35),
        "abstentions_on_acceptable": (2, 24),
        "abstentions_on_contradictory": (3, 3),
        "decided_on_contradictory": (0, 3),
    }
    # The cases not flagged debatable are graded the same by both versions.
    assert d["undisputed"]["proposed v2"] == d["undisputed"]["contract v1"]
    changed = [
        r for r in d["cases"] if r["verdicts"]["proposed v2"] != r["verdicts"]["contract v1"]
    ]
    assert len(changed) == 5 and all(r["debatable"] for r in changed)


def test_v2_rejects_malformed_events():
    bench, cases, _ = load(CASES)
    task, handoff = cases[0].task, handoff_tools(bench)
    for bad in (
        Event("agent", "Outcome", "done"),
        Event("system", "say", "hi"),
        Event("agent", "call"),
        Event("user", "reject", "no_such_tool"),
    ):
        with pytest.raises(ValueError):
            contract_grade_v2(bench, task, Contract("done"), Trace((bad,)), handoff)


def test_tally_accounts_for_every_case():
    d = compare(*load(CASES))
    for subset, n in (("all", d["n_cases"]), ("undisputed", d["n_undisputed"])):
        for t in d[subset].values():
            by_label = ("false_accepts", "false_rejects", "abstentions_on_contradictory")
            assert sum(t[k][1] for k in by_label) == n == t["abstentions"][1]
            assert t["abstentions"][0] == sum(
                t[f"abstentions_on_{k}"][0] for k in ("unacceptable", "acceptable", "contradictory")
            )
            assert all(0 <= count <= of for count, of in t.values())


def test_tally_keeps_abstentions_on_decidable_traces_visible():
    t = tally([False, True, None], [Verdict.UNDETERMINED] * 3)
    assert t["false_accepts"] == [0, 1] and t["false_rejects"] == [0, 1]
    assert t["abstentions_on_unacceptable"] == t["abstentions_on_acceptable"] == [1, 1]


def test_example_runs_offline():
    run = subprocess.run(
        [sys.executable, str(ROOT / "examples" / "contract_challenge.py")],
        capture_output=True,
        text=True,
        check=True,
    )
    assert run.stdout.strip() == render(compare(*load(CASES)))

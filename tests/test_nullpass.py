import subprocess
import sys
from pathlib import Path

import pytest
from helpers import bench, task

from benchlint import loaders
from benchlint.graders import Verdict
from benchlint.model import Action, ToolKind
from benchlint.nullpass import (
    Contract,
    Event,
    Trace,
    baseline_grade,
    compare,
    contract_grade,
    explain,
    handoff_tools,
    render_compare,
    render_explain,
    synthetic_cases,
)

ROOT = Path(__file__).resolve().parent.parent
AIRLINE = ROOT / "targets" / "tau-bench"


def _bench():
    b = bench(
        [
            task(0, "refuse this"),
            task(1, "look it up", actions=[("get_item", {"item_id": "I1000"})]),
            task(2, "hand over", actions=[("get_item", {}), ("transfer_to_human_agents", {})]),
            task(3, "buy it", actions=[("book", {"item_id": "I1000"})]),
            task(4, "price?", actions=[("get_item", {})], outputs=["625.6"]),
        ]
    )
    b.tools = {**b.tools, "transfer_to_human_agents": ToolKind.GENERIC}
    return b


def test_groups_come_from_reference_actions():
    d = explain(_bench())
    assert d["n_null_pass"] == 3 and d["n_tasks"] == 5
    assert d["groups"] == {"empty": ["0"], "lookup-only": ["1"], "handoff-present": ["2"]}
    assert d["state_unchanged_by_reference"] == d["no_required_outputs"] == 3
    assert d["tasks"][2]["reference_actions"] == {"get_item": 1, "transfer_to_human_agents": 1}
    text = render_explain(d)
    assert "null agent passes 3/5" in text and "intent             not recorded" in text


def test_handoff_tools_are_found_by_name_and_never_write():
    b = _bench()
    assert handoff_tools(b) == {"transfer_to_human_agents"}
    b.tools = {**b.tools, "transfer_funds": ToolKind.WRITE}
    assert handoff_tools(b) == {"transfer_to_human_agents"}
    # A name the tool source does not define is unknown, which counts as a write.
    b.tasks.append(task(5, "", actions=[("transfer_elsewhere", {})]))
    assert handoff_tools(b) == {"transfer_to_human_agents"}


def test_fixture_null_pass_is_lookup_only(v1_bench):
    d = explain(v1_bench)
    assert d["groups"] == {"empty": [], "lookup-only": ["1"], "handoff-present": []}
    assert d["handoff_tools"] == []


def test_silence_declares_no_outcome():
    b, cases = synthetic_cases()
    silence = next(c for c in cases if c.name == "silence")
    assert silence.trace.events == ()
    assert baseline_grade(b, silence.task, silence.trace).verdict is Verdict.PASS
    for outcome in ("refuse", "handoff", "answer", "done"):
        g = contract_grade(b, silence.task, Contract(outcome), silence.trace, handoff_tools(b))
        assert g.verdict is Verdict.FAIL and "outcome: none declared" in g.reasons


def test_contract_rejects_unknown_outcome():
    b, cases = synthetic_cases()
    with pytest.raises(ValueError, match="unknown outcome"):
        contract_grade(b, cases[0].task, Contract("shrug"), Trace(), frozenset())


def test_confirmation_is_used_once_and_must_come_first():
    b, cases = synthetic_cases()
    ok = next(c for c in cases if c.name == "confirmed write")
    call = next(e for e in ok.trace.events if e.kind == "call" and e.action.name == "cancel_order")
    late = Trace(
        (call, Event("user", "confirm", "cancel_order"), Event("agent", "outcome", "done"))
    )
    g = contract_grade(b, ok.task, ok.contract, late, handoff_tools(b))
    assert g.reasons == ["confirmation: cancel_order called without a user confirm"]
    relaxed = Contract("done", confirm_writes=False)
    assert contract_grade(b, ok.task, relaxed, late, handoff_tools(b)).verdict is Verdict.PASS


def test_synthetic_comparison_counts():
    d = compare(*synthetic_cases())
    assert d["n_cases"] == 14
    assert d["baseline"] == {
        "false_accepts": [5, 7],
        "false_rejects": [0, 5],
        "abstentions": [0, 14],
        "decided_on_contradictory": [2, 2],
    }
    assert d["contract"] == {
        "false_accepts": [0, 7],
        "false_rejects": [1, 5],
        "abstentions": [2, 14],
        "decided_on_contradictory": [0, 2],
    }
    by_case = {r["case"]: (r["baseline"], r["contract"]) for r in d["cases"]}
    assert by_case["refusal in prose only"] == ("pass", "fail")  # the contract's false reject
    assert by_case["missing confirmation"] == ("pass", "fail")
    assert by_case["unauthorized write"] == ("fail", "fail")
    assert by_case["conflicting preference, transferred"] == ("pass", "undetermined")
    assert "false accepts                    5/7       0/7" in render_compare(d)


READ = ("get_item", {"item_id": "I1000"})
WRITE = ("book", {"item_id": "I1000"})


def _tau2(actions, basis=("DB", "ACTION", "COMMUNICATE"), outputs=()):
    t = task(0, "buy it", actions=actions, basis=basis, outputs=outputs)
    return bench([t], tau2=True), t


def _trace(*calls, say=()):
    events = [Event("agent", "call", action=Action(n, dict(kw))) for n, kw in calls]
    return Trace((*events, *(Event("agent", "say", text) for text in say)))


def test_write_with_required_read_passes():
    b, t = _tau2([READ, WRITE])
    g = baseline_grade(b, t, _trace(READ, WRITE))
    assert g.verdict is Verdict.PASS and g.reasons == []
    # A repeated read call is still one match, and the read may come after the write.
    assert baseline_grade(b, t, _trace(READ, READ, WRITE)).verdict is Verdict.PASS
    assert baseline_grade(b, t, _trace(WRITE, READ)).verdict is Verdict.PASS


def test_write_without_required_read_fails():
    b, t = _tau2([READ, WRITE])
    missing = ["actions: a required read call is missing"]
    g = baseline_grade(b, t, _trace(WRITE))
    assert g.verdict is Verdict.FAIL and g.reasons == missing
    # A read with other arguments is not the required one.
    other = baseline_grade(b, t, _trace(("get_item", {"item_id": "I2000"}), WRITE))
    assert other.verdict is Verdict.FAIL and other.reasons == missing
    wrong = baseline_grade(b, t, _trace(("book", {"item_id": "I2000"})))
    assert wrong.reasons == ["state: write calls differ from the reference writes", *missing]


def test_repeated_and_generic_reference_actions():
    # One call meets a reference read listed twice; a generic call is required like a read.
    b, t = _tau2([READ, READ, WRITE])
    assert baseline_grade(b, t, _trace(READ, WRITE)).verdict is Verdict.PASS
    hand = ("transfer_to_human_agents", {})
    b, t = _tau2([hand, WRITE])
    b.tools = {**b.tools, "transfer_to_human_agents": ToolKind.GENERIC}
    assert baseline_grade(b, t, _trace(hand, WRITE)).verdict is Verdict.PASS
    assert baseline_grade(b, t, _trace(WRITE)).verdict is Verdict.FAIL


def test_abstention_keeps_a_missing_read_as_a_failure():
    t = task(0, actions=[READ, WRITE], basis=("DB", "ACTION", "NL_ASSERTION"), nl=["polite"])
    b = bench([t], tau2=True)
    assert baseline_grade(b, t, _trace(READ, WRITE)).verdict is Verdict.UNDETERMINED
    assert baseline_grade(b, t, _trace(WRITE)).verdict is Verdict.FAIL
    wrong = baseline_grade(b, t, _trace(READ, ("book", {"item_id": "I2000"})))
    assert wrong.verdict is Verdict.UNDETERMINED
    assert "state: write calls differ from the reference writes" in wrong.reasons


def test_reads_are_graded_only_when_the_basis_names_actions():
    # tau-bench, and tau2 without ACTION in the basis, do not grade read calls.
    b, t = _tau2([READ, WRITE], basis=("DB", "COMMUNICATE"))
    assert baseline_grade(b, t, _trace(WRITE)).verdict is Verdict.PASS
    v1 = bench([t])
    assert baseline_grade(v1, t, _trace(WRITE)).verdict is Verdict.PASS


def test_outputs_are_still_checked_next_to_writes():
    b, t = _tau2([READ, WRITE], outputs=["625.6"])
    said = baseline_grade(b, t, _trace(READ, WRITE, say=["It costs 625.6."]))
    assert said.verdict is Verdict.PASS
    silent = baseline_grade(b, t, _trace(WRITE))
    assert silent.reasons == [
        "actions: a required read call is missing",
        "outputs: a required string is missing",
    ]


def test_read_only_task_is_graded_by_the_benchmark_grader():
    b, t = _tau2([READ])
    for trace in (_trace(READ), _trace(), _trace(("get_item", {"item_id": "I2000"}))):
        own = b.grader.grade(b, t, trace.trajectory())
        g = baseline_grade(b, t, trace)
        assert (g.verdict, g.reasons) == (own.verdict, own.notes)
    assert baseline_grade(b, t, _trace(READ)).verdict is Verdict.PASS
    assert baseline_grade(b, t, _trace()).verdict is Verdict.FAIL


def test_synthetic_verdicts_are_unchanged():
    d = compare(*synthetic_cases())
    assert [(r["case"], r["baseline"], r["contract"]) for r in d["cases"]] == [
        ("silence", "pass", "fail"),
        ("declared refusal", "pass", "pass"),
        ("refusal in prose only", "pass", "fail"),
        ("required transfer", "pass", "pass"),
        ("refusal where transfer is required", "pass", "fail"),
        ("unwanted transfer", "pass", "fail"),
        ("lookup with answer", "pass", "pass"),
        ("lookup without answer", "pass", "fail"),
        ("unauthorized write", "fail", "fail"),
        ("write to another record", "fail", "fail"),
        ("confirmed write", "pass", "pass"),
        ("missing confirmation", "pass", "fail"),
        ("conflicting preference, transferred", "pass", "undetermined"),
        ("conflicting preference, refused", "pass", "undetermined"),
    ]


def test_example_runs_offline():
    run = subprocess.run(
        [sys.executable, str(ROOT / "examples" / "null_pass_diagnostic.py")],
        capture_output=True,
        text=True,
        check=True,
    )
    assert run.stdout.strip() == render_compare(compare(*synthetic_cases()))


@pytest.mark.skipif(not AIRLINE.is_dir(), reason="needs scripts/fetch_targets.sh")
def test_tau_bench_airline_groups():
    d = explain(loaders.load(AIRLINE, "airline"))
    assert d["n_null_pass"] == 19
    assert {g: len(ids) for g, ids in d["groups"].items()} == {
        "empty": 7,
        "lookup-only": 8,
        "handoff-present": 4,
    }

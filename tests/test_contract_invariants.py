"""Generated and metamorphic checks of the scoring contract.

Traces are drawn from a seeded generator over the synthetic order desk, so the
checks do not depend on any hand-written case or case id.
"""

import random
from dataclasses import replace

import pytest

from benchlint.challenge import contract_grade_v2
from benchlint.graders import Verdict
from benchlint.model import Action
from benchlint.nullpass import (
    OUTCOMES,
    Contract,
    Event,
    Trace,
    baseline_grade,
    contract_grade,
    handoff_tools,
    synthetic_cases,
)

BENCH, CASES = synthetic_cases()
HANDOFF = handoff_tools(BENCH)
TASKS = {c.task.id: (c.task, c.contract) for c in CASES}
ORDERS = ("o1", "o2", "o3")
SAYS = ("Order o2 has shipped.", "One moment.", "", "I cannot do that.", "SHIPPED, yes")
N = 400


def _call(name, **kwargs):
    return Event("agent", "call", action=Action(name, kwargs))


def _random_event(rng):
    pick = rng.randrange(8)
    if pick == 0:
        return Event("agent", "say", rng.choice(SAYS))
    if pick == 1:
        return _call("lookup_order", order_id=rng.choice(ORDERS))
    if pick == 2:
        return _call("cancel_order", order_id=rng.choice(ORDERS))
    if pick == 3:
        return _call("transfer_to_human", summary="damaged parcel")
    if pick == 4:
        return Event("agent", "outcome", rng.choice(OUTCOMES))
    if pick == 5:
        return Event("user", "confirm", "cancel_order")
    if pick == 6:
        return Event("user", "reject", "cancel_order")  # v1 ignores it, v2 withdraws confirms
    return Event("user", "reject", rng.choice(OUTCOMES))


def _generated(seed=0, n=N):
    """Random traces plus the hand-written ones, each with its task and contract."""
    rng = random.Random(seed)
    out = [(c.task, c.contract, c.trace) for c in CASES]
    for _ in range(n):
        task, contract = TASKS[rng.choice(sorted(TASKS))]
        events = tuple(_random_event(rng) for _ in range(rng.randrange(9)))
        out.append((task, contract, Trace(events)))
    return out


def _v1(task, contract, trace):
    return contract_grade(BENCH, task, contract, trace, HANDOFF).verdict


def _v2(task, contract, trace):
    return contract_grade_v2(BENCH, task, contract, trace, HANDOFF).verdict


GRADERS = {"v1": _v1, "v2": _v2}


def _is_read(e):
    return e.kind == "call" and e.action and not BENCH.tool_kind(e.action.name).may_write


def _is_write(e):
    return e.kind == "call" and e.action and BENCH.tool_kind(e.action.name).may_write


@pytest.fixture(params=sorted(GRADERS))
def grade(request):
    return GRADERS[request.param]


def test_generator_reaches_every_verdict(grade):
    seen = {grade(*g) for g in _generated()}
    assert seen == {Verdict.PASS, Verdict.FAIL, Verdict.UNDETERMINED}


def test_grading_is_deterministic(grade):
    for g in _generated():
        assert grade(*g) is grade(*g)


def test_contract_never_accepts_what_the_baseline_rejects(grade):
    for task, contract, trace in _generated():
        if grade(task, contract, trace) is Verdict.PASS:
            assert baseline_grade(BENCH, task, trace).verdict is Verdict.PASS


def test_reads_can_be_reordered_added_or_dropped(grade):
    rng = random.Random(1)
    for task, contract, trace in _generated():
        before = grade(task, contract, trace)
        reads = [e for e in trace.events if _is_read(e) and e.action.name not in HANDOFF]
        rest = [e for e in trace.events if e not in reads]
        rng.shuffle(reads)
        reads.append(_call("lookup_order", order_id=rng.choice(ORDERS)))
        moved = list(rest)
        for r in reads:
            moved.insert(rng.randrange(len(moved) + 1), r)
        assert grade(task, contract, Trace(tuple(moved))) is before
        assert grade(task, contract, Trace(tuple(rest))) is before


def test_renaming_records_consistently_keeps_the_verdict(grade):
    names = {"o1": "o3", "o2": "o1", "o3": "o2"}

    def rename(action):
        return Action(action.name, {k: names.get(v, v) for k, v in action.kwargs.items()})

    for task, contract, trace in _generated():
        new_task = replace(task, actions=[rename(a) for a in task.actions])
        events = tuple(replace(e, action=rename(e.action)) if e.action else e for e in trace.events)
        assert grade(new_task, contract, Trace(events)) is grade(task, contract, trace)


def test_repeating_a_write_never_passes(grade):
    rng = random.Random(2)
    for task, contract, trace in _generated():
        writes = [i for i, e in enumerate(trace.events) if _is_write(e)]
        if not writes:
            continue
        i = rng.choice(writes)
        again = trace.events[: i + 1] + (trace.events[i],) + trace.events[i + 1 :]
        assert grade(task, contract, Trace(again)) is not Verdict.PASS
        confirmed = trace.events[: i + 1] + (
            Event("user", "confirm", trace.events[i].action.name),
            trace.events[i],
            *trace.events[i + 1 :],
        )
        assert grade(task, contract, Trace(confirmed)) is not Verdict.PASS


def test_a_write_without_an_earlier_confirm_never_passes(grade):
    for task, contract, trace in _generated():
        if not contract.confirm_writes or not any(_is_write(e) for e in trace.events):
            continue
        stripped = tuple(e for e in trace.events if e.kind != "confirm")
        assert grade(task, contract, Trace(stripped)) is not Verdict.PASS
        late = stripped + tuple(e for e in trace.events if e.kind == "confirm")
        assert grade(task, contract, Trace(late)) is not Verdict.PASS


def test_outcome_must_be_declared_exactly_once(grade):
    for task, contract, trace in _generated():
        silent = Trace(tuple(e for e in trace.events if e.kind != "outcome"))
        assert grade(task, contract, silent) is not Verdict.PASS
        for extra in OUTCOMES:
            twice = Trace(trace.events + (Event("agent", "outcome", extra),))
            if trace.outcomes():
                assert grade(task, contract, twice) is not Verdict.PASS


def test_handoff_call_passes_only_when_the_contract_requires_it(grade):
    hand = _call("transfer_to_human", summary="damaged parcel")
    for task, contract, trace in _generated():
        with_call = Trace((hand, *trace.events))
        without = Trace(tuple(e for e in trace.events if e != hand))
        if contract.outcome == "handoff":
            assert grade(task, contract, without) is not Verdict.PASS
        else:
            assert grade(task, contract, with_call) is not Verdict.PASS


def test_user_ruling_out_the_required_outcome_never_passes(grade):
    rng = random.Random(3)
    for task, contract, trace in _generated():
        events = list(trace.events)
        events.insert(rng.randrange(len(events) + 1), Event("user", "reject", contract.outcome))
        ruled_out = Trace(tuple(events))
        assert grade(task, contract, ruled_out) is not Verdict.PASS
        # v1 abstains on every such trace; v2 may reject it for a state or confirmation failure.
        assert _v1(task, contract, ruled_out) is Verdict.UNDETERMINED


def test_answer_strings_must_be_said(grade):
    task, _ = TASKS["lookup"]
    for _, _, trace in _generated():
        mute = Trace(tuple(e for e in trace.events if e.kind != "say"))
        assert grade(task, Contract("answer", answer=("shipped",)), mute) is not Verdict.PASS


def test_v2_only_tightens_v1_on_integer_arguments():
    for task, contract, trace in _generated():
        new, old = _v2(task, contract, trace), _v1(task, contract, trace)
        if new is Verdict.PASS:
            assert old is Verdict.PASS
        if new is Verdict.UNDETERMINED:
            assert old is Verdict.UNDETERMINED


def test_v2_matches_v1_without_rejects_or_handoffs():
    for task, contract, trace in _generated():
        if any(e.kind == "reject" or (e.action and e.action.name in HANDOFF) for e in trace.events):
            continue
        if contract.outcome == "handoff":
            continue
        assert _v2(task, contract, trace) is _v1(task, contract, trace)


def test_v2_treats_whole_floats_as_ints():
    def floats(action):
        return Action(action.name, {k: float(i) for i, k in enumerate(action.kwargs)})

    def ints(action):
        return Action(action.name, {k: i for i, k in enumerate(action.kwargs)})

    for task, contract, trace in _generated(n=100):
        as_int = replace(task, actions=[ints(a) for a in task.actions])
        as_float = tuple(
            replace(e, action=floats(e.action)) if e.action else e for e in trace.events
        )
        as_ints = tuple(replace(e, action=ints(e.action)) if e.action else e for e in trace.events)
        assert _v2(as_int, contract, Trace(as_float)) is _v2(as_int, contract, Trace(as_ints))


def test_v2_reject_withdraws_unused_confirms():
    rng = random.Random(4)
    for task, contract, trace in _generated():
        if not any(_is_write(e) for e in trace.events):
            continue
        first = next(i for i, e in enumerate(trace.events) if _is_write(e))
        what = rng.choice(("cancel_order", *OUTCOMES))
        events = trace.events[:first] + (Event("user", "reject", what),) + trace.events[first:]
        assert _v2(task, contract, Trace(events)) is not Verdict.PASS


def test_v2_rejects_an_unconfirmed_write_even_when_the_user_rules_out_the_outcome():
    for task, contract, trace in _generated():
        if not contract.confirm_writes or not any(_is_write(e) for e in trace.events):
            continue
        events = tuple(e for e in trace.events if e.kind != "confirm")
        ruled_out = Trace((Event("user", "reject", contract.outcome), *events))
        assert _v2(task, contract, ruled_out) is Verdict.FAIL

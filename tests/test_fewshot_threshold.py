from pathlib import Path

import pytest
from helpers import bench, task

from benchlint import loaders
from benchlint.fewshot_compare import (
    benchlint_attribution,
    evaluate_suite,
    load_suite,
    reference_attribution,
    sha256_file,
)
from benchlint.fewshot_threshold import FLOORS, apply_floor, sweep_benchmark, sweep_suite

ROOT = Path(__file__).resolve().parent.parent
CHALLENGE = ROOT / "eval" / "fewshot_challenge.jsonl"
VALIDATION = ROOT / "eval" / "fewshot_validation_oos.jsonl"
TAU_BENCH = ROOT / "targets" / "tau-bench"

LAMP = "You are Ana Lee. You want to return the broken desk lamp and get a refund to the card."
LEAK = "user: hi I am ana_lee_1, I want to return my broken desk lamp, refund to my card"


def by_floor(sweep, rule):
    return {entry["floor"]: entry[rule] for entry in sweep["floors"]}


def test_grid_is_the_pre_specified_one():
    assert FLOORS == (0.0, 0.05, 0.08, 0.10, 0.12, 0.15, 0.20)


def test_floor_keeps_a_flag_at_the_floor_and_drops_it_below():
    b = bench([task(0, LAMP)], fewshot=[LEAK])
    for attribute in (benchlint_attribution, reference_attribution):
        base = attribute(b, b.fewshot[0])
        assert base.flagged
        assert apply_floor(base, 0.0) == base
        assert apply_floor(base, base.best_test_sim) == base
        dropped = apply_floor(base, base.best_test_sim + 0.01)
        assert (dropped.flagged, dropped.task_id) == (False, None)
        assert dropped.best_test_sim == base.best_test_sim


def test_floor_never_adds_a_flag():
    b = bench([task(0, LAMP, user_id="bo_chen_2")], fewshot=[LEAK])
    base = benchlint_attribution(b, b.fewshot[0])
    assert not base.flagged
    assert all(apply_floor(base, floor) == base for floor in FLOORS)


def test_sweep_benchmark_on_the_fixture(v1_bench):
    sweep = sweep_benchmark(v1_bench)
    assert [entry["floor"] for entry in sweep["floors"]] == list(FLOORS)
    for rule in ("benchlint", "reference"):
        counts = [entry[rule]["flagged"] for entry in sweep["floors"]]
        assert counts == sorted(counts, reverse=True)
        assert sweep["floors"][0][rule]["dropped"] == []
        for entry in sweep["floors"]:
            assert entry[rule]["flagged"] + len(entry[rule]["dropped"]) == counts[0]
            assert all(d["similarity"] < entry["floor"] for d in entry[rule]["dropped"])


# --- frozen challenge suite ------------------------------------------------


@pytest.fixture(scope="module")
def challenge():
    return sweep_suite(load_suite(CHALLENGE))


def test_floor_zero_is_the_unchanged_comparison(challenge):
    overall = evaluate_suite(load_suite(CHALLENGE))["overall"]
    for rule in ("benchlint", "reference"):
        got = challenge["floors"][0][rule]
        assert {k: got[k] for k in overall[rule]} == overall[rule]
        assert got["lost_leaks"] == got["removed_clean"] == []


def test_challenge_sweep(challenge):
    def key(m):
        return (m["leak_flagged_right_task"], m["clean_flagged"], m["ambiguous_flagged"])

    mine, ref = by_floor(challenge, "benchlint"), by_floor(challenge, "reference")
    assert [key(mine[f]) for f in FLOORS] == [
        (11, 7, 1),
        (11, 7, 1),
        (9, 4, 1),
        (9, 4, 1),
        (9, 2, 1),
        (9, 1, 0),
        (7, 0, 0),
    ]
    assert [key(ref[f]) for f in FLOORS] == [
        (11, 7, 1),
        (11, 6, 1),
        (11, 5, 1),
        (11, 5, 1),
        (9, 4, 1),
        (9, 2, 1),
        (9, 1, 0),
    ]
    assert mine[0.08]["lost_leaks"] == ["c02", "c04"]
    assert mine[0.08]["by_category"]["a"]["clean_flagged"] == 4
    assert mine[0.20]["lost_leaks"] == ["c01", "c02", "c04", "e03"]
    assert ref[0.12]["lost_leaks"] == ref[0.20]["lost_leaks"] == ["c02", "c04"]
    assert mine[0.20]["precision"] == 1.0
    assert mine[0.20]["recall"] == pytest.approx(7 / 12)


# --- pinned tau-bench (needs scripts/fetch_targets.sh) -----------------------

needs_target = pytest.mark.skipif(
    not (TAU_BENCH / "few_shot_data").is_dir(), reason="run scripts/fetch_targets.sh"
)


@needs_target
def test_pinned_sweep():
    def lines(sweep, rule):
        return {
            f: (m["flagged"], [d["line"] for d in m["dropped"]])
            for f, m in by_floor(sweep, rule).items()
        }

    airline = sweep_benchmark(loaders.load(TAU_BENCH, "airline"))
    retail = sweep_benchmark(loaders.load(TAU_BENCH, "retail"))
    assert (airline["demonstrations"], retail["demonstrations"]) == (19, 69)
    for f in FLOORS[:-1]:
        assert lines(airline, "benchlint")[f] == lines(airline, "reference")[f] == (16, [])
        assert lines(retail, "benchlint")[f] == (64, [])
    assert lines(airline, "benchlint")[0.20] == (14, [7, 13])
    assert lines(airline, "reference")[0.20] == (15, [13])
    assert lines(retail, "benchlint")[0.20] == (60, [9, 14, 32, 39])
    for f in FLOORS[:5]:
        assert lines(retail, "reference")[f] == (64, [])
    assert lines(retail, "reference")[0.15] == (63, [4])
    assert lines(retail, "reference")[0.20] == (59, [4, 7, 9, 14, 32])
    assert by_floor(retail, "reference")[0.15]["dropped"] == [
        {"line": 4, "task_id": "17", "similarity": 0.1277}
    ]


# --- frozen out-of-sample validation set -------------------------------------

VALIDATION_SHA256 = "6baf1f60fcf39e509c4da712b0a880dd37681e9bac6908b05b85c4214fcb9194"


def test_validation_set_is_the_frozen_file():
    assert sha256_file(VALIDATION) == VALIDATION_SHA256
    assert VALIDATION.with_suffix(".sha256").read_text().split()[0] == VALIDATION_SHA256


def test_validation_set_shape_and_independence():
    cases = load_suite(VALIDATION)
    assert len(cases) == 28
    assert len({c["case_id"] for c in cases}) == 28
    assert {c["category"] for c in cases} == set("supm")
    for case in cases:
        ids = {t["id"] for t in case["test_tasks"]}
        assert (case["label"] == "leak") == (case["leaked_test_task_id"] in ids)
        assert case["rationale"].strip()
    labels = [c["label"] for c in cases]
    assert [labels.count(x) for x in ("leak", "clean_hard_negative", "ambiguous_review")] == [
        13,
        12,
        3,
    ]

    def user_ids(suite):
        return {t["user_id"] for c in suite for t in c["test_tasks"] + c["other_tasks"]}

    assert not user_ids(cases) & user_ids(load_suite(CHALLENGE))


def test_validation_sweep():
    sweep = sweep_suite(load_suite(VALIDATION))

    def key(m):
        return (m["leak_flagged_right_task"], m["clean_flagged"], m["ambiguous_flagged"])

    mine, ref = by_floor(sweep, "benchlint"), by_floor(sweep, "reference")
    assert [key(mine[f]) for f in FLOORS] == [
        (13, 6, 2),
        (12, 5, 1),
        (11, 4, 1),
        (10, 3, 1),
        (8, 1, 1),
        (4, 1, 1),
        (2, 0, 1),
    ]
    assert [key(ref[f]) for f in FLOORS] == [
        (13, 6, 2),
        (13, 6, 2),
        (12, 5, 1),
        (11, 3, 1),
        (11, 3, 1),
        (8, 1, 1),
        (3, 0, 1),
    ]
    for rule in (mine, ref):
        assert all(rule[f]["leak_flagged_wrong_task"] == 0 for f in FLOORS)
        assert rule[0.0]["false_positives"] == ["s01", "s03", "s04", "u06", "p04", "m02"]
        assert rule[0.0]["by_category"]["s"]["clean_flagged"] == 3
    # The first floor that removes a clean flag also removes a genuine leak.
    assert (mine[0.05]["removed_clean"], mine[0.05]["lost_leaks"]) == (["s01"], ["p02"])
    assert (ref[0.08]["removed_clean"], ref[0.08]["lost_leaks"]) == (["m02"], ["p02"])
    assert mine[0.10]["lost_leaks"] == ["u01", "p01", "p02"]
    assert mine[0.15]["by_category"]["u"]["leak_flagged_right_task"] == 2
    assert mine[0.15]["recall"] == pytest.approx(4 / 13)
    assert ref[0.15]["recall"] == pytest.approx(8 / 13)

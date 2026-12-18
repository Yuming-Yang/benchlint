import json
from pathlib import Path

import pytest
from helpers import bench, task

from benchlint import loaders
from benchlint.fewshot_compare import (
    REFERENCE_STOPWORDS,
    benchlint_attribution,
    compare,
    evaluate_suite,
    load_suite,
    reference_attribution,
    reference_user_turns,
    reference_words,
    sha256_file,
)
from benchlint.static import fewshot_leak, user_turns

ROOT = Path(__file__).resolve().parent.parent
SUITE = ROOT / "eval" / "fewshot_challenge.jsonl"
SUITE_SHA256 = "5011cec9fdeac67eef63756ce204534e6b95428bb8802523affb46929c48cf79"
TAU_BENCH = ROOT / "targets" / "tau-bench"
PINNED = "59a200c6d575d595120f1cb70fea53cef0632f6b"

LAMP = "You are Ana Lee. You want to return the broken desk lamp and get a refund to the card."
LEAK = "user: hi I am ana_lee_1, I want to return my broken desk lamp, refund to my card"


def test_reference_words_keep_digits_and_short_tokens_and_drop_stopwords():
    assert reference_words("I'd like the 641 suite, order #W86 to my zip") == {
        "d",
        "like",
        "641",
        "suite",
        "order",
        "w86",
        "zip",
    }
    assert len(REFERENCE_STOPWORDS) == 64


def test_reference_user_turns_keep_continuation_lines():
    transcript = "user: ship to\n12 Elm Street\nassistant: ok\ntool: {}\nuser: thanks"
    assert reference_user_turns(transcript) == " ship to\n12 Elm Street\n thanks"
    assert user_turns(transcript) == " ship to\n thanks"


def test_reference_flags_a_plain_leak_and_names_the_task():
    b = bench(
        [task(0, "You are Ana Lee. Ask about shipping times."), task(1, LAMP)],
        other_splits={"train": [task(7, "You are Bo Chen. Cancel the lamp.", user_id="bo_1")]},
        fewshot=[LEAK],
    )
    result = reference_attribution(b, b.fewshot[0])
    assert (result.flagged, result.task_id, result.best_other) == (True, "1", "train task 7")


def test_reference_does_not_flag_a_tie_with_another_split():
    b = bench([task(0, LAMP)], other_splits={"train": [task(9, LAMP)]}, fewshot=[LEAK])
    result = reference_attribution(b, b.fewshot[0])
    assert not result.flagged
    assert result.best_test_sim == result.best_other_sim > 0


def test_reference_requires_the_user_id_of_the_closest_test_task():
    b = bench(
        [task(0, LAMP, user_id="bo_chen_2")],
        fewshot=["user: return my broken desk lamp, refund to my card\ntool: ana_lee_1"],
    )
    result = reference_attribution(b, b.fewshot[0])
    assert (result.flagged, result.best_test_id) == (False, "0")
    assert not result.best_test_user_id_present


def test_rules_can_disagree_on_a_continuation_line():
    # The request is on a continuation line, which only the reference rule reads.
    example = "user: hello\nreturn my broken desk lamp, refund to my card\ntool: ana_lee_1"
    b = bench([task(0, LAMP)], fewshot=[example])
    assert reference_attribution(b, b.fewshot[0]).flagged
    assert not benchlint_attribution(b, b.fewshot[0]).flagged


def test_benchlint_attribution_is_the_shipped_rule(v1_bench):
    flagged = {
        a.task_id
        for a in (benchlint_attribution(v1_bench, ex) for ex in v1_bench.fewshot)
        if a.flagged
    }
    assert flagged == {f.task for f in fewshot_leak(v1_bench)}


def test_compare_counts_on_the_fixture(v1_bench):
    result = compare(v1_bench)
    assert result["demonstrations"] == len(v1_bench.fewshot)
    assert result["both_flagged"] <= min(result["benchlint_flagged"], result["reference_flagged"])
    assert [r["line"] for r in result["rows"]] == sorted(r["line"] for r in result["rows"])


# --- frozen challenge suite ------------------------------------------------


def test_suite_is_the_frozen_file():
    assert sha256_file(SUITE) == SUITE_SHA256
    assert (ROOT / "eval" / "fewshot_challenge.sha256").read_text().split()[0] == SUITE_SHA256


def test_suite_shape():
    cases = load_suite(SUITE)
    assert len(cases) == 30
    assert len({c["case_id"] for c in cases}) == 30
    for case in cases:
        ids = {t["id"] for t in case["test_tasks"]}
        assert (case["label"] == "leak") == (case["leaked_test_task_id"] in ids)
        assert case["rationale"].strip()
    assert {c["category"] for c in cases} == set("abcde")


def test_suite_results_are_unchanged():
    result = evaluate_suite(load_suite(SUITE))
    assert result["labels"] == {"leak": 12, "clean_hard_negative": 15, "ambiguous_review": 3}
    expected = {
        "leak_cases": 12,
        "leak_flagged_right_task": 11,
        "leak_flagged_wrong_task": 0,
        "leak_missed": 1,
        "clean_cases": 15,
        "clean_flagged": 7,
        "ambiguous_cases": 3,
        "ambiguous_flagged": 1,
    }
    for rule in ("benchlint", "reference"):
        got = result["overall"][rule]
        assert {k: got[k] for k in expected} == expected
        assert got["recall"] == pytest.approx(11 / 12)
        assert got["precision"] == pytest.approx(11 / 18)
        assert got["false_positive_rate"] == pytest.approx(7 / 15)
        by_cat = result["by_category"]
        assert [by_cat[c][rule]["clean_flagged"] for c in "abcde"] == [6, 0, 1, 0, 0]
    flagged = {
        rule: sorted(r["case_id"] for r in result["rows"] if r[rule]["flagged"])
        for rule in ("benchlint", "reference")
    }
    assert flagged["benchlint"] == flagged["reference"]
    assert "d03" not in flagged["benchlint"]  # the one missed leak
    assert json.dumps(result)  # serialisable for --json


# --- pinned tau-bench (needs scripts/fetch_targets.sh) -----------------------

needs_target = pytest.mark.skipif(
    not (TAU_BENCH / "few_shot_data").is_dir(), reason="run scripts/fetch_targets.sh"
)


@pytest.fixture(scope="module")
def pinned():
    out = {d: compare(loaders.load(TAU_BENCH, d)) for d in ("airline", "retail")}
    assert out["retail"]["version"] == PINNED
    return out


@needs_target
def test_pinned_counts(pinned):
    def key(r):
        return (
            r["demonstrations"],
            r["benchlint_flagged"],
            r["reference_flagged"],
            r["both_flagged"],
            r["benchlint_only"],
            r["reference_only"],
        )

    assert key(pinned["airline"]) == (19, 16, 16, 16, [], [])
    assert key(pinned["retail"]) == (69, 64, 64, 63, [39], [4])
    assert pinned["airline"]["same_task_when_both"] == 16
    assert pinned["retail"]["same_task_when_both"] == 56


@needs_target
def test_pinned_retail_line_4(pinned):
    row = pinned["retail"]["rows"][3]
    ref, mine = row["reference"], row["benchlint"]
    assert (ref["task_id"], ref["best_test_sim"]) == ("17", 0.1277)
    assert (ref["best_other"], ref["best_other_sim"]) == ("train task 160", 0.125)
    assert (mine["flagged"], mine["best_test_id"], mine["best_test_sim"]) == (False, "82", 0.1277)
    assert not mine["best_test_user_id_present"]
    assert (mine["best_other"], mine["best_other_sim"]) == ("train task 160", 0.1316)


@needs_target
def test_pinned_retail_line_39(pinned):
    row = pinned["retail"]["rows"][38]
    ref, mine = row["reference"], row["benchlint"]
    assert (mine["task_id"], mine["best_test_sim"]) == ("65", 0.1607)
    assert (mine["best_other"], mine["best_other_sim"]) == ("train task 168", 0.1228)
    assert (ref["flagged"], ref["best_test_id"], ref["best_test_sim"]) == (False, "65", 0.1406)
    assert ref["best_test_user_id_present"]
    assert (ref["best_other"], ref["best_other_sim"]) == ("dev task 0", 0.1605)

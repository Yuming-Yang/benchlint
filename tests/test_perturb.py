from helpers import bench, checks, task

from benchlint.perturb import check_outputs, equivalent_renderings


def test_comma_in_gold_can_never_match():
    out = checks(check_outputs(bench([task(0, outputs=["1,093.34"])])))
    assert out == {("grader-unmatchable", "0", "error")}


def test_trailing_zero_gold_is_too_strict():
    out = checks(check_outputs(bench([task(0, outputs=["625.60"])])))
    assert ("grader-strict", "0", "warning") in out


def test_number_words_are_only_info():
    out = checks(check_outputs(bench([task(0, outputs=["4"])])))
    assert ("grader-strict", "0", "info") in out


def test_short_number_is_too_loose():
    out = checks(check_outputs(bench([task(0, outputs=["10"])])))
    assert ("grader-loose", "0", "warning") in out


def test_specific_amount_is_neither_strict_nor_loose():
    assert check_outputs(bench([task(0, outputs=["8276.23"])])) == []


def test_text_answer_is_case_insensitive():
    assert check_outputs(bench([task(0, outputs=["polyester"])])) == []


def test_outputs_outside_the_reward_basis_are_skipped():
    t = task(0, outputs=["1,093.34"], basis=("DB",))
    assert check_outputs(bench([t], tau2=True)) == []


def test_renderings_keep_the_value():
    r = equivalent_renderings("1093.34")
    assert r["thousands separator"] == "That is $1,093.34."
    assert "trailing zeros dropped" not in r

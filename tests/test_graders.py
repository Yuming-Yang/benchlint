from benchlint.graders import Trajectory, Verdict, substring_match
from benchlint.model import Action


def test_substring_match_strips_commas_from_message_only():
    assert substring_match("1093.34", ["Your refund is $1,093.34."])
    assert not substring_match("1,093.34", ["Your refund is $1,093.34."])


def test_substring_match_is_case_insensitive_and_unanchored():
    assert substring_match("Blue", ["it is BLUE"])
    assert substring_match("10", ["order 2010 shipped"])


def by_id(bench):
    return {t.id: t for t in bench.tasks}


def test_v1_grader_db_and_outputs(v1_bench):
    t = by_id(v1_bench)
    g = v1_bench.grader
    assert g.grade(v1_bench, t["0"], Trajectory([""])).verdict is Verdict.FAIL
    assert g.grade(v1_bench, t["1"], Trajectory([""])).verdict is Verdict.PASS
    assert g.grade(v1_bench, t["2"], Trajectory(["it costs 42"])).verdict is Verdict.PASS
    assert g.grade(v1_bench, t["2"], Trajectory(["no idea"])).verdict is Verdict.FAIL


def test_agent_writes_are_undetermined(v1_bench):
    t = by_id(v1_bench)["1"]
    traj = Trajectory([""], [Action("buy_item", {"user_id": "bo_kim_2", "item_id": "I100"})])
    assert v1_bench.grader.grade(v1_bench, t, traj).verdict is Verdict.UNDETERMINED


def test_tau2_grader_reward_basis(tau2_bench):
    t = by_id(tau2_bench)
    g = tau2_bench.grader
    # nl_assertions outside the basis are not graded at all
    r1 = g.grade(tau2_bench, t["1"], Trajectory([""]))
    assert r1.verdict is Verdict.PASS and "NL_ASSERTION" not in r1.components
    # inside the basis they need an LLM judge
    assert g.grade(tau2_bench, t["2"], Trajectory([""])).verdict is Verdict.UNDETERMINED
    assert g.grade(tau2_bench, t["3"], Trajectory(["$42"])).verdict is Verdict.PASS
    # ACTION basis requires the gold calls
    assert g.grade(tau2_bench, t["4"], Trajectory([""])).verdict is Verdict.FAIL
    call = Action("get_item", {"item_id": "I200"})
    assert g.grade(tau2_bench, t["4"], Trajectory([""], [call])).verdict is Verdict.PASS

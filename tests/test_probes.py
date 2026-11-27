from benchlint.probes import degenerate_agents


def test_v1_degenerate_agents(v1_bench):
    findings, summary = degenerate_agents(v1_bench, seeds=5)
    assert summary["null"]["tasks"] == ["1"]
    assert summary["echo"]["tasks"] == ["1", "3"]  # "blue" is in task 3's instruction
    assert summary["spam"]["tasks"] == ["1", "2", "3"]  # 42 and blue are in the DB
    keys = {(f.check, f.task) for f in findings}
    # echo and spam findings on task 1 are suppressed: the null pass explains them
    assert keys >= {("null-pass", "1"), ("echo-pass", "3"), ("spam-pass", "2")}
    assert ("echo-pass", "1") not in keys
    assert summary["null"]["pass_rate"] == 0.25


def test_random_agent_is_reproducible(v1_bench):
    _, a = degenerate_agents(v1_bench, seeds=5, agents=("random",))
    _, b = degenerate_agents(v1_bench, seeds=5, agents=("random",))
    assert a == b


def test_tau2_degenerate_agents(tau2_bench):
    _, summary = degenerate_agents(tau2_bench, seeds=0, agents=("null",))
    assert summary["null"]["tasks"] == ["1"]
    assert summary["null"]["undetermined"] == 1  # task 2 needs an LLM judge

import pytest

from benchlint import loaders
from benchlint.loaders.tau_v1 import parse_tasks
from benchlint.model import ToolKind


def test_detect(v1_root, tau2_root, tmp_path):
    assert loaders.detect(v1_root) == "tau-bench"
    assert loaders.detect(tau2_root) == "tau2-bench"
    with pytest.raises(loaders.LoaderError):
        loaders.detect(tmp_path)


def test_domains(v1_root, tau2_root):
    assert loaders.domains(v1_root) == ["shop"]
    assert loaders.domains(tau2_root) == ["shop"]


def test_v1_tasks(v1_bench):
    assert [t.id for t in v1_bench.tasks] == ["0", "1", "2", "3"]
    t0 = v1_bench.tasks[0]
    assert t0.user_id == "ana_lee_1"
    assert [a.name for a in t0.actions] == ["get_item", "buy_item"]
    assert t0.criteria.reward_basis == ("DB", "OUTPUTS")
    assert t0.location.endswith("tasks_test.py:4")
    assert v1_bench.tasks[2].criteria.outputs == ["42"]
    assert set(v1_bench.db) == {"items", "users"}
    assert list(v1_bench.other_splits) == ["train"]
    assert len(v1_bench.fewshot) == 1
    assert v1_bench.fewshot[0].location.endswith("few_shot.jsonl:1")


def test_v1_rejects_non_literal_fields():
    src = 'TASKS = [Task(user_id=make_id(), instruction="x", actions=[], outputs=[])]'
    with pytest.raises(loaders.LoaderError, match="not a literal"):
        parse_tasks(src, "f.py")


def test_v1_requires_a_tasks_list():
    with pytest.raises(loaders.LoaderError, match="no TASKS"):
        parse_tasks("X = 1", "f.py")


def test_tau2_tasks(tau2_bench):
    t = {t.id: t for t in tau2_bench.tasks}
    assert t["0"].criteria.reward_basis == ("DB", "COMMUNICATE")  # null -> default
    assert t["2"].criteria.reward_basis == ("DB", "NL_ASSERTION")
    assert t["3"].criteria.outputs == ["42"]
    assert "Buy the lamp" in t["0"].instruction and "Bo Kim" in t["0"].instruction
    assert t["0"].user_id == "bo_kim_2"


def test_git_revision(tmp_path):
    git = tmp_path / ".git"
    git.mkdir()
    (git / "HEAD").write_text("abc123\n")
    assert loaders.git_revision(tmp_path) == "abc123"
    (git / "HEAD").write_text("ref: refs/heads/main\n")
    (git / "packed-refs").write_text("# pack\ndef456 refs/heads/main\n")
    assert loaders.git_revision(tmp_path) == "def456"
    assert loaders.git_revision(tmp_path / "nowhere") == "unknown"


def test_fixture_tools(v1_bench):
    assert v1_bench.tools == {
        "buy_item": ToolKind.WRITE,
        "calculate": ToolKind.GENERIC,
        "get_item": ToolKind.READ,
        "search_items": ToolKind.READ,
    }

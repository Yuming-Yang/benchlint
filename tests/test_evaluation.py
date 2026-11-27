from benchlint.evaluation import planted
from benchlint.report_eval import render


def test_planted_defects_are_all_found_without_false_positives():
    result = planted()
    assert all(v.split("/")[0] == v.split("/")[1] for v in result["recall"].values())
    assert len(result["recall"]) == 13
    assert result["clean_tasks_with_findings"] == []


def test_render_handles_a_minimal_result():
    result = {
        "published": [
            {
                "id": "x",
                "claim": "c",
                "expected_rate": 0.38,
                "expected_tasks": 19,
                "found_tasks": 19,
                "n_tasks": 50,
                "found_rate": 0.38,
                "tasks": [],
            }
        ],
        "tau2_changelog": {
            "entries_by_class": {"A": 1},
            "class_a": [],
            "class_a_recall": "0/0",
            "class_a_found_and_gone_after_fix": "0/0",
            "any_finding_on_fixed_task_by_class": {"A": "0/1"},
        },
        "residuals": {"tau2-head": {}},
        "planted": {"recall": {}, "clean_tasks": 0, "clean_tasks_with_findings": []},
    }
    md = render(result)
    assert "19/50 = 38.0%" in md and "Class-A recall" in md

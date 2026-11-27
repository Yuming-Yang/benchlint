import pytest
from helpers import bench, checks, task

from benchlint import loaders
from benchlint.static import (
    dangling_ids,
    db_contradictions,
    duplicate_tasks,
    fewshot_leak,
    noop_writes,
    split_overlap,
    ungraded_criteria,
)

LAMP = "You are Ana Lee. You want to return the broken desk lamp and get a refund to the card."


def test_fewshot_leak_when_example_is_closest_to_a_test_task():
    example = "user: hi I am ana_lee_1, I want to return my broken desk lamp, refund to my card"
    b = bench(
        [task(0, LAMP)],
        other_splits={"train": [task(0, "You are Ana Lee. Ask about shipping times.")]},
        fewshot=[example],
    )
    assert checks(fewshot_leak(b)) == {("fewshot-leak", "0", "error")}


def test_no_fewshot_leak_when_a_train_task_is_as_close():
    example = "user: hi I am ana_lee_1, I want to return my broken desk lamp, refund to my card"
    b = bench([task(0, LAMP)], other_splits={"train": [task(9, LAMP)]}, fewshot=[example])
    assert fewshot_leak(b) == []


def test_no_fewshot_leak_without_the_user_id():
    b = bench([task(0, LAMP)], fewshot=["user: return my broken desk lamp, refund to my card"])
    assert fewshot_leak(b) == []


def test_split_overlap_exact_and_near():
    near = LAMP.replace("card", "credit card")
    b = bench(
        [task(0, LAMP), task(1, near), task(2, "Something else entirely.")],
        other_splits={"train": [task(5, LAMP)]},
    )
    out = checks(split_overlap(b))
    assert ("split-overlap", "0", "error") in out
    assert ("split-overlap", "1", "warning") in out
    assert not any(t == "2" for _, t, _ in out)


def test_duplicate_tasks():
    a = [("get_item", {"item_id": "I1000"})]
    b = bench([task(0, LAMP, a), task(1, LAMP, a), task(2, LAMP, [])])
    assert checks(duplicate_tasks(b)) == {("duplicate-task", "1", "warning")}


def test_dangling_ids():
    b = bench(
        [
            task(0, actions=[("swap_item", {"item_id": "I9999", "new_item_id": "I1000"})]),
            task(1, actions=[("get_item", {"item_id": "I9999"})]),
            task(2, "Give 9999 first.", actions=[("get_item", {"item_id": "#9999"})]),
            task(3, actions=[("book", {"user_id": "ana_lee_1"}), ("get_item", {"item_id": "R1"})]),
            task(4, actions=[("get_item", {"item_id": "I1000"})]),
        ]
    )
    assert checks(dangling_ids(b)) == {
        ("dangling-id", "0", "error"),
        ("dangling-id", "1", "warning"),
    }


def test_noop_writes():
    same = {"item_ids": ["I1000"], "new_item_ids": ["I1000"]}
    diff = {"item_ids": ["I1000"], "new_item_ids": ["I2000"]}
    b = bench(
        [
            task(0, actions=[("swap_item", same)]),
            task(1, actions=[("swap_item", diff)]),
            task(2, actions=[("get_item", same)]),  # reads cannot be no-op writes
        ]
    )
    assert checks(noop_writes(b)) == {("noop-write", "0", "error")}


def passenger(first, last, dob):
    return [("book", {"passengers": [{"first_name": first, "last_name": last, "dob": dob}]})]


def test_db_contradiction():
    b = bench(
        [
            task(0, actions=passenger("Raj", "Lee", "1990-01-02")),
            task(1, actions=passenger("Raj", "Lee", "1991-01-02")),  # same name, other dob
            task(2, actions=passenger("Ravi", "Lee", "1990-01-02")),  # same dob, other name
            task(3, actions=passenger("New", "Person", "2000-01-01")),
            task(4, actions=passenger("Raj", "Lee", "1991-01-02"), user_id="unknown_user"),
        ]
    )
    assert checks(db_contradictions(b)) == {
        ("db-contradiction", "1", "warning"),
        ("db-contradiction", "2", "warning"),
    }


def test_ungraded_criteria():
    b = bench(
        [
            task(0, nl=["Agent refuses."], basis=("DB", "COMMUNICATE")),
            task(1, nl=["Agent refuses."], basis=("DB", "NL_ASSERTION")),
            task(2, outputs=["42"], basis=("DB",)),
            task(3, outputs=["42"], basis=("DB", "NL_ASSERTION"), nl=["Agent says 42."]),
            task(4, outputs=["42"], basis=("DB", "NL_ASSERTION")),  # empty nl: nothing judges it
        ],
        tau2=True,
    )
    assert checks(ungraded_criteria(b)) == {
        ("ungraded-criteria", "0", "info"),
        ("ungraded-criteria", "2", "warning"),
        ("ungraded-criteria", "3", "info"),
        ("ungraded-criteria", "4", "warning"),
    }


def test_tau2_rejects_initial_state(tmp_path):
    d = tmp_path / "data" / "tau2" / "domains" / "x"
    d.mkdir(parents=True)
    (d / "tasks.json").write_text('[{"id": "0", "initial_state": {"a": 1}}]')
    assert loaders.domains(tmp_path) == []
    with pytest.raises(loaders.LoaderError, match="initial_state"):
        loaders.load(tmp_path, "x")

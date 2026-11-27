"""Build small in-memory benchmarks for unit tests."""

from benchlint.graders import Tau2Grader, TauV1Grader
from benchlint.model import Action, Benchmark, Criteria, FewShotExample, Task, ToolKind


def task(
    tid,
    instruction="",
    actions=(),
    outputs=(),
    user_id="ana_lee_1",
    basis=("DB", "OUTPUTS"),
    nl=(),
):
    return Task(
        id=str(tid),
        instruction=instruction,
        actions=[Action(n, dict(kw)) for n, kw in actions],
        criteria=Criteria(reward_basis=tuple(basis), outputs=list(outputs), nl_assertions=list(nl)),
        user_id=user_id,
        location=f"t.py:{tid}",
    )


DB = {
    "users": {
        "ana_lee_1": {
            "name": "Ana Lee",
            "saved_passengers": [{"first_name": "Raj", "last_name": "Lee", "dob": "1990-01-02"}],
            "payment_methods": {"card_1234": {}},
        }
    },
    "items": {"I1000": {"price": 625.6, "stock": 3}, "I2000": {"price": 10, "stock": 0}},
}
TOOLS = {"get_item": ToolKind.READ, "swap_item": ToolKind.WRITE, "book": ToolKind.WRITE}


def bench(tasks, db=None, other_splits=None, fewshot=(), tau2=False):
    return Benchmark(
        name="t",
        domain="d",
        version="v",
        split="test",
        tasks=list(tasks),
        db=DB if db is None else db,
        tools=TOOLS,
        grader=Tau2Grader() if tau2 else TauV1Grader(),
        other_splits=other_splits or {},
        fewshot=[FewShotExample(f"fs.jsonl:{i + 1}", t) for i, t in enumerate(fewshot)],
    )


def checks(findings):
    return {(f.check, f.task, f.severity.value) for f in findings}

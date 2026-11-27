"""A synthetic benchmark with one planted defect per check, for controlled recall.

Every task is built in memory. Clean tasks are designed to be free of every
defect benchlint checks for; each planted task carries exactly one defect.
Recall is the share of planted tasks whose intended check fires; false
positives are findings on clean tasks. Because the same author wrote the
checks and this generator, it measures whether each check does what its
definition says, not how well the definitions match real-world defects.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from benchlint.graders import Tau2Grader, TauV1Grader
from benchlint.model import Action, Benchmark, Criteria, FewShotExample, Task, ToolKind

FIRST = [
    "Ana",
    "Bo",
    "Cy",
    "Dee",
    "Eli",
    "Fay",
    "Gus",
    "Hal",
    "Ivy",
    "Jo",
    "Kai",
    "Lu",
    "Max",
    "Nia",
    "Oto",
    "Pia",
]
LAST = ["Lee", "Kim", "Diaz", "Novak", "Okafor", "Silva", "Sato", "Berg", "Rossi", "Khan"]
PRODUCTS = [
    "lamp",
    "desk",
    "chair",
    "kettle",
    "blender",
    "monitor",
    "speaker",
    "backpack",
    "jacket",
    "tent",
]
VERBS = ["return", "exchange", "cancel", "modify", "upgrade"]


@dataclass
class Planted:
    bench_v1: Benchmark
    bench_tau2: Benchmark
    expected: dict[str, str]  # task id -> check that must fire
    clean: set[str]


def _db(rng: random.Random, n_users: int) -> dict:
    users, orders = {}, {}
    for u in range(n_users):
        first, last = FIRST[u % len(FIRST)], LAST[u % len(LAST)]
        uid = f"{first.lower()}_{last.lower()}_{1000 + u}"
        oid = f"#W{5000000 + u}"
        users[uid] = {
            "name": f"{first} {last}",
            "saved_passengers": [
                {
                    "first_name": f"P{u}",
                    "last_name": last,
                    "dob": f"19{50 + u % 40}-01-0{1 + u % 9}",
                }
            ],
        }
        orders[oid] = {
            "user_id": uid,
            "item_id": f"{7000000000 + u}",
            "price": round(rng.uniform(1000, 9000), 2),
        }
    return {"users": users, "orders": orders}


TOOLS = {"get_order": ToolKind.READ, "refund_order": ToolKind.WRITE, "book": ToolKind.WRITE}


def build(n_clean: int = 40, copies: int = 3, seed: int = 0) -> Planted:
    rng = random.Random(seed)
    n_users = n_clean + 20 * copies
    db = _db(rng, n_users)
    uids = list(db["users"])
    oids = list(db["orders"])
    tasks: list[Task] = []
    tau2_tasks: list[Task] = []
    train: list[Task] = []
    fewshot: list[FewShotExample] = []
    expected: dict[str, str] = {}
    clean: set[str] = set()
    counter = iter(range(10_000))

    def instruction(u: int, extra: str = "") -> str:
        product = PRODUCTS[rng.randrange(len(PRODUCTS))]
        verb = VERBS[rng.randrange(len(VERBS))]
        zip_code = rng.randrange(10000, 99999)
        return (
            f"You are {db['users'][uids[u]]['name']} in zip code {zip_code}. You want to {verb} "
            f"the {product} in order {oids[u]} and ask for the total refund. {extra}"
        ).strip()

    def clean_task(u: int, basis=("DB", "OUTPUTS")) -> Task:
        tid = str(next(counter))
        amount = f"{rng.uniform(100, 999):.2f}".rstrip("0") + "1"  # never ends in 0
        return Task(
            id=tid,
            instruction=instruction(u),
            actions=[
                Action("get_order", {"order_id": oids[u]}),
                Action(
                    "refund_order",
                    {"order_id": oids[u], "item_ids": [db["orders"][oids[u]]["item_id"]]},
                ),
            ],
            criteria=Criteria(reward_basis=basis, outputs=[amount]),
            user_id=uids[u],
            location=f"planted:{tid}",
        )

    u = 0
    for _ in range(n_clean):
        t = clean_task(u)
        tasks.append(t)
        clean.add(t.id)
        u += 1

    def plant(check: str, t: Task) -> None:
        tasks.append(t)
        expected[t.id] = check

    for _ in range(copies):
        # null-pass: read-only gold, no outputs
        t = clean_task(u)
        t.actions = t.actions[:1]
        t.criteria.outputs = []
        plant("null-pass", t)
        u += 1
        # echo-pass: read-only gold, the answer is in the instruction
        t = clean_task(u)
        t.actions = t.actions[:1]
        t.instruction += f" You were told the refund is {t.criteria.outputs[0]}."
        plant("echo-pass", t)
        u += 1
        # spam-pass: read-only gold, the answer is a database value
        t = clean_task(u)
        t.actions = t.actions[:1]
        t.criteria.outputs = [db["orders"][oids[u]]["item_id"]]
        plant("spam-pass", t)
        u += 1
        # grader-unmatchable: comma in the gold
        t = clean_task(u)
        t.criteria.outputs = ["1,234.51"]
        plant("grader-unmatchable", t)
        u += 1
        # grader-strict: trailing zero in the gold
        t = clean_task(u)
        t.criteria.outputs = [f"{rng.randrange(100, 999)}.50"]
        plant("grader-strict", t)
        u += 1
        # grader-loose: one-digit answer
        t = clean_task(u)
        t.criteria.outputs = [str(rng.randrange(2, 9))]
        plant("grader-loose", t)
        u += 1
        # dangling-id: refund an order that does not exist
        t = clean_task(u)
        t.actions[1] = Action("refund_order", {"order_id": "#W0000000", "item_ids": []})
        plant("dangling-id", t)
        u += 1
        # noop-write: book with new_seat equal to seat
        t = clean_task(u)
        t.actions.append(Action("book", {"seat": "12A", "new_seat": "12A"}))
        plant("noop-write", t)
        u += 1
        # db-contradiction: a saved passenger with another date of birth
        t = clean_task(u)
        saved = db["users"][uids[u]]["saved_passengers"][0]
        person = {**saved, "dob": "2001-12-31"}
        t.actions.append(Action("book", {"passengers": [person]}))
        plant("db-contradiction", t)
        u += 1
        # duplicate-task: an exact copy of the previous clean-structured task
        t = clean_task(u)
        dup = Task(
            id=str(next(counter)),
            instruction=t.instruction,
            actions=list(t.actions),
            criteria=Criteria(
                reward_basis=t.criteria.reward_basis, outputs=list(t.criteria.outputs)
            ),
            user_id=t.user_id,
            location="planted:dup",
        )
        tasks.append(t)
        clean.add(t.id)
        plant("duplicate-task", dup)
        u += 1
        # split-overlap: the same task in the train split
        t = clean_task(u)
        train.append(
            Task("tr" + t.id, t.instruction, list(t.actions), t.criteria, t.user_id, "train")
        )
        plant("split-overlap", t)
        u += 1
        # fewshot-leak: a transcript of this task's user talking about it
        t = clean_task(u)
        words = t.instruction.replace("You are", "I am").replace("You want", "I want")
        fewshot.append(
            FewShotExample(f"fewshot:{len(fewshot) + 1}", f"user: {words}\ntool: {t.user_id}")
        )
        plant("fewshot-leak", t)
        u += 1

    # Unrelated training tasks, so the leak check has something to compare with.
    for k in range(20):
        train.append(clean_task(k))

    # tau2-only: ungraded criteria, plus clean tasks graded with DB and COMMUNICATE.
    for _ in range(copies):
        t = clean_task(u, basis=("DB", "COMMUNICATE"))
        tau2_tasks.append(t)
        clean.add(t.id)
        u += 1
        t = clean_task(u, basis=("DB", "COMMUNICATE"))
        t.criteria.nl_assertions = ["Agent explains the refund timeline."]
        tau2_tasks.append(t)
        expected[t.id] = "ungraded-criteria"
        u += 1

    v1 = Benchmark(
        "planted",
        "shop",
        "synthetic",
        "test",
        tasks,
        db,
        TOOLS,
        TauV1Grader(),
        other_splits={"train": train},
        fewshot=fewshot,
    )
    tau2 = Benchmark(
        "planted-tau2", "shop", "synthetic", "all", tau2_tasks, db, TOOLS, Tau2Grader()
    )
    return Planted(v1, tau2, expected, clean)

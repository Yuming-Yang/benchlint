from tau_bench.types import Action, Task

TASKS_TRAIN = [
    Task(
        user_id="bo_kim_2",
        instruction="You are Bo Kim. Buy the desk I200.",
        actions=[Action(name="buy_item", kwargs={"user_id": "bo_kim_2", "item_id": "I200"})],
        outputs=[],
    ),
]

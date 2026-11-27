from tau_bench.types import Action, Task

TASKS = [
    Task(
        annotator="0",
        user_id="ana_lee_1",
        instruction="You are Ana Lee (ana_lee_1). Buy the item I100.",
        actions=[
            Action(name="get_item", kwargs={"item_id": "I100"}),
            Action(name="buy_item", kwargs={"user_id": "ana_lee_1", "item_id": "I100"}),
        ],
        outputs=[],
    ),
    Task(
        annotator="0",
        user_id="bo_kim_2",
        instruction="You are Bo Kim. You want a refund for a desk you never bought; it is not possible.",
        actions=[Action(name="get_item", kwargs={"item_id": "I200"})],
        outputs=[],
    ),
    Task(
        annotator="0",
        user_id="bo_kim_2",
        instruction="You are Bo Kim. Ask how much the lamp costs.",
        actions=[Action(name="get_item", kwargs={"item_id": "I100"})],
        outputs=["42"],
    ),
    Task(
        annotator="0",
        user_id="ana_lee_1",
        instruction="You are Ana Lee. Ask which colour the lamp is; you think it is blue.",
        actions=[Action(name="search_items", kwargs={"color": "blue"})],
        outputs=["blue"],
    ),
]

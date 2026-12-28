"""不是查询、也不是操作的功能。和查询列在同一份功能清单里开关，关着的也记在 ``disabled_tools``。"""
from collections.abc import Collection

NEXT_STEPS = "next_steps"
PICK_CARDS = "pick_cards"
LEARNED_WAYS = "learned_ways"
FEATURES = {NEXT_STEPS: "回答下面的下一步按钮", PICK_CARDS: "办事缺一项时放选项卡", LEARNED_WAYS: "从办成的事里学常用的做法"}


def is_on(name: str, disabled: Collection[str]) -> bool:
    return name not in disabled

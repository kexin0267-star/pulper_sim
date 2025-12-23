from typing import Optional

import simpy

from weijia_sim.common.data_config import Item


class Slot:
    def __init__(self, env: simpy.Environment, slot_id: int, init_pos: int, capacity: int = 1):
        self.env = env
        self.slot_id = slot_id
        self.position = init_pos                # 关键：位置会随时间改变
        self.store = simpy.Store(env, capacity=capacity)

    def is_empty(self) -> bool:
        return len(self.store.items) == 0

    def has_item(self) -> bool:
        return len(self.store.items) == 1

    def peek(self) -> Optional[Item]:
        return self.store.items[0] if self.store.items else None

    def empty_state(self) -> str:
        return "empty" if self.is_empty() else "occupied"

    def __str__(self):
        item = self.peek()
        return (
            f"Slot(id={self.slot_id}, "
            f"pos={self.position}, "
            f"occupied={item is not None}, "
            f"item={item.id if item else None})"
        )

    def __repr__(self):
        return self.__str__()

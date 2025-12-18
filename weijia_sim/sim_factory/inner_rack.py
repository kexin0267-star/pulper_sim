import simpy
from dataclasses import dataclass
from typing import Optional, List, Set, Any
from outer_rack import OuterRack
from weijia_sim.common.data_config import InnerRackConfig


@dataclass
class Item:
    id: str
    payload: Any = None

class Slot:
    def __init__(self, env: simpy.Environment, slot_id: int, init_pos: int):
        self.env = env
        self.slot_id = slot_id
        self.position = init_pos                # 关键：位置会随时间改变
        self.store = simpy.Store(env, capacity=1)

    def is_empty(self) -> bool:
        return len(self.store.items) == 0

    def has_item(self) -> bool:
        return len(self.store.items) == 1

    def peek(self) -> Optional[Item]:
        return self.store.items[0] if self.store.items else None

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


class InnerRack:
    def __init__(
        self,
        env: simpy.Environment,
        cfg: InnerRackConfig,
        *,
        outer_rack: Optional[OuterRack] = None,        # 外部给料
        downstream_stores: Optional[List[Slot]] = None,  # 下游入口
        pickup_position: int = 5,                       # 对位取料位置
    ):
        self.env = env
        self.cfg = cfg

        # --- from config ---
        self.n = cfg.total_slots
        self.dt = cfg.rotate_interval
        self.drop_positions = list(cfg.drop_positions)

        # 初始化：slot_id 固定，position 分布在 0..n-1
        self.slots: List[Slot] = [Slot(env, i, i) for i in range(self.n)]

    def setup(self):
        self.env.process(self._rotate_slots())

    def _rotate_slots(self):
        while True:
            yield self.env.timeout(self.dt)
            for slot in self.slots:
                slot.position = (slot.position + 1) % self.n

    def __str__(self):
        slot_states = ", ".join(
            f"{s.slot_id}@{s.position}:{'1' if s.has_item() else '0'}"
            for s in self.slots
        )
        return (
            f"InnerRack(n_slots={self.n}, dt={self.dt}, "
            f"slots=[{slot_states}])"
        )

    def __repr__(self):
        return self.__str__()

    def snapshot(self) -> list[dict]:
        """
        UI / plotting friendly snapshot:
        one row per slot
        """
        return [
            {
                "slot_id": s.slot_id,
                "position": s.position,
                "occupied": int(s.has_item()),
                "item": s.peek().id if s.peek() else None,
            }
            for s in self.slots
        ]

if __name__ == "__main__":
    env = simpy.Environment()

    cfg = InnerRackConfig(
        total_slots=10,
        drop_positions=[3],
        rotate_interval=1.0,
    )

    inner_rack = InnerRack(env, cfg)
    inner_rack.setup()

    print(inner_rack)

import simpy
from dataclasses import dataclass
from typing import Optional, List, Set, Any, Mapping, Tuple
from weijia_sim.sim_factory.outer_rack import OuterRack
from weijia_sim.common.data_config import InnerRackConfig
from weijia_sim.sim_factory.logger import log

@dataclass
class Item:
    id: str
    payload: Any = None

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


class RotatingRack:
    def __init__(
        self,
        env: simpy.Environment,
        cfg: InnerRackConfig,
        *,
        outer_rack: Optional[OuterRack] = None,        # 外部给料
        downstream_stores: Optional[List[Slot]] = None,  # 下游入口
    ):
        self.env = env
        self.cfg = cfg

        # --- from config ---
        self.n = cfg.total_slots
        self.dt = cfg.rotate_interval
        self.drop_positions = list(cfg.drop_positions)
        self.pickup_position = cfg.pickup_position
        self.outer_rack = outer_rack

        # 初始化：slot_id 固定，position 分布在 0..n-1
        self.slots: List[Slot] = [Slot(env, i, i) for i in range(self.n)]

    def setup(self):
        self.env.process(self._rotate_slots())

    def _rotate_slots(self):
        while True:
            yield self.env.timeout(self.dt)
            for slot in self.slots:
                slot.position = (slot.position + 1) % self.n
                if self.outer_rack is not None:
                    if slot.position == self.pickup_position:
                        if slot.is_empty() and self.outer_rack.upper_level > self.outer_rack.upper_min:
                            # outer has items , get one from head
                            self._log_pickup(slot, action="PICK")
                            paper = yield self.outer_rack.get()
                            item = Item(id=paper)
                            yield slot.store.put(item)
                        elif not slot.is_empty() and self.outer_rack.upper_level > self.outer_rack.upper_min:
                            self._log_pickup(slot, action="SKIP", reason="slot occupied")

                        elif slot.is_empty() and self.outer_rack.upper_level <= self.outer_rack.upper_min:
                            self._log_pickup(slot, action="SKIP", reason="outer at min level")

                        else:
                            self._log_pickup(slot, action="SKIP", reason="slot occupied & outer at min")

    def _log_pickup(self, slot, action: str, reason: str = ""):
        log(
            f"[{self.env.now:0f}] "
            f"InnerRack pickup | "
            f"slot={slot.slot_id} "
            f"pos={slot.position} "
            f"state={slot.empty_state()} "
            f"outer={self.outer_rack.upper_level} "
            f"action={action}"
            + (f" | reason={reason}" if reason else "")
        )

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

class Conveyor:
    def __init__(
        self,
        env,
        n_slots: int,
        move_speed: float,
        pickup_pos: int,
        discharge_pos: int,
        upstream=None,
        downstream=None,
        init_occupied: Optional[List[Tuple[int, "Item"]]]= None,  # slot_id -> Item

    ):
        self.env = env
        self.n = n_slots
        self.dt = move_speed
        self.pickup_pos = pickup_pos
        self.discharge_pos = discharge_pos
        self.upstream = upstream
        self.downstream = downstream

        # 关键：cap=1
        self.slots = [Slot(env, i, i, capacity=1) for i in range(n_slots)]

        if init_occupied:
            used_slots = set()
            for slot_id, item in init_occupied:
                if not 0 <= slot_id < self.n:
                    raise ValueError(f"init_occupied slot_id={slot_id} too high (0..{self.n-1})")

                if slot_id in used_slots:
                    raise ValueError(f"init_occupied 里 slot_id={slot_id} repeated")
                used_slots.add(slot_id)

                slot = self.slots[slot_id]
                if slot.has_item():
                    raise ValueError(f"slot {slot_id} already occupied during init_occupied")
                slot.store.items.append(item)

    def setup(self):
        self.env.process(self._run())

    def _run(self):
        while True:
            yield self.env.timeout(self.dt)

            # A) 出料
            yield from self._try_discharge()

            # B) 同步推进（pause if front stopped）
            self._advance_one_tick()

            # C) 进料
            yield from self._try_pickup()

    # ---------- discharge ----------
    def _try_discharge(self):
        if self.downstream is None:
            return

        s = self.slots[self.discharge_pos]
        if not s.has_item():
            return

        # 非阻塞：下游满就停
        if hasattr(self.downstream, "capacity") and len(self.downstream.items) >= self.downstream.capacity:
            return

        it = yield s.store.get()
        yield self.downstream.put(it)

    # ---------- advance ----------
    def _advance_one_tick(self):
        # 倒序，防止同 tick 连跳
        for i in range(self.n - 2, -1, -1):
            cur = self.slots[i]
            nxt = self.slots[i + 1]

            if cur.has_item() and nxt.is_empty():
                # 同步位移（不推进 sim time）
                it = cur.store.items.pop(0)
                nxt.store.items.append(it)

    # ---------- pickup ----------
    def _try_pickup(self):
        if self.upstream is None:
            return

        s = self.slots[self.pickup_pos]
        if not s.is_empty():
            return

        if isinstance(self.upstream, simpy.Store):
            if len(self.upstream.items) == 0:
                return
            it = yield self.upstream.get()
            yield s.store.put(it)

    def snapshot(self) -> list[dict]:
        """
        UI / plotting friendly snapshot:
        one row per slot
        """
        return [
            {
                "slot_id": s.slot_id,
                "position": s.position,
                "occupied": 1 if s.has_item() else 0,
            }
            for s in self.slots
        ]


def _print_conveyor_state(env: simpy.Environment, c: "Conveyor") -> None:
    """
    打印每个 slot 的占用情况（按 slot_id 0..n-1），以及 occupied 的 ids。
    """
    occ = [int(s.has_item()) for s in c.slots]
    ids = {s.slot_id: (s.peek().id if s.peek() else None) for s in c.slots}
    print(f"t={env.now:>2}: occupied={occ} ids={ids}")

if __name__ == "__main__":
    env = simpy.Environment()

    cfg = InnerRackConfig(
        total_slots=10,
        drop_positions=[3],
        rotate_interval=1.0,
    )

    inner_rack = RotatingRack(env, cfg)
    inner_rack.setup()

    print(inner_rack)

    env = simpy.Environment()
    c = Conveyor(
        env=env,
        n_slots=10,
        move_speed=1.0,
        pickup_pos=0,
        discharge_pos=9,
        upstream=None,
        downstream=None,
        init_occupied=[
            (9, Item(id="init_9")),
            (6, Item(id="init_6")),
            (3, Item(id="init_3")),
        ],
    )
    c.setup()

    _print_conveyor_state(env, c)
    for _ in range(5):
        env.run(until=env.now + 1)
        _print_conveyor_state(env, c)
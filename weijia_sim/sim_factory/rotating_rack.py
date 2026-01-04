import simpy

from weijia_sim.sim_factory.conveyor import Conveyor
from weijia_sim.sim_factory.outer_rack import OuterRack
from weijia_sim.sim_factory.put_get_device import PutGetDevice
from typing import Optional, List, Tuple
from weijia_sim.common.data_config import RotatingRackCfg, RackToConveyorDropConfig, Item, zero_tolerance
from weijia_sim.sim_factory.logger import log
from weijia_sim.sim_factory.break_gate import BreakGate
from weijia_sim.common.data_config import BreakWindow
from weijia_sim.sim_factory.slot import Slot


class RotatingRack(PutGetDevice):
    def __init__(
        self,
        env: simpy.Environment,
        cfg: RotatingRackCfg,
    ):
        super().__init__(env=env, id=cfg.id)
        self.cfg = cfg
        # --- from config ---
        self.n = cfg.total_slots
        self.dt = cfg.rotate_interval
        self.pickup_position =None
        self.upper_stream: OuterRack = None

        # 初始化：slot_id 固定，position 分布在 0..n-1
        self.slots: List[Slot] = [Slot(env, i, i) for i in range(self.n)]
        self.roll_length_slots = cfg.params.get('roll_length_slots')

        self._drop_links = {}
        self.fill_ratio_history: list[dict] = []

    def setup(self):
        self.env.process(self._rotate_slots())

    def set_upper_stream(self, upper_stream: PutGetDevice, pickup_position: int):
        self.upper_stream = upper_stream
        self.pickup_position = pickup_position

    def _slot_at_position(self, position: int) -> Slot | None:
        """Return the slot whose current spatial position == position."""
        if position is None:
            return None
        for s in self.slots:
            if s.position == position:
                return s
        return None

    # ---- unified put/get ----
    def _default_put_pos(self) -> int:
        return self.pickup_position

    def can_put(self) -> bool:
        self.cal_full(action="try_put")
        pos = self._default_put_pos()
        s = self._slot_at_position(pos)
        return s.is_empty()

    def put(self, *args, **kwargs):
        return self.env.process(self._put())

    def get(self):
        assert False

    def can_get(self) -> bool:
        assert False

    def _put(self):
        if self.upper_stream is None:
            return
        if not self.upper_stream.can_get():
            return

        pos = self._default_put_pos()
        put_slot = self._slot_at_position(pos)
        slot_empty = put_slot.is_empty()
        assert slot_empty

        # PICK
        self._log_pickup(put_slot, action="PICK")
        item = self.upper_stream.get()
        item = item.copy(deep=True)
        item.payload[f'put_to_{self.id}']=float(self.env.now)
        yield put_slot.store.put(item)

    def _try_drop_roll_to_conveyor(self, slot: Slot, link: RackToConveyorDropConfig):
        downstream: Conveyor = link.conveyor_instance
        start = link.conv_start_slot
        L = self.roll_length_slots
        end = start + L

        # 边界检查
        if end > downstream.n:
            raise ValueError(
                f"drop roll 超出 conveyor 长度: start={start}, L={L}, n={downstream.n}"
            )

        # 1) 检查 start..end-1 是否全部空
        can_place = downstream.can_put_span(start, L)
        if not can_place:
            log(
                f"[{self.env.now:0f}] InnerRack drop | "
                f"pos={slot.position} -> downstream slots {start}-{start + L - 1} "
                f"SKIP | reason=downstream span not empty"
            )
            return

        big_item = slot.store.items.pop(0)

        items = []
        for offset in range(L):
            seg_id = f"{big_item.id}_seg{offset}"
            items.append(Item(
                id=seg_id,
                payload={
                    "parent_roll": big_item.id,
                    "segment_index": offset,
                    "total_segments": L,
                },
            ))

        downstream.put_span(start, items, hold_one_tick=True)

        log(
            f"[{self.env.now:0f}] InnerRack drop | "
            f"roll={big_item.id} -> downstream slots {start}-{end - 1} OK"
        )

    def _try_drop_to_conveyors(self):
        """
        每一圈旋转结束后，扫描所有 slot：
        - 若 slot.position 在 _drop_links 里
        - 且 slot.has_item() is false
        则尝试 drop（drop 内部会检查 conveyor 空位，不满足则直接 SKIP + return）
        """
        if not self._drop_links:
            return
        for s in self.slots:
            link = self._drop_links.get(s.position)
            if link is None:
                continue
            if not s.has_item():
                continue
            self._try_drop_roll_to_conveyor(s, link)

    def _rotate_slots(self):
        while True:
            yield self.env.timeout(self.dt)

            self._advance_one_tick()

            # 2) pickup from upper stream (e.g., outer rack)
            if self.can_put():
                yield self.put()
            # 3) drop to conveyor if needed
            self._try_drop_to_conveyors()

    def _advance_one_tick(self):
        for slot in self.slots:
            slot.position = (slot.position + 1) % self.n

    def _log_pickup(self, slot, action: str, reason: str = ""):
        log(
            f"[{self.env.now:0f}] "
            f"InnerRack pickup | "
            f"slot={slot.slot_id} "
            f"pos={slot.position} "
            f"state={slot.empty_state()} "
            f"outer={self.upper_stream.upper_level} "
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
                "payload": s.peek().payload if s.peek() else None,
            }
            for s in self.slots
        ]

    def add_rack_to_conveyor_drop(self, drop_cfg: RackToConveyorDropConfig):
        self._drop_links[drop_cfg.rack_drop_pos] = drop_cfg

    def cal_full(self, action: str = "") -> None:
        """
        RotatingRack fill ratio:
          occupied_slots / total_slots

        This is a "monitor" helper (no side effects except append history).
        """
        t = round(float(self.env.now), 2)
        cap = int(self.n)
        occ = sum(1 for s in self.slots if s.has_item())

        note = "NORMAL"
        if occ == 0:
            note = "EMPTY"
        elif occ == cap:
            note = "FULL"

        ratio = (occ / cap) if cap > 0 else 0.0

        self.fill_ratio_history.append({
            "time": t,
            "action": action,
            "occupied": occ,
            "cap": cap,
            "fill_ratio": ratio,
            "status": note,
        })

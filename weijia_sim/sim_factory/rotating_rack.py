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
        self.interval = cfg.rotate_interval
        self.pickup_position =None
        self.upper_stream: OuterRack = None

        # 初始化：slot_id 固定，position 分布在 0..n-1
        self.slots: List[Slot] = [Slot(env, i, i) for i in range(self.n)]
        self.roll_length_slots = cfg.params.get('roll_length_slots')
        self.allow_change_interval = cfg.params.get("allow_change_interval", False)

        init_slots = cfg.params.get("init_filled_slots")  or []
        self.init_slots(init_slots)

        self._drop_links = {}
        self.fill_ratio_history: list[dict] = []

        self.interval_change_records: list[dict] = []

        self.record_interval(self.interval)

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

    def record_interval(self, interval: float):
        rec = {
            "time": float(self.env.now),
            "id": self.id,
            "interval": interval
        }
        self.interval_change_records.append(rec)

    def set_interval(self, interval: float):

        if not self.allow_change_interval:
            return

        old = self.interval
        self.interval = interval

        self.record_interval(interval)

    def _rotate_slots(self):
        while True:
            yield self.env.timeout(self.interval)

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
            f"InnerRack(n_slots={self.n}, dt={self.interval}, "
            f"slots=[{slot_states}])"
        )


    # =========================
    # NEW: occupancy_set support
    # =========================
    def apply_state(self, params: dict) -> None:
        """
        Apply one-shot state override (used by occupancy_set event).

        Supported params:
          A) {"occupied_slots": [0,2,5]}
             - incremental fill: only fill these slot_ids if empty (do NOT clear others)

          B) {"occupied_slots": N}
             - incremental fill: fill first N slots [0..N-1] if empty (do NOT clear others)

          C) {"slots": [{"slot_id": 0, "roll": "R1"}, {"slot_id": 3, "parent_roll": "R2"}]}
             - override fill: CLEAR ALL then set exactly these slots (explicit roll ids)

          D) {"clear": true}
             - override clear: CLEAR ALL slots

        Notes:
          - Does NOT change slot.position (physical rotation continues)
        """
        params = params or {}

        # D) clear all
        if bool(params.get("clear", False)):
            self._force_clear_all_slots()
            self.cal_full(action="occupancy_set_clear")
            return

        # C) override explicit slots (clear + set)
        if "slots" in params and params["slots"] is not None:
            self._force_set_slots_override(params["slots"])
            self.cal_full(action="occupancy_set_slots_override")
            return

        # A/B) incremental fill by occupied_slots
        if "occupied_slots" in params and params["occupied_slots"] is not None:
            self._fill_occupied_slots_incremental(params["occupied_slots"])
            self.cal_full(action="occupancy_set_occupied_slots")
            return

        raise ValueError(
            f"RotatingRack.apply_state: unsupported params for {self.id}: {params}"
        )

    def _force_clear_all_slots(self) -> None:
        """Clear all items from all slots (override semantics)."""
        for s in self.slots:
            s.store.items.clear()

    def _force_set_slots_override(self, slots_spec) -> None:
        """
        Override semantics: CLEAR ALL then set given slot occupancy.

        slots_spec accepted formats:
          - [{"slot_id": 1, "roll": "R1"}, ...]
          - [{"slot_id": 1, "parent_roll": "R1"}, ...]
          - [(slot_id, roll_id), ...]
          - [slot_id, ...]  (auto roll_id)
        """
        if slots_spec is None:
            self._force_clear_all_slots()
            return

        if not isinstance(slots_spec, list):
            raise ValueError(f"slots must be a list, got {type(slots_spec)}")

        self._force_clear_all_slots()

        t = int(float(self.env.now) * 1000)

        def _place(slot_id: int, roll_id: str):
            if not (0 <= slot_id < self.n):
                raise ValueError(f"RotatingRack '{self.id}' slot_id out of range: {slot_id}")
            slot = self.slots[slot_id]
            if slot.has_item():
                raise ValueError(f"RotatingRack '{self.id}' duplicate slot_id in override: {slot_id}")

            it = Item(
                id=str(roll_id),
                payload={
                    "parent_roll": str(roll_id),
                    f"put_to_{self.id}": float(self.env.now),
                    "source": "occupancy_set",
                    "mode": "override",
                },
            )
            slot.store.items.append(it)

        for rec in slots_spec:
            # int slot_id
            if isinstance(rec, int):
                slot_id = int(rec)
                roll_id = f"{self.id}_occ_{slot_id}_{t}"
                _place(slot_id, roll_id)
                continue

            # tuple/list: (slot_id, roll_id?)
            if isinstance(rec, (tuple, list)):
                if len(rec) < 1:
                    raise ValueError(f"bad tuple/list element in slots_spec: {rec!r}")
                slot_id = int(rec[0])
                roll_id = str(rec[1]) if len(rec) >= 2 else f"{self.id}_occ_{slot_id}_{t}"
                _place(slot_id, roll_id)
                continue

            # dict: {"slot_id": x, "roll": "..."} etc
            if isinstance(rec, dict):
                if "slot_id" not in rec:
                    raise ValueError(f"slots_spec dict missing slot_id: {rec!r}")
                slot_id = int(rec.get("slot_id"))
                roll_id = rec.get("roll") or rec.get("parent_roll") or rec.get("id")
                if roll_id is None:
                    roll_id = f"{self.id}_occ_{slot_id}_{t}"
                _place(slot_id, str(roll_id))
                continue

            raise ValueError(f"Unsupported slots_spec element: {rec!r}")

    def _fill_occupied_slots_incremental(self, occ) -> None:
        """
        Incremental fill (do NOT clear existing items)

        occ formats:
          - [slot_id, ...] : for each slot_id, if empty -> fill
          - N (int/float)  : fill first N slots [0..N-1], only if empty
        """
        t = int(float(self.env.now) * 1000)

        def _place_if_empty(slot_id: int, roll_id: str):
            if not (0 <= slot_id < self.n):
                raise ValueError(f"RotatingRack '{self.id}' slot_id out of range: {slot_id}")
            slot = self.slots[slot_id]
            if slot.has_item():
                return  # already occupied -> leave as-is

            it = Item(
                id=str(roll_id),
                payload={
                    "parent_roll": str(roll_id),
                    f"put_to_{self.id}": float(self.env.now),
                    "source": "occupancy_set",
                    "mode": "incremental",
                },
            )
            slot.store.items.append(it)

        # Case A: list of slot_ids
        if isinstance(occ, list):
            for sid in occ:
                slot_id = int(sid)
                roll_id = f"{self.id}_occ_{slot_id}_{t}"
                _place_if_empty(slot_id, roll_id)
            return

        # Case B: count
        if isinstance(occ, (int, float)):
            count = int(occ)
            if count < 0:
                raise ValueError(f"occupied_slots count must be >= 0, got {occ}")
            count = min(count, int(self.n))
            for slot_id in range(count):
                roll_id = f"{self.id}_occ_{slot_id}_{t}"
                _place_if_empty(slot_id, roll_id)
            return

        raise ValueError(
            f"RotatingRack '{self.id}' occupied_slots must be list[int] or count(int), "
            f"got {type(occ)}: {occ!r}"
        )

    def __repr__(self):
        return self.__str__()

    def snapshot(self) -> list[dict]:
        """
        UI / plotting friendly snapshot:
        one row per slot
        """
        self.cal_full(action="monitor")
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


    def congestion_ratio(self) -> float:
        """
        Return fill ratio in [0, 1]:
            occupied_slots / total_slots
        No side effects (unlike cal_full which logs history).
        """
        cap = int(self.n) if getattr(self, "n", 0) else 0
        if cap <= 0:
            return 0.0

        occ = sum(1 for s in self.slots if s.has_item())
        return occ / cap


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

    def init_slots(self, init_spec) -> None:
        """
        Initialize rotating rack slots with items, like OuterRack._init_tokens()

        Supported formats:
          - [slot_id, ...]                         -> roll_id auto-generated
          - [(slot_id, roll_id), ...]              -> explicit roll ids
          - [{"slot_id": 1, "roll": "R1"}, ...]    -> explicit dict style

        Each initialized slot gets one Item with payload:
          - parent_roll: <roll_id>
          - put_to_<rack_id>: env.now  (for tracing, same spirit as OuterRack)
        """
        if not init_spec:
            return

        # clear existing items first (optional but matches "init" semantics)
        for s in self.slots:
            s.store.items.clear()

        def _place(slot_id: int, roll_id: str):
            if not (0 <= slot_id < self.n):
                raise ValueError(f"RotatingRack '{self.id}' init slot_id out of range: {slot_id}")
            slot = self.slots[slot_id]
            if slot.has_item():
                raise ValueError(f"RotatingRack '{self.id}' init duplicate slot_id: {slot_id}")

            it = Item(
                id=f"{roll_id}",
                payload={
                    "parent_roll": roll_id,
                    f"put_to_{self.id}": float(self.env.now),
                },
            )
            slot.store.items.append(it)

        # normalize
        if isinstance(init_spec, list):
            for idx, rec in enumerate(init_spec):
                # int: slot id
                if isinstance(rec, int):
                    roll_id = f"{self.id}_init_roll_{rec}"
                    _place(rec, roll_id)
                    continue

                # tuple/list: (slot_id, roll_id)
                if isinstance(rec, (tuple, list)) and len(rec) >= 1:
                    slot_id = int(rec[0])
                    roll_id = str(rec[1]) if len(rec) >= 2 else f"{self.id}_init_roll_{slot_id}"
                    _place(slot_id, roll_id)
                    continue

                # dict: {"slot_id": x, "roll": "..."} or {"slot_id": x, "parent_roll": "..."}
                if isinstance(rec, dict):
                    slot_id = int(rec.get("slot_id"))
                    roll_id = rec.get("roll") or rec.get("parent_roll") or f"{self.id}_init_roll_{slot_id}"
                    _place(slot_id, str(roll_id))
                    continue

                raise ValueError(f"Unsupported init_spec element: {rec!r}")

        else:
            raise ValueError(f"init_spec must be a list, got: {type(init_spec)}")


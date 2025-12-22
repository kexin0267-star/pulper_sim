import simpy
from simpy import Process

from weijia_sim.sim_factory.outer_rack import OuterRack
from weijia_sim.sim_factory.put_get_device import PutGetDevice
from typing import Optional, List, Set, Any, Mapping, Tuple, Generator
from weijia_sim.sim_factory.end_device import EndDevice
from weijia_sim.common.data_config import RotatingRackCfg, RackToConveyorDropConfig, Item, zero_tolerance
from weijia_sim.sim_factory.logger import log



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

        self._drop_links = {}

    def setup(self):
        self.env.process(self._rotate_slots())

    def set_upper_stream(self, outer_rack: OuterRack, pickup_position: int):
        self.upper_stream = outer_rack
        self.pickup_position = pickup_position

    # ---- unified put/get ----
    def _default_put_pos(self) -> int:
        return self.pickup_position

    def can_put(self, slot: Slot) -> bool:
        pos = self._default_put_pos()
        return slot.position == pos and slot.is_empty()

    def put(self, *args, **kwargs):
        pass

    def _outer_has_spare(self) -> bool:
        """outer rack 是否允许再取一个（高于 min）"""
        return (self.upper_stream is not None) and (self.upper_stream.upper_level > self.upper_stream.upper_min)

    def get(self):
        pass

    def can_get(self) -> bool:
        return self._outer_has_spare()

    def _put(self, put_slot: Slot):
        if self.upper_stream is None:
            return

        slot_empty = put_slot.is_empty()
        outer_can_give = self._outer_has_spare()

        if not outer_can_give:
            # 外架到下限了：不取
            if slot_empty:
                self._log_pickup(put_slot, action="SKIP", reason="outer at min level")
            else:
                self._log_pickup(put_slot, action="SKIP", reason="slot occupied & outer at min")
            return

        # outer has item
        if not slot_empty:
            self._log_pickup(put_slot, action="SKIP", reason="slot occupied")
            return

        # PICK
        self._log_pickup(put_slot, action="PICK")
        item = yield self.upper_stream.get()
        item.payload["put_to_outer"]=float(self.env.now)

        yield put_slot.store.put(item)

    def _try_drop_roll_to_conveyor(self, slot: Slot, link: RackToConveyorDropConfig):
        conv: Conveyor = link.conveyor_instance
        start = link.conv_start_slot
        L = link.roll_length_slots
        end = start + L

        # 边界检查
        if end > conv.n:
            raise ValueError(
                f"drop roll 超出 conveyor 长度: start={start}, L={L}, n={conv.n}"
            )

        # 1) 检查 start..end-1 是否全部空
        can_place = all(conv.slots[i].is_empty() for i in range(start, end))
        if not can_place:
            # 本轮不能落纸，等下一圈
            log(
                f"[{self.env.now:0f}] InnerRack drop | "
                f"pos={slot.position} -> conv slots {start}-{end - 1} "
                f"SKIP | reason=conveyor not empty"
            )
            return

        # 2) 真正落纸：从内圈拿出这个大卷，拆成 L 个 segment
        big_item = slot.store.items.pop(0)

        for offset in range(L):
            seg_id = f"{big_item.id}_seg{offset}"
            seg_item = Item(
                id=seg_id,
                payload={
                    "parent_roll": big_item.id,
                    "segment_index": offset,
                    "total_segments": L,
                },
            )
            conv_slot = conv.slots[start + offset]
            # 这里直接 append，跟你 init_occupied 一样，不推进时间
            conv_slot.store.items.append(seg_item)

        log(
            f"[{self.env.now:0f}] InnerRack drop | "
            f"roll={big_item.id} -> conv slots {start}-{end - 1} OK"
        )
        x = 3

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
            put_slot = None
            for slot in self.slots:
                slot.position = (slot.position + 1) % self.n
                if slot.position == self._default_put_pos():
                    put_slot = slot
            # 2) pickup from upper stream (e.g., outer rack)
            if self.can_put(put_slot):
                yield self.env.process(self._put(put_slot))
            # 3) drop to conveyor if needed
            self._try_drop_to_conveyors()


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


class Conveyor(PutGetDevice):
    def __init__(
        self,
        env,
        id,
        n_slots: int,
        move_speed: float,
        pickup_pos: int,
        discharge_pos: int,
        init_occupied: Optional[List[Tuple[int, "Item"]]]= None,  # slot_id -> Item

    ):
        super().__init__(env=env, id=id)
        self.n = n_slots
        self.dt = move_speed
        self.pickup_pos = pickup_pos
        self.discharge_pos = discharge_pos
        self.upstream: PutGetDevice | None = None
        self.downstream: PutGetDevice | None = None
        self.end_device: EndDevice | None = None
        self.slots = [Slot(env, i, i, capacity=1) for i in range(n_slots)]

        # ---- push-only + poke ----
        self._push_lock = simpy.Resource(env, capacity=1)  # 防止并发 push
        self._push_scheduled = False  # 去抖：避免 poke 风暴


        if init_occupied:
            used_slots = set()
            for slot_id, item in init_occupied:
                if not 0 <= slot_id < self.n:
                    raise ValueError(f"init_occupied slot_id={slot_id} too high (0..{self.n-1})")

                if slot_id in used_slots:
                    raise ValueError(f"init_occupied  slot_id={slot_id} repeated")
                used_slots.add(slot_id)

                slot = self.slots[slot_id]
                if slot.has_item():
                    raise ValueError(f"slot {slot_id} already occupied during init_occupied")
                slot.store.items.append(item)

    def setup(self):
        self.env.process(self._run())


    def set_end_device(self, device: EndDevice):
        self.end_device = device

    def set_upstream(self, upstream: PutGetDevice):
        self.upstream = upstream

    def set_downstream(self, downstream):
        self.downstream = downstream

    def can_accept_from_upstream(self) -> bool:
        s = self.slots[self.pickup_pos]
        return s.is_empty()

    def poke_push(self):
        """
        下游空位出现时调用：提醒我（上游）立刻试一次 push。
        去抖：同一时刻多次 poke 只会触发一次 push process。
        """
        if self._can_push_now():
            item = self.get()
            self.downstream.put(item)


    def _can_push_now(self) -> bool:
        """
        push-only 规则：
        - 只 push 本 tick 开始时就在 discharge_pos 的货（由 _discharge_latched 控制）
        - 下游必须存在且能接
        """

        if self.downstream is None:
            return False
        if not self.can_get():
            return False
        if not self.downstream.can_put():
            return False
        return True

    def _push_once(self):
        """
        真正执行一次 push：从我 discharge get -> downstream.put
        使用锁避免并发 push。
        """
        with self._push_lock.request() as req:
            yield req
            self._push_scheduled = False  # 允许后续 poke 再触发

            if not self._can_push_now():
                return

            item = self.get()  # 你的 get() 会 env.process(self._get())
            if item is None:
                return

            # downstream.put 是普通函数，不要 yield
            self.downstream.put(item)

    # ---- unified put/get ----

    def _peek_discharge(self) -> Optional[Item]:
        s = self.slots[self.discharge_pos]
        return s.peek()


    def can_get(self) -> bool:
        """
        只有当 discharge 有货，并且 ready_at <= now 才允许 get（用于避免“advance 刚到就被搬走”）
        """
        it: Item | None = self._peek_discharge()
        if it is None:
            return False
        ready_at = it.payload.get("ready_at", None)
        result = (ready_at is None) or (self.env.now - ready_at) > zero_tolerance
        log(f'[{self.env.now:0f}] Conveyor {self.id} can_get={result}')
        return result

    def get(self):
        return  self._get()

    def can_put(self) -> bool:
        return self.slots[self.pickup_pos].is_empty()

    def put(self, item: Item):
        assert self.can_put()
        s = self.slots[self.pickup_pos]
        s.store.items.append(item)

    def _run(self):
        while True:
            yield self.env.timeout(self.dt)
            # A) 出料
            log(f'[{self.env.now:0f}] Conveyor {self.id} tick')
            if self.can_get() and self.downstream is not None and self.downstream.can_put():
                item = self.get()
                self.downstream.put(item)

            self._advance_one_tick()


            # 4) 我作为“下游”如果出现空位（pickup 空），就 poke 上游来 push（解决异步 dt 漏机会）
            if self.upstream is not None and self.can_put():
                # 上游必须是 Conveyor 才有 poke_push（你也可以用 hasattr 保险）
                if hasattr(self.upstream, "poke_push"):
                    self.upstream.poke_push()

            # B) 入料 (Inner rack dont auto put by conveyor), this is for conveyor to conveyor atm
            #if self.can_put() and self.upstream is not None and not isinstance(self.upstream, RotatingRack) and self.upstream.can_get():
            #    item = yield self.upstream.get()
            #    self.put(item)

    # ---------- discharge ----------
    def _get(self):

        s = self.slots[self.discharge_pos]
        item_before = s.peek()

        # end_device 可能阻止 discharge
        if self.end_device is not None:

            # 先让 end_device 决定：切 OR 不切
            result = self.end_device.on_arrival(
                item_before
            )

            if result is None:
                # end_device 禁止 item 出料 → item 必须继续留在 slot 中
                return

            # end device 返回新的 item（可能已经被切过）
            item_processed = result

            # 从 slot 取出
            s.store.items.pop(0)  # 直接移除，无需 get/yield
            item = item_processed

        else:
            if not s.has_item():
                return
            item = s.store.items.pop(0)  # 直接移除，无需 get/yield
        # 正常 discharge
        log(f'[{self.env.now:0f}] Conveyor {self.id} discharge | item={item.id}')
        item.payload["picked_at"] = float(self.env.now)

        return item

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

                # 如果刚进入 discharge_pos：锁存到下一 tick 才能出料/推送
                if (i + 1) == self.discharge_pos:
                    it.payload["entered_discharge_at"] = float(self.env.now)
                    it.payload["ready_at"] = float(self.env.now) + zero_tolerance

        # ---------- snapshot ----------
        log(f'{self.env.now} Coneeyor {self.id} advance |   {self.snapshot()}')
        x = 3

    def snapshot(self) -> list[dict]:
        """
        UI / plotting friendly snapshot:
        one row per slot
        """
        return [
            {
                "conveyor": self.id,
                "slot_id": s.slot_id,
                "position": s.position,
                "occupied": 1 if s.has_item() else 0,
                "item": (s.peek().id if s.peek() else None),
                "payload": (s.peek().payload if s.peek() else None),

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

    cfg = RotatingRackCfg(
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
        id = 'conveyor_001',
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
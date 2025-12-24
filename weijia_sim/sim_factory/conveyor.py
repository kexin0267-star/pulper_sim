
import simpy
from weijia_sim.sim_factory.put_get_device import PutGetDevice
from typing import Optional
from weijia_sim.sim_factory.end_device import EndDevice
from weijia_sim.common.data_config import Item, zero_tolerance, ConveyorConfig, handshake_tolerance
from weijia_sim.sim_factory.logger import log
from weijia_sim.sim_factory.break_gate import BreakGate
from weijia_sim.sim_factory.slot import Slot


class Conveyor(PutGetDevice):
    def __init__(
        self,
        env,
        cfg: ConveyorConfig,
    ):
        super().__init__(env=env, id=cfg.id, break_gate=BreakGate(getattr(cfg, "break_windows", []) or []))
        self.n = cfg.n_slots
        self.dt = cfg.move_speed
        self.pickup_pos = 0
        self.discharge_pos = self.n - 1
        self.upstream: PutGetDevice | None = None
        self.downstream: PutGetDevice | None = None
        self.end_device: EndDevice | None = None
        self.slots = [Slot(env, i, i, capacity=1) for i in range(self.n)]

        # ---- push-only + poke ----
        self._push_lock = simpy.Resource(env, capacity=1)  # 防止并发 push
        self._push_scheduled = False  # 去抖：避免 poke 风暴

        self.running = True
        init_occupied = getattr(cfg, "init_occupied", None)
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

    def set_end_device(self, device: EndDevice,  port: str):
        if port != "drop":
            raise ValueError(
                f"Conveyor '{self.id}' only supports end_device on port='drop', got '{port}'"
            )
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
        if not self.is_working():
            return
        if self.downstream is None:
            return
        if self._can_push_now():
            item = self.get()
            self.downstream.put(item)
            # ✅ 关键：刚把 discharge 清空了，立刻做一次“补位推进”
            # 由于 moved_at 保护，只会推动本 tick 还没动过的那些货
            self.advance_one_tick()

            # ✅ NEW：补位后如果我的 pickup 也空了，立刻级联 poke 上游
            if self.upstream is not None and self.can_put():
                if hasattr(self.upstream, "poke_push"):
                    self.upstream.poke_push()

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
        if not self.is_working():
            return False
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
        if not self.is_working():
            return False
        return self.slots[self.pickup_pos].is_empty()

    def put(self, item: Item):
        assert self.can_put()
        now = float(self.env.now)

        # ✅ 新到货：本 tick 不允许被 advance 推走
        item.payload["entered_pickup_at"] = now
        item.payload["move_ready_at"] = now + handshake_tolerance

        s = self.slots[self.pickup_pos]
        s.store.items.append(item)

    def _run(self):
        while True:
            yield self.env.timeout(self.dt)
            if not self.is_working():
                log(f'[{self.env.now:0f}] Conveyor {self.id} BREAK/STOP')
                continue
            # A) 出料
            log(f'[{self.env.now:0f}] Conveyor {self.id} tick')
            if self.can_get() and self.downstream is not None and self.downstream.can_put():
                item = self.get()
                log(f'[{self.env.now:0f}] Conveyor {self.id} push to downstream {self.downstream.id} | item={item.id}')
                assert item is not None
                self.downstream.put(item)

            self.advance_one_tick()


            # 4) 我作为“下游”如果出现空位（pickup 空），就 poke 上游来 push（解决异步 dt 漏机会）
            if self.upstream is not None and self.can_put():
                # 上游必须是 Conveyor 才有 poke_push（你也可以用 hasattr 保险）
                if hasattr(self.upstream, "poke_push"):
                    self.upstream.poke_push()

    # ---------- discharge ----------
    def _get(self):

        s = self.slots[self.discharge_pos]
        item_before = s.peek()

        # end_device 可能阻止 discharge
        if self.end_device is not None:

            # 先让 end_device 决定：切 OR 不切
            result = self.end_device.on_arrival(
                item_before, self.env.now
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
    def advance_one_tick(self):
        now = float(self.env.now)

        for i in range(self.n - 2, -1, -1):
            cur = self.slots[i]
            nxt = self.slots[i + 1]

            if cur.has_item() and nxt.is_empty():
                it = cur.peek()

                # ✅ 刚 put 进来的货：本 tick 不推进
                mra = it.payload.get("move_ready_at", None)
                if (mra is not None) and (now - mra) < zero_tolerance:
                    continue

                # 2) ✅ 防止同一 tick 二次移动
                moved_at = it.payload.get("moved_at", None)
                if moved_at is not None and now - it.payload.get("moved_at") < zero_tolerance:
                    continue

                it = cur.store.items.pop(0)
                nxt.store.items.append(it)

                # ✅ 标记：本 tick 已移动过
                it.payload["moved_at"] = now

                # 如果刚进入 discharge_pos：锁存到下一 tick 才能出料/推送
                if (i + 1) == self.discharge_pos:
                    it.payload["entered_discharge_at"] = float(self.env.now)
                    it.payload["ready_at"] = float(self.env.now) + handshake_tolerance

        # ---------- snapshot ----------
        log(f'{self.env.now} Coneeyor {self.id} advance |   {self.snapshot()}')
        x = 3

    def can_put_span(self, start: int, length: int) -> bool:
        if not self.is_working():
            return False
        end = start + length
        if start < 0 or end > self.n:
            assert False
        return all(self.slots[i].is_empty() for i in range(start, end))

    def put_span(self, start: int, items: list[Item], *, hold_one_tick: bool = True) -> None:
        L = len(items)
        assert self.can_put_span(start, L)

        now = float(self.env.now)
        for k, it in enumerate(items):
            # 统一打时间戳/来源（可选，但非常利于 debug）
            it.payload.setdefault("entered_conveyor", self.id)
            it.payload.setdefault("entered_at", now)
            it.payload.setdefault("entered_slot", start + k)

            if hold_one_tick:
                # ✅ 关键：保证本 tick 不会被 _advance_one_tick 推走
                it.payload["move_ready_at"] = now + handshake_tolerance

            self.slots[start + k].store.items.append(it)

    def status(self) -> dict:
        now = float(self.env.now)

        running = bool(getattr(self, "running", True))
        in_break = bool(getattr(self, "in_break", lambda: False)()) if running else False
        is_working = bool(getattr(self, "is_working", lambda: True)())

        upstream_id = getattr(self.upstream, "id", None) if getattr(self, "upstream", None) is not None else None
        downstream_id = getattr(self.downstream, "id", None) if getattr(self, "downstream", None) is not None else None

        # 轻量 reason（不访问别的设备的内部状态）
        if not running:
            reason = "stop"
        elif in_break:
            reason = "break"
        else:
            reason = ""

        return {
            "running": running,
            "in_break": in_break,
            "is_working": is_working,
            "blocked_reason": reason,
            "upstream_id": upstream_id,
            "downstream_id": downstream_id,
            "pickup_pos": self.pickup_pos,
            "discharge_pos": self.discharge_pos,
            "n_slots": self.n,
        }

    def snapshot(self) -> list[dict]:
        st = self.status()
        rows = []
        for s in self.slots:
            rows.append({
                "conveyor": self.id,
                "slot_id": s.slot_id,
                "position": s.position,
                "occupied": 1 if s.has_item() else 0,
                "item": (s.peek().id if s.peek() else None),
                **st,  # ✅ 注入设备状态
            })
        return rows

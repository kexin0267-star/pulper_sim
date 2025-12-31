
import simpy
from weijia_sim.sim_factory.put_get_device import PutGetDevice
from typing import Optional, Dict
from weijia_sim.sim_factory.end_device import EndDevice
from weijia_sim.common.data_config import Item, zero_tolerance, ConveyorConfig, handshake_tolerance
from weijia_sim.sim_factory.logger import log
from weijia_sim.sim_factory.break_gate import BreakGate
from weijia_sim.sim_factory.slot import Slot
from weijia_sim.sim_factory.storage_rack import StorageRack


class Conveyor(PutGetDevice):
    def __init__(
        self,
        env,
        cfg: ConveyorConfig,
    ):
        super().__init__(env=env, id=cfg.id, break_gate=BreakGate(getattr(cfg, "break_windows", []) or []))
        self.n = cfg.n_slots
        self.interval = cfg.interval
        self.pickup_pos = 0
        self.discharge_pos = self.n - 1
        self.upstreams: Dict[str, PutGetDevice] = {}  # Multiple upstreams (using dict)
        self.downstreams: Dict[str, PutGetDevice] = {}  # Multiple downstreams (using dict)
        self.end_device: EndDevice | None = None
        self.slots = [Slot(env, i, i, capacity=1) for i in range(self.n)]

        self.running = True

        self._push_in_progress = False
        params = cfg.params or {}
        self.init_filled_slots = list(params.get("init_filled_slots", []))
        # Sanity check to ensure no repeated slots
        if len(self.init_filled_slots) != len(set(self.init_filled_slots)):
            raise ValueError(f"Duplicate slot entries found in 'init_filled_slots': {self.init_filled_slots}")

        for slot_index in self.init_filled_slots:
            item = Item(id=f"{self.id}_{slot_index}")  # Create item with unique ID
            item.payload['parent_roll'] = item.id
            self.slots[slot_index].store.items.append(item)  # Place item in the corresponding slot

        self.upstream_cycle_index = 0  # Used to alternate between upstreams
        self.downstream_cycle_index = 0  # Used to alternate between downstreams


        self.time_stamp_move_ready_at = 'move_ready_at'

    def setup(self):
        self.env.process(self._run())

    def set_interval(self, interval):
        self.interval = interval

    def set_end_device(self, device: EndDevice,  port: str):
        if port != "drop":
            raise ValueError(
                f"Conveyor '{self.id}' only supports end_device on port='drop', got '{port}'"
            )
        self.end_device = device

    def add_upstream(self, upstream_id: str, upstream: PutGetDevice):
        """Add upstream"""
        self.upstreams[upstream_id] = upstream

    def add_downstream(self, downstream_id: str, downstream: PutGetDevice):
        """Add a downstream device"""
        self.downstreams[downstream_id] = downstream

    def poke_push(self, target = None) -> None:
        if not self.is_working():
            return
        if len(self.downstreams) ==0:
            return

        if self._push_in_progress:
            # 防止同一调用栈/同一时刻重入（避免递归风暴）
            return

        self._push_in_progress = True
        self._do_push(target=target)
        self._push_in_progress = False

    def _can_push_now(self, target=None) -> bool:
        """
        push-only 规则：
        - 只 push 本 tick 开始时就在 discharge_pos 的货（由 _discharge_latched 控制）
        - 下游必须存在且能接
        """
        if not self.can_get():
            return False

        if target is not None:
            # ✅ 定向 push
            if target not in self.downstreams.values():
                return False
            return target.can_put()
        else:
            if not self.downstreams:
                return False

            log(f'[{self.env.now:0f}] Conveyor {self.id} _can_push_now {list(self.downstreams.keys())}')
            downstream_id = list(self.downstreams.keys())[self.downstream_cycle_index]
            downstream = self.downstreams[downstream_id]
            return downstream.can_put()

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

        if self.end_device is not None and not self.end_device.is_working(self.env.now):
            return False

        ready_at = it.payload.get(f'{self.time_stamp_move_ready_at}_{self.id}', None)
        result = (ready_at is None) or (self.env.now - ready_at) > zero_tolerance
        log(f'[{self.env.now:0f}] Conveyor {self.id} can_get={result}')
        return result

    def get(self):
        return  self._get()

    def can_put(self) -> bool:
        if not self.is_working():
            return False
        return self.slots[self.pickup_pos].is_empty()

    def can_put_span(self, start: int, length: int) -> bool:
        """
        Checks if a range of slots (from 'start' to 'start + length') can accept a batch of items.

        Arguments:
        - start: The starting position of the range in the conveyor.
        - length: The number of items to be placed.

        Returns:
        - True if all the slots in the range are empty and can accept the items, False otherwise.
        """
        if not self.is_working():
            return False

        end = start + length
        if start < 0 or end > self.n:
            raise ValueError(f"Invalid slot range: {start} to {end} (total slots: {self.n})")

        # Check if all slots in the range are empty
        return all(self.slots[i].is_empty() for i in range(start, end))

    def put(self, item: Item):
        assert self.can_put()
        now = float(self.env.now)
        item = item.copy(deep=True)

        log(f'[{self.env.now:0f}] Conveyor {self.id} put | item={item.id}')
        # ✅ 新到货：本 tick 不允许被 advance 推走
        item.payload[f"entered_pickup_at_{self.id}"] = now
        item.payload[f'{self.time_stamp_move_ready_at}_{self.id}'] = now + handshake_tolerance

        s = self.slots[self.pickup_pos]
        s.store.items.append(item)

    def _do_push(self, target=None) -> bool:
        """执行一次 push；成功返回 True。注意：不 yield。"""
        if not self._can_push_now(target=target):
            return False

        item = self.get()
        assert item is not None
        if target is None:
            downstream_id = list(self.downstreams.keys())[self.downstream_cycle_index]
            downstream = self.downstreams[downstream_id]
            self.downstream_cycle_index = (self.downstream_cycle_index + 1) % len(self.downstreams)
        else:
            downstream = target
            keys = list(self.downstreams.keys())
            vals = list(self.downstreams.values())
            j = vals.index(target)
            self.downstream_cycle_index = (j + 1) % len(keys)
        # Push to selected downstream
        downstream.put(item)

        # ✅ 1) 同 tick 立刻补位：让后面的货补到 discharge
        self.advance_one_tick()

        # ✅ 2) 级联补货：如果我的 pickup 空了，立刻 poke 上游
        self.upstream_push_callback()

        self._push_in_progress = False
        return True

    def upstream_push_callback(self):
        upstream_ids = list(self.upstreams.keys())
        if len(upstream_ids) > 0:
            # 选择当前上游设备
            target_upstream_id = upstream_ids[self.upstream_cycle_index]
            target_upstream = self.upstreams[target_upstream_id]
            self.upstream_cycle_index = (self.upstream_cycle_index + 1) % len(upstream_ids)

            if self.can_put() and isinstance(target_upstream,Conveyor):
                target_upstream.poke_push(target=self)

            if isinstance(target_upstream, StorageRack):
                batch_size = target_upstream.batch_size
                if self.can_put_span(self.pickup_pos, batch_size) and target_upstream.can_get():
                    # Get the batch of items from the StorageRack
                    items = target_upstream.get_for(self.id)
                    if not items:
                        return #不是我的轮次（或暂时拿不到），下个 tick 再说

                    # Use put_span to place all the items into the conveyor
                    start_position = self.pickup_pos  # or define a custom starting position
                    assert start_position == 0
                    assert len(items) == batch_size
                    self.put_span(start=start_position, items=items)

    def _run(self):
        while True:
            yield self.env.timeout(self.interval)
            if not self.is_working():
                log(f'[{self.env.now:0f}] Conveyor {self.id} BREAK/STOP')
                continue
            # A) 出料
            log(f'[{self.env.now:0f}] Conveyor {self.id} tick')
            # A) tick 内先尝试 push（和 poke_push 共用同一套逻辑）
            pushed = self._do_push()

            # B) 若没 push 成功，再推进一格
            #    （push 成功时 _do_push 内已经补位推进过一次了）
            if not pushed:
                self.advance_one_tick()
                # 4) 我作为“下游”如果出现空位（pickup 空），就 poke 上游来 push（解决异步 dt 漏机会）
                self.upstream_push_callback()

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

                # 2) ✅ 防止同一 tick 二次移动
                moved_at = it.payload.get(f'{self.time_stamp_move_ready_at}_{self.id}', None)
                if moved_at is not None and now - moved_at < zero_tolerance:
                    continue

                it = cur.store.items.pop(0)
                nxt.store.items.append(it)

                # ✅ 标记：本 tick 已移动过
                it.payload[f'{self.time_stamp_move_ready_at}_{self.id}'] = now + handshake_tolerance

                # 如果刚进入 discharge_pos：锁存到下一 tick 才能出料/推送
                if (i + 1) == self.discharge_pos:
                    it.payload[f'entered_discharge_at_{self.id}'] = float(self.env.now)
                    #it.payload[f'ready_at_{self.id}'] = float(self.env.now) + handshake_tolerance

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
            it = it.copy(deep=True)
            # 统一打时间戳/来源（可选，但非常利于 debug）
            it.payload.setdefault(f'put_to_{self.id}', now)

            if hold_one_tick:
                # ✅ 关键：保证本 tick 不会被 _advance_one_tick 推走
                it.payload[f'{self.time_stamp_move_ready_at}_{self.id}'] = now + handshake_tolerance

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
            "interval": self.interval,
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
                "payload": (s.peek().payload if s.peek() else {}),
                **st,  # ✅ 注入设备状态
            })
        return rows

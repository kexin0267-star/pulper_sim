from typing import List, Optional

from weijia_sim.sim_factory.outer_rack import OuterRack
from weijia_sim.common.data_config import Item, StorageRackConfig, handshake_tolerance, batch_size_str
import simpy


class StorageRack(OuterRack):
    """
    存包架，继承自 OuterRack，适用于存储包裹的场景。
    """

    def __init__(self, env: simpy.Environment, cfg: StorageRackConfig):
        # Initialize the parent class (OuterRack)
        super().__init__(env, cfg)
        params = cfg.params  or {}


        self._consumers: list[str] = []
        self._rr_idx: int = 0

    # ---------- init ----------
    def _init_tokens(self, init_upper: int) -> None:
        if not (self.cfg.upper_min <= init_upper <= self.cfg.upper_cap):
            raise ValueError(
                f"init_upper={init_upper} must be within "
                f"[{self.cfg.upper_min}, {self.cfg.upper_cap}]"
            )

        self.store.items.clear()

        for i in range(init_upper):
            parent_roll = f"{self.id}_{i}"

            # ✅ 预生成 batch_size 个子件（深拷贝语义：Item 本身是 dataclass/TypedDict? 这里直接新建最安全）
            subitems: List[Item] = []
            for k in range(self.batch_size):
                subitems.append(
                    Item(
                        id=f"{parent_roll}_batch_{k + 1}",
                        payload={
                            f"put_to_{self.id}": self.env.now,
                            "parent_roll": parent_roll,  # ✅ 保证同色
                            "batch_index": k + 1,
                            batch_size_str: self.batch_size,
                        },
                    )
                )

            # ✅ 初始化塞“batch item”（被 get() 的 batch 分支识别并 gate）
            batch_item = Item(
                id=parent_roll,
                payload={
                    f"put_to_{self.id}": self.env.now,
                    "parent_roll": parent_roll,  # ✅ table/ui 同色
                    "items": subitems,  # ✅ 子件列表
                    "is_batch": True,
                    batch_size_str: self.batch_size,
                },
            )
            self.store.items.append(batch_item)

        # 派生检查
        assert self.upper_level + self.lower_level == self.cfg.total_slots
        assert self.cfg.upper_min <= self.upper_level <= self.store.capacity
        assert self.lower_min <= self.lower_level <= self.lower_max

    def register_consumer(self, consumer_id: str) -> None:
        if consumer_id not in self._consumers:
            self._consumers.append(consumer_id)

    def _rr_turn(self) -> Optional[str]:
        if not self._consumers:
            return None
        return self._consumers[self._rr_idx % len(self._consumers)]

    def can_get_for(self, requester_id: str) -> bool:
        # 先过你原本的 can_get（min-level/break 等）
        if not self.can_get():
            return False
        # 没注册消费者就退化成“谁来都行”
        turn = self._rr_turn()
        return (turn is None) or (turn == requester_id)

    def get_for(self, requester_id: str, *, select=None) -> List[Item]:
        if not self.can_get_for(requester_id):
            # ✅ 不轮到你：返回空（或 raise；但返回空更适合上游 callback “拿不到就算了”）
            return []

        items = self.get(select=select)  # 复用你现在的 get()（pop + batch 展开/复制）:contentReference[oaicite:2]{index=2}

        # ✅ 成功服务一次 -> rr 指针前移
        if self._consumers:
            self._rr_idx = (self._rr_idx + 1) % len(self._consumers)

        return items
    # Add any specific behaviors or overrides for StorageRack
    def put(self, item: Item) -> None:
        """
        Override the put method to handle specific behavior for StorageRack.
        """
        if not self.can_put():
            raise ValueError(f"StorageRack '{self.id}' cannot put now (full/break).")
        # You can add additional logic specific to StorageRack here if needed
        item = item.copy(deep=True)
        super().put(item)  # Calls the parent class' put method

    def get(self, *, select=None) -> List[Item]:
        """
        Override the get method to handle specific behavior for StorageRack.
        """
        if not self.can_get():
            raise ValueError(f"StorageRack '{self.id}' cannot get now (min-level/break).")

        if not self.store.items:
            raise ValueError(f"StorageRack '{self.id}' store is empty unexpectedly.")

        if select is None:
            chosen = self.store.items[0]
        else:
            chosen = select(self.store.items)

        # ✅ 强约束：StorageRack 里只允许 batch
        if not chosen.payload.get("is_batch"):
            raise RuntimeError(
                f"[StorageRack:{self.id}] non-batch item detected in store: {chosen.id}"
            )


        put_to_time = chosen.payload.get(f"put_to_{self.id}", None)
        if put_to_time is not None and (float(self.env.now) - float(put_to_time)) < handshake_tolerance:
            return []  # ✅ 不 pop，货还在
        # ✅ 通过 gate 后才真正 pop
        idx = self.store.items.index(chosen)
        item = self.store.items.pop(idx)

        batch_items = item.payload.get("items", [])
        assert item.payload.get(batch_size_str) == len(batch_items), f"Batch size mismatch in item {item.id}."
        if not batch_items:
            raise ValueError(f"Batch items not found in payload for batch item {item.id}.")
        return batch_items




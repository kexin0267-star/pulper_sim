from typing import List, Optional

from weijia_sim.sim_factory.outer_rack import OuterRack
from weijia_sim.common.data_config import Item, StorageRackConfig, handshake_tolerance
import simpy


class StorageRack(OuterRack):
    """
    存包架，继承自 OuterRack，适用于存储包裹的场景。
    """

    def __init__(self, env: simpy.Environment, cfg: StorageRackConfig):
        # Initialize the parent class (OuterRack)
        super().__init__(env, cfg)
        params = cfg.params  or {}
        self.batch_size = params.get("batch_size", 3)

        self._consumers: list[str] = []
        self._rr_idx: int = 0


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

        # If the item payload contains 'is_batch' as True, return all items in the batch
        item = None
        if select is None:
            item = self.store.items.pop(0)
        else:
            chosen = select(self.store.items)
            # 从 list 里移除 chosen
            idx = self.store.items.index(chosen)
            item = self.store.items.pop(idx)

        if 'is_batch' in item.payload and item.payload['is_batch']:
            # Return all items in the batch
            put_to_time = item.payload.get(f'put_to_{self.id}', None)
            if put_to_time is not None and self.env.now - put_to_time < handshake_tolerance:
                return []
            batch_items = item.payload.get('items', [])
            if not batch_items:
                raise ValueError(f"Batch items not found in payload for batch item {item.id}.")
            return batch_items
        else:
            # Create self.batch_size of unique items
            batch_items = []
            for i in range(self.batch_size):
                # Create a new item with a unique ID based on the original item
                new_item = Item(id=f"{item.id}_batch_{i + 1}", payload=item.payload.copy())  # Create a unique copy
                batch_items.append(new_item)
            return batch_items



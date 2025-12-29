from typing import List

from weijia_sim.sim_factory.outer_rack import OuterRack
from weijia_sim.common.data_config import Item, StorageRackConfig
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


    # Add any specific behaviors or overrides for StorageRack
    def put(self, item: Item) -> None:
        """
        Override the put method to handle specific behavior for StorageRack.
        """
        if not self.can_put():
            raise ValueError(f"StorageRack '{self.id}' cannot put now (full/break).")
        # You can add additional logic specific to StorageRack here if needed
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



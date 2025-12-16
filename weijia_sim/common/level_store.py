# weijia_sim/common/level_store.py
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Optional
from simpy.core import BoundClass
from simpy.resources.store import Store, StoreGet


class CustomStoreGet(StoreGet):
    def __init__(
        self,
        resource: "LevelBoundCustomStore",
        select: Optional[Callable[[list], Any]] = None,
    ):
        self.select = select
        super().__init__(resource)


class LevelBoundCustomStore(Store):
    """
    Store with min_level gate on get():
      - put(): governed only by Store.capacity
      - get(): blocked if (len(items) - 1) < min_level

    level == len(self.items)
    """

    if TYPE_CHECKING:
        def get(self, select: Optional[Callable[[list], Any]] = None) -> CustomStoreGet:
            return CustomStoreGet(self, select)
    else:
        get = BoundClass(CustomStoreGet)

    def __init__(self, env, capacity: int, *, min_level: int = 0):
        super().__init__(env, capacity=capacity)
        self.min_level = int(min_level)

    @property
    def level(self) -> int:
        return len(self.items)

    def _do_get(self, event: StoreGet):
        # 下限 gate：取完后不能低于 min_level
        if len(self.items) - 1 < self.min_level:
            return True  # 关键：继续扫描队列（FilterStore 风格）

        # 支持 select（从你原 CustomStore 继承的能力）
        if isinstance(event, CustomStoreGet) and getattr(event, "select", None) is not None:
            if not self.items:
                return True
            selected = event.select(self.items)
            if selected is not None and selected in self.items:
                self.items.remove(selected)
                event.succeed(selected)
                return True
            return True

        return super()._do_get(event)

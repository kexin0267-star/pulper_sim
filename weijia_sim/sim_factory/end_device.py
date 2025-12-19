from typing import Any

from weijia_sim.common.data_config import Item


from typing import Any
from weijia_sim.common.data_config import Item


class EndDevice:
    """Base class: what happens when item reaches the last slot?"""

    def __init__(self, id: str = ""):
        self.id = id
        self.enabled = True  # 默认开启

    def turn_on(self):
        self.enabled = True

    def turn_off(self):
        self.enabled = False

    def on_arrival(self, item: Item):
        """
        Return:
            - item: 处理后的 item（正常操作）
            - None: 表示 item 不应被 discharge，应该继续留在槽位
        """
        return item

class KnifeEnd(EndDevice):
    def __init__(self, id='', action_str='cut', instance: Any = None):
        super().__init__(id=id)
        self.action_str = action_str
        self.instance = instance  # Conveyor

    def on_arrival(self, item: Item):
        """
        If enabled:
            modify item and return it.
        If disabled:
            return None → Conveyor MUST keep item in slot.
        """
        if not self.enabled:
            # 刀停机 → 不允许出料 → item 必须留在 slot 中
            return None

        # 开机 → 正常切割
        item.id = f"{item.id}_{self.action_str}"
        return item

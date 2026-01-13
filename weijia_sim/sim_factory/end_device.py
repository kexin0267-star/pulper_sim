from typing import Any, Dict
from weijia_sim.common.data_config import Item, EndDeviceConfig, BreakWindow
from weijia_sim.sim_factory.break_gate import BreakGate


class EndDevice:
    """Base class: what happens when item reaches the last slot?"""

    def __init__(self, cfg: EndDeviceConfig):
        self.id = cfg.id
        self.cfg= cfg
        self.enabled = True  # 默认开启
        self._gate = BreakGate(cfg.break_windows)

    def turn_on(self):
        self.enabled = True

    def turn_off(self):
        self.enabled = False


    def is_working(self, now: float) -> bool:
        """总开关 AND 不在 break window 内"""
        return self.enabled and self._gate.is_open(now)


    def on_arrival(self, item: Item, now: float):
        """
        Return:
            - item: 处理后的 item（正常操作）
            - None: 表示 item 不应被 discharge，应该继续留在槽位
        """
        return item

    def set_break_windows(self, windows: list[BreakWindow]) -> None:
        self._gate.set_windows(windows)

    def snapshot(self) -> dict:
        """
        Snapshot for monitoring / debugging.
        We try to infer `now` from any hooked instance that has `env`.
        """
        now: float | None = None

        hook_ids = None
        if hasattr(self, "instances") and isinstance(getattr(self, "instances"), dict):
            hook_ids = sorted(list(self.instances.keys()))

            # infer now from any instance.env
            for inst in self.instances.values():
                env = getattr(inst, "env", None)
                if env is not None:
                    now = float(env.now)
                    break

        in_break = None
        is_working = None
        if now is not None:
            in_break = not self._gate.is_open(now)
            is_working = self.is_working(now)

        return {
            "type": self.__class__.__name__,
            "enabled": self.enabled,
            "in_break": in_break,
            "is_working": is_working,
            "hook_device_ids": hook_ids,
        }


class KnifeEnd(EndDevice):
    def __init__(self, cfg: EndDeviceConfig):
        super().__init__(cfg=cfg)
        self.action_str = cfg.params.get('action')
        self.instances: Dict[str, Any] = {}  # 关联的设备实例

    def add_instance(self, instance_id: str, instance: Any) -> None:
        self.instances[instance_id] = instance

    def on_arrival(self, item: Item, now: float):
        """
        If enabled:
            modify item and return it.
        If disabled:
            return None → Conveyor MUST keep item in slot.
        """
        if not self.is_working(now):
            return None

        # 开机 → 正常切割
        item.id = f"{item.id}_{self.action_str}"
        item.payload['cut_at'] = now
        return item



class PackageEnd(EndDevice):
    def __init__(self, cfg: EndDeviceConfig):
        super().__init__(cfg=cfg)
        self.action_str = cfg.params.get('action')
        self.instances: Dict[str, Any] = {}  # 关联的设备实例

    def add_instance(self, instance_id: str, instance: Any) -> None:
        self.instances[instance_id] = instance

    def on_arrival(self, item: Item, now: float):
        """
        If enabled:
            modify item and return it.
        If disabled:
            return None → Conveyor MUST keep item in slot.
        """
        if not self.is_working(now):
            return None

        # 开机 → 正常切割
        item.id = f"{item.id}_{self.action_str}"
        item.payload['packed_at'] = now
        return item
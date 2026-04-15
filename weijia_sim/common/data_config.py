from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import List, Dict, TypeVar, Generic, Any, Optional, TypedDict, TypeAlias

batch_size_str = "batch_size"

class BreakWindow(TypedDict):
    start: float
    end: float

PlannedBreakWindow: TypeAlias = BreakWindow
RunBreakWindow: TypeAlias = BreakWindow

@dataclass(kw_only=True)
class BreakableCfgMixin:
    break_windows: List[PlannedBreakWindow] = field(default_factory=list)

@dataclass
class FolderMachineConfig(BreakableCfgMixin):
    interval: float # 每隔多少秒投一条纸
    id: str
    start_index: int # 初始纸条编号
    params: Dict[str, Any] = field(default_factory=dict)

@dataclass
class OuterRackConfig(BreakableCfgMixin):
    id: str
    total_slots: int

    # 上链条有效存储区间（折叠空间）
    upper_min: int
    upper_cap: int

    # 初始上链条纸条数（必须在 [upper_min, upper_max]）
    init_upper: int
    params: Dict[str, Any] = field(default_factory=dict)

@dataclass
class StorageRackConfig(BreakableCfgMixin):
    id: str
    total_slots: int

    # 上链条有效存储区间（折叠空间）
    upper_min: int
    upper_cap: int

    # 初始上链条纸条数（必须在 [upper_min, upper_max]）
    init_upper: int
    params: Dict[str, Any] = field(default_factory=dict)



@dataclass
class RotatingRackCfg(BreakableCfgMixin):

    outer_rack_id: str = None

    # 槽位总数（环形）
    id:str = ''
    total_slots: int = 10

    rotate_interval: float = 1.0  # 每隔多少秒转动一次槽位
    drop_positions: List[int] = field(default_factory=list)  # 对位放料位置列表,
    pickup_position: int = 4       # 对位取料位置
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class SimMonitorConfig:
    interval: float = 1.0
    offset = 0.1
    name: str = "monitor"
    enable_log: bool = False
    scenario_name: str = ""
    run_id: str = ""
    write_to_database: bool = False


@dataclass
class SimManagerConfig:
    until: float = None
    run_id: str | None = None

@dataclass
class RackToConveyorDropConfig:

    inner_rack_id:str

    rack_drop_pos: int        # 内圈上的 drop_position
    conveyor_name: str      # 对应的传送带实例
    roll_length_slots: int  = 5   # 这个大卷在传送带上占多少个连续 slot
    conv_start_slot: int = 0      # 在传送带上从哪个 slot 开始铺
    conveyor_instance: Optional['Conveyor'] = None

@dataclass
class ConveyorConfig(BreakableCfgMixin):
    id: str
    n_slots: int
    interval: float
    params: dict[str, Any] = field(default_factory=dict)


T = TypeVar("T")


@dataclass
class DeviceRegistry(Generic[T]):
    """
    实例级注册表：不使用全局变量\／单例。
    由上层（例如 SimManager）持有并按需传递给其他组件。
    """
    _by_id: Dict[str, T] = field(default_factory=dict)

    def set(self, device_id: str, device: T) -> None:
        self._by_id[device_id] = device

    def get(self, device_id: str) -> T:
        return self._by_id[device_id]

    def all(self) -> Dict[str, T]:
        return dict(self._by_id)

    def clear(self) -> None:
        self._by_id.clear()


@dataclass
class Item:
    id: str
    payload: dict[str, Any] = field(default_factory=dict)

    def copy(
        self,
        *,
        new_id: str | None = None,
        deep: bool = True,
    ) -> "Item":
        """
        Copy constructor.

        Args:
            new_id:
                If provided, override id in the copied item.
            deep:
                - True  -> deep copy payload (SAFE, default)
                - False -> shallow copy payload (ADVANCED USE ONLY)

        Returns:
            A new Item instance.
        """
        payload = copy.deepcopy(self.payload) if deep else dict(self.payload)
        return Item(
            id=new_id if new_id is not None else self.id,
            payload=payload,
        )


@dataclass(slots=True)
class EndDeviceConfig(BreakableCfgMixin):
    id: str
    type: str
    conveyor_id: str | None = None
    params: dict[str, Any] = field(default_factory=dict)
    hook_device_ids: list[str] = field(default_factory=list)


@dataclass
class BatchPutGetDeviceConfig:
    """用于配置 BatchPutGetDevice 的配置类"""
    id: str  # 设备ID
    capacity: int  # 存储容量
    params: dict[str, Any] = field(default_factory=dict)  # 其他参数，可以包含任何附加配置

@dataclass
class LinkConfig:
    """
    Generic device-to-device link.

    from_id:   source device id
    from_port: source port name (e.g. "discharge", "drop", "output")
    to_id:     target device id
    to_port:   target port name (e.g. "upstream", "input")
    params:    extra params for this link (optional),
               e.g. roll_length_slots, conv_start_slot, pickup_position
    break_windows:
        list of time windows [start, end) during which the link is OFF
    """

    from_id: str
    from_port: str
    to_id: str
    to_port: str

    params: Dict[str, Any] = field(default_factory=dict)



zero_tolerance = 1e-10
handshake_tolerance = 1e-5
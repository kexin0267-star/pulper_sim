from __future__ import annotations
from dataclasses import dataclass


@dataclass
class FolderMachineConfig:
    interval: float = 1.0          # 每隔多少秒投一条纸
    id: str = "folder"
    start_index: int = 0           # paper_in_{i} 的起始编号
    target_rack_id:str = ''
    speed : float = 1.0             # 折叠机速度，单位：slot/s


@dataclass(frozen=True)
class OuterRackConfig:
    id: str = ''
    total_slots: int = 10

    # 上链条有效存储区间（折叠空间）
    upper_min: int = 5
    upper_cap: int = 8

    # 初始上链条纸条数（必须在 [upper_min, upper_max]）
    init_upper: int = 6  # 你 demo 是 10/5/8，建议默认别写 150

from dataclasses import dataclass
from typing import List, Dict, TypeVar, Generic, Any, Optional


@dataclass(frozen=True)
class RotatingRackCfg:

    outer_rack_id: str = None

    # 槽位总数（环形）
    id:str = ''
    total_slots: int = 10

    rotate_interval: float = 1.0  # 每隔多少秒转动一次槽位
    drop_positions: List[int] = None  # 对位放料位置列表,
    pickup_position: int = 4       # 对位取料位置


@dataclass(frozen=True)
class SimMonitorConfig:
    interval: float = 1.0
    offset = 0.1
    name: str = "monitor"
    enable_log: bool = False


@dataclass(frozen=True)
class SimManagerConfig:
    until: float = 100.0


from dataclasses import dataclass

@dataclass
class RackToConveyorDropConfig:

    inner_rack_id:str

    rack_drop_pos: int        # 内圈上的 drop_position
    conveyor_name: str      # 对应的传送带实例
    roll_length_slots: int  = 5   # 这个大卷在传送带上占多少个连续 slot
    conv_start_slot: int = 0      # 在传送带上从哪个 slot 开始铺
    conveyor_instance: Optional['Conveyor'] = None

@dataclass(frozen=True)
class ConveyorConfig:
    id: str
    n_slots: int
    move_speed: float
    pickup_pos: int
    discharge_pos: int



from dataclasses import dataclass, field
from typing import Dict, Generic, TypeVar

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
    payload: Any = None


@dataclass(slots=True)
class EndDeviceConfig:
    id: str
    type: str
    conveyor_id: str | None = None
    params: dict[str, Any] = field(default_factory=dict)
    conveyor_instance: 'Conveyor' = None

from dataclasses import dataclass, field
from typing import Any

# ... existing configs (FolderMachineConfig, OuterRackConfig, RotatingRackCfg,
# SimMonitorConfig, SimManagerConfig, RackToConveyorDropConfig, ConveyorConfig,
# DeviceRegistry, Item, EndDeviceConfig) ...


@dataclass
class LinkConfig:
    """
    Generic device-to-device link.

    from_id:   source device id
    from_port: source port name (e.g. "discharge", "drop", "output")
    to_id:     target device id
    to_port:   target port name (e.g. "upstream", "input")
    params:    extra params for this link (optional), e.g. roll_length_slots, conv_start_slot
    """
    from_id: str
    from_port: str
    to_id: str
    to_port: str
    params: dict[str, Any] = field(default_factory=dict)


zero_tolerance = 1e-10
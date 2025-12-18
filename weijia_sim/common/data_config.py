from dataclasses import dataclass


@dataclass
class FolderMachineConfig:
    interval: float = 1.0          # 每隔多少秒投一条纸
    name: str = "folder"
    start_index: int = 0           # paper_in_{i} 的起始编号



@dataclass(frozen=True)
class OuterRackConfig:
    total_slots: int = 10

    # 上链条有效存储区间（折叠空间）
    upper_min: int = 5
    upper_cap: int = 8

    # 初始上链条纸条数（必须在 [upper_min, upper_max]）
    init_upper: int = 6  # 你 demo 是 10/5/8，建议默认别写 150

from dataclasses import dataclass
from typing import List

@dataclass(frozen=True)
class InnerRackConfig:
    # 槽位总数（环形）
    total_slots: int = 10

    # 触发落料的位置索引（环形坐标）
    drop_positions: List[int] = (3,)

    rotate_interval: float = 1.0  # 每隔多少秒转动一次槽位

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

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



@dataclass(frozen=True)
class SimMonitorConfig:
    interval: float = 1.0
    offset = 0.1
    name: str = "monitor"
    enable_log: bool = False


@dataclass(frozen=True)
class SimManagerConfig:
    until: float = 100.0

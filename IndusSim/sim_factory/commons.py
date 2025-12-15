import json
from typing import List, Optional
import os, sys
from pyparsing import Enum
import pandas as pd
from dataclasses import dataclass

if __package__ is None or __package__ == "":
    # add the project root to sys.path
    file_path = os.path.abspath(__file__)
    project_root = os.path.abspath(os.path.join(os.path.dirname(file_path), "../../"))
    sys.path.insert(0, project_root)
    from IndusSim.common.paths import PULP_BASE_DIR
    from IndusSim.sim_factory.sim_time import SimTime
    from IndusSim.sim_factory.device_info import PulperID, RoutingPlanID, LinkID, TankID

else:

    current_dir = os.path.dirname(os.path.abspath(__file__))        # .../IndusSim/sim_factory
    parent_dir = os.path.dirname(current_dir)                       # .../IndusSim
    if parent_dir not in sys.path:
        sys.path.insert(0, parent_dir)
    from IndusSim.common.paths import PULP_BASE_DIR

    from .sim_time import SimTime
    from .device_info import PulperID, RoutingPlanID, LinkID, TankID



from decimal import Decimal, getcontext, ROUND_HALF_UP
ZERO = Decimal("0")
# 设置全局精度（可根据业务调整）
getcontext().prec = 12  # 12 位有效数字一般够用了
LEVEL_QUANT = Decimal('0.0001')

def to_decimal(x) -> Decimal:
    """把 int/float/Decimal 统一转成 Decimal."""
    if isinstance(x, Decimal):
        return x.quantize(LEVEL_QUANT)
    return Decimal(str(x)).quantize(LEVEL_QUANT,rounding=ROUND_HALF_UP)

class TankPosition(Enum):
    MO_QIAN = "mo_qian"     # 磨前池
    MO_HOU = "mo_hou"       # 磨后池
    ZHI_JI = "zhi_ji"     # 纸机池

@dataclass
class LinkConfig:
    link_id: Optional[LinkID]
    from_id: Optional[PulperID | TankID]
    to_id: TankID
    flow_rate: Decimal
    flow_delay: Decimal


@dataclass
class PulperParams:
    """
    High-level pulper parameters as loaded from JSON.
    """
    pulper_id: PulperID        # concrete pulper id, e.g. PulperID.CQSJ1
    shifts: List[tuple['SimTime','SimTime']]
    routing_plans: List[RoutingPlanID]  # routing preset name
    process_times: List[int]          # seconds per batch
    capacity: Decimal          # m³ per batch
    power: Decimal             # kW
    cool_down_time: Decimal = Decimal('150') # seconds, default 150s

@dataclass
class TankParams:
    """
    High-level tank parameters as loaded from JSON.
    position: "mo_qian" / "mo_hou" etc.
    """
    position: TankPosition              # "mo_qian", "mo_hou", ...
    device_id: TankID
    capacity: Decimal          # m³ per tank
    in_flow_rate: Decimal      # m³/s
    out_flow_rate: Decimal     # m³/s
    min_level: Decimal = Decimal("0.0")     # dimensionless 0–1 (or whatever you use)
    max_level: Decimal = Decimal("1.0")
    init_volume: Decimal = Decimal("0.0")   # m³, default 0



class DeviceType(Enum):
    Pulper = 'Pulper'
    Tank = 'Tank'

class PulperStatus(Enum):
    ON = "On"
    OFF = "Off"



@dataclass
class ScenarioConfig:
    scenario_name: str
    pulpers: List[PulperParams]
    tanks: List[TankParams]
    links: List[LinkConfig]
    start_link_time: float



@dataclass
class TankConfig:
    device_id: TankID
    capacity: Decimal  # in m³
    in_flow_rate: Decimal
    out_flow_rate: Decimal
    init_volume: Decimal
    tank_position: TankPosition
    min_level: Decimal
    max_level: Decimal


class Scenario(Enum):
    OnePulperOneTank = "OnePulperOneTank"
    OnePulperTwoTanks = "OnePulperTwoTanks"
    TwoPulperOneTank = "TwoPulperOneTank"
    TwoPulperTwoTanks = "TwoPulperTwoTanks"



@dataclass
class PulperRunConfig:
    """
    One pulper run in a scenario:
    - Which pulper
    - When to start
    - Which routing plan
    - Batch-level parameters (process_time, capacity, power)
    """
    pulper_id: PulperID
    start: SimTime
    routing_plan: RoutingPlanID
    process_time: int


@dataclass
class CurrentSimConfig:
    """
    Unified entry for a simulation run.
    This is loaded from current_sim.json.
    """
    scenario_name: str
    scenario_file: str
    device_info_file: str

    @property
    def scenario_path(self) -> str:
        return os.path.join(PULP_BASE_DIR, "input", self.scenario_file)

    @property
    def device_info_path(self) -> str:
        return os.path.join(PULP_BASE_DIR, "input", self.device_info_file)

def load_current_sim_config(path: str = None) -> CurrentSimConfig:
    """
    Load current_sim.json into a strongly typed dataclass object.

    Default location: BASE_DIR/input/current_sim.json.
    """
    if path is None:
        path = os.path.join(PULP_BASE_DIR, "input", "current_sim.json")

    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    return CurrentSimConfig(
        scenario_name = raw["scenario_name"],
        scenario_file = raw["scenario_file"],
        device_info_file = raw["device_info_file"]
    )

@dataclass
class ScenarioDevices:
    """
    Aggregated view of a scenario:
    - list of runs
    - which pulpers / tanks / links are involved
    """
    pulper_runs: List[PulperRunConfig]
    pulper_ids: List[PulperID]
    tank_ids: List[TankID]
    link_ids: List[LinkID]

def load_pulper_runs_from_scenario(path: str) -> List[PulperRunConfig]:
    """
    Read scenario_config_*.json and turn pulper_runs[]
    into a list[PulperRunConfig].
    """
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    runs: List[PulperRunConfig] = []
    for r in raw.get("pulper_runs", []):
        runs.append(
            PulperRunConfig(
                pulper_id=PulperID(r["pulper_id"]),
                start=SimTime.from_hm(r["start"]),  # "00:00" -> SimTime
                routing_plan=RoutingPlanID(r["routing_plan"]),
                process_time=int(r["process_time"]),
            )
        )

    return runs

class ScenarioDeviceRegistry:
    """
    Load + cache device_info.json and a scenario_config_*.json,
    and expose convenient query methods.
    """

    def __init__(self, device_info_path: str, scenario_path: str) -> None:
        self.device_info_path = device_info_path
        self.scenario_path = scenario_path

        # raw JSON (device universe)
        with open(self.device_info_path, "r", encoding="utf-8") as f:
            self._device_info = json.load(f)

        # pulper_runs for this scenario
        self.pulper_runs: List[PulperRunConfig] = load_pulper_runs_from_scenario(
            self.scenario_path
        )

        # index structures
        self._routing_presets = self._device_info.get("routing_presets", {})
        self._links_by_id = {link["id"]: link for link in self._device_info.get("links", [])}
        self._tanks_by_id = {tank["id"]: tank for tank in self._device_info.get("tanks", [])}
        self._pulpers_by_id = {
            pulper["id"]: pulper for pulper in self._device_info.get("pulpers", [])
        }
        self._default_link_ids: list[str] = self._device_info.get("default_links", [])

        # precompute ScenarioDevices (pulpers/tanks/links used)
        self._scenario_devices = self._build_scenario_devices()

    # --- internal builder (basically your old build_scenario_devices) ---
    def _build_scenario_devices(self) -> ScenarioDevices:
        # which pulpers are directly used
        pulper_ids = sorted(
            {run.pulper_id for run in self.pulper_runs},
            key=lambda x: x.value,
        )

        # which links are used via routing_plan
        used_link_ids: set[LinkID] = set()
        for run in self.pulper_runs:
            pulper_key = run.pulper_id.value
            plan_key = run.routing_plan.value

            plan_dict = self._routing_presets.get(pulper_key, {})
            link_id_strs = plan_dict.get(plan_key, [])

            for lid in link_id_strs:
                used_link_ids.add(LinkID(lid))

        # which tanks appear at either end of those links
        tank_ids_set: set[TankID] = set()
        for lid in used_link_ids:
            link = self._links_by_id[lid.value]
            from_id = link["from"]
            to_id = link["to"]

            if from_id in TankID._value2member_map_:
                tank_ids_set.add(TankID(from_id))
            if to_id in TankID._value2member_map_:
                tank_ids_set.add(TankID(to_id))

        tank_ids = sorted(tank_ids_set, key=lambda x: x.value)
        link_ids = sorted(used_link_ids, key=lambda x: x.value)

        return ScenarioDevices(
            pulper_runs=self.pulper_runs,
            pulper_ids=list(set(pulper_ids)),
            tank_ids=tank_ids,
            link_ids=link_ids,
        )

    # --- convenience accessors ---

    @property
    def scenario_devices(self) -> ScenarioDevices:
        """Return the aggregated view (pulpers/tanks/links + runs)."""
        return self._scenario_devices

    def get_pulper_runs(self, pulper_id: PulperID | None = None) -> List[PulperRunConfig]:
        """All runs, or runs for a specific pulper."""
        if pulper_id is None:
            return list(self.pulper_runs)
        return [r for r in self.pulper_runs if r.pulper_id == pulper_id]

    def get_pulper_ids(self) -> List[PulperID]:
        return list(self._scenario_devices.pulper_ids)

    def get_unique_pulper_ids(self) -> List[PulperID]:
        """Unique pulpers referenced by pulper_runs in the scenario."""
        return self.get_pulper_ids()

    def get_tank_ids(self) -> List[TankID]:
        return list(self._scenario_devices.tank_ids)

    def get_unique_tank_ids(self) -> List[TankID]:
        """Unique tanks that appear in any link used by the scenario."""
        return self.get_tank_ids()

    def get_link_ids(self) -> List[LinkID]:
        return list(self._scenario_devices.link_ids)

    def get_link_info(self, link_id: LinkID) -> dict:
        """Return raw link dict from device_info.json for a given LinkID."""
        return self._links_by_id[link_id.value]

    def get_tank_info(self, tank_id: TankID) -> dict:
        """Return raw tank dict from device_info.json for a given TankID."""
        return self._tanks_by_id[tank_id.value]

    def get_pulper_info(self, pulper_id: PulperID) -> dict:
        """Return raw pulper dict from device_info.json for a given PulperID."""
        return self._pulpers_by_id[pulper_id.value]

    def get_default_targets_tank_ids(self, from_id: str) -> list[tuple[str, dict]]:
        """
        Return all default-links that originate from the given from_id.

        Returns:
            List[Tuple[target_id: str, link_info: dict]]
        """
        results: list[tuple[str, dict]] = []

        for link_id in self._default_link_ids:
            link = self._links_by_id.get(link_id)
            if not link:
                continue

            if link.get("from") == from_id:
                to_id = link.get("to")
                # return (target_id, full_link_dict)
                results.append((to_id, link))

        return results

    def get_links_for_routing_plan(
        self, pulper_id: PulperID, plan: RoutingPlanID
    ) -> List[LinkID]:
        """Return LinkIDs used by a specific routing plan for a specific pulper."""
        plan_dict = self._routing_presets.get(pulper_id.value, {})
        link_id_strs = plan_dict.get(plan.value, [])
        return [LinkID(lid) for lid in link_id_strs]

    def get_linked_container_ids(self, container_id: str) -> List[str]:
        """
        Return all FluidContainer IDs that the given container_id points TO.
        (Downstream only, direction = link.from -> link.to)

        Example chain:
            CQSJ1 → CQMQ1 → CHMH12 → ZHIJI12

        get_linked_containers("CQMQ1") → ["CHMH12"]
        get_linked_containers("CHMH12") → ["ZHIJI12"]
        get_linked_containers("ZHIJI12") → []
        """
        neighbors = set()

        # use only scenario links (not entire universe)
        for link_id in self.get_link_ids():
            link = self._links_by_id[link_id.value]
            from_id = link["from"]
            to_id = link["to"]

            if from_id == container_id:
                neighbors.add(to_id)

        return sorted(neighbors)

    def get_pulper_params_grouped(self, pulper_id: PulperID) -> PulperParams:
        """
        Group all PulperRunConfig entries for a given pulper_id
        into one PulperParams object.

        - shifts: [(start, end), ...] for each run
        - routing_plan: [RoutingPlanID, ...]
        - process_time: [int, ...]
        - capacity / power: taken from the first run (assumed constant)
        """
        runs = self.get_pulper_runs(pulper_id)
        if not runs:
            raise ValueError(f"No pulper runs found for pulper_id={pulper_id}")

        shifts: list[tuple[SimTime, SimTime]] = []
        routing_plan_list: list[RoutingPlanID] = []
        process_time_list: list[int] = []

        for run in runs:
            start = run.start
            # SimTime has get_time_by_offset in your codebase, so we use it
            end = start.get_time_by_offset(offset=run.process_time)
            shifts.append((start, end))
            routing_plan_list.append(run.routing_plan)
            process_time_list.append(run.process_time)

        # Assume capacity / power are identical for all runs of this pulper
        pulper_info = self.get_pulper_info(pulper_id)
        capacity = to_decimal(pulper_info["capacity"])
        power = pulper_info["power"]

        return PulperParams(
            pulper_id=pulper_id,
            shifts=shifts,
            routing_plans=routing_plan_list,
            process_times=process_time_list,
            capacity=capacity,
            power=power,
        )

    def get_containers_and_links_for_plan(
            self,
            plan: RoutingPlanID,
            pulper_key: str,
            source_id: str,
    ) -> list[tuple[str, dict]]:
        """
        For a given routing plan and a source container ID, return a list of tuples:
            (target_container_id, link_dict)

        - pulper_key: which pulper's routing_presets to look at (e.g. "CQSJ1")
        - source_id: source container id in this chain (can be pulper or tank)

        Example:
          routing_presets["CQSJ1"]["plan_cqmq1_cqmh1"] =
            ["CQSJ1_to_CQMQ1", "CQMQ1_to_CHMH12", "CHMH12_to_ZHIJI12"]

          get_containers_and_links_for_plan(plan_cqmq1_cqmh1, "CQSJ1", "CQSJ1")
            -> [("CQMQ1", {... CQSJ1_to_CQMQ1 ...})]

          get_containers_and_links_for_plan(plan_cqmq1_cqmh1, "CQSJ1", "CQMQ1")
            -> [("CHMH12", {... CQMQ1_to_CHMH12 ...})]
        """
        plan_key = plan.value
        results: list[tuple[str, dict]] = []

        # 1) 找到这个 pulper 的 routing 配置
        plans_dict = self._routing_presets.get(pulper_key)
        if plans_dict is None:
            raise KeyError(
                f"Unknown pulper_key={pulper_key!r} in routing_presets. "
                f"Available: {list(self._routing_presets.keys())}"
            )

        # 2) 拿到这个 plan 对应的所有 link id 字符串
        link_id_strs = plans_dict.get(plan_key, [])
        if not link_id_strs:
            return []

        # 3) 在这些 link 里筛选 from == source_id 的，收集 (to_id, link_dict)
        for lid_str in link_id_strs:
            link = self._links_by_id[lid_str]  # 来自 device_info.json
            from_id = link["from"]
            to_id = link["to"]

            if from_id == source_id:
                results.append((to_id, link))

        return results


def load_scenario_config_from_json(path: str) -> ScenarioConfig:
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    pulpers = [
        PulperParams(
            device_id_prefix=p["device_id_prefix"],
            count=p["count"],
            process_time=p["process_time"],
            capacity=Decimal(str(p["capacity"])),
            power=Decimal(str(p["power"]))
        )
        for p in raw.get("pulpers", [])
    ]

    tanks = [
        TankParams(
            position=t["position"],
            device_id_prefix=t["device_id_prefix"],
            count=t["count"],
            capacity=Decimal(str(t["capacity"])),
            in_flow_rate=Decimal(str(t["in_flow_rate"])),
            out_flow_rate=Decimal(str(t["out_flow_rate"])),
            min_level=Decimal(str(t.get("min_level", 0.0))),
            max_level=Decimal(str(t.get("max_level", 1.0))),
            init_volume=Decimal(str(t.get("init_volume", 0.0)))
        )
        for t in raw.get("tanks", [])
    ]

    links = [
        LinkConfig(
            from_id=link["from"],
            to_id=link["to"],
            flow_rate=Decimal(str(link.get("flow_rate", 0))),
            flow_delay=Decimal(str(link.get("flow_delay", 0)))
        )
        for link in raw.get("links", [])
    ]

    return ScenarioConfig(
        scenario_name=raw["scenario_name"],
        pulpers=pulpers,
        tanks=tanks,
        links=links,
    )



class TankRecorder:
    def __init__(self):
        # Columns: tank_id, action, volume, timestamp
        self.records = []
        self.record_put_get = False

    def record(self, tank_id,
               source_id,
               action,
               volume,
               timestamp,
               max_volume,
               min_volume,
               current_level,
               sim_time,
               capacity
               ):
        self.records.append({
            'tank_id': tank_id,
            'source_id': source_id,
            'action': action,
            'volume': volume,
            'timestamp': timestamp,
            'max_volume': max_volume,
            'min_volume': min_volume,
            'current_level': current_level,
            'sim_time': sim_time,
            'capacity': capacity
        })

    @classmethod
    def from_dataframe(cls, df: pd.DataFrame) -> "TankRecorder":
        """
        用一个现成的 DataFrame 构造 TankRecorder，
        方便后面直接复用 save() 的分片逻辑。
        """
        rec = cls()
        # 注意：这里假设 df 已经是你想要的列结构
        rec.records = df.to_dict(orient="records")
        return rec

    def to_dataframe(self):
        return pd.DataFrame(self.records)

    def save(self, filename: str, split_by_hour: bool = True):
        """
        保存记录到 CSV。

        - 如果 split_by_hour=False：保持原来行为，保存成一个大文件
        - 如果 split_by_hour=True（默认）：
            基于 sim_time (秒) 计算 hour_index = sim_time // seconds_per_hour，
            并按 hour_index 切成多个文件，每个文件 1 小时的数据。
        """
        seconds_per_hour = 3600
        df = self.to_dataframe()

        # 可选：去掉不需要的列
        if 'source_id' in df.columns and False:
            df = df.drop(columns=['source_id'])

        # 基础文件名处理（去掉 .csv 后缀，便于加小时后缀）
        base_name = filename
        if base_name.endswith('.csv'):
            base_name = base_name[:-4]

        output_dir = os.path.join(PULP_BASE_DIR, 'output')
        os.makedirs(output_dir, exist_ok=True)

        # 不分片：保持旧行为
        if (not split_by_hour) or ('sim_time' not in df.columns):
            full_path = os.path.join(output_dir, base_name + '.csv')
            df.to_csv(full_path, index=False)
            print(f"[TankRecorder] Saved full CSV to: {full_path}")
            return

        # ===== 分小时切片 =====
        # 1) 计算 hour_index（第几小时，从 0 开始）
        df['hour_index'] = (df['sim_time'] // seconds_per_hour).astype(int)

        min_hour = int(df['hour_index'].min())
        max_hour = int(df['hour_index'].max())

        print(f"[TankRecorder] Splitting into hours: {min_hour} .. {max_hour}")

        for h in range(min_hour, max_hour + 1):
            part = df[df['hour_index'] == h].copy()
            if part.empty:
                continue

            # 可选：不把 hour_index 写进文件，可以删掉
            part = part.drop(columns=['hour_index'])

            # 文件名示例：tank_recorder_XXXX_h000.csv
            part_filename = f"{base_name}_h{h:03d}.csv"
            part_path = os.path.join(output_dir, part_filename)
            part.to_csv(part_path, index=False)

            print(f"[TankRecorder] Saved hour {h} to: {part_path}")

if __name__ == "__main__":
    device_info_path = os.path.join(PULP_BASE_DIR, 'input', 'device_info.json')
    scenario_config_path = os.path.join(PULP_BASE_DIR, 'input', 'scenario_config_OnePulperOneTank.json')
    registry = ScenarioDeviceRegistry(device_info_path, scenario_config_path)

    print("Unique Pulpers in scenario:", [p.value for p in registry.get_unique_pulper_ids()])
    print("Unique Tanks in scenario:  ", [t.value for t in registry.get_unique_tank_ids()])
    print("Unique Links in scenario:  ", [l.value for l in registry.get_link_ids()])
    print("Neighbors of CQMQ1:", registry.get_linked_container_ids("CQMQ1"))
    print("Neighbors of CQSJ1:", registry.get_linked_container_ids("CQSJ1"))

    pulper_param_example = registry.get_pulper_params_grouped(PulperID.CQSJ1)
    print("PulperParams for CQSJ1:", pulper_param_example)

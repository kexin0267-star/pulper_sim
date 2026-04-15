import json
import os
from dataclasses import field, dataclass
from typing import Any, Dict, List, Optional
from weijia_sim.common.break_source_loader import RunBreakWindow,load_break_source_csv
from weijia_sim.common.data_config import (
    OuterRackConfig,
    RotatingRackCfg,
    ConveyorConfig,
    EndDeviceConfig,
    FolderMachineConfig,
    RackToConveyorDropConfig,
    LinkConfig, BatchPutGetDeviceConfig, StorageRackConfig
)
from weijia_sim.common.event import EventManager
from weijia_sim.common.event_source_loader import load_events_csv
from weijia_sim.common.paths import WEIJIA_BASE_DIR

INPUT_DIR = os.path.join(WEIJIA_BASE_DIR, "input")


@dataclass
class ScenarioConfig:
    """
    Scenario-level configuration aggregated from a scenario_XXX.json.

    New format: everything is a list in JSON, and here we also expose only lists.
    """
    name: str
    raw: Dict[str, Any]
    meta: Dict[str, Any] = field(default_factory=dict)

    outer_rack_cfgs: List[OuterRackConfig] = field(default_factory=list)
    inner_rack_cfgs: List[RotatingRackCfg] = field(default_factory=list)
    folder_cfgs: List[FolderMachineConfig] = field(default_factory=list)

    conveyor_cfgs: List[ConveyorConfig] = field(default_factory=list)
    rack_to_conveyor_drops: List[RackToConveyorDropConfig] = field(default_factory=list)
    end_devices: List[EndDeviceConfig] = field(default_factory=list)
    links: List[LinkConfig] = field(default_factory=list)
    break_source_file: Optional[str] = None
    event_manager: EventManager | None = None
    batch_device_cfgs: List[BatchPutGetDeviceConfig] = field(default_factory=list)
    storage_rack_cfgs: List[StorageRackConfig] = field(default_factory=list)
    write_to_database = False




def _as_dict(v: Any) -> dict[str, Any]:
    return v if isinstance(v, dict) else {}


def _as_list(v: Any) -> list[dict[str, Any]]:
    """
    Accept list-of-dicts or single dict, normalize to a list-of-dicts.
    (You said no backward compat is needed; this just makes the loader
    a bit more robust, but JSON is expected to provide lists.)
    """
    if v is None:
        return []
    if isinstance(v, list):
        return [x for x in v if isinstance(x, dict)]
    if isinstance(v, dict):
        return [v]
    raise TypeError(f"Expected dict or list[dict], got {type(v)}")


def load_scenario(name: str) -> ScenarioConfig:
    """
    name: 'scenario_001' or 'scenario_001.json'

    JSON format (example):
    {
      "outer_rack": [ {...} ],
      "inner_rack": [ {...} ],
      "folder_machine": [ {...} ],
      "conveyors": [ {...}, ... ],
      "rack_to_conveyor_drops": [ {...}, ... ],
      "end_devices": [ {...}, ... ]
    }
    """
    if not name.endswith(".json"):
        name = name + ".json"

    path = os.path.join(INPUT_DIR, name)

    if not os.path.exists(path):
        raise FileNotFoundError(f"Scenario file not found: {path}")

    with open(path, "r", encoding="utf-8") as f:
        raw: Dict[str, Any] = json.load(f)

    root = _as_dict(raw)

    meta = _as_dict(root.get("meta"))
    # --- outer_rack (list) ---
    outer_raw_list = _as_list(root.get("outer_rack"))
    outer_rack_cfgs = [OuterRackConfig(**d) for d in outer_raw_list]

    # -- storage_rack (list) ---
    storage_raw_list = _as_list(root.get("storage_rack"))
    storage_rack_cfgs = [StorageRackConfig(**d) for d in storage_raw_list]

    # --- inner_rack (list) ---
    inner_raw_list = _as_list(root.get("inner_rack"))
    inner_rack_cfgs = [RotatingRackCfg(**d) for d in inner_raw_list]

    # --- folder_machine (list) ---
    folder_raw_list = _as_list(root.get("folder_machine"))
    folder_cfgs = [FolderMachineConfig(**d) for d in folder_raw_list]

    # --- rack_to_conveyor_drops (list) ---
    drops_raw: List[Dict[str, Any]] = list(root.get("rack_to_conveyor_drops", []) or [])
    rack_to_conveyor_drops = [
        RackToConveyorDropConfig(
            rack_drop_pos=int(d["rack_drop_pos"]),
            conveyor_name=str(d["conveyor_name"]),
            roll_length_slots=int(d.get("roll_length_slots", 5)),
            conv_start_slot=int(d.get("conv_start_slot", 0)),
            inner_rack_id=str(d["inner_rack_id"]),
        )
        for d in drops_raw
    ]

    # --- conveyors (list) ---
    conveyors_raw: List[Dict[str, Any]] = list(root.get("conveyors", []) or [])
    conveyor_cfgs = [ConveyorConfig(**d) for d in conveyors_raw]
    # --- end_devices (list) ---
    end_devices_raw = root.get("end_devices") or []
    end_devices = [EndDeviceConfig(**_as_dict(x)) for x in end_devices_raw]

    # --- links (list) ---
    links_raw: List[Dict[str, Any]] = list(root.get("links", []) or [])
    links = [LinkConfig(**_as_dict(d)) for d in links_raw]



    # --- batchputgetdevices (list) ---
    batch_device_raw = root.get("batchputgetdevices", [])
    batch_device_cfgs = [
        BatchPutGetDeviceConfig(**d) for d in batch_device_raw
    ]

    # --- event_sources / break source file ---
    event_sources = _as_dict(root.get("event_source"))
    source_file = event_sources.get("file")
    event_manager = None
    if source_file is not None and source_file != 'None':
        source_file = str(source_file)
        csv_path = os.path.join(INPUT_DIR, source_file)
        event_manager = load_events_csv(
            csv_path)

    # --- build ScenarioConfig (only lists, no single cfgs) ---
    cfg = ScenarioConfig(
        name=os.path.splitext(name)[0],
        raw=raw,
        meta=meta,
        outer_rack_cfgs=outer_rack_cfgs,
        inner_rack_cfgs=inner_rack_cfgs,
        folder_cfgs=folder_cfgs,
        conveyor_cfgs=conveyor_cfgs,
        rack_to_conveyor_drops=rack_to_conveyor_drops,
        end_devices=end_devices,
        links=links,
        break_source_file=source_file,
        event_manager= event_manager,
        batch_device_cfgs=batch_device_cfgs,
        storage_rack_cfgs=storage_rack_cfgs
    )

    return cfg


if __name__ == "__main__":
    scenario = load_scenario("scenario_test")
    print("Loaded scenario:", scenario.event_manager.break_events)

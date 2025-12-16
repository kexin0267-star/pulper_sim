import json
import os
from pathlib import Path
from typing import Any, Dict

from weijia_sim.common.data_config import OuterRackConfig
from weijia_sim.common.data_config import FolderMachineConfig
from weijia_sim.common.paths import WEIJIA_BASE_DIR
INPUT_DIR = os.path.join(WEIJIA_BASE_DIR, "input")


class ScenarioConfig:
    def __init__(self, rack_cfg, folder_cfg, name: str):
        self.rack_cfg = rack_cfg
        self.folder_cfg = folder_cfg
        self.name = name


def load_scenario(name: str) -> ScenarioConfig:
    """
    name: 'scenario_001' or 'scenario_001.json'
    """
    if not name.endswith(".json"):
        name = name + ".json"

    path = os.path.join(INPUT_DIR, name)

    if not os.path.exists(path):
        raise FileNotFoundError(f"Scenario file not found: {path}")

    with open(path, "r", encoding="utf-8") as f:
        raw: Dict[str, Any] = json.load(f)

    rack_cfg = OuterRackConfig(**raw["rack"])
    folder_cfg = FolderMachineConfig(**raw["folder_machine"])

    # --- basic validation ---
    assert rack_cfg.upper_min <= rack_cfg.init_upper <= rack_cfg.upper_cap
    assert rack_cfg.upper_cap <= rack_cfg.total_slots

    return ScenarioConfig(
        rack_cfg=rack_cfg,
        folder_cfg=folder_cfg,
        name=os.path.splitext(name)[0],
    )


# write main
if __name__ == "__main__":
    scenario = load_scenario("scenario_001")
    print("Loaded scenario:", scenario.name)
    print("Rack config:", scenario.rack_cfg)
    print("Folder machine config:", scenario.folder_cfg)
import json
import os
from pathlib import Path
from typing import Any, Dict

from contourpy.array import outer_offsets_from_list_of_offsets

from weijia_sim.common.data_config import OuterRackConfig, InnerRackConfig
from weijia_sim.common.data_config import FolderMachineConfig
from weijia_sim.common.paths import WEIJIA_BASE_DIR
INPUT_DIR = os.path.join(WEIJIA_BASE_DIR, "input")


class ScenarioConfig:
    def __init__(self, outer_rack_config, inner_rack_config, folder_cfg, name: str, raw=None):
        self.outer_rack_cfg = outer_rack_config
        self.inner_rack_cfg = inner_rack_config
        self.folder_cfg = folder_cfg
        self.name = name
        self.raw = raw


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

    outer_rack_cfg = OuterRackConfig(**raw["outer_rack"])
    inner_rack_cfg = InnerRackConfig(**raw["inner_rack"])
    folder_cfg = FolderMachineConfig(**raw["folder_machine"])

    # --- basic validation ---
    assert outer_rack_cfg.upper_min <= outer_rack_cfg.init_upper <= outer_rack_cfg.upper_cap
    assert outer_rack_cfg.upper_cap <= outer_rack_cfg.total_slots

    assert inner_rack_cfg.total_slots > 0
    for p in inner_rack_cfg.drop_positions:
        assert 0 <= p < inner_rack_cfg.total_slots

    return ScenarioConfig(
        outer_rack_config=outer_rack_cfg,
        inner_rack_config=inner_rack_cfg,
        folder_cfg=folder_cfg,
        name=os.path.splitext(name)[0],
        raw =raw
    )


# write main
if __name__ == "__main__":
    scenario = load_scenario("scenario_001")
    print("Loaded scenario:", scenario.name)
    print("Outer Rack config:", scenario.outer_rack_cfg)
    print("Inner Rack config:", scenario.inner_rack_cfg)
    print("Folder machine config:", scenario.folder_cfg)
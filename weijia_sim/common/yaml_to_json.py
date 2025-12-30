#!/usr/bin/env python3
"""
yaml_to_scenario.py

Compile <INPUT_DIR>/<SCENARIO_NAME>.yaml
      -> <INPUT_DIR>/<SCENARIO_NAME>.json

Fully aligned with weijia_sim config_loader:
- Uses WEIJIA_BASE_DIR / input
- Output JSON is directly loadable by load_scenario()
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List

import yaml

from weijia_sim.common.paths import WEIJIA_BASE_DIR


# ============================================================
# 🔧 USER VARIABLE (only change this)
# ============================================================
SCENARIO_NAME = "scenario_006"


# ============================================================
# Derived paths (DO NOT CHANGE)
# ============================================================
INPUT_DIR = os.path.join(WEIJIA_BASE_DIR, "input")

YAML_PATH = Path(INPUT_DIR) / f"{SCENARIO_NAME}.yaml"
JSON_PATH = Path(INPUT_DIR) / f"{SCENARIO_NAME}.json"


# ============================================================
# Utilities
# ============================================================
def _as_dict(x: Any) -> dict:
    return x if isinstance(x, dict) else {}

def _as_list(x: Any) -> list:
    return x if isinstance(x, list) else []

def _deepcopy_jsonable(x: Any) -> Any:
    return json.loads(json.dumps(x, ensure_ascii=False))


# ============================================================
# Compile devices
# ============================================================
def compile_devices(devices: dict):
    outer_rack = []
    inner_rack = []
    storage_rack = []
    conveyors = []
    end_devices = []
    batch_devices = []

    for dev_id, spec in devices.items():
        spec = _as_dict(spec)
        dtype = spec.get("type")
        params = _deepcopy_jsonable(_as_dict(spec.get("params")))

        if dtype == "outer_rack":
            outer_rack.append({
                "id": dev_id,
                "total_slots": params["total_slots"],
                "init_upper": params.get("init_upper", 0),
                "upper_cap": params["upper_cap"],
                "upper_min": params["upper_min"],
            })

        elif dtype in ("rotating_rack", "inner_rack"):
            inner_rack.append({
                "id": dev_id,
                "total_slots": params["total_slots"],
                "rotate_interval": params.get("rotate_interval", 1.0),
            })

        elif dtype == "storage_rack":
            storage_rack.append({
                "id": dev_id,
                "total_slots": params["total_slots"],
                "init_upper": params.get("init_upper", 0),
                "upper_cap": params.get("upper_cap", params["total_slots"]),
                "upper_min": params.get("upper_min", 0),
            })

        elif dtype == "conveyor":
            conveyors.append({
                "id": dev_id,
                "n_slots": params["n_slots"],
                "interval": params.get("interval", 1.0),
            })

        elif dtype in ("batch", "sink"):
            batch_devices.append({
                "id": dev_id,
                "capacity": params.get("capacity", params.get("batch_size")),
            })

        elif dtype == "end_device":
            end_devices.append({
                "id": dev_id,
                "type": params.get("end_type", "KnifeEnd"),
                "hook_device_ids": params.get("hook_device_ids", []),
                "params": {
                    k: v for k, v in params.items()
                    if k not in ("end_type", "hook_device_ids")
                },
            })

        else:
            raise ValueError(f"Unknown device type: {dtype} ({dev_id})")

    return outer_rack, inner_rack, storage_rack, conveyors, end_devices, batch_devices


# ============================================================
# Compile links
# ============================================================
def compile_links(links: list[dict]) -> list[dict]:
    out = []
    for lk in links:
        out.append({
            "from_id": lk["from"],
            "from_port": lk.get("from_port", "drop"),
            "to_id": lk["to"],
            "to_port": lk.get("to_port", "upstream"),
            **({"params": _deepcopy_jsonable(lk["params"])} if "params" in lk else {}),
        })
    return out


# ============================================================
# Main compile
# ============================================================
def compile_yaml_to_scenario():
    if not YAML_PATH.exists():
        raise FileNotFoundError(f"YAML not found: {YAML_PATH}")

    root = yaml.safe_load(YAML_PATH.read_text(encoding="utf-8")) or {}

    devices = _as_dict(root.get("devices"))
    links = _as_list(root.get("links"))

    (
        outer_rack,
        inner_rack,
        storage_rack,
        conveyors,
        end_devices,
        batch_devices,
    ) = compile_devices(devices)

    scenario = {}

    if outer_rack:
        scenario["outer_rack"] = outer_rack
    if inner_rack:
        scenario["inner_rack"] = inner_rack
    if storage_rack:
        scenario["storage_rack"] = storage_rack
    if conveyors:
        scenario["conveyors"] = conveyors
    if batch_devices:
        scenario["batchputgetdevices"] = batch_devices
    if end_devices:
        scenario["end_devices"] = end_devices

    scenario["links"] = compile_links(links)

    JSON_PATH.write_text(
        json.dumps(scenario, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(f"[OK] Compiled {YAML_PATH.name} -> {JSON_PATH.name}")


if __name__ == "__main__":
    compile_yaml_to_scenario()

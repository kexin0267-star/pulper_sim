#!/usr/bin/env python3
"""
yaml_to_scenario.py

Compile <WEIJIA_BASE_DIR>/input/<SCENARIO_NAME>.yaml
      -> <WEIJIA_BASE_DIR>/input/<SCENARIO_NAME>.json

Key behaviors (aligned with your current weijia_sim loader):
- Uses INPUT_DIR = os.path.join(WEIJIA_BASE_DIR, "input")
- Output JSON is directly loadable by config_loader.load_scenario()

EndDevice hook rule (important):
- If a link's "to" is an end_device (e.g. knife_1), then:
    - DO NOT emit this link into scenario["links"]
    - Instead: append link.from into that end_device's hook_device_ids
    - Optional: link.params.hook_port can override end_device.params.hook_port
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
SCENARIO_NAME = "scenario_large"

# ============================================================
# Derived paths (do not change)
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
    # cheap deep copy for json-able nested dict/list
    return json.loads(json.dumps(x, ensure_ascii=False))


def _must(params: dict, key: str):
    if key not in params:
        raise ValueError(f"Missing required param '{key}'")
    return params[key]


# ============================================================
# Compile devices (YAML -> scenario.json device blocks)
# ============================================================
def compile_devices(devices: dict):
    outer_rack: list[dict] = []
    inner_rack: list[dict] = []
    storage_rack: list[dict] = []
    conveyors: list[dict] = []
    end_devices: list[dict] = []
    batch_devices: list[dict] = []
    folder_machine: list[dict] = []

    for dev_id, spec in devices.items():
        spec = _as_dict(spec)
        dtype = str(spec.get("type", "")).strip()
        params = _deepcopy_jsonable(_as_dict(spec.get("params")))

        if dtype == "outer_rack":
            outer_rack.append(
                {
                    "id": dev_id,
                    "total_slots": int(_must(params, "total_slots")),
                    "init_upper": int(params.get("init_upper", params.get("upper_init", 0))),
                    "upper_cap": int(_must(params, "upper_cap")),
                    "upper_min": int(_must(params, "upper_min")),
                    **({"params": {k: v for k, v in params.items()
                                   if k not in ("total_slots", "init_upper", "upper_init", "upper_cap", "upper_min")}}
                       if any(k not in ("total_slots", "init_upper", "upper_init", "upper_cap", "upper_min") for k in params.keys())
                       else {}),
                }
            )

        elif dtype in ("rotating_rack", "inner_rack"):
            inner_rack.append(
                {
                    "id": dev_id,
                    "total_slots": int(_must(params, "total_slots")),
                    "rotate_interval": float(params.get("rotate_interval", params.get("interval", 1.0))),
                    **({"params": {k: v for k, v in params.items()
                                   if k not in ("total_slots", "rotate_interval", "interval")}}
                       if any(k not in ("total_slots", "rotate_interval", "interval") for k in params.keys())
                       else {}),
                }
            )

        elif dtype == "storage_rack":
            storage_rack.append(
                {
                    "id": dev_id,
                    "total_slots": int(_must(params, "total_slots")),
                    "init_upper": int(params.get("init_upper", params.get("upper_init", 0))),
                    "upper_cap": int(params.get("upper_cap", params.get("total_slots"))),
                    "upper_min": int(params.get("upper_min", 0)),
                    **({"params": {k: v for k, v in params.items()
                                   if k not in ("total_slots", "init_upper", "upper_init", "upper_cap", "upper_min")}}
                       if any(k not in ("total_slots", "init_upper", "upper_init", "upper_cap", "upper_min") for k in params.keys())
                       else {}),
                }
            )

        elif dtype == "conveyor":
            conveyors.append(
                {
                    "id": dev_id,
                    "n_slots": int(_must(params, "n_slots")),
                    "interval": float(params.get("interval", params.get("dt", 1.0))),
                    **({"params": {k: v for k, v in params.items()
                                   if k not in ("n_slots", "interval", "dt")}}
                       if any(k not in ("n_slots", "interval", "dt") for k in params.keys())
                       else {}),
                }
            )

        elif dtype in ("batch", "batchputgetdevice"):
            cap = params.get("capacity", params.get("batch_size"))
            if cap is None:
                raise ValueError(f"Device '{dev_id}' type '{dtype}' requires params.capacity (or params.batch_size)")
            batch_devices.append(
                {
                    "id": dev_id,
                    "capacity": int(cap),
                }
            )

        elif dtype in ("end_device",):
            end_type = params.get("end_type", "KnifeEnd")
            hook_ids = params.get("hook_device_ids", [])
            hook_port = params.get("hook_port", "drop")

            ed_params = {k: v for k, v in params.items() if k not in ("end_type", "hook_device_ids")}
            ed_params.setdefault("hook_port", hook_port)

            end_devices.append(
                {
                    "id": dev_id,
                    "type": str(end_type),
                    "hook_device_ids": list(hook_ids) if isinstance(hook_ids, list) else [],
                    "params": ed_params,
                }
            )

        elif dtype in ("folder_machine",):
            # folder_machine is a controller-like device; doesn't go into links.
            folder_machine.append(
                {
                    "id": dev_id,
                    "interval": float(params.get("interval", 0.0)),
                    "start_index": int(params.get("start_index", 0)),
                    **(
                        {
                            "params": {
                                k: v
                                for k, v in params.items()
                                if k not in ("interval", "start_index")
                            }
                        }
                        if any(k not in ("interval", "start_index") for k in params.keys())
                        else {}
                    ),
                }
            )

        else:
            raise ValueError(f"Unknown device type '{dtype}' for device '{dev_id}'")

    return outer_rack, inner_rack, storage_rack, conveyors, end_devices, batch_devices, folder_machine



# ============================================================
# Compile links (with EndDevice hook absorption)
# ============================================================
def compile_links(
    links: list[dict],
    devices: dict | None = None,
    end_device_map: dict[str, dict] | None = None,
) -> list[dict]:
    """
    Simple link compiler:
      - Assume YAML links already connect real flow nodes (no end_device nodes present).
      - Just translate YAML links to scenario.json links.
    """
    out: list[dict] = []

    for lk in links:
        lk = _as_dict(lk)
        if not lk:
            continue

        fr = str(lk.get("from", lk.get("from_id", ""))).strip()
        to = str(lk.get("to", lk.get("to_id", ""))).strip()
        if not fr or not to:
            raise ValueError(f"Bad link (missing from/to): {lk!r}")

        rec = {
            "from_id": fr,
            "from_port": str(lk.get("from_port", "drop")),
            "to_id": to,
            "to_port": str(lk.get("to_port", "upstream")),
        }

        if "params" in lk:
            rec["params"] = _deepcopy_jsonable(_as_dict(lk.get("params")))
        if "break_windows" in lk:
            rec["break_windows"] = _deepcopy_jsonable(_as_list(lk.get("break_windows")))

        out.append(rec)

    return out



# ============================================================
# Main compile
# ============================================================
def compile_yaml_to_scenario() -> None:
    if not YAML_PATH.exists():
        raise FileNotFoundError(f"YAML not found: {YAML_PATH}")

    root = yaml.safe_load(YAML_PATH.read_text(encoding="utf-8")) or {}
    root = _as_dict(root)

    devices = _as_dict(root.get("devices"))
    links = _as_list(root.get("links"))

    outer_rack, inner_rack, storage_rack, conveyors, end_devices, batch_devices, folder_machine = compile_devices(
        devices)

    # build end_device id -> dict map (so links can mutate hook_device_ids)
    end_device_map: dict[str, dict] = {d["id"]: d for d in end_devices}

    scenario: dict[str, Any] = {}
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
        scenario["end_devices"] = end_devices  # (possibly updated by compile_links)
    if folder_machine:
        scenario["folder_machine"] = folder_machine

    if "meta" in root:
        scenario["meta"] = _deepcopy_jsonable(root["meta"])

    scenario["links"] = compile_links(links, devices, end_device_map)

    JSON_PATH.write_text(json.dumps(scenario, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[OK] Compiled {YAML_PATH.name} -> {JSON_PATH.name}")


if __name__ == "__main__":
    compile_yaml_to_scenario()

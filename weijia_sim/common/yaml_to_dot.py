#!/usr/bin/env python3
"""
yaml_to_dot.py

Read <WEIJIA_BASE_DIR>/input/<SCENARIO_NAME>.yaml and generate Graphviz DOT.

Features:
- Clusters by device type (racks / conveyors / batch / sinks / end_devices)
- EndDevice folding (optional): A -> end_device -> B becomes A -> B in the graph
- Label edges with small params if present
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Tuple

import yaml

from weijia_sim.common.paths import WEIJIA_BASE_DIR


# =========================
# USER VARIABLE
# =========================
SCENARIO_NAME = "scenario_006"

INPUT_DIR = Path(os.path.join(WEIJIA_BASE_DIR, "input"))
YAML_PATH = INPUT_DIR / f"{SCENARIO_NAME}.yaml"
DOT_PATH = INPUT_DIR / f"{SCENARIO_NAME}.dot"


def _as_dict(x: Any) -> dict:
    return x if isinstance(x, dict) else {}


def _as_list(x: Any) -> list:
    return x if isinstance(x, list) else []


def _short_params(params: dict, max_k: int = 3) -> str:
    """
    Turn params into short label for edges.
    """
    params = _as_dict(params)
    if not params:
        return ""
    items = list(params.items())[:max_k]
    s = ", ".join(f"{k}={v}" for k, v in items)
    if len(params) > max_k:
        s += ", ..."
    return s


def _device_groups(devices: dict) -> Dict[str, List[str]]:
    """
    Return groups for clustering.
    """
    groups = {
        "racks": [],
        "conveyors": [],
        "batch": [],
        "sinks": [],
        "end_devices": [],
        "other": [],
    }
    for dev_id, spec in devices.items():
        t = str(_as_dict(spec).get("type", "")).strip()
        if t in ("outer_rack", "storage_rack", "rotating_rack", "inner_rack"):
            groups["racks"].append(dev_id)
        elif t == "conveyor":
            groups["conveyors"].append(dev_id)
        elif t in ("batch", "batchputgetdevice"):
            groups["batch"].append(dev_id)
        elif t == "sink":
            groups["sinks"].append(dev_id)
        elif t in ("end_device", "enddevice"):
            groups["end_devices"].append(dev_id)
        else:
            groups["other"].append(dev_id)
    return groups


def fold_end_devices(
    links: List[dict],
    devices: dict,
) -> Tuple[List[Tuple[str, str, dict]], Dict[str, Dict[str, List[dict]]]]:
    """
    Build graph edges with optional end_device folding:
      - Any edges touching end_device are removed.
      - For each end_device E with preds P and succs S:
          add edges p -> s (cartesian product)
      - Return:
          edges: list of (from, to, link_dict_like_params)
          meta: dict with preds/succs per end_device for inspection
    """
    end_ids = {k for k, v in devices.items() if _as_dict(v).get("type") in ("end_device", "enddevice")}
    preds: Dict[str, List[dict]] = {eid: [] for eid in end_ids}
    succs: Dict[str, List[dict]] = {eid: [] for eid in end_ids}

    normal_edges: List[Tuple[str, str, dict]] = []

    for lk in links:
        lk = _as_dict(lk)
        if not lk:
            continue
        fr = str(lk.get("from", lk.get("from_id", ""))).strip()
        to = str(lk.get("to", lk.get("to_id", ""))).strip()
        if not fr or not to:
            continue

        if to in end_ids:
            preds[to].append({"from": fr, "link": lk})
            continue
        if fr in end_ids:
            succs[fr].append({"to": to, "link": lk})
            continue

        normal_edges.append((fr, to, lk))

    # fold
    folded_edges: List[Tuple[str, str, dict]] = list(normal_edges)
    seen = set()

    for eid in end_ids:
        for p in preds[eid]:
            for s in succs[eid]:
                fr = p["from"]
                to = s["to"]

                # policy: inherit outgoing (E->to) params/break_windows if present
                newlk = {}
                if "params" in _as_dict(s["link"]):
                    newlk["params"] = _as_dict(s["link"].get("params"))
                if "break_windows" in _as_dict(s["link"]):
                    newlk["break_windows"] = _as_list(s["link"].get("break_windows"))

                key = (fr, to, str(newlk.get("params", {})), str(newlk.get("break_windows", [])))
                if key in seen:
                    continue
                seen.add(key)
                folded_edges.append((fr, to, newlk))

    meta = {eid: {"preds": preds[eid], "succs": succs[eid]} for eid in end_ids}
    return folded_edges, meta


def yaml_to_dot(yaml_path: Path) -> str:
    root = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
    devices = _as_dict(root.get("devices"))
    links = _as_list(root.get("links"))

    edges, _meta = fold_end_devices(links, devices)

    groups = _device_groups(devices)

    # Node style by type group
    def node_style(dev_id: str) -> str:
        t = str(_as_dict(devices.get(dev_id, {})).get("type", ""))
        if t in ("outer_rack", "storage_rack"):
            return 'shape=box, style="rounded,filled", fillcolor=lightblue'
        if t in ("rotating_rack", "inner_rack"):
            return 'shape=box, style="rounded,filled", fillcolor=lightcyan'
        if t == "conveyor":
            return 'shape=box, style="rounded,filled", fillcolor=lightgray'
        if t in ("batch", "batchputgetdevice"):
            return 'shape=box, style="rounded,filled", fillcolor=khaki'
        if t == "sink":
            return 'shape=oval, style="filled", fillcolor=palegreen'
        if t in ("end_device", "enddevice"):
            return 'shape=diamond, style="filled", fillcolor=mistyrose'
        return 'shape=box'

    lines: List[str] = []
    lines.append("digraph G {")
    lines.append('  rankdir=LR;')
    lines.append('  splines=true;')
    lines.append('  nodesep=0.35; ranksep=0.55;')
    lines.append('  fontname="Helvetica";')
    lines.append('  node [fontname="Helvetica"];')
    lines.append('  edge [fontname="Helvetica"];')

    # clusters
    cluster_order = [
        ("racks", "Racks"),
        ("conveyors", "Conveyors"),
        ("batch", "Batch"),
        ("sinks", "Sinks"),
        ("end_devices", "EndDevices"),
        ("other", "Other"),
    ]

    for i, (gk, label) in enumerate(cluster_order):
        ids = groups.get(gk, [])
        if not ids:
            continue
        lines.append(f'  subgraph cluster_{gk} {{')
        lines.append(f'    label="{label}";')
        lines.append('    style="rounded"; color="#BBBBBB";')
        for dev_id in ids:
            lines.append(f'    "{dev_id}" [{node_style(dev_id)}];')
        lines.append("  }")

    # edges
    for fr, to, lk in edges:
        lp = _short_params(_as_dict(lk.get("params")))
        if lp:
            lines.append(f'  "{fr}" -> "{to}" [label="{lp}"];')
        else:
            lines.append(f'  "{fr}" -> "{to}";')

    lines.append("}")
    return "\n".join(lines)


def main():
    if not YAML_PATH.exists():
        raise FileNotFoundError(f"YAML not found: {YAML_PATH}")

    dot = yaml_to_dot(YAML_PATH)
    DOT_PATH.write_text(dot, encoding="utf-8")
    print(f"[OK] wrote DOT: {DOT_PATH}")


if __name__ == "__main__":
    main()

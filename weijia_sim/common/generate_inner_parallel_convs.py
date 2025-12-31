# generate_scenario_large.py
# ------------------------------------------------------------
# Generate a full scenario_large.yaml (meta + devices + links)
# EXACT style you use:
#   - top-level: meta / devices / links
#   - links:
#       - from: xxx
#         to: yyy
#         params:
#           key: val
#
# Updated per your requirements:
#   - gen_base_devices_block ALSO contains:
#       batch_1..batch_4 (type: batch)
#       final_1..final_4 (type: batch)
#   - outer_2 type is storage_rack
#   - final_1..final_4 are batch type
#   - inner parallel section generates ONLY conveyors (no batch devices)
#
# Usage:
#   python generate_scenario_large.py
#   python generate_scenario_large.py --out scenario_large.yaml --n_convs 20
#   python generate_scenario_large.py --drop 5 6 7 8
#
from __future__ import annotations

import argparse
import os
from typing import List, Tuple
from weijia_sim.common.paths import WEIJIA_BASE_DIR

INPUT_DIR = os.path.join(WEIJIA_BASE_DIR, "input")


def gen_meta_block(
    *,
    scenario_id: str,
    description: str,
    until: float,
    dt: float,
    enable_console: bool = False,
    enable_file: bool = False,
) -> str:
    return f"""meta:
  id: {scenario_id}
  description: {description}
  sim_time:
    until: {until}
    dt: {dt}
  log_option:
    enable_console: {"true" if enable_console else "false"}
    enable_file: {"true" if enable_file else "false"}
"""


def gen_base_devices_block(
    *,
    outer1_id: str = "outer_1",
    inner1_id: str = "inner_1",
    outer2_id: str = "outer_2",
    folder_id: str = "folder_1",
    n_paths: int = 4,
    batch_capacity: int = 5,
    # storage_rack params for outer_2
    outer2_total_slots: int = 20,
    outer2_init_upper: int = 0,
    outer2_upper_cap: int = 20,
    outer2_upper_min: int = 0,
    outer_2_batch_size: int = 5
) -> str:
    # NOTE: This block MUST contain batch_1..4 and final_1..4.
    lines: List[str] = []
    lines.append("devices:\n\n")

    # ---- outer_1 ----
    lines.append(f"""  {outer1_id}:
    type: outer_rack
    params:
      total_slots: 10
      init_upper: 4
      upper_cap: 8
      upper_min: 1
      explode_rows: true
      batch_size: {batch_capacity}

""")

    # ---- inner_1 ----
    lines.append(f"""  {inner1_id}:
    type: inner_rack
    params:
      total_slots: 19
      rotate_interval: 1.0
      roll_length_slots: 5

""")

    # ---- outer_2 (storage_rack) ----
    lines.append(f"""  {outer2_id}:
    type: storage_rack
    params:
      total_slots: {outer2_total_slots}
      init_upper: {outer2_init_upper}
      upper_cap: {outer2_upper_cap}
      upper_min: {outer2_upper_min}
      batch_size: {outer_2_batch_size}

""")

    # ---- folder ----
    lines.append(f"""  {folder_id}:
    type: folder_machine
    params:
      target_rack_id: {outer1_id}
      interval: 0.0
      start_index: 0

""")

    # ---- batch_1..batch_n ----
    for i in range(1, n_paths + 1):
        lines.append(f"""  batch_{i}:
    type: batch
    params:
      capacity: {batch_capacity}

""")

    # ---- final_1..final_n (also batch type) ----
    for i in range(1, n_paths + 1):
        lines.append(f"""  final_{i}:
    type: batch
    params:
      capacity: {batch_capacity}

""")

    return "".join(lines)


def gen_inner_parallel_conveyor_devices(
    *,
    n_paths: int,
    n_convs: int,
    conv_n_slots: int = 20,
    conv_interval: float = 1.0,
    conv_pickup_pos: int = 16,
    conv_discharge_pos: int = 19,
) -> str:
    # Generates ONLY conveyors for each path. No batch devices here.
    lines: List[str] = []
    lines.append("  # ========================\n")
    lines.append(f"  # Inner parallel: {n_paths} paths, {n_convs} conveyors each\n")
    lines.append("  # ========================\n\n")

    for p in range(1, n_paths + 1):
        lines.append(f"  # ---- Path {p} ----\n")

        # first conveyor
        lines.append(f"""  inner_1_conv_{p}:
    type: conveyor
    params: {{ n_slots: {conv_n_slots}, interval: {conv_interval}, pickup_pos: {conv_pickup_pos}, discharge_pos: {conv_discharge_pos} }}
""")

        # conveyors 2..n
        for i in range(2, n_convs + 1):
            lines.append(f"""  inner_1_conv_{p}_{i}:
    type: conveyor
    params: {{ n_slots: {conv_n_slots}, interval: {conv_interval}, pickup_pos: {conv_pickup_pos}, discharge_pos: {conv_discharge_pos} }}
""")

        lines.append("\n")

    return "".join(lines)


def gen_out2_split_conveyor_devices(
    *,
    outer2_id: str = "outer_2",
    n_out2_paths: int = 4,
    conv_n_slots: int = 20,
    conv_interval: float = 1.0,
    conv_pickup_pos: int = 16,
    conv_discharge_pos: int = 19,
) -> str:
    # Generates ONLY the out2 split conveyors (final batch devices already in base block)
    lines: List[str] = []
    lines.append("  # ========================\n")
    lines.append(f"  # {outer2_id} split to {n_out2_paths} conveyors\n")
    lines.append("  # ========================\n\n")

    for k in range(1, n_out2_paths + 1):
        lines.append(f"""  {outer2_id}_conv_{k}:
    type: conveyor
    params: {{ n_slots: {conv_n_slots}, interval: {conv_interval}, pickup_pos: {conv_pickup_pos}, discharge_pos: {conv_discharge_pos} }}
""")
    lines.append("\n")
    return "".join(lines)


def gen_links_block(
    *,
    outer1_id: str = "outer_1",
    inner1_id: str = "inner_1",
    outer2_id: str = "outer_2",
    pickup_position: int = 16,
    rack_drop_positions: Tuple[int, ...] = (5, 6, 7, 8),
    n_convs_per_path: int = 20,
    n_out2_paths: int = 4,
) -> str:
    n_paths = len(rack_drop_positions)
    lines: List[str] = []

    lines.append("links:\n\n")
    # ---- folder -> outer_1 ----
    lines.append("  # ---- folder -> outer_1 ----\n")
    lines.append("  - from: folder_1\n")
    lines.append(f"    to: {outer1_id}\n\n")

    # ---- out1 -> inner ----
    lines.append("  # ---- out1 -> inner_1 ----\n")
    lines.append(f"  - from: {outer1_id}\n")
    lines.append(f"    to: {inner1_id}\n")
    lines.append("    params:\n")
    lines.append(f"      pickup_position: {pickup_position}\n\n")

    # ---- inner split ----
    lines.append("  # ---- inner split ----\n")
    for p, drop in enumerate(rack_drop_positions, start=1):
        lines.append(f"  - from: {inner1_id}\n")
        lines.append(f"    to: inner_1_conv_{p}\n")
        lines.append("    params:\n")
        lines.append(f"      rack_drop_pos: {drop}\n\n")

    # ---- each path chain ----
    for p in range(1, n_paths + 1):
        lines.append(f"  # ---- Path {p} chain ({n_convs_per_path} conveyors) ----\n")

        if n_convs_per_path == 1:
            lines.append(f"  - from: inner_1_conv_{p}\n")
            lines.append(f"    to: batch_{p}\n\n")
            continue

        # first link: conv_p -> conv_p_2
        lines.append(f"  - from: inner_1_conv_{p}\n")
        lines.append(f"    to: inner_1_conv_{p}_2\n")

        # middle links
        for i in range(2, n_convs_per_path):
            lines.append(f"  - from: inner_1_conv_{p}_{i}\n")
            lines.append(f"    to: inner_1_conv_{p}_{i + 1}\n")

        # last to batch_p
        lines.append(f"  - from: inner_1_conv_{p}_{n_convs_per_path}\n")
        lines.append(f"    to: batch_{p}\n\n")

    # ---- merge batches -> outer_2 ----
    lines.append(f"  # ---- merge batches -> {outer2_id} ----\n")
    for p in range(1, n_paths + 1):
        lines.append(f"  - from: batch_{p}\n")
        lines.append(f"    to: {outer2_id}\n")
    lines.append("\n")

    # ---- outer_2 split ----
    lines.append(f"  # ---- {outer2_id} split ----\n")
    for k in range(1, n_out2_paths + 1):
        lines.append(f"  - from: {outer2_id}\n")
        lines.append(f"    to: {outer2_id}_conv_{k}\n")
    lines.append("\n")

    # ---- finals ----
    lines.append("  # ---- finals ----\n")
    for k in range(1, n_out2_paths + 1):
        lines.append(f"  - from: {outer2_id}_conv_{k}\n")
        lines.append(f"    to: final_{k}\n")

    return "".join(lines)


def build_full_yaml(
    *,
    scenario_id: str,
    until: float,
    dt: float,
    n_paths: int,
    rack_drop_positions: Tuple[int, ...],
    n_convs_per_path: int,
    n_out2_paths: int,
    out_path: str,
) -> str:
    assert len(rack_drop_positions) == n_paths, "rack_drop_positions length must equal n_paths"
    assert n_out2_paths == n_paths, (
        "For consistency, keep n_out2_paths == n_paths (final_1..final_n). "
        "If you really need different counts, we can extend naming."
    )

    description = f"inner split ({n_paths}x{n_convs_per_path} conveyors) -> batch merge -> split"

    text = ""
    text += gen_meta_block(
        scenario_id=scenario_id,
        description=description,
        until=until,
        dt=dt,
        enable_console=False,
        enable_file=False,
    )
    text += "\n"
    text += gen_base_devices_block(
        outer1_id="outer_1",
        inner1_id="inner_1",
        outer2_id="outer_2",
        folder_id="folder_1",
        n_paths=n_paths,
        batch_capacity=5,
    )
    text += gen_inner_parallel_conveyor_devices(
        n_paths=n_paths,
        n_convs=n_convs_per_path,
        conv_n_slots=20,
        conv_interval=1.0,
        conv_pickup_pos=16,
        conv_discharge_pos=19,
    )
    text += gen_out2_split_conveyor_devices(
        outer2_id="outer_2",
        n_out2_paths=n_out2_paths,
        conv_n_slots=20,
        conv_interval=1.0,
        conv_pickup_pos=16,
        conv_discharge_pos=19,
    )
    text += "\n"
    text += gen_links_block(
        outer1_id="outer_1",
        inner1_id="inner_1",
        outer2_id="outer_2",
        pickup_position=16,
        rack_drop_positions=rack_drop_positions,
        n_convs_per_path=n_convs_per_path,
        n_out2_paths=n_out2_paths,
    )

    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text)

    return out_path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--out",
        default=INPUT_DIR + "\scenario_test.yaml",
    )

    ap.add_argument("--id", default="scenario_test")
    ap.add_argument("--until", type=float, default=500.0)
    ap.add_argument("--dt", type=float, default=1.0)
    ap.add_argument("--n_paths", type=int, default=4)
    ap.add_argument("--n_convs", type=int, default=20)
    ap.add_argument("--drop", nargs="*", type=int, default=[5, 6, 7, 8])
    ap.add_argument("--out2_paths", type=int, default=4)
    args = ap.parse_args()

    out_path = build_full_yaml(
        scenario_id=args.id,
        until=args.until,
        dt=args.dt,
        n_paths=args.n_paths,
        rack_drop_positions=tuple(args.drop),
        n_convs_per_path=args.n_convs,
        n_out2_paths=args.out2_paths,
        out_path=args.out,
    )
    print(f"Wrote: {out_path}")


if __name__ == "__main__":
    main()

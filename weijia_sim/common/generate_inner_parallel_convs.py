# generate_inner_parallel_convs.py
# ------------------------------------------------------------
# Generate a full scenario_large.yaml (meta + devices + links)
#
# Updates (per request):
#   - gen_out2_split_conveyor_devices uses a NEW param: out_path_count
#     (NOT n_out2_paths), so out2 split can differ from inner n_paths.
#   - final_1..final_k also uses the same out_path_count.
#
# Usage:
#   python generate_inner_parallel_convs.py
#   python generate_inner_parallel_convs.py --out scenario_test.yaml --n_convs 20
#   python generate_inner_parallel_convs.py --drop 5 6 7 8
#   python generate_inner_parallel_convs.py --out_paths 6   (out2 split to 6 paths)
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

def gen_knife_end_device(
    *,
    knife_id: str = "knife_1",
    inner_conv_prefix: str = "inner_1_conv",
    n_paths: int,
    action: str = "cut",
    hook_port: str = "drop",
) -> str:
    """
    Generate a KnifeEnd end_device that hooks to the FIRST conveyor
    of each inner path: inner_1_conv_1 .. inner_1_conv_n
    """
    hook_ids = [f"{inner_conv_prefix}_{p}" for p in range(1, n_paths + 1)]

    lines: List[str] = []
    lines.append(f"""  {knife_id}:
    type: end_device
    params:
      end_type: KnifeEnd
      hook_device_ids: {hook_ids}
      action: {action}
      hook_port: {hook_port}

""")
    return "".join(lines)


def gen_base_devices_block(
    *,
    outer1_id: str = "outer_1",
    inner1_id: str = "inner_1",
    outer2_id: str = "outer_2",
    folder_id: str = "folder_1",
    inner_roll_length_slots: int = 3,
    folder_interval: float = 1.0,
    n_paths: int = 4,
    out_path_count: int | None = None,
    batch_capacity: int = 3,
    final_capacity: int = 500,
    # storage_rack params for outer_2
    outer2_total_slots: int = 20,
    outer2_init_upper: int = 10,
    outer2_upper_cap: int = 15,
    outer2_upper_min: int = 1,
) -> str:
    """
    This block contains:
      - outer_1 / inner_1 / outer_2 / folder_1
      - batch_1..batch_n_paths
      - final_1..final_out_path_count   (NEW)
    """
    if out_path_count is None:
        out_path_count = n_paths
    outer_2_batch_size = batch_capacity
    assert  batch_capacity  == outer_2_batch_size
    lines: List[str] = []
    lines.append("devices:\n\n")

    # ---- outer_1 ----
    lines.append(f"""  {outer1_id}:
    type: outer_rack
    params:
      total_slots: 15
      init_upper: 9
      upper_cap: 13
      upper_min: 1
      explode_rows: true

""")

    # ---- inner_1 ----
    lines.append(f"""  {inner1_id}:
    type: inner_rack
    params:
      total_slots: 12
      rotate_interval: 1.0
      roll_length_slots: {inner_roll_length_slots}
      init_filled_slots: [0,1,2,3,4]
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
      interval: {folder_interval}
      start_index: 0

""")

    # ---- batch_1..batch_n_paths ----
    for i in range(1, n_paths + 1):
        lines.append(f"""  batch_{i}:
    type: batch
    params:
      capacity: {batch_capacity}

""")

    # ---- final_1..final_out_path_count (also batch type) ----
    for i in range(1, out_path_count + 1):
        lines.append(f"""  final_{i}:
    type: batch
    params:
      capacity: {final_capacity}

""")

    return "".join(lines)


def gen_inner_parallel_conveyor_devices(
    *,
    n_paths: int,
    n_convs: int,
    first_conv_n_slots: int,
    conv_n_slots: int = 20,
    conv_interval: float = 1.0,
) -> str:
    # Generates ONLY conveyors for each path. No batch devices here.
    lines: List[str] = []
    lines.append("  # ========================\n")
    lines.append(f"  # Inner parallel: {n_paths} paths, {n_convs} conveyors each\n")
    lines.append("  # ========================\n\n")

    for p in range(1, n_paths + 1):
        lines.append(f"  # ---- Path {p} ----\n")

        # first conveyor
        slots_count = conv_n_slots
        if p ==1:
            slots_count =first_conv_n_slots
        lines.append(f"""  inner_1_conv_{p}:
    type: conveyor
    params: {{ n_slots: {slots_count}, interval: {conv_interval} }}
""")

        # conveyors 2..n
        for i in range(2, n_convs + 1):
            lines.append(f"""  inner_1_conv_{p}_{i}:
        type: conveyor
        params:
          n_slots: {conv_n_slots}
          interval: {conv_interval}
          init_filled_slots: [0,1,2,3,4,5]
        """)
        lines.append("\n")

    return "".join(lines)


def gen_out2_split_conveyor_devices(
    *,
    outer2_id: str = "outer_2",
    out_path_count: int = 4,
    conv_n_slots: int = 9,
    conv_interval: float = 1.0,
) -> str:
    """
    Generates ONLY the out2 split conveyors.
    NOTE: final batch devices are in base block and use the SAME out_path_count.
    """
    lines: List[str] = []
    lines.append("  # ========================\n")
    lines.append(f"  # {outer2_id} split to {out_path_count} conveyors\n")
    lines.append("  # ========================\n\n")

    for k in range(1, out_path_count + 1):
        lines.append(f"""  {outer2_id}_conv_{k}:
    type: conveyor
    params: {{ n_slots: {conv_n_slots}, interval: {conv_interval} }}
""")
    lines.append("\n")
    return "".join(lines)


def gen_links_block(
    *,
    outer1_id: str = "outer_1",
    inner1_id: str = "inner_1",
    outer2_id: str = "outer_2",
    folder_id: str = "folder_1",
    pickup_position: int = 16,
    rack_drop_positions: Tuple[int, ...] = (5, 6, 7, 8),
    n_convs_per_path: int = 20,
    out_path_count: int = 4,
) -> str:
    n_paths = len(rack_drop_positions)
    lines: List[str] = []

    lines.append("links:\n\n")

    # ---- folder -> outer_1 ----
    lines.append("  # ---- folder -> outer_1 ----\n")
    lines.append(f"  - from: {folder_id}\n")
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

    # ---- outer_2 split (NEW: out_path_count) ----
    lines.append(f"  # ---- {outer2_id} split ({out_path_count}) ----\n")
    for k in range(1, out_path_count + 1):
        lines.append(f"  - from: {outer2_id}\n")
        lines.append(f"    to: {outer2_id}_conv_{k}\n")
    lines.append("\n")

    # ---- finals (NEW: out_path_count) ----
    lines.append("  # ---- finals ----\n")
    for k in range(1, out_path_count + 1):
        lines.append(f"  - from: {outer2_id}_conv_{k}\n")
        lines.append(f"    to: final_{k}\n")

    return "".join(lines)

def gen_event_source_block(file: str = "event_source.csv") -> str:
    return f"""event_source:
  file: {file}

"""


def build_full_yaml(
    *,
    scenario_id: str,
    until: float,
    dt: float,
    inner_roll_length_slots,
    pickup_position,
    n_paths: int,
    rack_drop_positions: Tuple[int, ...],
    n_convs_per_path: int,
    out_path_count: int,
    out_path: str,
    folder_interval: float) -> str:
    assert len(rack_drop_positions) == n_paths, "rack_drop_positions length must equal n_paths"
    assert out_path_count >= 1, "out_path_count must be >= 1"

    description = (
        f"inner split ({n_paths}x{n_convs_per_path} conveyors) -> batch merge -> "
        f"outer_2 split ({out_path_count})"
    )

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
    text += gen_event_source_block()
    batch_capacity = inner_roll_length_slots
    text += gen_base_devices_block(
        outer1_id="outer_1",
        inner1_id="inner_1",
        outer2_id="outer_2",
        folder_id="folder_1",
        inner_roll_length_slots=inner_roll_length_slots,
        folder_interval=folder_interval,
        n_paths=n_paths,
        out_path_count=out_path_count,   # NEW
        batch_capacity=batch_capacity
    )

    # 🔪 NEW: knife end device (hooks to inner_1_conv_*)
    text += gen_knife_end_device(
        knife_id="knife_1",
        inner_conv_prefix="inner_1_conv",
        n_paths=n_paths,
        action="cut",
        hook_port="drop",
    )

    text += gen_inner_parallel_conveyor_devices(
        n_paths=n_paths,
        n_convs=n_convs_per_path,
        first_conv_n_slots=inner_roll_length_slots,
        conv_n_slots=6,
        conv_interval=1,
    )
    text += gen_out2_split_conveyor_devices(
        outer2_id="outer_2",
        out_path_count=out_path_count,   # NEW
        conv_n_slots=9,
        conv_interval=1.0,
    )
    text += "\n"
    text += gen_links_block(
        outer1_id="outer_1",
        inner1_id="inner_1",
        outer2_id="outer_2",
        folder_id="folder_1",
        pickup_position=pickup_position,
        rack_drop_positions=rack_drop_positions,
        n_convs_per_path=n_convs_per_path,
        out_path_count=out_path_count,   # NEW
    )

    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text)

    return out_path


def main() -> None:
    ap = argparse.ArgumentParser()

    ap.add_argument(
        "--out",
        default=os.path.join(INPUT_DIR, "scenario_test.yaml"),
    )
    ap.add_argument("--id", default="scenario_test")
    ap.add_argument("--until", type=float, default=100.0)
    ap.add_argument("--dt", type=float, default=1.0)

    ap.add_argument("--inner_roll_length_slots", type=int, default=1)
    ap.add_argument("--folder_interval", type=float, default=1.0)
    ap.add_argument("--pickup_position", type=int, default=10)
    ap.add_argument("--n_paths", type=int, default=1)
    ap.add_argument("--n_convs", type=int, default=2)
    ap.add_argument("--drop", nargs="*", type=int, default=[5])

    # NEW: out_path_count (outer_2 split count + final batch count)
    ap.add_argument("--out_paths", type=int, default=1)

    args = ap.parse_args()

    out_path = build_full_yaml(
        scenario_id=args.id,
        until=args.until,
        dt=args.dt,
        inner_roll_length_slots=args.inner_roll_length_slots,
        folder_interval=args.folder_interval,
        pickup_position=args.pickup_position,
        n_paths=args.n_paths,
        rack_drop_positions=tuple(args.drop),
        n_convs_per_path=args.n_convs,
        out_path_count=args.out_paths,   # NEW
        out_path=args.out,
    )
    print(f"Wrote: {out_path}")


if __name__ == "__main__":
    main()

import os
import re

import graphviz
import plotly.express as px
import plotly.graph_objects as go
from typing import List, Any
import pandas as pd
import streamlit as st
import time
from pathlib import Path
import shutil
import json

import yaml

from weijia_sim.common.data_config import SimManagerConfig
from weijia_sim.common.paths import WEIJIA_BASE_DIR
from weijia_sim.ui_factory.pages.app_generate_scenario import save_path


# ==========================================
# 全局路径配置
# ==========================================
# 设定默认保存和读取路径
INPUT_DIR = Path(WEIJIA_BASE_DIR) / "input"
DEFAULT_SAVE_DIR = str(INPUT_DIR)

# 仿真引擎当前使用的输出目录（保持和引擎现有逻辑一致）
OUTPUT_DIR = Path(WEIJIA_BASE_DIR) / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

# 中转站目录：每个场景跑完后，把 OUTPUT_DIR 的内容拷贝到这里
# 目录结构：out_1/<scenario_name>/...
ARCHIVE_ROOT = Path(WEIJIA_BASE_DIR) / "out_1"
ARCHIVE_ROOT.mkdir(exist_ok=True)

# Generator 生成 JSON 的目录（与仿真运行 Tab 中的 scan_path 一致）
INPUT_DIR = Path(save_path)

# ==========================================
# 2. 核心生成逻辑 (YAML Generator)
# ==========================================

def gen_meta_block(scenario_id, description, until, dt, event_csv=None):
    yaml_str = f"""meta:
  id: {scenario_id}
  description: {description}
  sim_time:
    until: {until}
    dt: {dt}
  log_option:
    enable_console: false
    enable_file: false
"""
    # 永远写 event_source，只是 file 不同
    yaml_str += "event_source:\n"
    if event_csv :
        yaml_str += f"  file: {event_csv}\n"
    else:
        yaml_str += "  file: None\n"  # 这里是占位，将来你手动改成某个 csv 即可

    return yaml_str


def gen_knife_end_device(knife_id,  n_paths, action, hook_port):
    # 修改：Hook ID 统一改为 i_{p}_1 格式 (第p排，第1个)
    hook_ids = [f"i_{p}_2" for p in range(1, n_paths + 1)]
    return f"""  {knife_id}:
    type: end_device
    params:
      end_type: KnifeEnd
      hook_device_ids: {hook_ids}
      action: {action}
      hook_port: {hook_port}
"""


def gen_small_pack_devices(base_id: str, n_paths: int, n_convs: int,
                           action: str, hook_port: str) -> str:
    """
    批量生成“小包机”设备，每条 inner path 一个：
      - 设备 id：{base_id}_{p}，比如 small_pack_1, small_pack_2, ...
      - 每个小包机挂在该 path 的最后一段传送带 i_{p}_{n_convs} 后面
    """
    lines = []

    for p in range(1, n_paths + 1):
        dev_id = f"{base_id}_{p}"          # e.g. small_pack_1
        hook_id = f"i_{p}_{n_convs}"       # e.g. i_1_3 （最后一段传送带）

        lines.append(
            f"""  {dev_id}:
    type: end_device
    params:
      end_type: PackageEnd
      hook_device_ids: ["{hook_id}"]
      action: {action}
      hook_port: {hook_port}
"""
        )

    return "".join(lines)


def gen_base_devices_block(
        outer1_id, inner1_id, outer2_id, folder_id, folder_interval,
        o1_total, o1_init, o1_cap, o1_min,
        i1_total, i1_roll, i1_rotate,
        batch_capacity, final_capacity,
        o2_total, o2_init, o2_cap, o2_min,
        n_paths, out_path_count
):
    lines = ["devices:\n"]
    lines.append(f"""  {outer1_id}:
    type: outer_rack
    params: {{ total_slots: {o1_total}, init_upper: {o1_init}, upper_cap: {o1_cap}, upper_min: {o1_min}, explode_rows: true }}
""")
    lines.append(f"""  {inner1_id}:
    type: inner_rack
    params: {{ total_slots: {i1_total}, rotate_interval: {i1_rotate}, roll_length_slots: {i1_roll}, init_filled_slots: [0,1,2,3,4] }}
""")
    lines.append(f"""  {outer2_id}:
    type: storage_rack
    params: {{ total_slots: {o2_total}, init_upper: {o2_init}, upper_cap: {o2_cap}, upper_min: {o2_min}, batch_size: {batch_capacity} }}
""")
    lines.append(f"""  {folder_id}:
    type: folder_machine
    params: {{ target_rack_id: {outer1_id}, interval: {folder_interval}, start_index: 0 }}
""")

    # 修改：中间 Batch 命名为 b_{i}
    for i in range(1, n_paths + 1):
        lines.append(f"""  b_{i}:\n    type: batch\n    params: {{ capacity: {batch_capacity} }}\n""")

    # 修改：终点 Batch 命名为 f_{i}
    for i in range(1, out_path_count + 1):
        lines.append(f"""  f_{i}:\n    type: batch\n    params: {{ capacity: {final_capacity} }}\n""")

    return "".join(lines)


def gen_conveyors(n_paths, n_convs, first_conv_n_slots, inner_conv_slots, out_conv_slots, conv_interval,
                  out_path_count):
    lines = ["  # ---- Inner Conveyors (i_row_col) ----\n"]
    for p in range(1, n_paths + 1):
        # 修改：第一段传送带命名为 i_{p}_1
        lines.append(
            f"""  i_{p}_1:\n    type: conveyor\n    params: {{ n_slots: {first_conv_n_slots}, interval: {conv_interval} }}\n""")

        # 修改：后续传送带命名为 i_{p}_{i}
        # ====== 这里修改：第2段也使用 first_conv_n_slots，其余使用 inner_conv_slots ======
        for i in range(2, n_convs + 1):
            if i == 2:
               lines.append(f"""  i_{p}_2:\n    type: conveyor\n    params: {{ n_slots: {first_conv_n_slots}, interval: {conv_interval} }}\n""")
            else:
                n_slots=inner_conv_slots
                lines.append(
                    f"""  i_{p}_{i}:\n    type: conveyor\n    params: {{ n_slots: {n_slots}, interval: {conv_interval}, init_filled_slots: [0,1,2,3,4,5] }}\n""")
        # ====== 修改结束 ======

    lines.append("  # ---- Outer 2 Split Conveyors (o_row_col) ----\n")
    for k in range(1, out_path_count + 1):
        # 修改：连接 Outer2 的传送带命名为 o_{k}_1
        lines.append(
            f"""  o_{k}_1:\n    type: conveyor\n    params: {{ n_slots: {out_conv_slots}, interval: {conv_interval} }}\n""")

    return "".join(lines)


def gen_links(outer1_id, inner1_id, outer2_id, folder_id, pickup_pos, rack_drops, n_convs_per_path, out_path_count):
    n_paths = len(rack_drops)
    lines = ["links:\n"]
    lines.append(f"  - {{ from: {folder_id}, to: {outer1_id} }}\n")
    lines.append(f"  - {{ from: {outer1_id}, to: {inner1_id}, params: {{ pickup_position: {pickup_pos} }} }}\n")

    # 1. Inner Rack -> Inner Conveyor First (i_p_1)
    for p, drop in enumerate(rack_drops, start=1):
        lines.append(f"  - {{ from: {inner1_id}, to: i_{p}_1, params: {{ rack_drop_pos: {drop} }} }}\n")

    # 2. Inner Conveyor Chain -> Batch (b_p)
    for p in range(1, n_paths + 1):
        if n_convs_per_path == 1:
            # 如果只有一段，直接连 b_{p}
            lines.append(f"  - {{ from: i_{p}_1, to: b_{p} }}\n")
        else:
            # 连第一段到第二段
            lines.append(f"  - {{ from: i_{p}_1, to: i_{p}_2 }}\n")
            # 连中间段
            for i in range(2, n_convs_per_path):
                lines.append(f"  - {{ from: i_{p}_{i}, to: i_{p}_{i + 1} }}\n")
            # 连最后一段到 b_{p}
            lines.append(f"  - {{ from: i_{p}_{n_convs_per_path}, to: b_{p} }}\n")

    # 3. Batch (b_p) -> Outer 2 Rack
    for p in range(1, n_paths + 1):
        lines.append(f"  - {{ from: b_{p}, to: {outer2_id} }}\n")

    # 4. Outer 2 Rack -> Outer Conveyor (o_k_1)
    for k in range(1, out_path_count + 1):
        lines.append(f"  - {{ from: {outer2_id}, to: o_{k}_1 }}\n")

    # 5. Outer Conveyor (o_k_1) -> Final Batch (f_k)
    for k in range(1, out_path_count + 1):
        lines.append(f"  - {{ from: o_{k}_1, to: f_{k} }}\n")

    return "".join(lines)


# ==========================================
# 3. 转换逻辑核心区 (Compiler)
# ==========================================
def _as_dict(x: Any) -> dict:
    return x if isinstance(x, dict) else {}


def _as_list(x: Any) -> list:
    return x if isinstance(x, list) else []


def _deepcopy_jsonable(x: Any) -> Any:
    return json.loads(json.dumps(x, ensure_ascii=False))


def _must(params: dict, key: str):
    if key not in params:
        raise ValueError(f"Missing required param '{key}'")
    return params[key]


def compile_devices(devices: dict):
    outer_rack, inner_rack, storage_rack, conveyors = [], [], [], []
    end_devices, batch_devices, folder_machine = [], [], []

    for dev_id, spec in devices.items():
        spec = _as_dict(spec)
        dtype = str(spec.get("type", "")).strip()
        params = _deepcopy_jsonable(_as_dict(spec.get("params")))

        if dtype == "outer_rack":
            outer_rack.append({
                "id": dev_id, "total_slots": int(_must(params, "total_slots")),
                "init_upper": int(params.get("init_upper", params.get("upper_init", 0))),
                "upper_cap": int(_must(params, "upper_cap")),
                "upper_min": int(_must(params, "upper_min")),
                **({"params": {k: v for k, v in params.items()
                               if k not in ("total_slots", "init_upper", "upper_init", "upper_cap", "upper_min")}}
                   if any(k not in ("total_slots", "init_upper", "upper_init", "upper_cap", "upper_min")
                          for k in params.keys()) else {}),
            })
        elif dtype in ("rotating_rack", "inner_rack"):
            inner_rack.append({
                "id": dev_id, "total_slots": int(_must(params, "total_slots")),
                "rotate_interval": float(params.get("rotate_interval", params.get("interval", 1.0))),
                **({"params": {k: v for k, v in params.items()
                               if k not in ("total_slots", "rotate_interval", "interval")}}
                   if any(k not in ("total_slots", "rotate_interval", "interval")
                          for k in params.keys()) else {}),
            })
        elif dtype == "storage_rack":
            storage_rack.append({
                "id": dev_id, "total_slots": int(_must(params, "total_slots")),
                "init_upper": int(params.get("init_upper", params.get("upper_init", 0))),
                "upper_cap": int(params.get("upper_cap", params.get("total_slots"))),
                "upper_min": int(params.get("upper_min", 0)),
                **({"params": {k: v for k, v in params.items()
                               if k not in ("total_slots", "init_upper", "upper_init", "upper_cap", "upper_min")}}
                   if any(k not in ("total_slots", "init_upper", "upper_init", "upper_cap", "upper_min")
                          for k in params.keys()) else {}),
            })

        elif dtype == "conveyor":
            conveyors.append({
                "id": dev_id, "n_slots": int(_must(params, "n_slots")),
                "interval": float(params.get("interval", params.get("dt", 1.0))),
                **({"params": {k: v for k, v in params.items()
                               if k not in ("n_slots", "interval", "dt")}}
                   if any(k not in ("n_slots", "interval", "dt") for k in params.keys()) else {}),
            })

        elif dtype in ("batch", "batchputgetdevice"):
            cap = params.get("capacity", params.get("batch_size"))
            batch_devices.append({"id": dev_id, "capacity": int(cap) if cap is not None else 100})

        elif dtype in ("end_device",):

            end_type = str(params.pop("end_type", "KnifeEnd"))
            hook_ids = params.pop("hook_device_ids", [])
            if not isinstance(hook_ids, list):
                hook_ids = [hook_ids]
            params.setdefault("hook_port", "drop")
            end_devices.append({
                "id": dev_id,
                "type": end_type,  # KnifeEnd / SmallPack
                "hook_device_ids": hook_ids,
                "params": params,  # 里面是 action / hook_port / 自定义参数
            })

        elif dtype in ("folder_machine",):
            folder_machine.append({
                "id": dev_id,
                "interval": float(params.get("interval", 0.0)),
                "start_index": int(params.get("start_index", 0)),
                **({"params": {k: v for k, v in params.items()
                               if k not in ("interval", "start_index")}}
                   if any(k not in ("interval", "start_index") for k in params.keys()) else {}),
            })
    return outer_rack, inner_rack, storage_rack, conveyors, end_devices, batch_devices, folder_machine


def compile_links(links: list[dict]):
    out: list[dict] = []
    for lk in links:
        lk = _as_dict(lk)
        if not lk:
            continue
        fr = str(lk.get("from", lk.get("from_id", ""))).strip()
        to = str(lk.get("to", lk.get("to_id", ""))).strip()
        if not fr or not to:
            continue
        rec = {
            "from_id": fr,
            "from_port": str(lk.get("from_port", "drop")),
            "to_id": to,
            "to_port": str(lk.get("to_port", "upstream"))
        }
        if "params" in lk:
            rec["params"] = _deepcopy_jsonable(_as_dict(lk.get("params")))
        if "break_windows" in lk:
            rec["break_windows"] = _deepcopy_jsonable(_as_list(lk.get("break_windows")))
        out.append(rec)
    return out


def compile_yaml_obj_to_scenario_dict(root: dict) -> dict[str, Any]:
    root = _as_dict(root)
    devices = _as_dict(root.get("devices"))
    links = _as_list(root.get("links"))
    outer_rack, inner_rack, storage_rack, conveyors, end_devices, batch_devices, folder_machine = compile_devices(
        devices)

    scenario: dict[str, Any] = {}

    # 1. Meta
    if "meta" in root:
        scenario["meta"] = _deepcopy_jsonable(root["meta"])

    # 2. Event Source (紧跟在 meta 后面)
    if "event_source" in root:
        scenario["event_source"] = _deepcopy_jsonable(root["event_source"])

    # 3. Devices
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
    if folder_machine:
        scenario["folder_machine"] = folder_machine

    # 4. Links
    scenario["links"] = compile_links(links)
    return scenario


def dump_scenario_json(scenario: dict[str, Any], *, indent: int = 2) -> str:
    json_str = json.dumps(scenario, indent=indent, ensure_ascii=False)
    pattern = re.compile(r'\[\s*([-\d\.,\s]+?)\s*\]')

    def collapse_array(match):
        return "[" + ", ".join([s.strip() for s in match.group(1).split(',') if s.strip()]) + "]"

    return pattern.sub(collapse_array, json_str)


def draw_topology(n_paths, n_convs, out_paths):
    dot = graphviz.Digraph(comment='Topology')
    dot.attr(rankdir='LR', size='12,6')
    dot.node('F', 'Folder')
    dot.node('O1', 'Outer 1')
    dot.node('I1', 'Inner 1')
    dot.node('O2', 'Outer 2')
    dot.edge('F', 'O1')
    dot.edge('O1', 'I1')

    with dot.subgraph(name='cluster_inner') as c:
        c.attr(label=f'Parallel Processing ({n_paths} paths)')
        c.attr(style='dashed')
        for p in range(1, n_paths + 1):
            # 新命名: i_{p}_1
            start = f'i_{p}_1'
            end = f'i_{p}_{n_convs}'
            batch = f'b_{p}'  # 新命名: b_{p}

            c.node(start, f'i_{p}_1')
            c.node(batch, f'b_{p}', shape='box')

            if n_convs > 1:
                c.node(end, f'i_{p}_{n_convs}')
                c.edge(start, end, style='dotted', label=f'x{n_convs}' if n_convs > 2 else '')
                c.edge(end, batch)
            else:
                c.edge(start, batch)
            dot.edge('I1', start)
            dot.edge(batch, 'O2')

    with dot.subgraph(name='cluster_out') as c:
        c.attr(label=f'Output Split ({out_paths})')
        for k in range(1, out_paths + 1):
            cv = f'o_{k}_1'  # 新命名: o_{k}_1
            fn = f'f_{k}'  # 新命名: f_{k}
            c.node(cv, f'o_{k}_1')
            c.node(fn, f'f_{k}', shape='box')
            c.edge(cv, fn)
            dot.edge('O2', cv)

    return dot


# ==========================================
# 额外：构造 description 的函数（只在 YAML→JSON 时用）
# ==========================================
def build_description_for_scenario(n_paths: int, n_convs: int, out_paths: int) -> str:
    """
    在 YAML -> JSON 时自动生成一个简单的描述，覆盖 meta.description。
    不改 UI，只用当前页面的 n_paths / n_convs / out_paths。
    """
    return (
        f"inner split ({n_paths} paths, {n_convs} conveyors each) -> "
        f"batch merge -> outer_2 split ({out_paths} paths)"
    )
# ========= helpers =========
def _load_csv(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)

    # 兼容列名
    if "time" not in df.columns:
        for cand in ["simtime", "timestamp", "t"]:
            if cand in df.columns:
                df = df.rename(columns={cand: "time"})
                break

    if "fill_ratio" not in df.columns:
        for cand in ["ratio", "full_ratio", "fill", "fillRate"]:
            if cand in df.columns:
                df = df.rename(columns={cand: "fill_ratio"})
                break

    return df


def _paginate_df(df: pd.DataFrame, page: int, page_size: int) -> pd.DataFrame:
    if df.empty:
        return df
    page = max(1, int(page))
    page_size = max(1, int(page_size))
    start = (page - 1) * page_size
    end = start + page_size
    return df.iloc[start:end]


def _dedup_monitor_rows(df: pd.DataFrame) -> pd.DataFrame:
    """
    去重策略（业务语义）：
    认为以下字段完全相同 => 重复事件
    """
    preferred_keys = [
        "time",
        "action",
        "upper_level",
        "upper_cap",
        "fill_ratio",
        "status",
    ]
    keys = [c for c in preferred_keys if c in df.columns]
    if not keys:
        return df
    return df.drop_duplicates(subset=keys, keep="first")


def _clear_dir(dir_path: Path) -> None:
    """
    清空目录下的所有内容（文件 + 子文件夹），但保留这个目录本身。
    每次跑一个新场景之前，把 OUTPUT_DIR 清空，避免不同场景的输出混在一起。
    """
    if not dir_path.exists():
        return

    for child in dir_path.iterdir():
        try:
            if child.is_file():
                child.unlink()
            else:
                shutil.rmtree(child)
        except Exception as e:
            # 这里只做简单提示，不要直接让程序崩掉
            st.warning(f"清空目录时出错: {child} -> {e}")


def _archive_output_for_scenario(base_output_dir: Path, archive_root: Path, scenario_name: str) -> None:
    """
    将 base_output_dir 下当前所有文件复制到 archive_root/scenario_name/ 目录，
    相当于给这个场景做一次“快照”。

    目录结构按相对路径保持不变：
        output/a/b.csv  ->  out_1/<scenario_name>/a/b.csv

    如果 archive_root/<scenario_name>/ 已存在，会先删除再重建。
    """
    if not base_output_dir.exists():
        st.warning(f"输出目录不存在，无法归档: {base_output_dir}")
        return

    scenario_dir = archive_root / scenario_name

    # 如果希望每次覆盖同名场景的旧结果，这里先删掉旧目录
    if scenario_dir.exists():
        shutil.rmtree(scenario_dir)

    for path in base_output_dir.rglob("*"):
        if path.is_file():
            rel = path.relative_to(base_output_dir)  # 相对于 output 的相对路径
            dst_path = scenario_dir / rel
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dst_path)

def _value_at_time(df: pd.DataFrame, t: float):
    """
    返回最接近 t 的 (actual_time, fill_ratio)
    """
    if df.empty:
        return None, None

    idx = (df["time"] - t).abs().idxmin()
    row = df.loc[idx]
    return float(row["time"]), float(row["fill_ratio"])


def _load_sim_manager():
    """
    加载 SimManager。由于环境已配置好 WEIJIA_BASE_DIR，直接标准导入即可。
    """
    try:
        from weijia_sim.common.config_loader import load_scenario
        from weijia_sim.sim_factory.logger import get_logger
        from weijia_sim.sim_factory.sim_manager import SimManager
        return SimManager, load_scenario, get_logger
    except ImportError as e:
        st.error(f"❌ 无法导入仿真模块: {e}")
        return None, None, None


# ========= UI =========
tab_gen ,= st.tabs(["🏭 场景生成 (Generator)"])

# ==========================================
# 场景生成
# ==========================================
with tab_gen:
    # ===========================
    # 左侧：参数配置（Sidebar）
    # ===========================
    with st.sidebar:
        st.header("⚙️ 场景参数配置")
        with st.expander("0. 全局设置 (Meta)", expanded=False):
            file_name = st.text_input("文件名", "scenario test")
            scenario_id = st.text_input("ID", "scenario_test")
            until_time = st.number_input("Sim Time", 100.0)
            dt_time = st.number_input("dt", 1.0)

            # 扫描 INPUT_DIR 下 CSV 文件，供 event_source 选择
            try:
                if not INPUT_DIR.exists():
                    os.makedirs(INPUT_DIR, exist_ok=True)
                csv_files = [f.name for f in INPUT_DIR.glob("*.csv")]
                if not csv_files:
                    csv_options = ["None"]
                else:
                    csv_options = ["None"] + sorted(csv_files)
            except Exception as e:
                csv_options = ["None"]
                st.error(f"Scan csv error: {e}")

            event_csv = st.selectbox("Event Source (CSV)", options=csv_options, index=0)

        with st.expander("1. Folder (入口)", expanded=False):
            folder_int = st.number_input("产生间隔", value=1.0)
        with st.expander("2. Outer 1 (上游料架)", expanded=True):
            o1_total = st.number_input("Outer1: 总槽位数", value=15)
            o1_init = st.number_input("Outer1: 初始数量", value=9)
            o1_cap = st.number_input("Outer1: 最大容量", value=13)
            o1_min = st.number_input("Outer1: 最小数量", value=1)
            pickup_pos = st.number_input("Outer1 -> Inner1 抓取位置", value=10)
        with st.expander("3. Inner 1 (分流料架)", expanded=True):
            i1_total = st.number_input("Inner1: 总槽位数", value=12)
            i1_roll = st.number_input("Inner1: 卷长", value=1)
            i1_rotate = st.number_input("Inner1: 旋转间隔", value=1.0)
            knife_action = st.selectbox("Knife 动作", ["cut", "pass"], index=0)
        with st.expander("4. Conveyors (传送带)", expanded=False):
            conv_interval = st.number_input("传送带: 速度/间隔", value=1.0)
            inner_conv_len = st.number_input("Inner Path 传送带长度", value=20)
            outer_conv_len = st.number_input("Outer2 Split 传送带长度", value=9)
        with st.expander("5. Batch Devices", expanded=False):
            # ====== 这里修改：中间 Batch 容量 自动等于 Inner 卷长 ======
            batch_cap = int(i1_roll)
            st.text(f"中间 Batch 容量 (Batch Capacity) = {batch_cap} （自动等于 Inner 卷长）")
            # ====== 修改结束 ======
            final_cap = st.number_input("Final Batch 容量", value=500)
        with st.expander("6. Outer 2 (下游缓存)", expanded=True):
            o2_total = st.number_input("Outer2: 总槽位数", value=20)
            o2_init = st.number_input("Outer2: 初始数量", value=10)
            o2_cap = st.number_input("Outer2: 最大容量", value=15)
            o2_min = st.number_input("Outer2: 最小数量", value=1)

        st.markdown("---")
        st.markdown("**💾 保存路径:**")
        save_path = st.text_input("目标文件夹", DEFAULT_SAVE_DIR)

    # ===========================
    # 右侧：主工作区
    # ===========================
    st.subheader("🔗 链路结构与拓扑 (Topology)")
    col_struct_1, col_struct_2, col_struct_3 = st.columns(3)
    with col_struct_1:
        drops_str = st.text_input("Rack Drop Positions (逗号分隔)", "8, 7, 6, 5")
        try:
            drop_list = [int(x.strip()) for x in drops_str.split(",") if x.strip()]
            n_paths = len(drop_list)
            st.caption(f"路径数: {n_paths}")
        except Exception:
            n_paths = 1
            drop_list = [5]
            st.error("格式错误")
    with col_struct_2:
        n_convs = st.number_input("单路 Conveyor 数量", min_value=1, value=3)
    with col_struct_3:
        out_paths = st.number_input("Outer 2 分流数量", min_value=1, value=4)

    try:
        st.graphviz_chart(draw_topology(n_paths, n_convs, out_paths), use_container_width=True)
    except Exception:
        st.warning("Graphviz 未安装")

    st.divider()

    # 初始化 State
    if 'generated_yaml' not in st.session_state:
        st.session_state['generated_yaml'] = None
    if 'generated_json' not in st.session_state:
        st.session_state['generated_json'] = None

    # 当前保存目录对象 + 预扫描 YAML
    current_dir = Path(save_path) if save_path else Path(DEFAULT_SAVE_DIR)
    yaml_files = []
    if current_dir.exists():
        yaml_files = sorted(current_dir.glob("*.yaml"))

    # ===========================
    # 步骤 1：生成 YAML 并保存
    # ===========================
    st.markdown("### ① 生成 YAML 并保存到磁盘")

    step1_col1, step1_col2 = st.columns([1, 3])
    with step1_col1:
        if st.button("🚀 生成 YAML 并保存", type="primary", use_container_width=True, key="btn_gen_yaml_save"):
            try:
                yaml_str = gen_meta_block(
                    scenario_id,
                    "Streamlit Generated",
                    until_time,
                    dt_time,
                    event_csv=event_csv
                )
                yaml_str += gen_base_devices_block(
                    "outer_1", "inner_1", "outer_2", "folder_1", folder_int,
                    o1_total, o1_init, o1_cap, o1_min,
                    i1_total, i1_roll, i1_rotate,
                    batch_cap, final_cap,
                    o2_total, o2_init, o2_cap, o2_min,
                    n_paths, out_paths
                )
                yaml_str += gen_knife_end_device("k_1",  n_paths, knife_action, "drop")

                yaml_str += gen_small_pack_devices(
                    base_id="p",  # 设备前缀 p_1, p_2, ...
                    n_paths=n_paths,
                    n_convs=n_convs,  # 单路 conveyor 数量，最后一段就是 i_{p}_{n_convs}
                    action="pack",  # 随便起名，和你内核协议保持一致
                    hook_port="drop"  # 一般也是 drop / exit 之类
                )
                yaml_str += gen_conveyors(
                    n_paths, n_convs,
                    i1_roll, inner_conv_len, outer_conv_len,
                    conv_interval, out_paths
                )
                yaml_str += "\n" + gen_links(
                    "outer_1", "inner_1", "outer_2", "folder_1",
                    pickup_pos, tuple(drop_list), n_convs, out_paths
                )

                # 保存到 Session，方便预览
                st.session_state['generated_yaml'] = yaml_str
                st.session_state['generated_json'] = None

                # 写入磁盘
                current_dir.mkdir(parents=True, exist_ok=True)
                yaml_path = current_dir / f"{file_name}.yaml"
                with open(yaml_path, "w", encoding="utf-8") as f:
                    f.write(yaml_str)

                st.success(f"YAML 已生成并保存到:\n{yaml_path}")

            except Exception as e:
                st.error(f"生成或保存 YAML 失败: {e}")

    with step1_col2:
        st.caption("说明：此步骤会根据左侧参数生成 YAML，并直接写入上方指定的目标文件夹。")

    st.markdown("---")

    # ===========================
    # 步骤 2：从磁盘选择 YAML → 转 JSON 并保存
    # ===========================
    st.markdown("### ② 从 YAML 生成 JSON 并保存")

    if not current_dir.exists():
        st.error(f"当前保存目录不存在: {current_dir}")
    elif not yaml_files:
        st.info(f"目录 {current_dir} 中暂无 .yaml 文件，请先执行步骤 ① 生成。")
    else:
        step2_col1, step2_col2 = st.columns([3, 1])
        with step2_col1:
            selected_yaml = st.selectbox(
                "选择 YAML 文件进行转换",
                options=yaml_files,
                format_func=lambda p: p.name,
                key="yaml_select_for_json"
            )
        with step2_col2:
            if st.button("🔄 转换为 JSON 并保存", use_container_width=True, key="btn_yaml_to_json"):
                try:
                    # 读取选中的 YAML 文件
                    with open(selected_yaml, "r", encoding="utf-8") as f:
                        yaml_text = f.read()

                    raw_yaml_obj = yaml.safe_load(yaml_text)

                    # ✅ 在这里覆盖 meta.description，不改页面 UI
                    try:
                        desc = build_description_for_scenario(
                            n_paths=int(n_paths),
                            n_convs=int(n_convs),
                            out_paths=int(out_paths),
                        )
                        if isinstance(raw_yaml_obj, dict):
                            meta = _as_dict(raw_yaml_obj.get("meta", {}))
                            meta["description"] = desc
                            raw_yaml_obj["meta"] = meta
                    except Exception:
                        # 出问题就静默跳过，保持原始 description
                        pass

                    compiled_scenario = compile_yaml_obj_to_scenario_dict(raw_yaml_obj)
                    json_str = dump_scenario_json(compiled_scenario, indent=2)

                    # 更新 Session 里的预览内容
                    st.session_state['generated_yaml'] = yaml_text
                    st.session_state['generated_json'] = json_str

                    # 保存 JSON 到同目录，同名 .json
                    json_path = selected_yaml.with_suffix(".json")
                    with open(json_path, "w", encoding="utf-8") as f:
                        f.write(json_str)

                    st.success(f"JSON 已生成并保存到:\n{json_path}")

                except Exception as e:
                    st.error(f"转换 YAML → JSON 失败: {e}")

    st.markdown("---")

    # ===========================
    # 步骤 3：预览（从磁盘选择，跟当前执行无强绑定）
    # ===========================
    st.markdown("### ③ 预览 YAML / JSON（从磁盘选择文件）")

    # 从当前目录扫描 yaml / json 文件
    if current_dir.exists():
        yaml_files_all = sorted(current_dir.glob("*.yaml"))
        json_files_all = sorted(current_dir.glob("*.json"))
    else:
        yaml_files_all = []
        json_files_all = []

    preview_col1, preview_col2 = st.columns(2)

    # ---- YAML 预览 ----
    with preview_col1:
        with st.expander("📄 YAML 文件预览（点击展开）", expanded=False):
            if not current_dir.exists():
                st.caption(f"当前保存目录不存在：{current_dir}")
            elif not yaml_files_all:
                st.caption(f"目录 {current_dir} 中暂无 .yaml 文件。")
            else:
                yaml_to_preview = st.selectbox(
                    "选择一个 YAML 文件进行预览",
                    options=yaml_files_all,
                    format_func=lambda p: p.name,
                    key="yaml_preview_select"
                )
                if yaml_to_preview:
                    try:
                        with open(yaml_to_preview, "r", encoding="utf-8") as f:
                            yaml_text = f.read()
                        st.code(yaml_text, language="yaml", line_numbers=True)
                    except Exception as e:
                        st.error(f"读取 YAML 失败：{e}")

    # ---- JSON 预览 ----
    with preview_col2:
        with st.expander("📋 JSON 文件预览（点击展开）", expanded=False):
            if not current_dir.exists():
                st.caption(f"当前保存目录不存在：{current_dir}")
            elif not json_files_all:
                st.caption(f"目录 {current_dir} 中暂无 .json 文件。")
            else:
                json_to_preview = st.selectbox(
                    "选择一个 JSON 文件进行预览",
                    options=json_files_all,
                    format_func=lambda p: p.name,
                    key="json_preview_select"
                )
                if json_to_preview:
                    try:
                        with open(json_to_preview, "r", encoding="utf-8") as f:
                            json_text = f.read()
                        st.code(json_text, language="json", line_numbers=True)
                    except Exception as e:
                        st.error(f"读取 JSON 失败：{e}")

# # ==========================================
# # 满仓监控 Tab：支持「选场景 → 选设备」和「两场景对比」
# # ==========================================
# with tab_Fill:
#     st.header("🏭 满仓监控（单场景 & 多场景对比）")
#
#     # 收集场景目录：来自 out_1 下的所有子目录
#     scenario_map: dict[str, Path] = {}
#
#     if ARCHIVE_ROOT.exists():
#         for d in sorted(ARCHIVE_ROOT.iterdir()):
#             if d.is_dir():
#                 scenario_map[d.name] = d
#
#     # 额外加一个“当前 output”选项（没有归档但刚跑完的结果）
#     current_output_has_files = any(OUTPUT_DIR.glob("monitor__*_fill_ratio.csv"))
#     if current_output_has_files:
#         scenario_map["[当前 output]"] = OUTPUT_DIR
#
#     if not scenario_map:
#         st.info(
#             "未在 out_1/ 或 output/ 下发现可用的监控文件。\n\n"
#             "请先在『仿真运行』中完成至少一次仿真。"
#         )
#         st.stop()
#
#     # 模式选择：单场景 / 两场景对比
#     mode = st.radio(
#         "选择查看模式",
#         options=["单场景查看", "多场景对比"],
#         horizontal=True,
#     )
#
#     # ----------------- 单场景查看 -----------------
#     if mode == "单场景查看":
#         scenario_label = st.selectbox(
#             "选择场景",
#             options=list(scenario_map.keys()),
#             format_func=lambda s: s,
#         )
#         base_dir = scenario_map[scenario_label]
#
#         csv_files = sorted(base_dir.glob("monitor__*_fill_ratio.csv"))
#         if not csv_files:
#             st.info(f"在场景目录 {base_dir} 下未找到 monitor__*_fill_ratio.csv")
#             st.stop()
#
#         # 默认优先 outer_1
#         default_idx = 0
#         for i, p in enumerate(csv_files):
#             if p.name == "monitor__outer_1_fill_ratio.csv":
#                 default_idx = i
#                 break
#
#         picked = st.selectbox(
#             f"选择监控 CSV（来自场景：{scenario_label}）",
#             options=csv_files,
#             index=default_idx,
#             format_func=lambda p: p.name,
#         )
#
#         # ---- load ----
#         try:
#             df_raw = _load_csv(picked)
#         except Exception as e:
#             st.error(f"读取失败：{picked.name}\n\n{e}")
#             st.stop()
#
#         need_cols = {"time", "action", "fill_ratio"}
#         missing = [c for c in need_cols if c not in df_raw.columns]
#         if missing:
#             st.error(f"CSV 缺少关键列：{missing}\n现有列：{list(df_raw.columns)}")
#             st.stop()
#
#         # ---- base normalize ----
#         df = df_raw.reset_index(drop=True)  # index = 事件序列
#
#         # ========= options =========
#         st.subheader("Options")
#
#         col_opt1, col_opt2 = st.columns([0.6, 0.4])
#
#         with col_opt1:
#             remove_dup = st.toggle(
#                 "Remove duplicate rows (business-level)",
#                 value=True,
#                 help=(
#                     "基于 time/action/upper_level/upper_cap/fill_ratio/status 去重。\n"
#                     "关闭后将显示完全原始的 append-only 日志。"
#                 ),
#             )
#
#         with col_opt2:
#             st.caption("排序（按 index / 事件序列）")
#             sort_asc = st.toggle("index asc", value=True)
#
#         # ---- optional dedup ----
#         before = len(df)
#         if remove_dup:
#             df = _dedup_monitor_rows(df)
#         after = len(df)
#
#         # ========= filters =========
#         st.subheader("Filters")
#
#         col1, col2 = st.columns([0.6, 0.4], gap="large")
#
#         with col1:
#             actions: List[str] = sorted(df["action"].dropna().astype(str).unique().tolist())
#             picked_actions = st.multiselect(
#                 "action (unique)",
#                 options=actions,
#                 default=actions,
#             )
#
#         with col2:
#             if "status" in df.columns:
#                 statuses = sorted(df["status"].dropna().astype(str).unique().tolist())
#                 picked_status = st.multiselect(
#                     "status",
#                     options=statuses,
#                     default=statuses,
#                 )
#             else:
#                 picked_status = None
#
#         # ---- apply filters ----
#         fdf = df.copy()
#         if picked_actions:
#             fdf = fdf[fdf["action"].astype(str).isin(set(picked_actions))]
#         if picked_status is not None:
#             fdf = fdf[fdf["status"].astype(str).isin(set(picked_status))]
#
#         # ---- sort by index (event order) ----
#         fdf = fdf.sort_index(ascending=sort_asc)
#
#         st.caption(
#             f"场景: {scenario_label} | 文件: {picked.name} | "
#             f"Rows shown: {len(fdf)} | raw: {len(df_raw)} | "
#             f"after_dedup: {after} | removed: {before - after if remove_dup else 0}"
#         )
#
#         # ========= plot =========
#         st.subheader("Plot: fill_ratio over time")
#
#         group_by_action = st.toggle(
#             "Show separate lines by action",
#             value=False,
#         )
#
#         if fdf.empty:
#             st.info("过滤后没有数据。")
#         else:
#             if group_by_action:
#                 pvt = (
#                     fdf[["time", "action", "fill_ratio"]]
#                     .assign(action=lambda x: x["action"].astype(str))
#                     .groupby(["time", "action"], as_index=False)["fill_ratio"]
#                     .mean()
#                     .pivot(index="time", columns="action", values="fill_ratio")
#                     .sort_index()
#                 )
#                 st.line_chart(pvt)
#             else:
#                 series = (
#                     fdf[["time", "fill_ratio"]]
#                     .groupby("time", as_index=True)["fill_ratio"]
#                     .mean()
#                     .sort_index()
#                 )
#                 st.line_chart(series)
#
#         st.subheader("📌 Snapshot @ fixed times")
#
#         t1, t2 = 100, 580
#
#         time_200, fr_200 = _value_at_time(fdf, t1)
#         time_260, fr_260 = _value_at_time(fdf, t2)
#
#         if fr_200 is None or fr_260 is None:
#             st.info("数据不足，无法计算 200 / 260 时刻的指标。")
#         else:
#             drop_rate = (fr_260 - fr_200)  * 100 / ((t2-t1)/60.0)  # 每个时间单位的 drop 百分比
#
#             c1, c2, c3 = st.columns(3)
#
#             c1.metric(
#                 label=f"Fill ratio @ {t1}",
#                 value=f"{fr_200:.3f}",
#                 delta=f"t={time_200:.1f}",
#             )
#
#             c2.metric(
#                 label=f"Fill ratio @ {t2}",
#                 value=f"{fr_260:.3f}",
#                 delta=f"t={time_260:.1f}",
#             )
#
#             c3.metric(
#                 label="Drop rate",
#                 value=f"{drop_rate:.2f}%",
#                 delta="per time unit",
#             )
#
#
#         # ========= table =========
#         st.subheader("Table")
#
#         c1, c2, c3 = st.columns([0.25, 0.25, 0.5], gap="large")
#
#         with c1:
#             page_size = st.number_input(
#                 "page size",
#                 min_value=10,
#                 max_value=5000,
#                 value=200,
#                 step=10,
#             )
#
#         with c2:
#             max_page = max(1, (len(fdf) + int(page_size) - 1) // int(page_size))
#             page = st.number_input(
#                 "page",
#                 min_value=1,
#                 max_value=max_page,
#                 value=1,
#                 step=1,
#             )
#
#         with c3:
#             st.caption("Download (filtered)")
#             st.download_button(
#                 label="Download CSV",
#                 data=fdf.to_csv(index=False).encode("utf-8"),
#                 file_name=f"filtered__{scenario_label}__{picked.name}",
#                 mime="text/csv",
#             )
#
#         show_df = _paginate_df(fdf, int(page), int(page_size))
#
#         front = [
#             c
#             for c in ["time", "action", "fill_ratio", "upper_level", "upper_cap", "status"]
#             if c in show_df.columns
#         ]
#         rest = [c for c in show_df.columns if c not in front]
#         show_df = show_df[front + rest]
#
#         st.dataframe(show_df, use_container_width=True, height=520)
#
#     # ----------------- 多场景对比 -----------------
#     else:
#         st.subheader("多场景对比：同一设备在多个场景下的 fill_ratio 曲线")
#
#         # 1. 选择要对比的场景（目录来自 scenario_map）
#         labels = list(scenario_map.keys())
#         picked_scenarios = st.multiselect(
#             "选择要对比的场景（至少两个）",
#             options=labels,
#             default=labels[:2] if len(labels) >= 2 else labels,
#         )
#
#         # 2. 用 JSON meta.id 作为“场景名”
#         #    scenario_id_map: folder_name -> meta.id（找不到就退回 folder_name）
#         scenario_id_map: dict[str, str] = {}
#
#         if picked_scenarios:
#             for folder_name in picked_scenarios:
#                 # 默认先用文件夹名兜底
#                 meta_id = folder_name
#                 json_path = None
#
#                 # 特殊情况：[当前 output] 通常没有对应 JSON，直接用名字即可
#                 if folder_name != "[当前 output]" and INPUT_DIR.exists():
#                     # 精确匹配：<folder>.json
#                     exact = list(INPUT_DIR.glob(f"{folder_name}.json"))
#                     if exact:
#                         json_path = exact[0]
#                     else:
#                         # 模糊匹配：文件名里包含 folder_name
#                         fuzzy = [p for p in INPUT_DIR.glob("*.json") if folder_name in p.stem]
#                         if fuzzy:
#                             json_path = fuzzy[0]
#
#                     if json_path is not None and json_path.exists():
#                         try:
#                             with open(json_path, "r", encoding="utf-8") as f:
#                                 cfg = json.load(f)
#                             meta_id = cfg.get("meta", {}).get("id", folder_name)
#                         except Exception:
#                             # 解析失败就用 folder_name
#                             meta_id = folder_name
#
#                 scenario_id_map[folder_name] = meta_id
#
#         # 展示选中的场景名（用 meta.id）
#         if picked_scenarios:
#             st.caption("选中场景（JSON meta.id）：")
#             for folder in picked_scenarios:
#                 scene_name = scenario_id_map.get(folder, folder)
#                 st.code(scene_name, language=None)
#
#         if len(picked_scenarios) < 2:
#             st.info("请至少选择两个场景进行对比。")
#             st.stop()
#
#         # 3. 图例名称（场景显示名）可编辑，默认 = meta.id
#         st.subheader("场景图例名称（可编辑）")
#         display_name_map: dict[str, str] = {}
#
#         with st.expander("展开编辑场景图例名称（可选）", expanded=False):
#             for folder in picked_scenarios:
#                 default_name = scenario_id_map.get(folder, folder)
#                 display_name = st.text_input(
#                     f"场景 {folder} 的图例名称",
#                     value=default_name,
#                     key=f"legend_name_{folder}",
#                     help="这里填写的名字会显示在图表图例、统计表和对比数据列名中。",
#                 )
#                 display_name_map[folder] = display_name
#
#         # 确保没有编辑时也有默认值（仍用 meta.id）
#         for folder in picked_scenarios:
#             display_name_map.setdefault(folder, scenario_id_map.get(folder, folder))
#
#         # 4. 场景目录映射（内部仍然用“文件夹名”作为 key）
#         scenario_dirs = {name: scenario_map[name] for name in picked_scenarios}
#
#         # 5. 找到所有场景共同拥有的监控 CSV（同一个设备）
#         file_sets: list[set[str]] = []
#         for name, d in scenario_dirs.items():
#             files = {p.name for p in d.glob("monitor__*_fill_ratio.csv")}
#             file_sets.append(files)
#
#         common_files = sorted(set.intersection(*file_sets)) if file_sets else []
#
#         if not common_files:
#             st.warning("所选场景之间不存在共同的监控文件，无法对比。")
#             st.stop()
#
#         device_file_name = st.selectbox(
#             "选择需要对比的设备监控（同名 CSV）",
#             options=common_files,
#         )
#
#         # 6. 全局 action / status 过滤配置
#         st.subheader("全局 Filters（对所有场景统一生效）")
#
#         all_actions: set[str] = set()
#         all_status: set[str] = set()
#         raw_map: dict[str, pd.DataFrame] = {}
#
#         for name, d in scenario_dirs.items():
#             df_raw = _load_csv(d / device_file_name)
#             raw_map[name] = df_raw
#
#             if "action" in df_raw.columns:
#                 all_actions.update(
#                     df_raw["action"].dropna().astype(str).unique().tolist()
#                 )
#             if "status" in df_raw.columns:
#                 all_status.update(
#                     df_raw["status"].dropna().astype(str).unique().tolist()
#                 )
#
#         all_actions = sorted(all_actions)
#         all_status = sorted(all_status)
#
#         col_f1, col_f2, col_f3 = st.columns([0.4, 0.4, 0.2])
#
#         with col_f1:
#             picked_actions_cmp = st.multiselect(
#                 "action（全局）",
#                 options=all_actions,
#                 default=all_actions,
#             )
#
#         with col_f2:
#             picked_status_cmp = st.multiselect(
#                 "status（全局）",
#                 options=all_status,
#                 default=all_status,
#             )
#
#         with col_f3:
#             remove_dup_cmp = st.toggle(
#                 "业务去重",
#                 value=True,
#             )
#
#         # 7. 按过滤规则生成每个场景的时间序列：series_map[folder] = Series(time -> fill_ratio)
#         series_map: dict[str, pd.Series] = {}
#
#         for name, df_raw in raw_map.items():
#             df = df_raw.copy()
#
#             if remove_dup_cmp:
#                 df = _dedup_monitor_rows(df)
#
#             if picked_actions_cmp:
#                 df = df[df["action"].astype(str).isin(set(picked_actions_cmp))]
#             if picked_status_cmp and "status" in df.columns:
#                 df = df[df["status"].astype(str).isin(set(picked_status_cmp))]
#
#             if df.empty:
#                 continue
#
#             s = (
#                 df[["time", "fill_ratio"]]
#                 .groupby("time", as_index=True)["fill_ratio"]
#                 .mean()
#                 .sort_index()
#             )
#             if not s.empty:
#                 # key 仍然用“内部场景名”（文件夹名），避免显示名重复导致丢线
#                 series_map[name] = s
#
#         if not series_map:
#             st.warning("筛选后全部为空，无可对比数据。")
#             st.stop()
#
#         # 8. 合并为宽表：index=time，列=内部场景名（文件夹名）
#         cmp_df = pd.DataFrame(series_map)
#
#         # -------------------------------------------------------
#         # 9. 标题（可编辑）
#         # -------------------------------------------------------
#         default_title = f"设备 {device_file_name} — 多场景曲线对比"
#
#         # 👇 这个输入框就是“编辑器”，用户修改这里的文字，图表标题会自动更新
#         title_str = st.text_input("图标题（可在下方编辑，回车生效）", value=default_title)
#
#         # -------------------------------------------------------
#         # 10. 用 Plotly 画折线图
#         # -------------------------------------------------------
#         plot_df = cmp_df.reset_index().rename(columns={"index": "time"})
#
#         long_df = plot_df.melt(
#             id_vars="time",
#             var_name="scenario_internal",
#             value_name="fill_ratio",
#         )
#
#         # 使用 display_name_map 作为最终图例名称
#         long_df["scenario"] = long_df["scenario_internal"].map(
#             lambda n: display_name_map.get(n, scenario_id_map.get(n, n))
#         )
#
#         fig = px.line(
#             long_df,
#             x="time",
#             y="fill_ratio",
#             color="scenario",
#             labels={
#                 "time": "仿真时间",
#                 "fill_ratio": "充满率",
#                 "scenario": "场景",
#             },
#         )
#
#         # ✅ 核心修改：将标题放入图表内部，并居中
#         fig.update_layout(
#             title={
#                 'text': title_str,  # 👈 绑定上面的输入框变量
#                 'x': 0.5,  # 水平居中 (0-1之间)
#                 'xanchor': 'center',  # 锚点居中
#                 'yanchor': 'top'
#             },
#             xaxis_title="仿真时间",
#             yaxis_title="充满率",
#             legend_title_text="场景",
#             dragmode="pan",
#             margin=dict(t=80),  # 增加顶部留白，避免标题遮挡
#         )
#
#         fig.update_xaxes(fixedrange=True)
#         fig.update_yaxes(fixedrange=True)
#
#         # 配置下载选项
#         st.plotly_chart(
#             fig,
#             use_container_width=True,
#             config={
#                 "scrollZoom": False,
#                 "displayModeBar": True,
#                 "toImageButtonOptions": {
#                     "format": "png",
#                     "filename": title_str,  # 下载的文件名也跟随标题自动变化
#                     "height": 600,
#                     "width": 1000,
#                     "scale": 2  # 提高分辨率
#                 },
#                 "modeBarButtonsToRemove": [
#                     "zoom", "zoomIn", "zoomOut", "autoScale",
#                     "resetScale2d", "zoom2d", "zoomIn2d", "zoomOut2d",
#                     "select2d", "lasso2d"
#                 ],
#             },
#         )
#
#         # 11. 首次满仓时间统计（fill_ratio ≥ 1）
#         st.subheader("首次满仓时间统计")
#
#         # ➕ 新增：是否显示小数点
#         show_decimal = st.toggle("显示小数点", value=True)
#
#         records = []
#         for name, s in series_map.items():
#             mask_full = s >= 1.0
#             if mask_full.any():
#                 first_t = s.index[mask_full][0]
#                 first_val = first_t
#             else:
#                 first_val = "无"
#
#             # ➕ 控制显示格式
#             if first_val != "无":
#                 first_val = float(first_val)
#                 if not show_decimal:
#                     # 不显示小数 → 取整
#                     first_val = int(round(first_val))
#
#             records.append(
#                 {
#                     "场景名": display_name_map.get(name, scenario_id_map.get(name, name)),
#                     "首次满仓时间": first_val,
#                 }
#             )
#
#         stat_df = pd.DataFrame(records)
#
#
#         # 排序："无" 放最后
#         def sort_key(v):
#             return float("inf") if v == "无" else v
#
#
#         stat_df = stat_df.sort_values(
#             by="首次满仓时间",
#             key=lambda col: col.map(sort_key),
#         )
#
#         st.dataframe(
#             stat_df,
#             use_container_width=True,
#             height=min(300, 60 + 30 * len(stat_df)),
#             hide_index=True  # 👈 加上这一行即可隐藏索引
#         )
#
#         st.subheader("📉 Drop rate (200 → 260)")
#
#         t1, t2 = 100, 580
#
#         drop_records = []
#
#         for name, s in series_map.items():
#             # s: Series(index=time, value=fill_ratio)
#             df_tmp = s.reset_index().rename(columns={"index": "time"})
#
#             time_200, fr_200 = _value_at_time(df_tmp, t1)
#             time_260, fr_260 = _value_at_time(df_tmp, t2)
#
#             if fr_200 is None or fr_260 is None:
#                 drop_rate = None
#             else:
#                 drop_rate = (fr_260 - fr_200) * 100 / ((t2-t1)/60.0)  # 与单场景一致
#
#             drop_records.append({
#                 "场景": display_name_map.get(name, scenario_id_map.get(name, name)),
#                 "fill@200": fr_200,
#                 "fill@260": fr_260,
#                 "drop_rate_200_260(%)": drop_rate,
#             })
#
#             drop_df = pd.DataFrame(drop_records)
#             st.dataframe(
#                 drop_df,
#                 use_container_width=True,
#                 hide_index=True,
#             )
#
#         # 12. 对比数据明细表（列名用“图例名称”，便于阅读）
#         st.subheader("对比数据")
#         cmp_df_display = cmp_df.rename(
#             columns={
#                 name: display_name_map.get(name, scenario_id_map.get(name, name))
#                 for name in cmp_df.columns
#             }
#         )
#         st.dataframe(
#             cmp_df_display.reset_index().rename(columns={"index": "time"}).head(300),
#             use_container_width=True,
#         )
#
# # ==========================================
# # 仿真运行 Tab（支持批量 & 归档）
# # ==========================================
# with tab_sim:
#     st.header("▶️ 仿真控制器（支持批量运行 & 输出归档）")
#
#     # 1. 扫描 JSON 配置文件目录（Generator 输出目录）
#     scan_path = Path(save_path)
#
#     if not scan_path.exists():
#         st.error(f"扫描路径不存在: {scan_path}。请确认 Generator 已生成 JSON，或路径配置正确。")
#     else:
#         json_files = sorted(scan_path.glob("*.json"))
#
#         if not json_files:
#             st.info(f"在 {scan_path} 未找到 .json 文件。请先在 Generator 中完成 YAML→JSON。")
#         else:
#             # 2. 多选场景（一次可以选多个一起跑）
#             col_sel1, col_sel2 = st.columns([3, 1])
#             with col_sel1:
#                 selected_json_files = st.multiselect(
#                     "选择一个或多个仿真配置文件 (.json) 进行批量仿真",
#                     options=json_files,
#                     default=[json_files[0]],
#                     format_func=lambda p: p.name,
#                 )
#
#             with col_sel2:
#                 st.caption("当前可用场景数量")
#                 st.metric(label="JSON 文件数", value=len(json_files))
#
#             # 3. 运行配置（对所有选中场景统一生效）
#             st.subheader("运行配置（对所有选中场景统一生效）")
#             col_run1, col_run2 = st.columns([1, 1])
#             with col_run1:
#                 override_until = st.number_input(
#                     "覆盖运行时间 (Until)",
#                     value=0.0,
#                     help=(
#                         "0 表示使用 JSON / 场景配置中的 until 时间；\n"
#                         "输入正数时，所有选中场景都按该时间运行。"
#                     ),
#                 )
#
#             # 4. 批量启动按钮
#             if st.button(
#                 "🔥 开始批量仿真 (Start Batch Simulation)",
#                 type="primary",
#                 use_container_width=True,
#             ):
#                 if not selected_json_files:
#                     st.warning("请至少选择一个 JSON 场景再开始仿真。")
#                 else:
#                     # 4.1 加载仿真引擎
#                     SimManager, load_scenario, get_logger = _load_sim_manager()
#
#                     if SimManager is None:
#                         st.error("❌ 无法加载 weijia_sim 仿真引擎。请确认代码目录结构正确。")
#                     else:
#                         total_start = time.time()
#                         results = []  # 记录每个场景的耗时信息
#
#                         # 确保目录存在
#                         OUTPUT_DIR.mkdir(exist_ok=True)
#                         ARCHIVE_ROOT.mkdir(exist_ok=True)
#
#                         n = len(selected_json_files)
#
#                         for idx, json_path in enumerate(selected_json_files, start=1):
#                             scenario_name = json_path.stem  # 去掉 .json 后缀
#
#                             try:
#                                 # 4.2 每个场景开始前，清空 output 目录，
#                                 #     防止不同场景输出混在一起
#                                 _clear_dir(OUTPUT_DIR)
#
#                                 with st.spinner(f"[{idx}/{n}] 正在加载并运行场景: {scenario_name} ..."):
#                                     # 加载场景配置与日志
#                                     scfg = load_scenario(scenario_name)
#                                     get_logger(filename=scenario_name)  # 初始化日志
#
#                                     # 针对本场景的 SimManagerConfig
#                                     manager = SimManager(scenario_cfg=scfg,)
#                                     st.text(f"场景 {scenario_name} 初始化完成，开始运行...")
#
#                                     t0 = time.time()
#
#                                     # 运行：如果 override_until > 0，则统一覆盖
#                                     if override_until > 0:
#                                         manager.run(until=float(override_until))
#                                     else:
#                                         manager.run()
#
#                                     t1 = time.time()
#                                     st.text(f'final sim time: {manager.env.now}')
#                                     # 保存仿真信息（按你原来的逻辑来）
#                                     _ = manager.save_info()
#
#                                     # 4.3 本场景仿真结束后，
#                                     #     把 output 目录完整拷贝到 out_1/场景名/
#                                     _archive_output_for_scenario(
#                                         base_output_dir=OUTPUT_DIR,
#                                         archive_root=ARCHIVE_ROOT,
#                                         scenario_name=scenario_name,
#                                     )
#
#                                     elapsed = t1 - t0
#                                     results.append(
#                                         {
#                                             "scenario": scenario_name,
#                                             "elapsed_s": elapsed,
#                                             "archive_dir": str(ARCHIVE_ROOT / scenario_name),
#                                         }
#                                     )
#
#                                     st.success(
#                                         f"✅ 场景 {scenario_name} 运行完成！"
#                                         f" 耗时: {elapsed:.2f} 秒，"
#                                         f"输出已归档到: out_1/{scenario_name}/"
#                                     )
#
#                             except Exception as e:
#                                 st.error(f"场景 {scenario_name} 仿真运行出错: {e}")
#                                 import traceback
#                                 st.code(traceback.format_exc())
#
#                         total_end = time.time()
#                         st.success(
#                             f"🎉 所有选中场景仿真结束！"
#                             f" 共 {len(results)}/{n} 个场景成功运行，"
#                             f"总耗时: {total_end - total_start:.2f} 秒"
#                         )
#
#                         if results:
#                             st.subheader("本次批量仿真结果概览")
#                             st.dataframe(
#                                 pd.DataFrame(results),
#                                 use_container_width=True,
#                             )




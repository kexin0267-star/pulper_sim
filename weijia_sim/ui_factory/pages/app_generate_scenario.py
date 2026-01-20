# '''
# 文件名称: app_generate_scenario.py
# 功能描述:
#     基于 Streamlit 的仿真场景生成与运行工具。
#     Updates:
#     - 支持 event_source (csv) 文件的选择与配置生成。
# '''
# import streamlit as st
# import graphviz
# import json
# import yaml  # pip install PyYAML
# import re
# import os
# import time
# from pathlib import Path
# from typing import Any
# import subprocess
# import sys
#
# from weijia_sim.common.data_config import SimManagerConfig
# from weijia_sim.common.paths import WEIJIA_BASE_DIR
#
# # 设定默认保存和读取路径
# INPUT_DIR = Path(WEIJIA_BASE_DIR) / "input"
# DEFAULT_SAVE_DIR = str(INPUT_DIR)
#
#
# # ==========================================
# # 1. 动态加载仿真引擎
# # ==========================================
# def _load_sim_manager():
#     """
#     加载 SimManager。由于环境已配置好 WEIJIA_BASE_DIR，直接标准导入即可。
#     """
#     try:
#         from weijia_sim.common.config_loader import load_scenario
#         from weijia_sim.sim_factory.logger import get_logger
#         from weijia_sim.sim_factory.sim_manager import SimManager
#         return SimManager, load_scenario, get_logger
#     except ImportError as e:
#         st.error(f"❌ 无法导入仿真模块: {e}")
#         return None, None, None
#
#
# # ==========================================
# # 2. 核心生成逻辑 (YAML Generator)
# # ==========================================
#
# def gen_meta_block(scenario_id, description, until, dt, event_csv=None):
#     yaml_str = f"""meta:
#   id: {scenario_id}
#   description: {description}
#   sim_time:
#     until: {until}
#     dt: {dt}
#   log_option:
#     enable_console: false
#     enable_file: false
# """
#     # 永远写 event_source，只是 file 不同
#     yaml_str += "event_source:\n"
#     if event_csv :
#         yaml_str += f"  file: {event_csv}\n"
#     else:
#         yaml_str += "  file: None\n"  # 这里是占位，将来你手动改成某个 csv 即可
#
#     return yaml_str
#
#
#
# def gen_knife_end_device(knife_id,  n_paths, action, hook_port):
#     # 修改：Hook ID 统一改为 i_{p}_1 格式 (第p排，第1个)
#     hook_ids = [f"i_{p}_2" for p in range(1, n_paths + 1)]
#     return f"""  {knife_id}:
#     type: end_device
#     params:
#       end_type: KnifeEnd
#       hook_device_ids: {hook_ids}
#       action: {action}
#       hook_port: {hook_port}
# """
# def gen_small_pack_devices(base_id: str, n_paths: int, n_convs: int,
#                            action: str, hook_port: str) -> str:
#     """
#     批量生成“小包机”设备，每条 inner path 一个：
#       - 设备 id：{base_id}_{p}，比如 small_pack_1, small_pack_2, ...
#       - 每个小包机挂在该 path 的最后一段传送带 i_{p}_{n_convs} 后面
#     """
#     lines = []
#
#     for p in range(1, n_paths + 1):
#         dev_id = f"{base_id}_{p}"          # e.g. small_pack_1
#         hook_id = f"i_{p}_{n_convs}"       # e.g. i_1_3 （最后一段传送带）
#
#         lines.append(
#             f"""  {dev_id}:
#     type: end_device
#     params:
#       end_type: SmallPack
#       hook_device_ids: ["{hook_id}"]
#       action: {action}
#       hook_port: {hook_port}
# """
#         )
#
#     return "".join(lines)
#
#
#
# def gen_base_devices_block(
#         outer1_id, inner1_id, outer2_id, folder_id, folder_interval,
#         o1_total, o1_init, o1_cap, o1_min,
#         i1_total, i1_roll, i1_rotate,
#         batch_capacity, final_capacity,
#         o2_total, o2_init, o2_cap, o2_min,
#         n_paths, out_path_count
# ):
#     lines = ["devices:\n"]
#     lines.append(f"""  {outer1_id}:
#     type: outer_rack
#     params: {{ total_slots: {o1_total}, init_upper: {o1_init}, upper_cap: {o1_cap}, upper_min: {o1_min}, explode_rows: true }}
# """)
#     lines.append(f"""  {inner1_id}:
#     type: inner_rack
#     params: {{ total_slots: {i1_total}, rotate_interval: {i1_rotate}, roll_length_slots: {i1_roll}, init_filled_slots: [0,1,2,3,4] }}
# """)
#     lines.append(f"""  {outer2_id}:
#     type: storage_rack
#     params: {{ total_slots: {o2_total}, init_upper: {o2_init}, upper_cap: {o2_cap}, upper_min: {o2_min}, batch_size: {batch_capacity} }}
# """)
#     lines.append(f"""  {folder_id}:
#     type: folder_machine
#     params: {{ target_rack_id: {outer1_id}, interval: {folder_interval}, start_index: 0 }}
# """)
#
#     # 修改：中间 Batch 命名为 b_{i}
#     for i in range(1, n_paths + 1):
#         lines.append(f"""  b_{i}:\n    type: batch\n    params: {{ capacity: {batch_capacity} }}\n""")
#
#     # 修改：终点 Batch 命名为 f_{i}
#     for i in range(1, out_path_count + 1):
#         lines.append(f"""  f_{i}:\n    type: batch\n    params: {{ capacity: {final_capacity} }}\n""")
#
#     return "".join(lines)
#
#
# def gen_conveyors(n_paths, n_convs, first_conv_n_slots, inner_conv_slots, out_conv_slots, conv_interval,
#                   out_path_count):
#     lines = ["  # ---- Inner Conveyors (i_row_col) ----\n"]
#     for p in range(1, n_paths + 1):
#         # 修改：第一段传送带命名为 i_{p}_1
#         lines.append(
#             f"""  i_{p}_1:\n    type: conveyor\n    params: {{ n_slots: {first_conv_n_slots}, interval: {conv_interval} }}\n""")
#
#         # 修改：后续传送带命名为 i_{p}_{i}
#         # ====== 这里修改：第2段也使用 first_conv_n_slots，其余使用 inner_conv_slots ======
#         for i in range(2, n_convs + 1):
#             if i == 2:
#                lines.append(f"""  i_{p}_2:\n    type: conveyor\n    params: {{ n_slots: {first_conv_n_slots}, interval: {conv_interval} }}\n""")
#             else:
#                 n_slots=inner_conv_slots
#                 lines.append(
#                     f"""  i_{p}_{i}:\n    type: conveyor\n    params: {{ n_slots: {n_slots}, interval: {conv_interval}, init_filled_slots: [0,1,2,3,4,5] }}\n""")
#         # ====== 修改结束 ======
#
#     lines.append("  # ---- Outer 2 Split Conveyors (o_row_col) ----\n")
#     for k in range(1, out_path_count + 1):
#         # 修改：连接 Outer2 的传送带命名为 o_{k}_1
#         lines.append(
#             f"""  o_{k}_1:\n    type: conveyor\n    params: {{ n_slots: {out_conv_slots}, interval: {conv_interval} }}\n""")
#
#     return "".join(lines)
#
#
# def gen_links(outer1_id, inner1_id, outer2_id, folder_id, pickup_pos, rack_drops, n_convs_per_path, out_path_count):
#     n_paths = len(rack_drops)
#     lines = ["links:\n"]
#     lines.append(f"  - {{ from: {folder_id}, to: {outer1_id} }}\n")
#     lines.append(f"  - {{ from: {outer1_id}, to: {inner1_id}, params: {{ pickup_position: {pickup_pos} }} }}\n")
#
#     # 1. Inner Rack -> Inner Conveyor First (i_p_1)
#     for p, drop in enumerate(rack_drops, start=1):
#         lines.append(f"  - {{ from: {inner1_id}, to: i_{p}_1, params: {{ rack_drop_pos: {drop} }} }}\n")
#
#     # 2. Inner Conveyor Chain -> Batch (b_p)
#     for p in range(1, n_paths + 1):
#         if n_convs_per_path == 1:
#             # 如果只有一段，直接连 b_{p}
#             lines.append(f"  - {{ from: i_{p}_1, to: b_{p} }}\n")
#         else:
#             # 连第一段到第二段
#             lines.append(f"  - {{ from: i_{p}_1, to: i_{p}_2 }}\n")
#             # 连中间段
#             for i in range(2, n_convs_per_path):
#                 lines.append(f"  - {{ from: i_{p}_{i}, to: i_{p}_{i + 1} }}\n")
#             # 连最后一段到 b_{p}
#             lines.append(f"  - {{ from: i_{p}_{n_convs_per_path}, to: b_{p} }}\n")
#
#     # 3. Batch (b_p) -> Outer 2 Rack
#     for p in range(1, n_paths + 1):
#         lines.append(f"  - {{ from: b_{p}, to: {outer2_id} }}\n")
#
#     # 4. Outer 2 Rack -> Outer Conveyor (o_k_1)
#     for k in range(1, out_path_count + 1):
#         lines.append(f"  - {{ from: {outer2_id}, to: o_{k}_1 }}\n")
#
#     # 5. Outer Conveyor (o_k_1) -> Final Batch (f_k)
#     for k in range(1, out_path_count + 1):
#         lines.append(f"  - {{ from: o_{k}_1, to: f_{k} }}\n")
#
#     return "".join(lines)
#
#
# # ==========================================
# # 3. 转换逻辑核心区 (Compiler)
# # ==========================================
# def _as_dict(x: Any) -> dict:
#     return x if isinstance(x, dict) else {}
#
#
# def _as_list(x: Any) -> list:
#     return x if isinstance(x, list) else []
#
#
# def _deepcopy_jsonable(x: Any) -> Any:
#     return json.loads(json.dumps(x, ensure_ascii=False))
#
#
# def _must(params: dict, key: str):
#     if key not in params:
#         raise ValueError(f"Missing required param '{key}'")
#     return params[key]
#
#
# def compile_devices(devices: dict):
#     outer_rack, inner_rack, storage_rack, conveyors = [], [], [], []
#     end_devices, batch_devices, folder_machine = [], [], []
#
#     for dev_id, spec in devices.items():
#         spec = _as_dict(spec)
#         dtype = str(spec.get("type", "")).strip()
#         params = _deepcopy_jsonable(_as_dict(spec.get("params")))
#
#         if dtype == "outer_rack":
#             outer_rack.append({
#                 "id": dev_id, "total_slots": int(_must(params, "total_slots")),
#                 "init_upper": int(params.get("init_upper", params.get("upper_init", 0))),
#                 "upper_cap": int(_must(params, "upper_cap")),
#                 "upper_min": int(_must(params, "upper_min")),
#                 **({"params": {k: v for k, v in params.items()
#                                if k not in ("total_slots", "init_upper", "upper_init", "upper_cap", "upper_min")}}
#                    if any(k not in ("total_slots", "init_upper", "upper_init", "upper_cap", "upper_min")
#                           for k in params.keys()) else {}),
#             })
#         elif dtype in ("rotating_rack", "inner_rack"):
#             inner_rack.append({
#                 "id": dev_id, "total_slots": int(_must(params, "total_slots")),
#                 "rotate_interval": float(params.get("rotate_interval", params.get("interval", 1.0))),
#                 **({"params": {k: v for k, v in params.items()
#                                if k not in ("total_slots", "rotate_interval", "interval")}}
#                    if any(k not in ("total_slots", "rotate_interval", "interval")
#                           for k in params.keys()) else {}),
#             })
#         elif dtype == "storage_rack":
#             storage_rack.append({
#                 "id": dev_id, "total_slots": int(_must(params, "total_slots")),
#                 "init_upper": int(params.get("init_upper", params.get("upper_init", 0))),
#                 "upper_cap": int(params.get("upper_cap", params.get("total_slots"))),
#                 "upper_min": int(params.get("upper_min", 0)),
#                 **({"params": {k: v for k, v in params.items()
#                                if k not in ("total_slots", "init_upper", "upper_init", "upper_cap", "upper_min")}}
#                    if any(k not in ("total_slots", "init_upper", "upper_init", "upper_cap", "upper_min")
#                           for k in params.keys()) else {}),
#             })
#
#         elif dtype == "conveyor":
#             conveyors.append({
#                 "id": dev_id, "n_slots": int(_must(params, "n_slots")),
#                 "interval": float(params.get("interval", params.get("dt", 1.0))),
#                 **({"params": {k: v for k, v in params.items()
#                                if k not in ("n_slots", "interval", "dt")}}
#                    if any(k not in ("n_slots", "interval", "dt") for k in params.keys()) else {}),
#             })
#
#         elif dtype in ("batch", "batchputgetdevice"):
#             cap = params.get("capacity", params.get("batch_size"))
#             batch_devices.append({"id": dev_id, "capacity": int(cap) if cap is not None else 100})
#
#         elif dtype in ("end_device",):
#
#             end_type = str(params.pop("end_type", "KnifeEnd"))
#             hook_ids = params.pop("hook_device_ids", [])
#             if not isinstance(hook_ids, list):
#                 hook_ids = [hook_ids]
#             params.setdefault("hook_port", "drop")
#             end_devices.append({
#                 "id": dev_id,
#                 "type": end_type,  # KnifeEnd / SmallPack
#                 "hook_device_ids": hook_ids,
#                 "params": params,  # 里面是 action / hook_port / 自定义参数
#             })
#
#         elif dtype in ("folder_machine",):
#             folder_machine.append({
#                 "id": dev_id,
#                 "interval": float(params.get("interval", 0.0)),
#                 "start_index": int(params.get("start_index", 0)),
#                 **({"params": {k: v for k, v in params.items()
#                                if k not in ("interval", "start_index")}}
#                    if any(k not in ("interval", "start_index") for k in params.keys()) else {}),
#             })
#     return outer_rack, inner_rack, storage_rack, conveyors, end_devices, batch_devices, folder_machine
#
#
# def compile_links(links: list[dict]):
#     out: list[dict] = []
#     for lk in links:
#         lk = _as_dict(lk)
#         if not lk:
#             continue
#         fr = str(lk.get("from", lk.get("from_id", ""))).strip()
#         to = str(lk.get("to", lk.get("to_id", ""))).strip()
#         if not fr or not to:
#             continue
#         rec = {
#             "from_id": fr,
#             "from_port": str(lk.get("from_port", "drop")),
#             "to_id": to,
#             "to_port": str(lk.get("to_port", "upstream"))
#         }
#         if "params" in lk:
#             rec["params"] = _deepcopy_jsonable(_as_dict(lk.get("params")))
#         if "break_windows" in lk:
#             rec["break_windows"] = _deepcopy_jsonable(_as_list(lk.get("break_windows")))
#         out.append(rec)
#     return out
#
#
# def compile_yaml_obj_to_scenario_dict(root: dict) -> dict[str, Any]:
#     root = _as_dict(root)
#     devices = _as_dict(root.get("devices"))
#     links = _as_list(root.get("links"))
#     outer_rack, inner_rack, storage_rack, conveyors, end_devices, batch_devices, folder_machine = compile_devices(
#         devices)
#
#     scenario: dict[str, Any] = {}
#
#     # 1. Meta
#     if "meta" in root:
#         scenario["meta"] = _deepcopy_jsonable(root["meta"])
#
#     # 2. Event Source (紧跟在 meta 后面)
#     if "event_source" in root:
#         scenario["event_source"] = _deepcopy_jsonable(root["event_source"])
#
#     # 3. Devices
#     if outer_rack:
#         scenario["outer_rack"] = outer_rack
#     if inner_rack:
#         scenario["inner_rack"] = inner_rack
#     if storage_rack:
#         scenario["storage_rack"] = storage_rack
#     if conveyors:
#         scenario["conveyors"] = conveyors
#     if batch_devices:
#         scenario["batchputgetdevices"] = batch_devices
#     if end_devices:
#         scenario["end_devices"] = end_devices
#     if folder_machine:
#         scenario["folder_machine"] = folder_machine
#
#     # 4. Links
#     scenario["links"] = compile_links(links)
#     return scenario
#
#
# def dump_scenario_json(scenario: dict[str, Any], *, indent: int = 2) -> str:
#     json_str = json.dumps(scenario, indent=indent, ensure_ascii=False)
#     pattern = re.compile(r'\[\s*([-\d\.,\s]+?)\s*\]')
#
#     def collapse_array(match):
#         return "[" + ", ".join([s.strip() for s in match.group(1).split(',') if s.strip()]) + "]"
#
#     return pattern.sub(collapse_array, json_str)
#
#
# def draw_topology(n_paths, n_convs, out_paths):
#     dot = graphviz.Digraph(comment='Topology')
#     dot.attr(rankdir='LR', size='12,6')
#     dot.node('F', 'Folder')
#     dot.node('O1', 'Outer 1')
#     dot.node('I1', 'Inner 1')
#     dot.node('O2', 'Outer 2')
#     dot.edge('F', 'O1')
#     dot.edge('O1', 'I1')
#
#     with dot.subgraph(name='cluster_inner') as c:
#         c.attr(label=f'Parallel Processing ({n_paths} paths)')
#         c.attr(style='dashed')
#         for p in range(1, n_paths + 1):
#             # 新命名: i_{p}_1
#             start = f'i_{p}_1'
#             end = f'i_{p}_{n_convs}'
#             batch = f'b_{p}'  # 新命名: b_{p}
#
#             c.node(start, f'i_{p}_1')
#             c.node(batch, f'b_{p}', shape='box')
#
#             if n_convs > 1:
#                 c.node(end, f'i_{p}_{n_convs}')
#                 c.edge(start, end, style='dotted', label=f'x{n_convs}' if n_convs > 2 else '')
#                 c.edge(end, batch)
#             else:
#                 c.edge(start, batch)
#             dot.edge('I1', start)
#             dot.edge(batch, 'O2')
#
#     with dot.subgraph(name='cluster_out') as c:
#         c.attr(label=f'Output Split ({out_paths})')
#         for k in range(1, out_paths + 1):
#             cv = f'o_{k}_1'  # 新命名: o_{k}_1
#             fn = f'f_{k}'  # 新命名: f_{k}
#             c.node(cv, f'o_{k}_1')
#             c.node(fn, f'f_{k}', shape='box')
#             c.edge(cv, fn)
#             dot.edge('O2', cv)
#
#     return dot
#
#
# # ==========================================
# # 4. UI 界面布局
# # ==========================================
#
# st.set_page_config(page_title="Scenario Builder Pro", layout="wide")
#
# st.title("🏗️ 仿真一体化工作台")
# st.caption(f"项目根目录: {WEIJIA_BASE_DIR}")
# st.caption(f"Input 目录: {DEFAULT_SAVE_DIR}")
#
# # 创建两个 Tab
# tab_gen, tab_sim = st.tabs(["🏭 场景生成 (Generator)", "▶️ 仿真运行 (Simulator)"])
#
# # =========================================================
# # Tab 1: 场景生成器 (Generator)
# # =========================================================
# with tab_gen:
#     # ===========================
#     # 左侧：参数配置（Sidebar）
#     # ===========================
#     with st.sidebar:
#         st.header("⚙️ 场景参数配置")
#         with st.expander("0. 全局设置 (Meta)", expanded=False):
#             scenario_id = st.text_input("ID (文件名)", "scenario_test")
#             until_time = st.number_input("Sim Time", 100.0)
#             dt_time = st.number_input("dt", 1.0)
#
#             # 扫描 INPUT_DIR 下 CSV 文件，供 event_source 选择
#             try:
#                 if not INPUT_DIR.exists():
#                     os.makedirs(INPUT_DIR, exist_ok=True)
#                 csv_files = [f.name for f in INPUT_DIR.glob("*.csv")]
#                 if not csv_files:
#                     csv_options = ["None"]
#                 else:
#                     csv_options = ["None"] + sorted(csv_files)
#             except Exception as e:
#                 csv_options = ["None"]
#                 st.error(f"Scan csv error: {e}")
#
#             event_csv = st.selectbox("Event Source (CSV)", options=csv_options, index=0)
#
#         with st.expander("1. Folder (入口)", expanded=False):
#             folder_int = st.number_input("产生间隔", value=1.0)
#         with st.expander("2. Outer 1 (上游料架)", expanded=True):
#             o1_total = st.number_input("Outer1: 总槽位数", value=15)
#             o1_init = st.number_input("Outer1: 初始数量", value=9)
#             o1_cap = st.number_input("Outer1: 最大容量", value=13)
#             o1_min = st.number_input("Outer1: 最小数量", value=1)
#             pickup_pos = st.number_input("Outer1 -> Inner1 抓取位置", value=10)
#         with st.expander("3. Inner 1 (分流料架)", expanded=True):
#             i1_total = st.number_input("Inner1: 总槽位数", value=12)
#             i1_roll = st.number_input("Inner1: 卷长", value=1)
#             i1_rotate = st.number_input("Inner1: 旋转间隔", value=1.0)
#             knife_action = st.selectbox("Knife 动作", ["cut", "pass"], index=0)
#         with st.expander("4. Conveyors (传送带)", expanded=False):
#             conv_interval = st.number_input("传送带: 速度/间隔", value=1.0)
#             inner_conv_len = st.number_input("Inner Path 传送带长度", value=20)
#             outer_conv_len = st.number_input("Outer2 Split 传送带长度", value=9)
#         with st.expander("5. Batch Devices", expanded=False):
#             # ====== 这里修改：中间 Batch 容量 自动等于 Inner 卷长 ======
#             batch_cap = int(i1_roll)
#             st.text(f"中间 Batch 容量 (Batch Capacity) = {batch_cap} （自动等于 Inner 卷长）")
#             # ====== 修改结束 ======
#             final_cap = st.number_input("Final Batch 容量", value=500)
#         with st.expander("6. Outer 2 (下游缓存)", expanded=True):
#             o2_total = st.number_input("Outer2: 总槽位数", value=20)
#             o2_init = st.number_input("Outer2: 初始数量", value=10)
#             o2_cap = st.number_input("Outer2: 最大容量", value=15)
#             o2_min = st.number_input("Outer2: 最小数量", value=1)
#
#         st.markdown("---")
#         st.markdown("**💾 保存路径:**")
#         save_path = st.text_input("目标文件夹", DEFAULT_SAVE_DIR)
#
#     # ===========================
#     # 右侧：主工作区
#     # ===========================
#     st.subheader("🔗 链路结构与拓扑 (Topology)")
#     col_struct_1, col_struct_2, col_struct_3 = st.columns(3)
#     with col_struct_1:
#         drops_str = st.text_input("Rack Drop Positions (逗号分隔)", "8, 7, 6, 5")
#         try:
#             drop_list = [int(x.strip()) for x in drops_str.split(",") if x.strip()]
#             n_paths = len(drop_list)
#             st.caption(f"路径数: {n_paths}")
#         except Exception:
#             n_paths = 1
#             drop_list = [5]
#             st.error("格式错误")
#     with col_struct_2:
#         n_convs = st.number_input("单路 Conveyor 数量", min_value=1, value=3)
#     with col_struct_3:
#         out_paths = st.number_input("Outer 2 分流数量", min_value=1, value=4)
#
#     try:
#         st.graphviz_chart(draw_topology(n_paths, n_convs, out_paths), use_container_width=True)
#     except Exception:
#         st.warning("Graphviz 未安装")
#
#     st.divider()
#
#     # 初始化 State
#     if 'generated_yaml' not in st.session_state:
#         st.session_state['generated_yaml'] = None
#     if 'generated_json' not in st.session_state:
#         st.session_state['generated_json'] = None
#
#     # 当前保存目录对象 + 预扫描 YAML
#     current_dir = Path(save_path) if save_path else Path(DEFAULT_SAVE_DIR)
#     yaml_files = []
#     if current_dir.exists():
#         yaml_files = sorted(current_dir.glob("*.yaml"))
#
#     # ===========================
#     # 步骤 1：生成 YAML 并保存
#     # ===========================
#     st.markdown("### ① 生成 YAML 并保存到磁盘")
#
#     step1_col1, step1_col2 = st.columns([1, 3])
#     with step1_col1:
#         if st.button("🚀 生成 YAML 并保存", type="primary", use_container_width=True, key="btn_gen_yaml_save"):
#             try:
#                 yaml_str = gen_meta_block(
#                     scenario_id,
#                     "Streamlit Generated",
#                     until_time,
#                     dt_time,
#                     event_csv=event_csv
#                 )
#                 yaml_str += gen_base_devices_block(
#                     "outer_1", "inner_1", "outer_2", "folder_1", folder_int,
#                     o1_total, o1_init, o1_cap, o1_min,
#                     i1_total, i1_roll, i1_rotate,
#                     batch_cap, final_cap,
#                     o2_total, o2_init, o2_cap, o2_min,
#                     n_paths, out_paths
#                 )
#                 yaml_str += gen_knife_end_device("k_1",  n_paths, knife_action, "drop")
#
#                 yaml_str += gen_small_pack_devices(
#                     base_id="p",  # 设备前缀 p_1, p_2, ...
#                     n_paths=n_paths,
#                     n_convs=n_convs,  # 单路 conveyor 数量，最后一段就是 i_{p}_{n_convs}
#                     action="pack",  # 随便起名，和你内核协议保持一致
#                     hook_port="drop"  # 一般也是 drop / exit 之类
#                 )
#                 yaml_str += gen_conveyors(
#                     n_paths, n_convs,
#                     i1_roll, inner_conv_len, outer_conv_len,
#                     conv_interval, out_paths
#                 )
#                 yaml_str += "\n" + gen_links(
#                     "outer_1", "inner_1", "outer_2", "folder_1",
#                     pickup_pos, tuple(drop_list), n_convs, out_paths
#                 )
#
#                 # 保存到 Session，方便预览
#                 st.session_state['generated_yaml'] = yaml_str
#                 st.session_state['generated_json'] = None
#
#                 # 写入磁盘
#                 current_dir.mkdir(parents=True, exist_ok=True)
#                 yaml_path = current_dir / f"{scenario_id}.yaml"
#                 with open(yaml_path, "w", encoding="utf-8") as f:
#                     f.write(yaml_str)
#
#                 st.success(f"YAML 已生成并保存到:\n{yaml_path}")
#
#             except Exception as e:
#                 st.error(f"生成或保存 YAML 失败: {e}")
#
#     with step1_col2:
#         st.caption("说明：此步骤会根据左侧参数生成 YAML，并直接写入上方指定的目标文件夹。")
#
#     st.markdown("---")
#
#     # ===========================
#     # 步骤 2：从磁盘选择 YAML → 转 JSON 并保存
#     # ===========================
#     st.markdown("### ② 从 YAML 生成 JSON 并保存")
#
#     if not current_dir.exists():
#         st.error(f"当前保存目录不存在: {current_dir}")
#     elif not yaml_files:
#         st.info(f"目录 {current_dir} 中暂无 .yaml 文件，请先执行步骤 ① 生成。")
#     else:
#         step2_col1, step2_col2 = st.columns([3, 1])
#         with step2_col1:
#             selected_yaml = st.selectbox(
#                 "选择 YAML 文件进行转换",
#                 options=yaml_files,
#                 format_func=lambda p: p.name,
#                 key="yaml_select_for_json"
#             )
#         with step2_col2:
#             if st.button("🔄 转换为 JSON 并保存", use_container_width=True, key="btn_yaml_to_json"):
#                 try:
#                     # 读取选中的 YAML 文件
#                     with open(selected_yaml, "r", encoding="utf-8") as f:
#                         yaml_text = f.read()
#
#                     raw_yaml_obj = yaml.safe_load(yaml_text)
#                     compiled_scenario = compile_yaml_obj_to_scenario_dict(raw_yaml_obj)
#                     json_str = dump_scenario_json(compiled_scenario, indent=2)
#
#                     # 更新 Session 里的预览内容
#                     st.session_state['generated_yaml'] = yaml_text
#                     st.session_state['generated_json'] = json_str
#
#                     # 保存 JSON 到同目录，同名 .json
#                     json_path = selected_yaml.with_suffix(".json")
#                     with open(json_path, "w", encoding="utf-8") as f:
#                         f.write(json_str)
#
#                     st.success(f"JSON 已生成并保存到:\n{json_path}")
#
#                 except Exception as e:
#                     st.error(f"转换 YAML → JSON 失败: {e}")
#
#     st.markdown("---")
#
#     # ===========================
#     # 步骤 3：预览（从磁盘选择，跟当前执行无强绑定）
#     # ===========================
#     st.markdown("### ③ 预览 YAML / JSON（从磁盘选择文件）")
#
#     # 从当前目录扫描 yaml / json 文件
#     if current_dir.exists():
#         yaml_files_all = sorted(current_dir.glob("*.yaml"))
#         json_files_all = sorted(current_dir.glob("*.json"))
#     else:
#         yaml_files_all = []
#         json_files_all = []
#
#     preview_col1, preview_col2 = st.columns(2)
#
#     # ---- YAML 预览 ----
#     with preview_col1:
#         with st.expander("📄 YAML 文件预览（点击展开）", expanded=False):
#             if not current_dir.exists():
#                 st.caption(f"当前保存目录不存在：{current_dir}")
#             elif not yaml_files_all:
#                 st.caption(f"目录 {current_dir} 中暂无 .yaml 文件。")
#             else:
#                 yaml_to_preview = st.selectbox(
#                     "选择一个 YAML 文件进行预览",
#                     options=yaml_files_all,
#                     format_func=lambda p: p.name,
#                     key="yaml_preview_select"
#                 )
#                 if yaml_to_preview:
#                     try:
#                         with open(yaml_to_preview, "r", encoding="utf-8") as f:
#                             yaml_text = f.read()
#                         st.code(yaml_text, language="yaml", line_numbers=True)
#                     except Exception as e:
#                         st.error(f"读取 YAML 失败：{e}")
#
#     # ---- JSON 预览 ----
#     with preview_col2:
#         with st.expander("📋 JSON 文件预览（点击展开）", expanded=False):
#             if not current_dir.exists():
#                 st.caption(f"当前保存目录不存在：{current_dir}")
#             elif not json_files_all:
#                 st.caption(f"目录 {current_dir} 中暂无 .json 文件。")
#             else:
#                 json_to_preview = st.selectbox(
#                     "选择一个 JSON 文件进行预览",
#                     options=json_files_all,
#                     format_func=lambda p: p.name,
#                     key="json_preview_select"
#                 )
#                 if json_to_preview:
#                     try:
#                         with open(json_to_preview, "r", encoding="utf-8") as f:
#                             json_text = f.read()
#                         st.code(json_text, language="json", line_numbers=True)
#                     except Exception as e:
#                         st.error(f"读取 JSON 失败：{e}")
#
# # =========================================================
# # Tab 2: 仿真运行器 (Simulator)
# # =========================================================
# with tab_sim:
#     st.header("▶️ 仿真控制器")
#
#     # 1. 扫描文件
#     scan_path = Path(save_path)
#
#     if not scan_path.exists():
#         st.error(f"扫描路径不存在: {scan_path}。请确认文件已生成或路径配置正确。")
#     else:
#         json_files = sorted(scan_path.glob("*.json"))
#
#         if not json_files:
#             st.info(f"在 {scan_path} 未找到 .json 文件。请先在 Generator 中完成 YAML→JSON。")
#         else:
#             # 2. 文件选择
#             col_sel1, col_sel2 = st.columns([3, 1])
#             with col_sel1:
#                 selected_json_file = st.selectbox(
#                     "选择仿真配置文件 (.json)",
#                     options=json_files,
#                     format_func=lambda p: p.name
#                 )
#
#             # 3. 运行参数
#             st.subheader("运行配置")
#             col_run1, col_run2 = st.columns([1, 1])
#             with col_run1:
#                 override_until = st.number_input(
#                     "覆盖运行时间 (Until)",
#                     value=0.0,
#                     help="0 表示使用 JSON 文件中定义的 until 时间，输入正数则覆盖它。"
#                 )
#
#             # 4. 启动按钮
#             if st.button("🔥 开始仿真 (Start Simulation)", type="primary", use_container_width=True):
#                 # 4.1 加载引擎
#                 SimManager, load_scenario, get_logger = _load_sim_manager()
#
#                 if SimManager is None:
#                     st.error("❌ 无法加载 weijia_sim 仿真引擎。请确认代码目录结构正确。")
#                 else:
#                     scenario_name = selected_json_file.stem  # 去掉 .json 后缀
#
#                     try:
#                         # 4.2 显示进度
#                         with st.spinner(f"正在加载场景: {scenario_name} ..."):
#
#                             scfg = load_scenario(scenario_name)
#                             get_logger(filename=scenario_name)  # 初始化日志
#
#                             manager_cfg_override = SimManagerConfig(
#                                 until=50.0,
#                                 run_id='r001',
#                             )
#                             manager = SimManager(
#                                 scenario_cfg=scfg,
#                                 manager_cfg_override=manager_cfg_override
#                             )
#
#                             st.text("仿真初始化完成，开始运行...")
#                             t0 = time.time()
#
#                             if override_until > 0:
#                                 manager.run(until=float(override_until))
#                             else:
#                                 manager.run()
#
#                             t1 = time.time()
#
#                             _ = manager.save_info()
#
#                         st.success(f"✅ 仿真完成！耗时: {t1 - t0:.2f} 秒")
#
#                     except Exception as e:
#                         st.error(f"仿真运行出错: {e}")
#                         import traceback
#                         st.code(traceback.format_exc())
#
#             # ==========================================
#             # 底部按钮：启动 Qt 程序
#             # ==========================================
#             if st.button("Open Qt App"):
#                 # 1. 确定脚本路径,假设 WEIJIA_BASE_DIR 是 .../weijia_sim 目录
#                 base_path = Path(WEIJIA_BASE_DIR)
#                 qt_script_path = base_path / "ui_factory" / "chain_app_new.py"
#
#                 # Python 解释器路径 (请确认此路径正确)
#                 python_exe = r"C:\Users\msr\.conda\envs\indus_sim\python.exe"
#
#                 # 2. 计算项目根目录并设置环境变量
#                 if base_path.name == "weijia_sim":
#                     project_root = str(base_path.parent)
#                 else:
#                     project_root = str(base_path)
#
#                 env = os.environ.copy()
#                 current_pythonpath = env.get("PYTHONPATH", "")
#                 if current_pythonpath:
#                     env["PYTHONPATH"] = project_root + os.pathsep + current_pythonpath
#                 else:
#                     env["PYTHONPATH"] = project_root
#
#                 # 3. 启动子进程
#                 try:
#                     st.info(f"正在启动...\n脚本: {qt_script_path}\n根目录(PYTHONPATH): {project_root}")
#
#                     subprocess.Popen(
#                         [python_exe, str(qt_script_path)],
#                         cwd=project_root,
#                         env=env
#                     )
#                     st.success("Qt 程序启动命令已发送！")
#
#                 except Exception as e:
#                     st.error(f"启动失败: {e}")



'''
文件名称: app_generate_scenario.py
功能描述:
    基于 Streamlit 的仿真场景生成与运行工具。
    Updates:
    - 支持 event_source (csv) 文件的选择与配置生成。
'''
import streamlit as st
import graphviz
import json
import yaml  # pip install PyYAML
import re
import os
import time
from pathlib import Path
from typing import Any
import subprocess
import sys

from weijia_sim.common.data_config import SimManagerConfig
from weijia_sim.common.paths import WEIJIA_BASE_DIR

# 设定默认保存和读取路径
INPUT_DIR = Path(WEIJIA_BASE_DIR) / "input"
DEFAULT_SAVE_DIR = str(INPUT_DIR)


# ==========================================
# 1. 动态加载仿真引擎
# ==========================================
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
      end_type: SmallPack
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


# ==========================================
# 4. UI 界面布局
# ==========================================

st.set_page_config(page_title="Scenario Builder Pro", layout="wide")

st.title("🏗️ 仿真一体化工作台")
st.caption(f"项目根目录: {WEIJIA_BASE_DIR}")
st.caption(f"Input 目录: {DEFAULT_SAVE_DIR}")

# 创建两个 Tab
tab_gen, tab_sim = st.tabs(["🏭 场景生成 (Generator)", "▶️ 仿真运行 (Simulator)"])

# =========================================================
# Tab 1: 场景生成器 (Generator)
# =========================================================
with tab_gen:
    # ===========================
    # 左侧：参数配置（Sidebar）
    # ===========================
    with st.sidebar:
        st.header("⚙️ 场景参数配置")
        with st.expander("0. 全局设置 (Meta)", expanded=False):
            scenario_id = st.text_input("ID (文件名)", "scenario_test")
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
                yaml_path = current_dir / f"{scenario_id}.yaml"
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

# =========================================================
# Tab 2: 仿真运行器 (Simulator)
# =========================================================
with tab_sim:
    st.header("▶️ 仿真控制器")

    # 1. 扫描文件
    scan_path = Path(save_path)

    if not scan_path.exists():
        st.error(f"扫描路径不存在: {scan_path}。请确认文件已生成或路径配置正确。")
    else:
        json_files = sorted(scan_path.glob("*.json"))

        if not json_files:
            st.info(f"在 {scan_path} 未找到 .json 文件。请先在 Generator 中完成 YAML→JSON。")
        else:
            # 2. 文件选择
            col_sel1, col_sel2 = st.columns([3, 1])
            with col_sel1:
                selected_json_file = st.selectbox(
                    "选择仿真配置文件 (.json)",
                    options=json_files,
                    format_func=lambda p: p.name
                )

            # 3. 运行参数
            st.subheader("运行配置")
            col_run1, col_run2 = st.columns([1, 1])
            with col_run1:
                override_until = st.number_input(
                    "覆盖运行时间 (Until)",
                    value=0.0,
                    help="0 表示使用 JSON 文件中定义的 until 时间，输入正数则覆盖它。"
                )

            # 4. 启动按钮
            if st.button("🔥 开始仿真 (Start Simulation)", type="primary", use_container_width=True):
                # 4.1 加载引擎
                SimManager, load_scenario, get_logger = _load_sim_manager()

                if SimManager is None:
                    st.error("❌ 无法加载 weijia_sim 仿真引擎。请确认代码目录结构正确。")
                else:
                    scenario_name = selected_json_file.stem  # 去掉 .json 后缀

                    try:
                        # 4.2 显示进度
                        with st.spinner(f"正在加载场景: {scenario_name} ..."):

                            scfg = load_scenario(scenario_name)
                            get_logger(filename=scenario_name)  # 初始化日志

                            manager_cfg_override = SimManagerConfig(
                                until=50.0,
                                run_id='r001',
                            )
                            manager = SimManager(
                                scenario_cfg=scfg,
                                manager_cfg_override=manager_cfg_override
                            )

                            st.text("仿真初始化完成，开始运行...")
                            t0 = time.time()

                            if override_until > 0:
                                manager.run(until=float(override_until))
                            else:
                                manager.run()

                            t1 = time.time()

                            _ = manager.save_info()

                        st.success(f"✅ 仿真完成！耗时: {t1 - t0:.2f} 秒")

                    except Exception as e:
                        st.error(f"仿真运行出错: {e}")
                        import traceback
                        st.code(traceback.format_exc())

            # ==========================================
            # 底部按钮：启动 Qt 程序
            # ==========================================
            if st.button("Open Qt App"):
                # 1. 确定脚本路径,假设 WEIJIA_BASE_DIR 是 .../weijia_sim 目录
                base_path = Path(WEIJIA_BASE_DIR)
                qt_script_path = base_path / "ui_factory" / "chain_app_new.py"

                # Python 解释器路径 (请确认此路径正确)
                python_exe = r"C:\Users\msr\.conda\envs\indus_sim\python.exe"

                # 2. 计算项目根目录并设置环境变量
                if base_path.name == "weijia_sim":
                    project_root = str(base_path.parent)
                else:
                    project_root = str(base_path)

                env = os.environ.copy()
                current_pythonpath = env.get("PYTHONPATH", "")
                if current_pythonpath:
                    env["PYTHONPATH"] = project_root + os.pathsep + current_pythonpath
                else:
                    env["PYTHONPATH"] = project_root

                # 3. 启动子进程
                try:
                    st.info(f"正在启动...\n脚本: {qt_script_path}\n根目录(PYTHONPATH): {project_root}")

                    subprocess.Popen(
                        [python_exe, str(qt_script_path)],
                        cwd=project_root,
                        env=env
                    )
                    st.success("Qt 程序启动命令已发送！")

                except Exception as e:
                    st.error(f"启动失败: {e}")

# import os
# import re
# import json
# import shutil
# from pathlib import Path
# from typing import Any
# import graphviz
# import pandas as pd
# import streamlit as st
# import yaml
#
# from weijia_sim.common.paths import WEIJIA_BASE_DIR
# from weijia_sim.ui_factory.pages.app_generate_scenario import save_path as generator_save_path
#
#
# # ==========================================
# # 全局路径配置
# # ==========================================
# BASE_INPUT_DIR = Path(WEIJIA_BASE_DIR) / "input"
# DEFAULT_SAVE_DIR = str(BASE_INPUT_DIR)
#
# OUTPUT_DIR = Path(WEIJIA_BASE_DIR) / "output"
# OUTPUT_DIR.mkdir(exist_ok=True)
#
# ARCHIVE_ROOT = Path(WEIJIA_BASE_DIR) / "out_1"
# ARCHIVE_ROOT.mkdir(exist_ok=True)
#
#
# # ==========================================
# # YAML 生成逻辑
# # ==========================================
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
#     yaml_str += "event_source:\n"
#     if event_csv and str(event_csv) != "None":
#         yaml_str += f"  file: {event_csv}\n"
#     else:
#         yaml_str += "  file: None\n"
#
#     return yaml_str
#
#
# def gen_knife_end_device(knife_id, n_paths, action, hook_port):
#     hook_ids = [f"i_{p}_2" for p in range(1, n_paths + 1)]
#     return f"""  {knife_id}:
#     type: end_device
#     params:
#       end_type: KnifeEnd
#       hook_device_ids: {hook_ids}
#       action: {action}
#       hook_port: {hook_port}
# """
#
#
# def gen_small_pack_devices(base_id: str, n_paths: int, n_convs: int, action: str, hook_port: str) -> str:
#     lines = []
#     for p in range(1, n_paths + 1):
#         dev_id = f"{base_id}_{p}"
#         hook_id = f"i_{p}_{n_convs}"
#         lines.append(
#             f"""  {dev_id}:
#     type: end_device
#     params:
#       end_type: PackageEnd
#       hook_device_ids: ["{hook_id}"]
#       action: {action}
#       hook_port: {hook_port}
# """
#         )
#     return "".join(lines)
#
#
# def gen_base_devices_block(
#     outer1_id, inner1_id, outer2_id, folder_id, folder_interval,
#     o1_total, o1_init, o1_cap, o1_min,
#     i1_total, i1_roll, i1_rotate,
#     batch_capacity, final_capacity,
#     o2_total, o2_init, o2_cap, o2_min,
#     n_paths, out_path_count
# ):
#     lines = ["devices:\n"]
#
#     lines.append(
#         f"""  {outer1_id}:
#     type: outer_rack
#     params: {{ total_slots: {o1_total}, init_upper: {o1_init}, upper_cap: {o1_cap}, upper_min: {o1_min}, explode_rows: true }}
# """
#     )
#
#     inner_init_slots = "[" + ",".join(str(i) for i in range(int(i1_total))) + "]"
#     lines.append(
#         f"""  {inner1_id}:
#     type: inner_rack
#     params: {{ total_slots: {i1_total}, rotate_interval: {i1_rotate}, roll_length_slots: {i1_roll}, init_filled_slots: {inner_init_slots} }}
# """
#     )
#
#     lines.append(
#         f"""  {outer2_id}:
#     type: storage_rack
#     params: {{ total_slots: {o2_total}, init_upper: {o2_init}, upper_cap: {o2_cap}, upper_min: {o2_min}, batch_size: {batch_capacity} }}
# """
#     )
#
#     lines.append(
#         f"""  {folder_id}:
#     type: folder_machine
#     params: {{ target_rack_id: {outer1_id}, interval: {folder_interval}, start_index: 0 }}
# """
#     )
#
#     for i in range(1, n_paths + 1):
#         lines.append(
#             f"""  b_{i}:
#     type: batch
#     params: {{ capacity: {batch_capacity} }}
# """
#         )
#
#     for i in range(1, out_path_count + 1):
#         lines.append(
#             f"""  f_{i}:
#     type: batch
#     params: {{ capacity: {final_capacity} }}
# """
#         )
#
#     return "".join(lines)
#
#
# def gen_conveyors(
#     n_paths,
#     n_convs,
#     first_conv_n_slots,
#     middle_conv_n_slots,
#     last_conv_n_slots,
#     first_conv_init_filled,
#     middle_conv_init_filled,
#     last_conv_init_filled,
#     out_conv_slots,
#     conv_interval,
#     out_path_count,
#     out_conv_interval=1.0
# ):
#     lines = ["  # ---- Inner Conveyors (i_row_col) ----\n"]
#
#     for p in range(1, n_paths + 1):
#         for i in range(1, n_convs + 1):
#             if i == 1:
#                 lines.append(
#                     f"""  i_{p}_1:
#     type: conveyor
#     params: {{ n_slots: {first_conv_n_slots}, interval: {conv_interval}, init_filled_slots: {first_conv_init_filled} }}
# """
#                 )
#             elif i == n_convs:
#                 lines.append(
#                     f"""  i_{p}_{i}:
#     type: conveyor
#     params: {{ n_slots: {last_conv_n_slots}, interval: {conv_interval}, init_filled_slots: {last_conv_init_filled} }}
# """
#                 )
#             else:
#                 lines.append(
#                     f"""  i_{p}_{i}:
#     type: conveyor
#     params: {{ n_slots: {middle_conv_n_slots}, interval: {conv_interval}, init_filled_slots: {middle_conv_init_filled} }}
# """
#                 )
#
#     lines.append("  # ---- Outer 2 Split Conveyors (o_row_col) ----\n")
#     for k in range(1, out_path_count + 1):
#         lines.append(
#             f"""  o_{k}_1:
#     type: conveyor
#     params: {{ n_slots: {out_conv_slots}, interval: {out_conv_interval} }}
# """
#         )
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
#     for p, drop in enumerate(rack_drops, start=1):
#         lines.append(f"  - {{ from: {inner1_id}, to: i_{p}_1, params: {{ rack_drop_pos: {drop} }} }}\n")
#
#     for p in range(1, n_paths + 1):
#         if n_convs_per_path == 1:
#             lines.append(f"  - {{ from: i_{p}_1, to: b_{p} }}\n")
#         else:
#             lines.append(f"  - {{ from: i_{p}_1, to: i_{p}_2 }}\n")
#             for i in range(2, n_convs_per_path):
#                 lines.append(f"  - {{ from: i_{p}_{i}, to: i_{p}_{i + 1} }}\n")
#             lines.append(f"  - {{ from: i_{p}_{n_convs_per_path}, to: b_{p} }}\n")
#
#     for p in range(1, n_paths + 1):
#         lines.append(f"  - {{ from: b_{p}, to: {outer2_id} }}\n")
#
#     for k in range(1, out_path_count + 1):
#         lines.append(f"  - {{ from: {outer2_id}, to: o_{k}_1 }}\n")
#
#     for k in range(1, out_path_count + 1):
#         lines.append(f"  - {{ from: o_{k}_1, to: f_{k} }}\n")
#
#     return "".join(lines)
#
#
# # ==========================================
# # 编译逻辑：YAML -> JSON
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
#                 "id": dev_id,
#                 "total_slots": int(_must(params, "total_slots")),
#                 "init_upper": int(params.get("init_upper", params.get("upper_init", 0))),
#                 "upper_cap": int(_must(params, "upper_cap")),
#                 "upper_min": int(_must(params, "upper_min")),
#                 **({"params": {k: v for k, v in params.items()
#                                if k not in ("total_slots", "init_upper", "upper_init", "upper_cap", "upper_min")}}
#                    if any(k not in ("total_slots", "init_upper", "upper_init", "upper_cap", "upper_min")
#                           for k in params.keys()) else {}),
#             })
#
#         elif dtype in ("rotating_rack", "inner_rack"):
#             inner_rack.append({
#                 "id": dev_id,
#                 "total_slots": int(_must(params, "total_slots")),
#                 "rotate_interval": float(params.get("rotate_interval", params.get("interval", 1.0))),
#                 **({"params": {k: v for k, v in params.items()
#                                if k not in ("total_slots", "rotate_interval", "interval")}}
#                    if any(k not in ("total_slots", "rotate_interval", "interval")
#                           for k in params.keys()) else {}),
#             })
#
#         elif dtype == "storage_rack":
#             storage_rack.append({
#                 "id": dev_id,
#                 "total_slots": int(_must(params, "total_slots")),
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
#                 "id": dev_id,
#                 "n_slots": int(_must(params, "n_slots")),
#                 "interval": float(params.get("interval", params.get("dt", 1.0))),
#                 **({"params": {k: v for k, v in params.items()
#                                if k not in ("n_slots", "interval", "dt")}}
#                    if any(k not in ("n_slots", "interval", "dt") for k in params.keys()) else {}),
#             })
#
#         elif dtype in ("batch", "batchputgetdevice"):
#             cap = params.get("capacity", params.get("batch_size"))
#             batch_devices.append({
#                 "id": dev_id,
#                 "capacity": int(cap) if cap is not None else 100
#             })
#
#         elif dtype == "end_device":
#             end_type = str(params.pop("end_type", "KnifeEnd"))
#             hook_ids = params.pop("hook_device_ids", [])
#             if not isinstance(hook_ids, list):
#                 hook_ids = [hook_ids]
#             params.setdefault("hook_port", "drop")
#             end_devices.append({
#                 "id": dev_id,
#                 "type": end_type,
#                 "hook_device_ids": hook_ids,
#                 "params": params,
#             })
#
#         elif dtype == "folder_machine":
#             folder_machine.append({
#                 "id": dev_id,
#                 "interval": float(params.get("interval", 0.0)),
#                 "start_index": int(params.get("start_index", 0)),
#                 **({"params": {k: v for k, v in params.items()
#                                if k not in ("interval", "start_index")}}
#                    if any(k not in ("interval", "start_index") for k in params.keys()) else {}),
#             })
#
#     return outer_rack, inner_rack, storage_rack, conveyors, end_devices, batch_devices, folder_machine
#
#
# def compile_links(links: list[dict]):
#     out: list[dict] = []
#     for lk in links:
#         lk = _as_dict(lk)
#         if not lk:
#             continue
#
#         fr = str(lk.get("from", lk.get("from_id", ""))).strip()
#         to = str(lk.get("to", lk.get("to_id", ""))).strip()
#         if not fr or not to:
#             continue
#
#         rec = {
#             "from_id": fr,
#             "from_port": str(lk.get("from_port", "drop")),
#             "to_id": to,
#             "to_port": str(lk.get("to_port", "upstream")),
#         }
#
#         if "params" in lk:
#             rec["params"] = _deepcopy_jsonable(_as_dict(lk.get("params")))
#         if "break_windows" in lk:
#             rec["break_windows"] = _deepcopy_jsonable(_as_list(lk.get("break_windows")))
#
#         out.append(rec)
#
#     return out
#
#
# def compile_yaml_obj_to_scenario_dict(root: dict) -> dict[str, Any]:
#     root = _as_dict(root)
#     devices = _as_dict(root.get("devices"))
#     links = _as_list(root.get("links"))
#
#     outer_rack, inner_rack, storage_rack, conveyors, end_devices, batch_devices, folder_machine = compile_devices(devices)
#
#     scenario: dict[str, Any] = {}
#
#     if "meta" in root:
#         scenario["meta"] = _deepcopy_jsonable(root["meta"])
#
#     if "event_source" in root:
#         scenario["event_source"] = _deepcopy_jsonable(root["event_source"])
#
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
#     scenario["links"] = compile_links(links)
#     return scenario
#
#
# def dump_scenario_json(scenario: dict[str, Any], *, indent: int = 2) -> str:
#     return json.dumps(scenario, indent=indent, ensure_ascii=False)
#
#
# # ==========================================
# # 拓扑图
# # ==========================================
# def draw_topology(n_paths, n_convs, out_paths):
#     dot = graphviz.Digraph(comment="Topology")
#     dot.attr(rankdir="LR", size="12,6")
#     dot.node("F", "Folder")
#     dot.node("O1", "Outer 1")
#     dot.node("I1", "Inner 1")
#     dot.node("O2", "Outer 2")
#     dot.edge("F", "O1")
#     dot.edge("O1", "I1")
#
#     with dot.subgraph(name="cluster_inner") as c:
#         c.attr(label=f"Parallel Processing ({n_paths} paths)")
#         c.attr(style="dashed")
#         for p in range(1, n_paths + 1):
#             start = f"i_{p}_1"
#             end = f"i_{p}_{n_convs}"
#             batch = f"b_{p}"
#
#             c.node(start, start)
#             c.node(batch, batch, shape="box")
#
#             if n_convs > 1:
#                 c.node(end, end)
#                 c.edge(start, end, style="dotted", label=f"x{n_convs}" if n_convs > 2 else "")
#                 c.edge(end, batch)
#             else:
#                 c.edge(start, batch)
#
#             dot.edge("I1", start)
#             dot.edge(batch, "O2")
#
#     with dot.subgraph(name="cluster_out") as c:
#         c.attr(label=f"Output Split ({out_paths})")
#         for k in range(1, out_paths + 1):
#             cv = f"o_{k}_1"
#             fn = f"f_{k}"
#             c.node(cv, cv)
#             c.node(fn, fn, shape="box")
#             c.edge(cv, fn)
#             dot.edge("O2", cv)
#
#     return dot
#
#
# # ==========================================
# # 事件 CSV 相关
# # ==========================================
# def build_default_event_rules() -> pd.DataFrame:
#     return pd.DataFrame([
#         {
#             "run_id": "r001",
#             "device_id": "p_1",
#             "start": 1.0,
#             "end": 600.0,
#             "event_type": "break",
#             "param_interval": None,
#             "note": "package_1 down for maintenance",
#         },
#         {
#             "run_id": "r001",
#             "device_id": "folder_1",
#             "start": 0.0,
#             "end": 600.0,
#             "event_type": "rate_change",
#             "param_interval": 4.0,
#             "note": "rate_change_all_i_to_0.6",
#         },
#     ])
#
#
# def add_default_break_row(df: pd.DataFrame) -> pd.DataFrame:
#     new_row = pd.DataFrame([{
#         "run_id": "r001",
#         "device_id": "p_1",
#         "start": 1.0,
#         "end": 600.0,
#         "event_type": "break",
#         "param_interval": None,
#         "note": "package_1 down for maintenance",
#     }])
#     return pd.concat([df, new_row], ignore_index=True)
#
#
# def add_default_rate_change_row(df: pd.DataFrame) -> pd.DataFrame:
#     new_row = pd.DataFrame([{
#         "run_id": "r001",
#         "device_id": "folder_1",
#         "start": 0.0,
#         "end": 600.0,
#         "event_type": "rate_change",
#         "param_interval": 4.0,
#         "note": "rate_change_all_i_to_0.6",
#     }])
#     return pd.concat([df, new_row], ignore_index=True)
#
#
# def event_editor_df_to_csv_df(df: pd.DataFrame) -> pd.DataFrame:
#     rows = []
#
#     for _, row in df.iterrows():
#         event_type = str(row.get("event_type", "")).strip()
#
#         if event_type == "rate_change":
#             interval_val = row.get("param_interval", None)
#             if pd.isna(interval_val) or interval_val is None or str(interval_val).strip() == "":
#                 params = json.dumps({}, ensure_ascii=False)
#             else:
#                 params = json.dumps({"interval": float(interval_val)}, ensure_ascii=False)
#         elif event_type == "break":
#             params = json.dumps({}, ensure_ascii=False)
#         else:
#             params = json.dumps({}, ensure_ascii=False)
#
#         rows.append({
#             "run_id": str(row.get("run_id", "")).strip(),
#             "device_id": str(row.get("device_id", "")).strip(),
#             "start": float(row.get("start", 0)),
#             "end": float(row.get("end", 0)),
#             "event_type": event_type,
#             "params": params,
#             "note": str(row.get("note", "")).strip(),
#         })
#
#     return pd.DataFrame(rows)
#
#
# def event_csv_df_to_editor_df(df: pd.DataFrame) -> pd.DataFrame:
#     rows = []
#
#     for _, row in df.iterrows():
#         event_type = str(row.get("event_type", "")).strip()
#         params_raw = row.get("params", "{}")
#
#         try:
#             params = json.loads(params_raw) if isinstance(params_raw, str) else (params_raw or {})
#         except Exception:
#             params = {}
#
#         param_interval = None
#         if event_type == "rate_change":
#             param_interval = params.get("interval", None)
#
#         rows.append({
#             "run_id": row.get("run_id", ""),
#             "device_id": row.get("device_id", ""),
#             "start": row.get("start", 0),
#             "end": row.get("end", 0),
#             "event_type": event_type,
#             "param_interval": param_interval,
#             "note": row.get("note", ""),
#         })
#
#     return pd.DataFrame(rows)
#
#
# def validate_event_rules(df: pd.DataFrame):
#     errors = []
#
#     required_cols = ["run_id", "device_id", "start", "end", "event_type"]
#     for c in required_cols:
#         if c not in df.columns:
#             errors.append(f"缺少列: {c}")
#
#     if errors:
#         return errors
#
#     for i, row in df.iterrows():
#         row_no = i + 1
#
#         if str(row.get("run_id", "")).strip() == "":
#             errors.append(f"第 {row_no} 行 run_id 为空")
#
#         if str(row.get("device_id", "")).strip() == "":
#             errors.append(f"第 {row_no} 行 device_id 为空")
#
#         try:
#             start_val = float(row.get("start", 0))
#             end_val = float(row.get("end", 0))
#             if end_val < start_val:
#                 errors.append(f"第 {row_no} 行 end 小于 start")
#         except Exception:
#             errors.append(f"第 {row_no} 行 start/end 不是有效数字")
#
#         event_type = str(row.get("event_type", "")).strip()
#         if event_type == "":
#             errors.append(f"第 {row_no} 行 event_type 为空")
#         elif event_type not in ["break", "rate_change"]:
#             errors.append(f"第 {row_no} 行 event_type 不支持: {event_type}")
#
#         if event_type == "rate_change":
#             val = row.get("param_interval", None)
#             if val is None or (not pd.isna(val) and str(val).strip() == ""):
#                 errors.append(f"第 {row_no} 行 rate_change 缺少 interval")
#             elif pd.isna(val):
#                 errors.append(f"第 {row_no} 行 rate_change 缺少 interval")
#
#     return errors
#
#
# def save_event_csv(df: pd.DataFrame, save_path: Path):
#     save_path.parent.mkdir(parents=True, exist_ok=True)
#     df.to_csv(save_path, index=False, encoding="utf-8-sig")
#
#
# def load_event_csv(csv_path: Path) -> pd.DataFrame:
#     return pd.read_csv(csv_path)
#
#
# # ==========================================
# # 一些辅助函数
# # ==========================================
# def _load_csv(path: Path) -> pd.DataFrame:
#     df = pd.read_csv(path)
#
#     if "time" not in df.columns:
#         for cand in ["simtime", "timestamp", "t"]:
#             if cand in df.columns:
#                 df = df.rename(columns={cand: "time"})
#                 break
#
#     if "fill_ratio" not in df.columns:
#         for cand in ["ratio", "full_ratio", "fill", "fillRate"]:
#             if cand in df.columns:
#                 df = df.rename(columns={cand: "fill_ratio"})
#                 break
#
#     return df
#
#
# def _paginate_df(df: pd.DataFrame, page: int, page_size: int) -> pd.DataFrame:
#     if df.empty:
#         return df
#     page = max(1, int(page))
#     page_size = max(1, int(page_size))
#     start = (page - 1) * page_size
#     end = start + page_size
#     return df.iloc[start:end]
#
#
# def _dedup_monitor_rows(df: pd.DataFrame) -> pd.DataFrame:
#     preferred_keys = ["time", "action", "upper_level", "upper_cap", "fill_ratio", "status"]
#     keys = [c for c in preferred_keys if c in df.columns]
#     if not keys:
#         return df
#     return df.drop_duplicates(subset=keys, keep="first")
#
#
# def _clear_dir(dir_path: Path) -> None:
#     if not dir_path.exists():
#         return
#
#     for child in dir_path.iterdir():
#         try:
#             if child.is_file():
#                 child.unlink()
#             else:
#                 shutil.rmtree(child)
#         except Exception as e:
#             st.warning(f"清空目录时出错: {child} -> {e}")
#
#
# def _archive_output_for_scenario(base_output_dir: Path, archive_root: Path, scenario_name: str) -> None:
#     if not base_output_dir.exists():
#         st.warning(f"输出目录不存在，无法归档: {base_output_dir}")
#         return
#
#     scenario_dir = archive_root / scenario_name
#     if scenario_dir.exists():
#         shutil.rmtree(scenario_dir)
#
#     for path in base_output_dir.rglob("*"):
#         if path.is_file():
#             rel = path.relative_to(base_output_dir)
#             dst_path = scenario_dir / rel
#             dst_path.parent.mkdir(parents=True, exist_ok=True)
#             shutil.copy2(path, dst_path)
#
#
# def _value_at_time(df: pd.DataFrame, t: float):
#     if df.empty:
#         return None, None
#     idx = (df["time"] - t).abs().idxmin()
#     row = df.loc[idx]
#     return float(row["time"]), float(row["fill_ratio"])
#
#
# def _load_sim_manager():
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
# # UI
# # ==========================================
# tab_gen, tab_event = st.tabs([
#     "🏭 场景生成 (Generator)",
#     "📄 事件CSV生成 (Event CSV Builder)"
# ])
#
#
# # ==========================================
# # TAB1: 场景生成
# # ==========================================
# with tab_gen:
#     with st.sidebar:
#         st.header("⚙️ 场景参数配置")
#
#         current_input_dir = Path(generator_save_path) if generator_save_path else BASE_INPUT_DIR
#
#         with st.expander("0. 全局设置 (Meta)", expanded=False):
#             file_name = st.text_input("文件名", "s_multi_4_real_rate_change")
#             scenario_id = st.text_input("ID", "22多通道rate_change")
#             description = st.text_input(
#                 "Description",
#                 "inner split (4 paths, 3 conveyors each) -> batch merge -> outer_2 split (4 paths)"
#             )
#             until_time = st.number_input("Sim Time", value=300.0)
#             dt_time = st.number_input("dt", value=1.0)
#
#             try:
#                 if not current_input_dir.exists():
#                     os.makedirs(current_input_dir, exist_ok=True)
#                 csv_files = [f.name for f in current_input_dir.glob("*.csv")]
#                 if not csv_files:
#                     csv_options = ["None"]
#                 else:
#                     csv_options = ["None"] + sorted(csv_files)
#             except Exception as e:
#                 csv_options = ["None"]
#                 st.error(f"Scan csv error: {e}")
#
#             default_csv_index = csv_options.index("folder_rates.csv") if "folder_rates.csv" in csv_options else 0
#             event_csv = st.selectbox("Event Source (CSV)", options=csv_options, index=default_csv_index)
#
#         with st.expander("1. Folder (入口)", expanded=False):
#             folder_int = st.number_input("产生间隔", value=4.0)
#
#         with st.expander("2. Outer 1 (上游料架)", expanded=True):
#             o1_total = st.number_input("Outer1: 总槽位数", value=200)
#             o1_init = st.number_input("Outer1: 初始数量", value=160)
#             o1_cap = st.number_input("Outer1: 最大容量", value=171)
#             o1_min = st.number_input("Outer1: 最小数量", value=97)
#             pickup_pos = st.number_input("Outer1 -> Inner1 抓取位置", value=15)
#
#         with st.expander("3. Inner 1 (分流料架)", expanded=True):
#             i1_total = st.number_input("Inner1: 总槽位数", value=19)
#             i1_roll = st.number_input("Inner1: 卷长", value=25)
#             i1_rotate = st.number_input("Inner1: 旋转间隔", value=2.0)
#             knife_action = st.selectbox("Knife 动作", ["cut", "pass"], index=0)
#
#         with st.expander("4. Conveyors (传送带)", expanded=False):
#             conv_interval = st.number_input("Inner Conveyor 间隔", value=0.5)
#             first_conv_n_slots = st.number_input("第一段 Inner Conveyor 长度", value=25)
#             middle_conv_n_slots = st.number_input("中间段 Inner Conveyor 长度", value=25)
#             last_conv_n_slots = st.number_input("最后一段 Inner Conveyor 长度", value=500)
#
#             first_conv_init_filled = st.number_input("第一段 Inner Conveyor 初始填充", value=25)
#             middle_conv_init_filled = st.number_input("中间段 Inner Conveyor 初始填充", value=25)
#             last_conv_init_filled = st.number_input("最后一段 Inner Conveyor 初始填充", value=490)
#
#             outer_conv_len = st.number_input("Outer2 Split Conveyor 长度", value=20)
#             out_conv_interval = st.number_input("Outer2 Split Conveyor 间隔", value=1.0)
#
#         with st.expander("5. Batch Devices", expanded=False):
#             batch_cap = st.number_input("中间 Batch 容量", value=15)
#             final_cap = st.number_input("Final Batch 容量", value=500)
#
#         with st.expander("6. Outer 2 (下游缓存)", expanded=True):
#             o2_total = st.number_input("Outer2: 总槽位数", value=2000)
#             o2_init = st.number_input("Outer2: 初始数量", value=80)
#             o2_cap = st.number_input("Outer2: 最大容量", value=1500)
#             o2_min = st.number_input("Outer2: 最小数量", value=50)
#
#         st.markdown("---")
#         st.markdown("**💾 保存路径:**")
#         save_dir_str = st.text_input("目标文件夹", str(current_input_dir))
#
#     st.subheader("🔗 链路结构与拓扑 (Topology)")
#     col_struct_1, col_struct_2, col_struct_3 = st.columns(3)
#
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
#
#     with col_struct_2:
#         n_convs = st.number_input("单路 Conveyor 数量", min_value=1, value=3)
#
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
#     if "generated_yaml" not in st.session_state:
#         st.session_state["generated_yaml"] = None
#     if "generated_json" not in st.session_state:
#         st.session_state["generated_json"] = None
#
#     current_dir = Path(save_dir_str) if save_dir_str else Path(DEFAULT_SAVE_DIR)
#     yaml_files = sorted(current_dir.glob("*.yaml")) if current_dir.exists() else []
#
#     st.markdown("### ① 生成 YAML 并保存到磁盘")
#
#     step1_col1, step1_col2 = st.columns([1, 3])
#
#     with step1_col1:
#         if st.button("🚀 生成 YAML 并保存", type="primary", use_container_width=True, key="btn_gen_yaml_save"):
#             try:
#                 yaml_str = gen_meta_block(
#                     scenario_id,
#                     description,
#                     until_time,
#                     dt_time,
#                     event_csv=event_csv
#                 )
#
#                 yaml_str += gen_base_devices_block(
#                     "outer_1", "inner_1", "outer_2", "folder_1", folder_int,
#                     o1_total, o1_init, o1_cap, o1_min,
#                     i1_total, i1_roll, i1_rotate,
#                     batch_cap, final_cap,
#                     o2_total, o2_init, o2_cap, o2_min,
#                     n_paths, out_paths
#                 )
#
#                 yaml_str += gen_knife_end_device("k_1", n_paths, knife_action, "drop")
#
#                 yaml_str += gen_small_pack_devices(
#                     base_id="p",
#                     n_paths=n_paths,
#                     n_convs=n_convs,
#                     action="pack",
#                     hook_port="drop"
#                 )
#
#                 yaml_str += gen_conveyors(
#                     n_paths=n_paths,
#                     n_convs=n_convs,
#                     first_conv_n_slots=first_conv_n_slots,
#                     middle_conv_n_slots=middle_conv_n_slots,
#                     last_conv_n_slots=last_conv_n_slots,
#                     first_conv_init_filled=first_conv_init_filled,
#                     middle_conv_init_filled=middle_conv_init_filled,
#                     last_conv_init_filled=last_conv_init_filled,
#                     out_conv_slots=outer_conv_len,
#                     conv_interval=conv_interval,
#                     out_path_count=out_paths,
#                     out_conv_interval=out_conv_interval
#                 )
#
#                 yaml_str += "\n" + gen_links(
#                     "outer_1", "inner_1", "outer_2", "folder_1",
#                     pickup_pos, tuple(drop_list), n_convs, out_paths
#                 )
#
#                 st.session_state["generated_yaml"] = yaml_str
#                 st.session_state["generated_json"] = None
#
#                 current_dir.mkdir(parents=True, exist_ok=True)
#                 yaml_path = current_dir / f"{file_name}.yaml"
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
#     st.markdown("### ② 从 YAML 生成 JSON 并保存")
#
#     if not current_dir.exists():
#         st.error(f"当前保存目录不存在: {current_dir}")
#     elif not yaml_files:
#         st.info(f"目录 {current_dir} 中暂无 .yaml 文件，请先执行步骤 ① 生成。")
#     else:
#         step2_col1, step2_col2 = st.columns([3, 1])
#
#         with step2_col1:
#             selected_yaml = st.selectbox(
#                 "选择 YAML 文件进行转换",
#                 options=yaml_files,
#                 format_func=lambda p: p.name,
#                 key="yaml_select_for_json"
#             )
#
#         with step2_col2:
#             if st.button("🔄 转换为 JSON 并保存", use_container_width=True, key="btn_yaml_to_json"):
#                 try:
#                     with open(selected_yaml, "r", encoding="utf-8") as f:
#                         yaml_text = f.read()
#
#                     raw_yaml_obj = yaml.safe_load(yaml_text)
#                     compiled_scenario = compile_yaml_obj_to_scenario_dict(raw_yaml_obj)
#                     json_str = dump_scenario_json(compiled_scenario, indent=2)
#
#                     st.session_state["generated_yaml"] = yaml_text
#                     st.session_state["generated_json"] = json_str
#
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
#     st.markdown("### ③ 预览 YAML / JSON（从磁盘选择文件）")
#
#     if current_dir.exists():
#         yaml_files_all = sorted(current_dir.glob("*.yaml"))
#         json_files_all = sorted(current_dir.glob("*.json"))
#     else:
#         yaml_files_all = []
#         json_files_all = []
#
#     preview_col1, preview_col2 = st.columns(2)
#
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
#
# # ==========================================
# # TAB2: 事件 CSV 生成
# # ==========================================
# with tab_event:
#     st.subheader("📄 事件 CSV 生成 (Event CSV Builder)")
#
#     event_input_dir = Path(generator_save_path) if generator_save_path else BASE_INPUT_DIR
#
#     if "event_editor_df" not in st.session_state:
#         st.session_state["event_editor_df"] = build_default_event_rules()
#
#     st.markdown("### ① 基础设置")
#     event_col1, event_col2 = st.columns(2)
#
#     with event_col1:
#         event_file_name = st.text_input("事件文件名（不含后缀）", "folder_rates", key="event_file_name_input")
#
#     with event_col2:
#         event_save_dir_str = st.text_input("事件CSV保存目录", str(event_input_dir), key="event_save_dir_input")
#
#     event_save_dir = Path(event_save_dir_str) if event_save_dir_str else event_input_dir
#     event_save_dir.mkdir(parents=True, exist_ok=True)
#
#     st.markdown("### ② 快捷操作")
#     quick_col1, quick_col2, quick_col3, quick_col4 = st.columns(4)
#
#     with quick_col1:
#         if st.button("➕ 新增默认 break 行", use_container_width=True):
#             st.session_state["event_editor_df"] = add_default_break_row(st.session_state["event_editor_df"])
#
#     with quick_col2:
#         if st.button("➕ 新增默认 rate_change 行", use_container_width=True):
#             st.session_state["event_editor_df"] = add_default_rate_change_row(st.session_state["event_editor_df"])
#
#     with quick_col3:
#         if st.button("♻️ 重置为默认模板", use_container_width=True):
#             st.session_state["event_editor_df"] = build_default_event_rules()
#
#     with quick_col4:
#         event_csv_files = sorted(event_save_dir.glob("*.csv")) if event_save_dir.exists() else []
#         if event_csv_files:
#             selected_existing_event_csv = st.selectbox(
#                 "读取已有CSV",
#                 options=event_csv_files,
#                 format_func=lambda p: p.name,
#                 key="event_existing_csv_select"
#             )
#             if st.button("📥 读取并加载到编辑器", use_container_width=True):
#                 try:
#                     raw_df = load_event_csv(selected_existing_event_csv)
#                     st.session_state["event_editor_df"] = event_csv_df_to_editor_df(raw_df)
#                     st.success(f"已加载: {selected_existing_event_csv.name}")
#                 except Exception as e:
#                     st.error(f"读取失败: {e}")
#         else:
#             st.caption("当前目录暂无 CSV")
#
#     st.markdown("### ③ 编辑事件规则")
#     st.caption("编辑态列中的 param_interval 仅对 rate_change 生效；保存时会自动转成 params JSON 字符串。")
#
#     edited_event_df = st.data_editor(
#         st.session_state["event_editor_df"],
#         num_rows="dynamic",
#         use_container_width=True,
#         key="event_data_editor",
#         column_config={
#             "run_id": st.column_config.TextColumn("run_id"),
#             "device_id": st.column_config.TextColumn("device_id"),
#             "start": st.column_config.NumberColumn("start"),
#             "end": st.column_config.NumberColumn("end"),
#             "event_type": st.column_config.SelectboxColumn(
#                 "event_type",
#                 options=["break", "rate_change"]
#             ),
#             "param_interval": st.column_config.NumberColumn("param_interval"),
#             "note": st.column_config.TextColumn("note"),
#         },
#     )
#     st.session_state["event_editor_df"] = edited_event_df.copy()
#
#     st.markdown("### ④ 校验与预览")
#     validate_col1, validate_col2 = st.columns(2)
#
#     with validate_col1:
#         if st.button("✅ 校验事件规则", use_container_width=True):
#             errs = validate_event_rules(st.session_state["event_editor_df"])
#             if errs:
#                 for err in errs:
#                     st.error(err)
#             else:
#                 st.success("校验通过。")
#
#     with validate_col2:
#         preview_csv_df = event_editor_df_to_csv_df(st.session_state["event_editor_df"])
#         st.caption("下面是保存前转换后的最终 CSV 结构预览。")
#
#     st.dataframe(preview_csv_df, use_container_width=True)
#
#     st.markdown("### ⑤ 保存事件 CSV")
#     save_event_col1, save_event_col2 = st.columns([1, 3])
#
#     with save_event_col1:
#         if st.button("💾 保存事件 CSV", type="primary", use_container_width=True):
#             errs = validate_event_rules(st.session_state["event_editor_df"])
#             if errs:
#                 for err in errs:
#                     st.error(err)
#             else:
#                 try:
#                     final_event_df = event_editor_df_to_csv_df(st.session_state["event_editor_df"])
#                     csv_path = event_save_dir / f"{event_file_name}.csv"
#                     save_event_csv(final_event_df, csv_path)
#                     st.success(f"事件 CSV 已保存到:\n{csv_path}")
#                 except Exception as e:
#                     st.error(f"保存失败: {e}")
#
#     with save_event_col2:
#         st.caption("保存后的 CSV 列结构为：run_id, device_id, start, end, event_type, params, note")
#
#     st.markdown("---")
#     st.markdown("### ⑥ 预览目录中的事件 CSV")
#
#     event_csv_files_preview = sorted(event_save_dir.glob("*.csv")) if event_save_dir.exists() else []
#
#     if not event_csv_files_preview:
#         st.info(f"目录 {event_save_dir} 中暂无 CSV 文件。")
#     else:
#         selected_event_csv_preview = st.selectbox(
#             "选择一个事件 CSV 文件进行预览",
#             options=event_csv_files_preview,
#             format_func=lambda p: p.name,
#             key="event_csv_preview_select"
#         )
#         if selected_event_csv_preview:
#             try:
#                 preview_df = pd.read_csv(selected_event_csv_preview)
#                 st.dataframe(preview_df, use_container_width=True)
#             except Exception as e:
#                 st.error(f"读取预览失败: {e}")




import os
import json
import shutil
from pathlib import Path
from typing import Any

import graphviz
import pandas as pd
import streamlit as st
import yaml

from weijia_sim.common.paths import WEIJIA_BASE_DIR
from weijia_sim.ui_factory.pages.app_generate_scenario import save_path as generator_save_path


# ==========================================
# 全局路径配置
# ==========================================
BASE_INPUT_DIR = Path(WEIJIA_BASE_DIR) / "input"
DEFAULT_SAVE_DIR = str(BASE_INPUT_DIR)

OUTPUT_DIR = Path(WEIJIA_BASE_DIR) / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

ARCHIVE_ROOT = Path(WEIJIA_BASE_DIR) / "out_1"
ARCHIVE_ROOT.mkdir(exist_ok=True)


# ==========================================
# YAML 生成逻辑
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
    yaml_str += "event_source:\n"
    if event_csv and str(event_csv) != "None":
        yaml_str += f"  file: {event_csv}\n"
    else:
        yaml_str += "  file: None\n"

    return yaml_str


def gen_knife_end_device(knife_id, n_paths, action, hook_port):
    hook_ids = [f"i_{p}_2" for p in range(1, n_paths + 1)]
    return f"""  {knife_id}:
    type: end_device
    params:
      end_type: KnifeEnd
      hook_device_ids: {hook_ids}
      action: {action}
      hook_port: {hook_port}
"""


def gen_small_pack_devices(base_id: str, n_paths: int, n_convs: int, action: str, hook_port: str) -> str:
    lines = []
    for p in range(1, n_paths + 1):
        dev_id = f"{base_id}_{p}"
        hook_id = f"i_{p}_{n_convs}"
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

    lines.append(
        f"""  {outer1_id}:
    type: outer_rack
    params: {{ total_slots: {o1_total}, init_upper: {o1_init}, upper_cap: {o1_cap}, upper_min: {o1_min}, explode_rows: true }}
"""
    )

    inner_init_slots = "[" + ",".join(str(i) for i in range(int(i1_total))) + "]"
    lines.append(
        f"""  {inner1_id}:
    type: inner_rack
    params: {{ total_slots: {i1_total}, rotate_interval: {i1_rotate}, roll_length_slots: {i1_roll}, init_filled_slots: {inner_init_slots} }}
"""
    )

    lines.append(
        f"""  {outer2_id}:
    type: storage_rack
    params: {{ total_slots: {o2_total}, init_upper: {o2_init}, upper_cap: {o2_cap}, upper_min: {o2_min}, batch_size: {batch_capacity} }}
"""
    )

    lines.append(
        f"""  {folder_id}:
    type: folder_machine
    params: {{ target_rack_id: {outer1_id}, interval: {folder_interval}, start_index: 0 }}
"""
    )

    for i in range(1, n_paths + 1):
        lines.append(
            f"""  b_{i}:
    type: batch
    params: {{ capacity: {batch_capacity} }}
"""
        )

    for i in range(1, out_path_count + 1):
        lines.append(
            f"""  f_{i}:
    type: batch
    params: {{ capacity: {final_capacity} }}
"""
        )

    return "".join(lines)


def gen_conveyors(
    n_paths,
    n_convs,
    first_conv_n_slots,
    middle_conv_n_slots,
    last_conv_n_slots,
    first_conv_init_filled,
    middle_conv_init_filled,
    last_conv_init_filled,
    out_conv_slots,
    conv_interval,
    out_path_count,
    out_conv_interval=1.0
):
    lines = ["  # ---- Inner Conveyors (i_row_col) ----\n"]

    for p in range(1, n_paths + 1):
        for i in range(1, n_convs + 1):
            if i == 1:
                lines.append(
                    f"""  i_{p}_1:
    type: conveyor
    params: {{ n_slots: {first_conv_n_slots}, interval: {conv_interval}, init_filled_slots: {first_conv_init_filled} }}
"""
                )
            elif i == n_convs:
                lines.append(
                    f"""  i_{p}_{i}:
    type: conveyor
    params: {{ n_slots: {last_conv_n_slots}, interval: {conv_interval}, init_filled_slots: {last_conv_init_filled} }}
"""
                )
            else:
                lines.append(
                    f"""  i_{p}_{i}:
    type: conveyor
    params: {{ n_slots: {middle_conv_n_slots}, interval: {conv_interval}, init_filled_slots: {middle_conv_init_filled} }}
"""
                )

    lines.append("  # ---- Outer 2 Split Conveyors (o_row_col) ----\n")
    for k in range(1, out_path_count + 1):
        lines.append(
            f"""  o_{k}_1:
    type: conveyor
    params: {{ n_slots: {out_conv_slots}, interval: {out_conv_interval} }}
"""
        )

    return "".join(lines)


def gen_links(outer1_id, inner1_id, outer2_id, folder_id, pickup_pos, rack_drops, n_convs_per_path, out_path_count):
    n_paths = len(rack_drops)
    lines = ["links:\n"]
    lines.append(f"  - {{ from: {folder_id}, to: {outer1_id} }}\n")
    lines.append(f"  - {{ from: {outer1_id}, to: {inner1_id}, params: {{ pickup_position: {pickup_pos} }} }}\n")

    for p, drop in enumerate(rack_drops, start=1):
        lines.append(f"  - {{ from: {inner1_id}, to: i_{p}_1, params: {{ rack_drop_pos: {drop} }} }}\n")

    for p in range(1, n_paths + 1):
        if n_convs_per_path == 1:
            lines.append(f"  - {{ from: i_{p}_1, to: b_{p} }}\n")
        else:
            lines.append(f"  - {{ from: i_{p}_1, to: i_{p}_2 }}\n")
            for i in range(2, n_convs_per_path):
                lines.append(f"  - {{ from: i_{p}_{i}, to: i_{p}_{i + 1} }}\n")
            lines.append(f"  - {{ from: i_{p}_{n_convs_per_path}, to: b_{p} }}\n")

    for p in range(1, n_paths + 1):
        lines.append(f"  - {{ from: b_{p}, to: {outer2_id} }}\n")

    for k in range(1, out_path_count + 1):
        lines.append(f"  - {{ from: {outer2_id}, to: o_{k}_1 }}\n")

    for k in range(1, out_path_count + 1):
        lines.append(f"  - {{ from: o_{k}_1, to: f_{k} }}\n")

    return "".join(lines)


# ==========================================
# 编译逻辑：YAML -> JSON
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
                "id": dev_id,
                "total_slots": int(_must(params, "total_slots")),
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
                "id": dev_id,
                "total_slots": int(_must(params, "total_slots")),
                "rotate_interval": float(params.get("rotate_interval", params.get("interval", 1.0))),
                **({"params": {k: v for k, v in params.items()
                               if k not in ("total_slots", "rotate_interval", "interval")}}
                   if any(k not in ("total_slots", "rotate_interval", "interval")
                          for k in params.keys()) else {}),
            })

        elif dtype == "storage_rack":
            storage_rack.append({
                "id": dev_id,
                "total_slots": int(_must(params, "total_slots")),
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
                "id": dev_id,
                "n_slots": int(_must(params, "n_slots")),
                "interval": float(params.get("interval", params.get("dt", 1.0))),
                **({"params": {k: v for k, v in params.items()
                               if k not in ("n_slots", "interval", "dt")}}
                   if any(k not in ("n_slots", "interval", "dt") for k in params.keys()) else {}),
            })

        elif dtype in ("batch", "batchputgetdevice"):
            cap = params.get("capacity", params.get("batch_size"))
            batch_devices.append({
                "id": dev_id,
                "capacity": int(cap) if cap is not None else 100
            })

        elif dtype == "end_device":
            end_type = str(params.pop("end_type", "KnifeEnd"))
            hook_ids = params.pop("hook_device_ids", [])
            if not isinstance(hook_ids, list):
                hook_ids = [hook_ids]
            params.setdefault("hook_port", "drop")
            end_devices.append({
                "id": dev_id,
                "type": end_type,
                "hook_device_ids": hook_ids,
                "params": params,
            })

        elif dtype == "folder_machine":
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
            "to_port": str(lk.get("to_port", "upstream")),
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

    outer_rack, inner_rack, storage_rack, conveyors, end_devices, batch_devices, folder_machine = compile_devices(devices)

    scenario: dict[str, Any] = {}

    if "meta" in root:
        scenario["meta"] = _deepcopy_jsonable(root["meta"])

    if "event_source" in root:
        scenario["event_source"] = _deepcopy_jsonable(root["event_source"])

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

    scenario["links"] = compile_links(links)
    return scenario


def dump_scenario_json(scenario: dict[str, Any], *, indent: int = 2) -> str:
    return json.dumps(scenario, indent=indent, ensure_ascii=False)


# ==========================================
# 拓扑图
# ==========================================
def draw_topology(n_paths, n_convs, out_paths):
    dot = graphviz.Digraph(comment="Topology")
    dot.attr(rankdir="LR", size="12,6")
    dot.node("F", "Folder")
    dot.node("O1", "Outer 1")
    dot.node("I1", "Inner 1")
    dot.node("O2", "Outer 2")
    dot.edge("F", "O1")
    dot.edge("O1", "I1")

    with dot.subgraph(name="cluster_inner") as c:
        c.attr(label=f"Parallel Processing ({n_paths} paths)")
        c.attr(style="dashed")
        for p in range(1, n_paths + 1):
            start = f"i_{p}_1"
            end = f"i_{p}_{n_convs}"
            batch = f"b_{p}"

            c.node(start, start)
            c.node(batch, batch, shape="box")

            if n_convs > 1:
                c.node(end, end)
                c.edge(start, end, style="dotted", label=f"x{n_convs}" if n_convs > 2 else "")
                c.edge(end, batch)
            else:
                c.edge(start, batch)

            dot.edge("I1", start)
            dot.edge(batch, "O2")

    with dot.subgraph(name="cluster_out") as c:
        c.attr(label=f"Output Split ({out_paths})")
        for k in range(1, out_paths + 1):
            cv = f"o_{k}_1"
            fn = f"f_{k}"
            c.node(cv, cv)
            c.node(fn, fn, shape="box")
            c.edge(cv, fn)
            dot.edge("O2", cv)

    return dot


# ==========================================
# TAB2：简化版事件 CSV
# ==========================================
def build_event_row(run_id, device_id, start, end, event_type, note="", interval=None):
    if event_type == "rate_change":
        params = json.dumps({"interval": float(interval)}, ensure_ascii=False)
    else:
        params = json.dumps({}, ensure_ascii=False)

    return {
        "run_id": str(run_id).strip(),
        "device_id": str(device_id).strip(),
        "start": float(start),
        "end": float(end),
        "event_type": str(event_type).strip(),
        "params": params,
        "note": str(note).strip(),
    }


def validate_event_input(run_id, device_id, start, end, event_type, interval=None):
    errs = []

    if str(run_id).strip() == "":
        errs.append("run_id 不能为空")
    if str(device_id).strip() == "":
        errs.append("device_id 不能为空")

    try:
        start = float(start)
        end = float(end)
        if end < start:
            errs.append("end 不能小于 start")
    except Exception:
        errs.append("start / end 必须是数字")

    if event_type == "rate_change":
        try:
            float(interval)
        except Exception:
            errs.append("rate_change 必须填写 interval")

    return errs


def save_simple_event_csv(df: pd.DataFrame, save_path: Path):
    save_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(save_path, index=False, encoding="utf-8-sig")


def load_simple_event_csv(csv_path: Path) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    need_cols = ["run_id", "device_id", "start", "end", "event_type", "params", "note"]
    for c in need_cols:
        if c not in df.columns:
            df[c] = ""
    return df[need_cols].copy()


# ==========================================
# 其他辅助函数
# ==========================================
def _load_csv(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)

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
    preferred_keys = ["time", "action", "upper_level", "upper_cap", "fill_ratio", "status"]
    keys = [c for c in preferred_keys if c in df.columns]
    if not keys:
        return df
    return df.drop_duplicates(subset=keys, keep="first")


def _clear_dir(dir_path: Path) -> None:
    if not dir_path.exists():
        return

    for child in dir_path.iterdir():
        try:
            if child.is_file():
                child.unlink()
            else:
                shutil.rmtree(child)
        except Exception as e:
            st.warning(f"清空目录时出错: {child} -> {e}")


def _archive_output_for_scenario(base_output_dir: Path, archive_root: Path, scenario_name: str) -> None:
    if not base_output_dir.exists():
        st.warning(f"输出目录不存在，无法归档: {base_output_dir}")
        return

    scenario_dir = archive_root / scenario_name
    if scenario_dir.exists():
        shutil.rmtree(scenario_dir)

    for path in base_output_dir.rglob("*"):
        if path.is_file():
            rel = path.relative_to(base_output_dir)
            dst_path = scenario_dir / rel
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dst_path)


def _value_at_time(df: pd.DataFrame, t: float):
    if df.empty:
        return None, None
    idx = (df["time"] - t).abs().idxmin()
    row = df.loc[idx]
    return float(row["time"]), float(row["fill_ratio"])


def _load_sim_manager():
    try:
        from weijia_sim.common.config_loader import load_scenario
        from weijia_sim.sim_factory.logger import get_logger
        from weijia_sim.sim_factory.sim_manager import SimManager
        return SimManager, load_scenario, get_logger
    except ImportError as e:
        st.error(f"❌ 无法导入仿真模块: {e}")
        return None, None, None


# ==========================================
# UI
# ==========================================
tab_gen, tab_event = st.tabs([
    "🏭 场景生成 (Generator)",
    "📄 事件CSV生成 (Simple Event CSV)"
])


# ==========================================
# TAB1：场景生成
# ==========================================
with tab_gen:
    with st.sidebar:
        st.header("⚙️ 场景参数配置")

        current_input_dir = Path(generator_save_path) if generator_save_path else BASE_INPUT_DIR

        with st.expander("0. 全局设置 (Meta)", expanded=False):
            file_name = st.text_input("文件名", "s_multi_4_real_rate_change")
            scenario_id = st.text_input("ID", "22多通道rate_change")
            description = st.text_input(
                "Description",
                "inner split (4 paths, 3 conveyors each) -> batch merge -> outer_2 split (4 paths)"
            )
            until_time = st.number_input("Sim Time", value=300.0)
            dt_time = st.number_input("dt", value=1.0)

            try:
                if not current_input_dir.exists():
                    os.makedirs(current_input_dir, exist_ok=True)
                csv_files = [f.name for f in current_input_dir.glob("*.csv")]
                if not csv_files:
                    csv_options = ["None"]
                else:
                    csv_options = ["None"] + sorted(csv_files)
            except Exception as e:
                csv_options = ["None"]
                st.error(f"Scan csv error: {e}")

            default_csv_index = csv_options.index("folder_rates.csv") if "folder_rates.csv" in csv_options else 0
            event_csv = st.selectbox("Event Source (CSV)", options=csv_options, index=default_csv_index)

        with st.expander("1. Folder (入口)", expanded=False):
            folder_int = st.number_input("产生间隔", value=4.0)

        with st.expander("2. Outer 1 (上游料架)", expanded=True):
            o1_total = st.number_input("Outer1: 总槽位数", value=200)
            o1_init = st.number_input("Outer1: 初始数量", value=160)
            o1_cap = st.number_input("Outer1: 最大容量", value=171)
            o1_min = st.number_input("Outer1: 最小数量", value=97)
            pickup_pos = st.number_input("Outer1 -> Inner1 抓取位置", value=15)

        with st.expander("3. Inner 1 (分流料架)", expanded=True):
            i1_total = st.number_input("Inner1: 总槽位数", value=19)
            i1_roll = st.number_input("Inner1: 卷长", value=25)
            i1_rotate = st.number_input("Inner1: 旋转间隔", value=2.0)
            knife_action = st.selectbox("Knife 动作", ["cut", "pass"], index=0)

        with st.expander("4. Conveyors (传送带)", expanded=False):
            conv_interval = st.number_input("Inner Conveyor 间隔", value=0.5)
            first_conv_n_slots = st.number_input("第一段 Inner Conveyor 长度", value=25)
            middle_conv_n_slots = st.number_input("中间段 Inner Conveyor 长度", value=25)
            last_conv_n_slots = st.number_input("最后一段 Inner Conveyor 长度", value=500)

            first_conv_init_filled = st.number_input("第一段 Inner Conveyor 初始填充", value=25)
            middle_conv_init_filled = st.number_input("中间段 Inner Conveyor 初始填充", value=25)
            last_conv_init_filled = st.number_input("最后一段 Inner Conveyor 初始填充", value=490)

            outer_conv_len = st.number_input("Outer2 Split Conveyor 长度", value=20)
            out_conv_interval = st.number_input("Outer2 Split Conveyor 间隔", value=1.0)

        with st.expander("5. Batch Devices", expanded=False):
            batch_cap = st.number_input("中间 Batch 容量", value=15)
            final_cap = st.number_input("Final Batch 容量", value=500)

        with st.expander("6. Outer 2 (下游缓存)", expanded=True):
            o2_total = st.number_input("Outer2: 总槽位数", value=2000)
            o2_init = st.number_input("Outer2: 初始数量", value=80)
            o2_cap = st.number_input("Outer2: 最大容量", value=1500)
            o2_min = st.number_input("Outer2: 最小数量", value=50)

        st.markdown("---")
        st.markdown("**💾 保存路径:**")
        save_dir_str = st.text_input("目标文件夹", str(current_input_dir))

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

    if "generated_yaml" not in st.session_state:
        st.session_state["generated_yaml"] = None
    if "generated_json" not in st.session_state:
        st.session_state["generated_json"] = None

    current_dir = Path(save_dir_str) if save_dir_str else Path(DEFAULT_SAVE_DIR)
    yaml_files = sorted(current_dir.glob("*.yaml")) if current_dir.exists() else []

    st.markdown("### ① 生成 YAML 并保存到磁盘")

    step1_col1, step1_col2 = st.columns([1, 3])

    with step1_col1:
        if st.button("🚀 生成 YAML 并保存", type="primary", use_container_width=True, key="btn_gen_yaml_save"):
            try:
                yaml_str = gen_meta_block(
                    scenario_id,
                    description,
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

                yaml_str += gen_knife_end_device("k_1", n_paths, knife_action, "drop")

                yaml_str += gen_small_pack_devices(
                    base_id="p",
                    n_paths=n_paths,
                    n_convs=n_convs,
                    action="pack",
                    hook_port="drop"
                )

                yaml_str += gen_conveyors(
                    n_paths=n_paths,
                    n_convs=n_convs,
                    first_conv_n_slots=first_conv_n_slots,
                    middle_conv_n_slots=middle_conv_n_slots,
                    last_conv_n_slots=last_conv_n_slots,
                    first_conv_init_filled=first_conv_init_filled,
                    middle_conv_init_filled=middle_conv_init_filled,
                    last_conv_init_filled=last_conv_init_filled,
                    out_conv_slots=outer_conv_len,
                    conv_interval=conv_interval,
                    out_path_count=out_paths,
                    out_conv_interval=out_conv_interval
                )

                yaml_str += "\n" + gen_links(
                    "outer_1", "inner_1", "outer_2", "folder_1",
                    pickup_pos, tuple(drop_list), n_convs, out_paths
                )

                st.session_state["generated_yaml"] = yaml_str
                st.session_state["generated_json"] = None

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
                    with open(selected_yaml, "r", encoding="utf-8") as f:
                        yaml_text = f.read()

                    raw_yaml_obj = yaml.safe_load(yaml_text)
                    compiled_scenario = compile_yaml_obj_to_scenario_dict(raw_yaml_obj)
                    json_str = dump_scenario_json(compiled_scenario, indent=2)

                    st.session_state["generated_yaml"] = yaml_text
                    st.session_state["generated_json"] = json_str

                    json_path = selected_yaml.with_suffix(".json")
                    with open(json_path, "w", encoding="utf-8") as f:
                        f.write(json_str)

                    st.success(f"JSON 已生成并保存到:\n{json_path}")

                except Exception as e:
                    st.error(f"转换 YAML → JSON 失败: {e}")

    st.markdown("---")
    st.markdown("### ③ 预览 YAML / JSON（从磁盘选择文件）")

    if current_dir.exists():
        yaml_files_all = sorted(current_dir.glob("*.yaml"))
        json_files_all = sorted(current_dir.glob("*.json"))
    else:
        yaml_files_all = []
        json_files_all = []

    preview_col1, preview_col2 = st.columns(2)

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


# ==========================================
# TAB2：简化版事件 CSV
# ==========================================
with tab_event:
    st.subheader("📄 事件 CSV 生成")

    event_input_dir = Path(generator_save_path) if generator_save_path else BASE_INPUT_DIR
    event_input_dir.mkdir(parents=True, exist_ok=True)

    if "simple_event_df" not in st.session_state:
        st.session_state["simple_event_df"] = pd.DataFrame(
            columns=["run_id", "device_id", "start", "end", "event_type", "params", "note"]
        )

    st.markdown("### ① 当前事件")

    col1, col2, col3 = st.columns(3)

    with col1:
        run_id = st.text_input("run_id", "r001")
        device_id = st.selectbox(
            "设备",
            ["folder_1", "p_1", "p_2", "p_3", "p_4", "all"]
        )

    with col2:
        start = st.number_input("start", value=0.0)
        end = st.number_input("end", value=600.0)

    with col3:
        event_type = st.selectbox("事件类型", ["rate_change", "break"])
        # note = st.text_input("note", "rate_change_all_i_to_0.6")

    interval = None
    if event_type == "rate_change":
        interval = st.number_input("interval", value=4.0, step=0.1)
    else:
        st.caption("当前事件无需额外参数")

    errs = validate_event_input(
        run_id=run_id,
        device_id=device_id,
        start=start,
        end=end,
        event_type=event_type,
        interval=interval,
    )

    if errs:
        preview_df = pd.DataFrame(columns=["run_id", "device_id", "start", "end", "event_type", "params"])
    else:
        row = build_event_row(
            run_id=run_id,
            device_id=device_id,
            start=start,
            end=end,
            event_type=event_type,
            interval=interval,
        )
        preview_df = pd.DataFrame([row])

    st.markdown("### ② 当前生成的一行 CSV")
    if errs:
        for e in errs:
            st.warning(e)
    st.dataframe(preview_df, use_container_width=True)

    st.markdown("### ③ 操作")
    op1, op2, op3 = st.columns(3)

    with op1:
        if st.button("➕ 添加到列表", use_container_width=True):
            if errs:
                for e in errs:
                    st.error(e)
            else:
                st.session_state["simple_event_df"] = pd.concat(
                    [st.session_state["simple_event_df"], preview_df],
                    ignore_index=True
                )
                st.success("已添加。")

    with op2:
        if st.button("↩️ 删除最后一行", use_container_width=True):
            if st.session_state["simple_event_df"].empty:
                st.warning("当前列表为空")
            else:
                st.session_state["simple_event_df"] = (
                    st.session_state["simple_event_df"].iloc[:-1].reset_index(drop=True)
                )
                st.success("已删除最后一行。")

    with op3:
        if st.button("🧹 清空列表", use_container_width=True):
            st.session_state["simple_event_df"] = pd.DataFrame(
                columns=["run_id", "device_id", "start", "end", "event_type", "params"]
            )
            st.success("已清空。")

    st.markdown("### ④ 当前事件列表")
    st.dataframe(st.session_state["simple_event_df"], use_container_width=True)

    st.markdown("### ⑤ 保存 CSV")
    save_col1, save_col2 = st.columns([1, 2])

    with save_col1:
        event_file_name = st.text_input("文件名（不含后缀）", "folder_rates")

        if st.button("💾 保存事件 CSV", type="primary", use_container_width=True):
            if st.session_state["simple_event_df"].empty:
                st.error("当前事件列表为空，不能保存。")
            else:
                save_path = event_input_dir / f"{event_file_name}.csv"
                save_simple_event_csv(st.session_state["simple_event_df"], save_path)
                st.success(f"已保存到: {save_path}")

    with save_col2:
        csv_files = sorted(event_input_dir.glob("*.csv"))
        if csv_files:
            selected_csv = st.selectbox(
                "预览已有 CSV",
                csv_files,
                format_func=lambda p: p.name
            )
            if selected_csv:
                try:
                    old_df = load_simple_event_csv(selected_csv)
                    st.dataframe(old_df, use_container_width=True)
                except Exception as e:
                    st.error(f"读取失败: {e}")
        else:
            st.caption("当前 input 目录下暂无 CSV 文件")
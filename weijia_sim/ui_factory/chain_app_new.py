# # chain_app_new.py  V2.5 (Main)
# # 基础配置与依赖层 + UI 组织层 + 播放渲染层（主文件）
# from __future__ import annotations
# import sys
# import glob
# import json
# from pathlib import Path
# from typing import List, Dict, Any
# import pandas as pd
# from PyQt6 import QtCore, QtWidgets
#
# # --- AII_qt（物理面板/内循环帧/传送带 cell 类型）---
# from AII_qt import (
#     PhysicalPanel,
#     Frame,
#     load_frames_long as load_inner_frames_raw,
#     ConveyorCellState,
# )
#
# #--调用的组件文件（数据解析/表格/仿真worker/json编辑）--
# from chain_app_components import (
#     OuterFrame,
#     load_outer_frames,
#     ConveyorFrame,
#     load_conveyor_frames,
#     pick_conveyor_frame,
#     DataFrameModel,
#     SimulationWorker,
#     JsonEditorPage,
# )
#
# # ==========================================
# # [配置] 路径配置（基础配置与依赖层）
# # ==========================================
# WEIJIA_BASE_DIR = Path(__file__).parent.parent.parent
#
# DEFAULT_CSV_DIR = WEIJIA_BASE_DIR / r"weijia_sim\output"
# if not DEFAULT_CSV_DIR.exists():
#     DEFAULT_CSV_DIR = Path.cwd() / "output"
#     if not DEFAULT_CSV_DIR.exists():
#         DEFAULT_CSV_DIR = Path.cwd()
#
# INPUT_DIR = WEIJIA_BASE_DIR / r"weijia_sim\input"
# if not INPUT_DIR.exists():
#     INPUT_DIR = Path.cwd() / "input"
#
#
# # =========================
# # 主窗口（UI 组织层 + 播放渲染层）
# # =========================
# class MainWindow(QtWidgets.QMainWindow):
#     def __init__(self):
#         super().__init__()
#         self.setWindowTitle("Unified Sim: Dynamic Control & Visualization (V2.5 - Split)")
#         self.resize(1500, 900)
#
#         # 动态数据存储
#         self.conveyor_data: Dict[str, Any] = {}
#
#         # Outer / Inner
#         self.outer_frames: List[OuterFrame] = []
#         self.outer_df = None
#         self.inner_frames: List[Frame] = []
#         self.inner_df = None
#
#         # 播放状态
#         self.playing = False
#         self.step_ms = 300
#         self.acc_ms = 0.0
#         self.k = 0
#         self._prev_upper = None
#
#         # 当前场景 json
#         self.current_scenario_config: Dict[str, Any] = {}
#
#         # 顶层 tabs：固定两个 + 动态 JSON tab
#         self.tabs = QtWidgets.QTabWidget()
#         self.tabs.setTabsClosable(True)
#         self.tabs.tabCloseRequested.connect(self.on_top_tab_close_requested)
#         self.setCentralWidget(self.tabs)
#
#         self.tab_sim = self._build_simulation_tab()
#         self.tab_data = self._build_data_tab()
#
#         self.tabs.addTab(self.tab_sim, " Simulation (Run & View) ")
#         self.tabs.addTab(self.tab_data, " Raw Data Tables ")
#         self._hide_fixed_tab_close_buttons()
#
#         self._refresh_scenarios()
#
#         # 定时器（播放渲染层）
#         self.timer = QtCore.QTimer(self)
#         self.timer.timeout.connect(self._tick)
#         self.timer.start(16)
#         self.clock = QtCore.QElapsedTimer()
#         self.clock.start()
#
#     # -------------------------
#     # 顶层 Tab 关闭控制
#     # -------------------------
#     def _hide_fixed_tab_close_buttons(self):
#         bar = self.tabs.tabBar()
#         for idx in (0, 1):
#             bar.setTabButton(idx, QtWidgets.QTabBar.ButtonPosition.LeftSide, None)
#             bar.setTabButton(idx, QtWidgets.QTabBar.ButtonPosition.RightSide, None)
#
#     def on_top_tab_close_requested(self, index: int):
#         if index in (0, 1):
#             self._hide_fixed_tab_close_buttons()
#             return
#         w = self.tabs.widget(index)
#         self.tabs.removeTab(index)
#         if w is not None:
#             w.deleteLater()
#         self._hide_fixed_tab_close_buttons()
#
#     # -------------------------
#     # JSON 编辑（顶层 Tab）
#     # -------------------------
#     def _open_selected_json_as_top_tab(self):
#         scenario_name = self.combo_scenarios.currentText().strip()
#         if not scenario_name or "not found" in scenario_name or "No .json" in scenario_name:
#             QtWidgets.QMessageBox.warning(self, "提示", "请选择有效的场景文件。")
#             return
#
#         json_path = INPUT_DIR / f"{scenario_name}.json"
#         if not json_path.exists():
#             QtWidgets.QMessageBox.critical(self, "错误", f"文件不存在：\n{json_path}")
#             return
#
#         # 已打开则切换到该页
#         for i in range(2, self.tabs.count()):
#             w = self.tabs.widget(i)
#             if isinstance(w, JsonEditorPage) and Path(w.json_path) == json_path:
#                 self.tabs.setCurrentIndex(i)
#                 self._hide_fixed_tab_close_buttons()
#                 return
#
#         page = JsonEditorPage(json_path, input_dir=INPUT_DIR)
#         page.saved.connect(self._on_json_saved_refresh)
#
#         idx = self.tabs.addTab(page, f" {json_path.stem}.json ")
#         self.tabs.setCurrentIndex(idx)
#         self._hide_fixed_tab_close_buttons()
#
#     def _on_json_saved_refresh(self, saved_path_str: str):
#         saved_path = Path(saved_path_str)
#         self._refresh_scenarios()
#
#         if saved_path.exists() and saved_path.suffix.lower() == ".json":
#             try:
#                 if INPUT_DIR.exists() and saved_path.parent.resolve() == INPUT_DIR.resolve():
#                     stem = saved_path.stem
#                     idx = self.combo_scenarios.findText(stem)
#                     if idx >= 0:
#                         self.combo_scenarios.setCurrentIndex(idx)
#                 else:
#                     QtWidgets.QMessageBox.information(
#                         self,
#                         "提示",
#                         f"已保存：\n{saved_path}\n\n注意：只有放在 input 目录下的 JSON 才会出现在下拉框中。\n当前 input 目录：\n{INPUT_DIR}",
#                     )
#             except Exception:
#                 pass
#
#     # -------------------------
#     # UI 组织层：Simulation Tab
#     # -------------------------
#     def _build_simulation_tab(self):
#         wrapper = QtWidgets.QWidget()
#         main_layout = QtWidgets.QHBoxLayout(wrapper)
#         main_layout.setContentsMargins(0, 0, 0, 0)
#
#         splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
#         splitter.setHandleWidth(5)
#         splitter.setStyleSheet("QSplitter::handle { background-color: #DDD; }")
#         main_layout.addWidget(splitter)
#
#         # 左侧控制
#         left_panel = QtWidgets.QWidget()
#         left_panel.setMinimumWidth(320)
#         left_panel.setMaximumWidth(600)
#         left_panel.setStyleSheet("background-color: #F8F9FA; border-right: 1px solid #DDD;")
#
#         left_layout = QtWidgets.QVBoxLayout(left_panel)
#         left_layout.setContentsMargins(15, 15, 15, 15)
#         left_layout.setSpacing(15)
#
#         grp1 = QtWidgets.QGroupBox("1. Simulation Execution")
#         grp1.setStyleSheet(
#             "QGroupBox { font-weight: bold; border: 1px solid #CCC; border-radius: 6px; margin-top: 10px; }"
#             "QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; background-color: #F8F9FA;}"
#         )
#         l1 = QtWidgets.QVBoxLayout(grp1)
#         l1.setSpacing(10)
#         l1.setContentsMargins(10, 20, 10, 10)
#
#         l1.addWidget(QtWidgets.QLabel("Select Scenario (input/*.json):"))
#
#         row_scn = QtWidgets.QHBoxLayout()
#         self.combo_scenarios = QtWidgets.QComboBox()
#         self.combo_scenarios.currentTextChanged.connect(self.on_scenario_changed)
#         row_scn.addWidget(self.combo_scenarios, 1)
#
#         self.btn_open_json = QtWidgets.QPushButton("📂 Open")
#         self.btn_open_json.setFixedHeight(28)
#         self.btn_open_json.setStyleSheet(
#             "background:#1976D2; color:white; font-weight:bold; border-radius:4px; padding:4px 10px;"
#         )
#         self.btn_open_json.clicked.connect(self._open_selected_json_as_top_tab)
#         row_scn.addWidget(self.btn_open_json, 0)
#         l1.addLayout(row_scn)
#
#         time_layout = QtWidgets.QHBoxLayout()
#         time_layout.addWidget(QtWidgets.QLabel("Duration (s):"))
#         self.spin_duration = QtWidgets.QSpinBox()
#         self.spin_duration.setRange(1, 99999)
#         self.spin_duration.setValue(30)
#         time_layout.addWidget(self.spin_duration)
#         l1.addLayout(time_layout)
#
#         self.btn_run_sim = QtWidgets.QPushButton("🚀 Run Simulation")
#         self.btn_run_sim.setFixedHeight(40)
#         self.btn_run_sim.setStyleSheet("background-color: #4CAF50; color: white; font-weight: bold; border-radius: 4px;")
#         self.btn_run_sim.clicked.connect(self.on_run_simulation)
#         l1.addWidget(self.btn_run_sim)
#
#         self.txt_sim_log = QtWidgets.QTextEdit()
#         self.txt_sim_log.setPlaceholderText("Simulation logs will appear here...")
#         self.txt_sim_log.setReadOnly(True)
#         self.txt_sim_log.setMaximumHeight(500)
#         self.txt_sim_log.setStyleSheet("background-color: #222; color: #00E676; font-family: monospace; font-size: 11px; border-radius: 4px;")
#         l1.addWidget(self.txt_sim_log)
#
#         left_layout.addWidget(grp1, 0)
#
#         grp2 = QtWidgets.QGroupBox("2. Load Data Sources")
#         grp2.setStyleSheet(
#             "QGroupBox { font-weight: bold; border: 1px solid #CCC; border-radius: 6px; margin-top: 10px; }"
#             "QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; background-color: #F8F9FA;}"
#         )
#         l2 = QtWidgets.QVBoxLayout(grp2)
#         l2.setSpacing(8)
#         l2.setContentsMargins(10, 20, 10, 10)
#
#         self.lbl_status = QtWidgets.QLabel("Status: No data loaded")
#         self.lbl_status.setStyleSheet("color: #666; font-size: 11px;")
#         l2.addWidget(self.lbl_status)
#
#         self.btn_load_auto = self._create_styled_btn("⚡ 一键自动加载 (Auto Load)", "#673AB7")
#         self.btn_load_auto.clicked.connect(self.on_load_hardcoded_files)
#         l2.addWidget(self.btn_load_auto)
#         left_layout.addWidget(grp2, 0)
#
#         grp3 = QtWidgets.QGroupBox("3. Playback Controls")
#         grp3.setStyleSheet(
#             "QGroupBox { font-weight: bold; border: 1px solid #CCC; border-radius: 6px; margin-top: 10px; }"
#             "QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; background-color: #F8F9FA;}"
#         )
#         l3 = QtWidgets.QVBoxLayout(grp3)
#         l3.setContentsMargins(10, 20, 10, 10)
#
#         row_btns = QtWidgets.QHBoxLayout()
#         self.btn_play = self._create_styled_btn("▶ Play", "#66BB6A")
#         self.btn_pause = self._create_styled_btn("⏸ Pause", "#FFA726")
#         self.btn_step = self._create_styled_btn("⏭ Step", "#78909C")
#         self.btn_reset = self._create_styled_btn("↺ Reset", "#EF5350")
#         row_btns.addWidget(self.btn_play)
#         row_btns.addWidget(self.btn_pause)
#         row_btns.addWidget(self.btn_step)
#         row_btns.addWidget(self.btn_reset)
#         l3.addLayout(row_btns)
#
#         l3.addWidget(QtWidgets.QLabel("Speed (ms/step):"))
#         self.speed_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
#         self.speed_slider.setRange(50, 2000)
#         self.speed_slider.setValue(300)
#         l3.addWidget(self.speed_slider)
#
#         left_layout.addWidget(grp3, 0)
#         left_layout.addStretch()
#
#         # 右侧显示
#         right_panel = QtWidgets.QWidget()
#         right_panel.setStyleSheet("background-color: white;")
#         right_layout = QtWidgets.QVBoxLayout(right_panel)
#         right_layout.setContentsMargins(10, 10, 10, 10)
#
#         self.view_container = QtWidgets.QFrame()
#         self.view_container.setStyleSheet("border: 1px solid #DDD; border-radius: 4px;")
#         self.vc_layout = QtWidgets.QVBoxLayout(self.view_container)
#
#         self.phys_panel = QtWidgets.QLabel("Loading layout...")
#         self.vc_layout.addWidget(self.phys_panel)
#
#         bottom_bar = QtWidgets.QWidget()
#         bottom_bar.setFixedHeight(50)
#         bb_layout = QtWidgets.QHBoxLayout(bottom_bar)
#
#         self.lbl_time = QtWidgets.QLabel("t=0.00")
#         self.lbl_time.setFixedWidth(80)
#         self.lbl_time.setStyleSheet("font-family: monospace; font-size: 14px; font-weight: bold; color: #333;")
#
#         self.frame_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
#         self.frame_slider.setStyleSheet(
#             "QSlider::groove:horizontal { height: 8px; background: #E0E0E0; border-radius: 4px; }"
#             "QSlider::handle:horizontal { background: #4A90E2; width: 16px; margin: -4px 0; border-radius: 8px; border: 1px solid #357ABD; }"
#             "QSlider::sub-page:horizontal { background: #A4C6E9; border-radius: 4px; }"
#         )
#
#         bb_layout.addWidget(QtWidgets.QLabel("Timeline:"))
#         bb_layout.addWidget(self.frame_slider)
#         bb_layout.addWidget(self.lbl_time)
#
#         right_layout.addWidget(self.view_container, 1)
#         right_layout.addWidget(bottom_bar, 0)
#
#         splitter.addWidget(left_panel)
#         splitter.addWidget(right_panel)
#         splitter.setSizes([350, 1150])
#
#         # 信号绑定
#         self.btn_play.clicked.connect(self.on_play)
#         self.btn_pause.clicked.connect(self.on_pause)
#         self.btn_step.clicked.connect(self.on_step)
#         self.btn_reset.clicked.connect(self.on_reset)
#         self.speed_slider.valueChanged.connect(lambda v: setattr(self, "step_ms", v))
#         self.frame_slider.valueChanged.connect(self.on_seek)
#
#         return wrapper
#
#     def _create_styled_btn(self, text, base_color):
#         btn = QtWidgets.QPushButton(text)
#         btn.setStyleSheet(
#             f"QPushButton {{ background-color: {base_color}; color: white; border: none; padding: 6px; "
#             f"border-radius: 4px; font-weight: bold; text-align: left; padding-left: 15px; }} "
#             f"QPushButton:hover {{ background-color: {base_color}DD; }} "
#             f"QPushButton:pressed {{ background-color: #555555; }}"
#         )
#         btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
#         return btn
#
#     # -------------------------
#     # UI 组织层：Raw Data Tables
#     # -------------------------
#     def _build_data_tab(self):
#         w = QtWidgets.QWidget()
#         layout = QtWidgets.QVBoxLayout(w)
#         self.data_tabs = QtWidgets.QTabWidget()
#         layout.addWidget(self.data_tabs)
#
#         self.view_out, self.model_out = self._add_table_tab_helper("Outer")
#         self.view_in, self.model_in = self._add_table_tab_helper("Inner")
#         return w
#
#     def _add_table_tab_helper(self, name: str):
#         view = QtWidgets.QTableView()
#         model = DataFrameModel()
#         view.setModel(model)
#         view.setAlternatingRowColors(True)
#         t = QtWidgets.QWidget()
#         l = QtWidgets.QVBoxLayout(t)
#         l.addWidget(view)
#         self.data_tabs.addTab(t, name)
#         return view, model
#
#     def _add_table_tab_dynamic(self, name: str):
#         return self._add_table_tab_helper(name)
#
#     # -------------------------
#     # 场景刷新 / 选择变化
#     # -------------------------
#     def _refresh_scenarios(self):
#         self.combo_scenarios.blockSignals(True)
#         self.combo_scenarios.clear()
#
#         if not INPUT_DIR.exists():
#             self.combo_scenarios.addItem("input folder not found")
#             self.combo_scenarios.blockSignals(False)
#             return
#
#         files = sorted(glob.glob(str(INPUT_DIR / "*.json")))
#         if not files:
#             self.combo_scenarios.addItem("No .json files found")
#             self.combo_scenarios.blockSignals(False)
#             return
#
#         for f in files:
#             self.combo_scenarios.addItem(Path(f).stem)
#
#         self.combo_scenarios.blockSignals(False)
#
#         if self.combo_scenarios.count() > 0:
#             self.on_scenario_changed(self.combo_scenarios.currentText())
#
#     def on_scenario_changed(self, scenario_name: str):
#         if not scenario_name or "not found" in scenario_name or "No .json" in scenario_name:
#             return
#
#         json_path = INPUT_DIR / f"{scenario_name}.json"
#         if not json_path.exists():
#             return
#
#         try:
#             new_config = json.loads(json_path.read_text(encoding="utf-8"))
#             self.current_scenario_config = new_config
#
#             if self.phys_panel:
#                 self.vc_layout.removeWidget(self.phys_panel)
#                 self.phys_panel.deleteLater()
#
#             self.phys_panel = PhysicalPanel(new_config)
#             self.vc_layout.addWidget(self.phys_panel)
#
#             self.lbl_status.setText(f"Layout Updated: {scenario_name}")
#             self.on_reset()
#         except Exception as e:
#             self.lbl_status.setText(f"Error loading layout: {e}")
#
#     # -------------------------
#     # 仿真分析层：Run Simulation（worker 在 components 文件）
#     # -------------------------
#     def on_run_simulation(self):
#         name = self.combo_scenarios.currentText()
#         if not name or "not found" in name or "No .json" in name:
#             QtWidgets.QMessageBox.warning(self, "提示", "请选择有效的场景文件。")
#             return
#
#         self.btn_run_sim.setEnabled(False)
#         self.btn_run_sim.setText("Running...")
#         self.txt_sim_log.clear()
#
#         self.sim_worker = SimulationWorker(name, self.spin_duration.value())
#         self.sim_worker.log_signal.connect(self.update_sim_log)
#         self.sim_worker.finished_signal.connect(self.on_sim_finished)
#         self.sim_worker.error_signal.connect(self.on_sim_error)
#         self.sim_worker.start()
#
#     def update_sim_log(self, text: str):
#         self.txt_sim_log.append(text)
#         sb = self.txt_sim_log.verticalScrollBar()
#         sb.setValue(sb.maximum())
#
#     def on_sim_finished(self):
#         self.btn_run_sim.setEnabled(True)
#         self.btn_run_sim.setText("🚀 Run Simulation")
#         self.txt_sim_log.append("\n✅ Simulation Completed.")
#         QtWidgets.QMessageBox.information(self, "Done", "仿真已完成，请使用下方的 Auto Load 按钮加载数据。")
#
#     def on_sim_error(self, err_msg: str):
#         self.btn_run_sim.setEnabled(True)
#         self.btn_run_sim.setText("🚀 Run Simulation")
#         self.txt_sim_log.append(f"\n❌ Error:\n{err_msg}")
#         QtWidgets.QMessageBox.critical(self, "Simulation Error", f"仿真出错:\n{err_msg}")
#
#     # -------------------------
#     # 数据加载：Auto Load（解析层在 components 文件）
#     # -------------------------
#     def on_load_hardcoded_files(self):
#         if not DEFAULT_CSV_DIR.exists():
#             QtWidgets.QMessageBox.critical(self, "错误", f"默认文件夹不存在:\n{DEFAULT_CSV_DIR}")
#             return
#
#         cfg = self.current_scenario_config
#         if not cfg:
#             QtWidgets.QMessageBox.warning(self, "警告", "当前配置为空，请检查 JSON 文件。")
#             return
#
#         self.lbl_status.setText("Auto matching files dynamically...")
#         loaded_list = []
#         all_csvs = list(DEFAULT_CSV_DIR.glob("*.csv"))
#         if not all_csvs:
#             QtWidgets.QMessageBox.warning(self, "警告", "输出目录下没有找到任何 CSV 文件。\n请先运行仿真。")
#             return
#
#         def find_file_by_id(target_id):
#             if not target_id:
#                 return None
#             t = str(target_id).lower()
#             for p in all_csvs:
#                 if t in p.name.lower():
#                     return p
#             return None
#
#         # Outer
#         outer_list = cfg.get("outer_rack", [])
#         if outer_list:
#             oid = outer_list[0].get("id")
#             f_path = find_file_by_id(oid)
#             if f_path:
#                 self._execute_load_outer(f_path)
#                 self.data_tabs.setTabText(0, oid)
#                 loaded_list.append(f"✅ Outer ({oid})")
#             else:
#                 loaded_list.append(f"❌ Missing Outer: {oid}")
#
#         # Inner
#         inner_list = cfg.get("inner_rack", [])
#         if inner_list:
#             iid = inner_list[0].get("id")
#             f_path = find_file_by_id(iid)
#             if f_path:
#                 self._execute_load_inner(f_path)
#                 self.data_tabs.setTabText(1, iid)
#                 loaded_list.append(f"✅ Inner ({iid})")
#             else:
#                 loaded_list.append(f"❌ Missing Inner: {iid}")
#
#         # 清理旧 conveyors tabs
#         while self.data_tabs.count() > 2:
#             self.data_tabs.removeTab(2)
#         self.conveyor_data.clear()
#
#         conv_configs = cfg.get("conveyors", [])
#         if not hasattr(self.phys_panel, "devices"):
#             QtWidgets.QMessageBox.warning(self, "Error", "Physical Panel not ready.")
#             return
#
#         for c_cfg in conv_configs:
#             cid = c_cfg.get("id")
#             f_path = find_file_by_id(cid)
#             real_widget = self.phys_panel.devices.get(cid)
#
#             if f_path and real_widget:
#                 try:
#                     # 注意：ConveyorCellState 由 AII_qt 导入，这里传给解析函数
#                     df, frames, times, n = load_conveyor_frames(f_path, cid, ConveyorCellState)
#
#                     view, model = self._add_table_tab_dynamic(cid)
#                     model.set_df(df)
#                     view.resizeColumnsToContents()
#
#                     real_widget.set_total_slots(n)
#
#                     self.conveyor_data[cid] = {
#                         "frames": frames,
#                         "times": times,
#                         "widget": real_widget,
#                         "model": model,
#                         "view": view,
#                     }
#                     loaded_list.append(f"✅ Conv ({cid})")
#                 except Exception as e:
#                     loaded_list.append(f"⚠️ Error {cid}: {e}")
#             else:
#                 if not f_path:
#                     loaded_list.append(f"⚪ No CSV for: {cid} (Skipped)")
#                 elif not real_widget:
#                     loaded_list.append(f"❌ Widget Missing: {cid}")
#
#         self.on_reset()
#         QtCore.QTimer.singleShot(100, lambda: self.phys_panel.update())
#
#         msg = "动态加载报告：\n" + ", ".join(loaded_list)
#         QtWidgets.QMessageBox.information(self, "加载成功", msg)
#         self.lbl_status.setText(f"Loaded {len(self.conveyor_data)} conveyors dynamically.")
#
#     def _execute_load_outer(self, path: Path):
#         try:
#             self.outer_df, self.outer_frames = load_outer_frames(path)
#             self.model_out.set_df(self.outer_df)
#             self.view_out.resizeColumnsToContents()
#             self.frame_slider.setMaximum(max(0, len(self.outer_frames) - 1))
#             self.on_reset()
#             if self.outer_frames and hasattr(self.phys_panel, "outer_widget"):
#                 self.phys_panel.outer_widget.set_total_slots(self.outer_frames[0].total)
#                 QtCore.QTimer.singleShot(50, lambda: self.phys_panel.update())
#         except Exception as e:
#             print(f"Error loading Outer: {e}")
#
#     def _execute_load_inner(self, path: Path):
#         try:
#             self.inner_frames = load_inner_frames_raw(path)
#             self.inner_df = pd.read_csv(path)
#             self.model_in.set_df(self.inner_df)
#             self.view_in.resizeColumnsToContents()
#             if hasattr(self.phys_panel, "inner_widget"):
#                 self.phys_panel.inner_widget.set_frames(self.inner_frames)
#         except Exception as e:
#             print(f"Error loading Inner: {e}")
#
#     # -------------------------
#     # 播放渲染层
#     # -------------------------
#     def on_play(self):
#         self.playing = True
#         self.clock.restart()
#
#     def on_pause(self):
#         self.playing = False
#
#     def on_reset(self):
#         self.playing = False
#         self.k = 0
#         self.acc_ms = 0.0
#         self._prev_upper = None
#         self.frame_slider.setValue(0)
#
#         for _, data in self.conveyor_data.items():
#             w = data.get("widget")
#             if w:
#                 w.clear()
#
#         self._render_scene(logic_step=False)
#
#     def on_step(self):
#         self.playing = False
#         if self.outer_frames and self.k < len(self.outer_frames) - 1:
#             self.k += 1
#             self.frame_slider.setValue(self.k)
#             self._render_scene(logic_step=True)
#
#     def on_seek(self, val: int):
#         self.playing = False
#         self.k = val
#         self._render_scene(logic_step=False)
#
#     def _tick(self):
#         # outer 的动画 tick
#         if hasattr(self.phys_panel, "outer_widget") and self.phys_panel.outer_widget:
#             self.phys_panel.outer_widget.tick_anim()
#
#         if not self.playing or not self.outer_frames:
#             return
#
#         dt = self.clock.restart()
#         self.acc_ms += dt
#         if self.acc_ms >= self.step_ms:
#             steps = int(self.acc_ms // self.step_ms)
#             self.acc_ms %= self.step_ms
#             if self.k + steps < len(self.outer_frames):
#                 self.k += steps
#             else:
#                 self.k = len(self.outer_frames) - 1
#                 self.playing = False
#
#             self.frame_slider.blockSignals(True)
#             self.frame_slider.setValue(self.k)
#             self.frame_slider.blockSignals(False)
#
#             self._render_scene(logic_step=True)
#         else:
#             self._render_scene(logic_step=False)
#
#     def _render_scene(self, logic_step: bool = False):
#         if not self.outer_frames:
#             return
#
#         f_curr = self.outer_frames[self.k]
#         if self.k < len(self.outer_frames) - 1:
#             f_next = self.outer_frames[self.k + 1]
#             alpha = self.acc_ms / self.step_ms if self.step_ms > 1e-9 else 0.0
#             cur_time = f_curr.t + (f_next.t - f_curr.t) * alpha
#         else:
#             cur_time = f_curr.t
#
#         self.lbl_time.setText(f"t={cur_time:.2f}")
#
#         # Outer + 红绿灯 + 掉球触发
#         if hasattr(self.phys_panel, "outer_widget") and self.phys_panel.outer_widget:
#             if logic_step:
#                 if self._prev_upper is not None and f_curr.upper < self._prev_upper:
#                     self.phys_panel.outer_widget.transfer_one_from_right()
#                 self._prev_upper = f_curr.upper
#
#             self.phys_panel.outer_widget.set_state(f_curr.upper, f_curr.lower)
#             self.phys_panel.outer_widget.set_stall_status(f_curr.stall)
#
#         # Inner：按时间更新
#         if self.inner_frames and hasattr(self.phys_panel, "inner_widget") and self.phys_panel.inner_widget:
#             self.phys_panel.inner_widget.set_time(cur_time)
#
#         # Conveyors：按时间取帧更新
#         for _, data in self.conveyor_data.items():
#             frames = data.get("frames")
#             times = data.get("times")
#             widget = data.get("widget")
#             if widget and frames:
#                 fr = pick_conveyor_frame(frames, times, cur_time)
#                 if fr:
#                     widget.set_cells(fr.cells)
#
#
# def main():
#     app = QtWidgets.QApplication(sys.argv)
#     win = MainWindow()
#     win.show()
#     sys.exit(app.exec())
#
#
# if __name__ == "__main__":
#     main()

# ======================
# chain_app_new.py  V2.5 (Main) (patched)
# ======================
# 基础配置与依赖层 + UI 组织层 + 播放渲染层（主文件）
from __future__ import annotations
import sys
import glob
import json
from pathlib import Path
from typing import List, Dict, Any
import pandas as pd
from PyQt6 import QtCore, QtWidgets

# --- AII_qt（物理面板/内循环帧/传送带 cell 类型）---
from AII_qt import (
    PhysicalPanel,
    Frame,
    load_frames_long as load_inner_frames_raw,
    ConveyorCellState,
)

# --调用的组件文件（数据解析/表格/仿真worker/json编辑）--
from chain_app_components import (
    OuterFrame,
    load_outer_frames,
    ConveyorFrame,
    load_conveyor_frames,
    pick_conveyor_frame,
    DataFrameModel,
    SimulationWorker,
    JsonEditorPage,
)

# ==========================================
# [配置] 路径配置（基础配置与依赖层）
# ==========================================
WEIJIA_BASE_DIR = Path(__file__).parent.parent.parent

DEFAULT_CSV_DIR = WEIJIA_BASE_DIR / r"weijia_sim\output"
if not DEFAULT_CSV_DIR.exists():
    DEFAULT_CSV_DIR = Path.cwd() / "output"
    if not DEFAULT_CSV_DIR.exists():
        DEFAULT_CSV_DIR = Path.cwd()

INPUT_DIR = WEIJIA_BASE_DIR / r"weijia_sim\input"
if not INPUT_DIR.exists():
    INPUT_DIR = Path.cwd() / "input"


# =========================
# 主窗口（UI 组织层 + 播放渲染层）
# =========================
class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Unified Sim: Dynamic Control & Visualization (V2.5 - Split)")
        self.resize(1500, 900)

        # 动态数据存储
        self.conveyor_data: Dict[str, Any] = {}

        # Outer / Inner
        self.outer_frames: List[OuterFrame] = []
        self.outer_df = None
        self.inner_frames: List[Frame] = []
        self.inner_df = None

        # 播放状态
        self.playing = False
        self.step_ms = 300
        self.acc_ms = 0.0
        self.k = 0
        self._prev_upper = None

        # 当前场景 json
        self.current_scenario_config: Dict[str, Any] = {}

        # 顶层 tabs：固定两个 + 动态 JSON tab
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self.on_top_tab_close_requested)
        self.setCentralWidget(self.tabs)

        self.tab_sim = self._build_simulation_tab()
        self.tab_data = self._build_data_tab()

        self.tabs.addTab(self.tab_sim, " Simulation (Run & View) ")
        self.tabs.addTab(self.tab_data, " Raw Data Tables ")
        self._hide_fixed_tab_close_buttons()

        self._refresh_scenarios()

        # 定时器（播放渲染层）
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(16)
        self.clock = QtCore.QElapsedTimer()
        self.clock.start()

    # -------------------------
    # 顶层 Tab 关闭控制
    # -------------------------
    def _hide_fixed_tab_close_buttons(self):
        bar = self.tabs.tabBar()
        for idx in (0, 1):
            bar.setTabButton(idx, QtWidgets.QTabBar.ButtonPosition.LeftSide, None)
            bar.setTabButton(idx, QtWidgets.QTabBar.ButtonPosition.RightSide, None)

    def on_top_tab_close_requested(self, index: int):
        if index in (0, 1):
            self._hide_fixed_tab_close_buttons()
            return
        w = self.tabs.widget(index)
        self.tabs.removeTab(index)
        if w is not None:
            w.deleteLater()
        self._hide_fixed_tab_close_buttons()

    # -------------------------
    # JSON 编辑（顶层 Tab）
    # -------------------------
    def _open_selected_json_as_top_tab(self):
        scenario_name = self.combo_scenarios.currentText().strip()
        if not scenario_name or "not found" in scenario_name or "No .json" in scenario_name:
            QtWidgets.QMessageBox.warning(self, "提示", "请选择有效的场景文件。")
            return

        json_path = INPUT_DIR / f"{scenario_name}.json"
        if not json_path.exists():
            QtWidgets.QMessageBox.critical(self, "错误", f"文件不存在：\n{json_path}")
            return

        # 已打开则切换到该页
        for i in range(2, self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, JsonEditorPage) and Path(w.json_path) == json_path:
                self.tabs.setCurrentIndex(i)
                self._hide_fixed_tab_close_buttons()
                return

        page = JsonEditorPage(json_path, input_dir=INPUT_DIR)
        page.saved.connect(self._on_json_saved_refresh)

        idx = self.tabs.addTab(page, f" {json_path.stem}.json ")
        self.tabs.setCurrentIndex(idx)
        self._hide_fixed_tab_close_buttons()

    def _on_json_saved_refresh(self, saved_path_str: str):
        saved_path = Path(saved_path_str)
        self._refresh_scenarios()

        if saved_path.exists() and saved_path.suffix.lower() == ".json":
            try:
                if INPUT_DIR.exists() and saved_path.parent.resolve() == INPUT_DIR.resolve():
                    stem = saved_path.stem
                    idx = self.combo_scenarios.findText(stem)
                    if idx >= 0:
                        self.combo_scenarios.setCurrentIndex(idx)
                else:
                    QtWidgets.QMessageBox.information(
                        self,
                        "提示",
                        f"已保存：\n{saved_path}\n\n注意：只有放在 input 目录下的 JSON 才会出现在下拉框中。\n当前 input 目录：\n{INPUT_DIR}",
                    )
            except Exception:
                pass

    # -------------------------
    # UI 组织层：Simulation Tab
    # -------------------------
    def _build_simulation_tab(self):
        wrapper = QtWidgets.QWidget()
        main_layout = QtWidgets.QHBoxLayout(wrapper)
        main_layout.setContentsMargins(0, 0, 0, 0)

        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        splitter.setHandleWidth(5)
        splitter.setStyleSheet("QSplitter::handle { background-color: #DDD; }")
        main_layout.addWidget(splitter)

        # 左侧控制
        left_panel = QtWidgets.QWidget()
        left_panel.setMinimumWidth(320)
        left_panel.setMaximumWidth(600)
        left_panel.setStyleSheet("background-color: #F8F9FA; border-right: 1px solid #DDD;")

        left_layout = QtWidgets.QVBoxLayout(left_panel)
        left_layout.setContentsMargins(15, 15, 15, 15)
        left_layout.setSpacing(15)

        grp1 = QtWidgets.QGroupBox("1. Simulation Execution")
        grp1.setStyleSheet(
            "QGroupBox { font-weight: bold; border: 1px solid #CCC; border-radius: 6px; margin-top: 10px; }"
            "QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; background-color: #F8F9FA;}"
        )
        l1 = QtWidgets.QVBoxLayout(grp1)
        l1.setSpacing(10)
        l1.setContentsMargins(10, 20, 10, 10)

        l1.addWidget(QtWidgets.QLabel("Select Scenario (input/*.json):"))

        row_scn = QtWidgets.QHBoxLayout()
        self.combo_scenarios = QtWidgets.QComboBox()
        self.combo_scenarios.currentTextChanged.connect(self.on_scenario_changed)
        row_scn.addWidget(self.combo_scenarios, 1)

        self.btn_open_json = QtWidgets.QPushButton("📂 Open")
        self.btn_open_json.setFixedHeight(28)
        self.btn_open_json.setStyleSheet(
            "background:#1976D2; color:white; font-weight:bold; border-radius:4px; padding:4px 10px;"
        )
        self.btn_open_json.clicked.connect(self._open_selected_json_as_top_tab)
        row_scn.addWidget(self.btn_open_json, 0)
        l1.addLayout(row_scn)

        time_layout = QtWidgets.QHBoxLayout()
        time_layout.addWidget(QtWidgets.QLabel("Duration (s):"))
        self.spin_duration = QtWidgets.QSpinBox()
        self.spin_duration.setRange(1, 99999)
        self.spin_duration.setValue(30)
        time_layout.addWidget(self.spin_duration)
        l1.addLayout(time_layout)

        self.btn_run_sim = QtWidgets.QPushButton("🚀 Run Simulation")
        self.btn_run_sim.setFixedHeight(40)
        self.btn_run_sim.setStyleSheet("background-color: #4CAF50; color: white; font-weight: bold; border-radius: 4px;")
        self.btn_run_sim.clicked.connect(self.on_run_simulation)
        l1.addWidget(self.btn_run_sim)

        self.txt_sim_log = QtWidgets.QTextEdit()
        self.txt_sim_log.setPlaceholderText("Simulation logs will appear here...")
        self.txt_sim_log.setReadOnly(True)
        self.txt_sim_log.setMaximumHeight(500)
        self.txt_sim_log.setStyleSheet("background-color: #222; color: #00E676; font-family: monospace; font-size: 11px; border-radius: 4px;")
        l1.addWidget(self.txt_sim_log)

        left_layout.addWidget(grp1, 0)

        grp2 = QtWidgets.QGroupBox("2. Load Data Sources")
        grp2.setStyleSheet(
            "QGroupBox { font-weight: bold; border: 1px solid #CCC; border-radius: 6px; margin-top: 10px; }"
            "QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; background-color: #F8F9FA;}"
        )
        l2 = QtWidgets.QVBoxLayout(grp2)
        l2.setSpacing(8)
        l2.setContentsMargins(10, 20, 10, 10)

        self.lbl_status = QtWidgets.QLabel("Status: No data loaded")
        self.lbl_status.setStyleSheet("color: #666; font-size: 11px;")
        l2.addWidget(self.lbl_status)

        self.btn_load_auto = self._create_styled_btn("⚡ 一键自动加载 (Auto Load)", "#673AB7")
        self.btn_load_auto.clicked.connect(self.on_load_hardcoded_files)
        l2.addWidget(self.btn_load_auto)
        left_layout.addWidget(grp2, 0)

        grp3 = QtWidgets.QGroupBox("3. Playback Controls")
        grp3.setStyleSheet(
            "QGroupBox { font-weight: bold; border: 1px solid #CCC; border-radius: 6px; margin-top: 10px; }"
            "QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; background-color: #F8F9FA;}"
        )
        l3 = QtWidgets.QVBoxLayout(grp3)
        l3.setContentsMargins(10, 20, 10, 10)

        row_btns = QtWidgets.QHBoxLayout()
        self.btn_play = self._create_styled_btn("▶ Play", "#66BB6A")
        self.btn_pause = self._create_styled_btn("⏸ Pause", "#FFA726")
        self.btn_step = self._create_styled_btn("⏭ Step", "#78909C")
        self.btn_reset = self._create_styled_btn("↺ Reset", "#EF5350")
        row_btns.addWidget(self.btn_play)
        row_btns.addWidget(self.btn_pause)
        row_btns.addWidget(self.btn_step)
        row_btns.addWidget(self.btn_reset)
        l3.addLayout(row_btns)

        l3.addWidget(QtWidgets.QLabel("Speed (ms/step):"))
        self.speed_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.speed_slider.setRange(50, 2000)
        self.speed_slider.setValue(300)
        l3.addWidget(self.speed_slider)

        left_layout.addWidget(grp3, 0)
        left_layout.addStretch()

        # 右侧显示
        right_panel = QtWidgets.QWidget()
        right_panel.setStyleSheet("background-color: white;")
        right_layout = QtWidgets.QVBoxLayout(right_panel)
        right_layout.setContentsMargins(10, 10, 10, 10)

        self.view_container = QtWidgets.QFrame()
        self.view_container.setStyleSheet("border: 1px solid #DDD; border-radius: 4px;")
        self.vc_layout = QtWidgets.QVBoxLayout(self.view_container)

        self.phys_panel = QtWidgets.QLabel("Loading layout...")
        self.vc_layout.addWidget(self.phys_panel)

        bottom_bar = QtWidgets.QWidget()
        bottom_bar.setFixedHeight(50)
        bb_layout = QtWidgets.QHBoxLayout(bottom_bar)

        self.lbl_time = QtWidgets.QLabel("t=0.00")
        self.lbl_time.setFixedWidth(80)
        self.lbl_time.setStyleSheet("font-family: monospace; font-size: 14px; font-weight: bold; color: #333;")

        self.frame_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.frame_slider.setStyleSheet(
            "QSlider::groove:horizontal { height: 8px; background: #E0E0E0; border-radius: 4px; }"
            "QSlider::handle:horizontal { background: #4A90E2; width: 16px; margin: -4px 0; border-radius: 8px; border: 1px solid #357ABD; }"
            "QSlider::sub-page:horizontal { background: #A4C6E9; border-radius: 4px; }"
        )

        bb_layout.addWidget(QtWidgets.QLabel("Timeline:"))
        bb_layout.addWidget(self.frame_slider)
        bb_layout.addWidget(self.lbl_time)

        right_layout.addWidget(self.view_container, 1)
        right_layout.addWidget(bottom_bar, 0)

        splitter.addWidget(left_panel)
        splitter.addWidget(right_panel)
        splitter.setSizes([350, 1150])

        # 信号绑定
        self.btn_play.clicked.connect(self.on_play)
        self.btn_pause.clicked.connect(self.on_pause)
        self.btn_step.clicked.connect(self.on_step)
        self.btn_reset.clicked.connect(self.on_reset)
        self.speed_slider.valueChanged.connect(lambda v: setattr(self, "step_ms", v))
        self.frame_slider.valueChanged.connect(self.on_seek)

        return wrapper

    def _create_styled_btn(self, text, base_color):
        btn = QtWidgets.QPushButton(text)
        btn.setStyleSheet(
            f"QPushButton {{ background-color: {base_color}; color: white; border: none; padding: 6px; "
            f"border-radius: 4px; font-weight: bold; text-align: left; padding-left: 15px; }} "
            f"QPushButton:hover {{ background-color: {base_color}DD; }} "
            f"QPushButton:pressed {{ background-color: #555555; }}"
        )
        btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        return btn

    # -------------------------
    # UI 组织层：Raw Data Tables
    # -------------------------
    def _build_data_tab(self):
        w = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(w)
        self.data_tabs = QtWidgets.QTabWidget()
        layout.addWidget(self.data_tabs)

        self.view_out, self.model_out = self._add_table_tab_helper("Outer")
        self.view_in, self.model_in = self._add_table_tab_helper("Inner")
        return w

    def _add_table_tab_helper(self, name: str):
        view = QtWidgets.QTableView()
        model = DataFrameModel()
        view.setModel(model)
        view.setAlternatingRowColors(True)
        t = QtWidgets.QWidget()
        l = QtWidgets.QVBoxLayout(t)
        l.addWidget(view)
        self.data_tabs.addTab(t, name)
        return view, model

    def _add_table_tab_dynamic(self, name: str):
        return self._add_table_tab_helper(name)

    # -------------------------
    # 场景刷新 / 选择变化
    # -------------------------
    def _refresh_scenarios(self):
        self.combo_scenarios.blockSignals(True)
        self.combo_scenarios.clear()

        if not INPUT_DIR.exists():
            self.combo_scenarios.addItem("input folder not found")
            self.combo_scenarios.blockSignals(False)
            return

        files = sorted(glob.glob(str(INPUT_DIR / "*.json")))
        if not files:
            self.combo_scenarios.addItem("No .json files found")
            self.combo_scenarios.blockSignals(False)
            return

        for f in files:
            self.combo_scenarios.addItem(Path(f).stem)

        self.combo_scenarios.blockSignals(False)

        if self.combo_scenarios.count() > 0:
            self.on_scenario_changed(self.combo_scenarios.currentText())

    def on_scenario_changed(self, scenario_name: str):
        if not scenario_name or "not found" in scenario_name or "No .json" in scenario_name:
            return

        json_path = INPUT_DIR / f"{scenario_name}.json"
        if not json_path.exists():
            return

        try:
            new_config = json.loads(json_path.read_text(encoding="utf-8"))
            self.current_scenario_config = new_config

            if self.phys_panel:
                self.vc_layout.removeWidget(self.phys_panel)
                self.phys_panel.deleteLater()

            self.phys_panel = PhysicalPanel(new_config)
            self.vc_layout.addWidget(self.phys_panel)

            self.lbl_status.setText(f"Layout Updated: {scenario_name}")
            self.on_reset()
        except Exception as e:
            self.lbl_status.setText(f"Error loading layout: {e}")

    # -------------------------
    # 仿真分析层：Run Simulation
    # -------------------------
    def on_run_simulation(self):
        name = self.combo_scenarios.currentText()
        if not name or "not found" in name or "No .json" in name:
            QtWidgets.QMessageBox.warning(self, "提示", "请选择有效的场景文件。")
            return

        self.btn_run_sim.setEnabled(False)
        self.btn_run_sim.setText("Running...")
        self.txt_sim_log.clear()

        self.sim_worker = SimulationWorker(name, self.spin_duration.value())
        self.sim_worker.log_signal.connect(self.update_sim_log)
        self.sim_worker.finished_signal.connect(self.on_sim_finished)
        self.sim_worker.error_signal.connect(self.on_sim_error)
        self.sim_worker.start()

    def update_sim_log(self, text: str):
        self.txt_sim_log.append(text)
        sb = self.txt_sim_log.verticalScrollBar()
        sb.setValue(sb.maximum())

    def on_sim_finished(self):
        self.btn_run_sim.setEnabled(True)
        self.btn_run_sim.setText("🚀 Run Simulation")
        self.txt_sim_log.append("\n✅ Simulation Completed.")
        QtWidgets.QMessageBox.information(self, "Done", "仿真已完成，请使用下方的 Auto Load 按钮加载数据。")

    def on_sim_error(self, err_msg: str):
        self.btn_run_sim.setEnabled(True)
        self.btn_run_sim.setText("🚀 Run Simulation")
        self.txt_sim_log.append(f"\n❌ Error:\n{err_msg}")
        QtWidgets.QMessageBox.critical(self, "Simulation Error", f"仿真出错:\n{err_msg}")

    # -------------------------
    # 数据加载：Auto Load
    # -------------------------
    def on_load_hardcoded_files(self):
        if not DEFAULT_CSV_DIR.exists():
            QtWidgets.QMessageBox.critical(self, "错误", f"默认文件夹不存在:\n{DEFAULT_CSV_DIR}")
            return

        cfg = self.current_scenario_config
        if not cfg:
            QtWidgets.QMessageBox.warning(self, "警告", "当前配置为空，请检查 JSON 文件。")
            return

        self.lbl_status.setText("Auto matching files dynamically...")
        loaded_list = []
        all_csvs = list(DEFAULT_CSV_DIR.glob("*.csv"))
        if not all_csvs:
            QtWidgets.QMessageBox.warning(self, "警告", "输出目录下没有找到任何 CSV 文件。\n请先运行仿真。")
            return

        def find_file_by_id(target_id):
            if not target_id:
                return None
            t = str(target_id).lower()
            for p in all_csvs:
                if t in p.name.lower():
                    return p
            return None

        # Outer
        outer_list = cfg.get("outer_rack", [])
        if outer_list:
            oid = outer_list[0].get("id")
            f_path = find_file_by_id(oid)
            if f_path:
                self._execute_load_outer(f_path)
                self.data_tabs.setTabText(0, oid)
                loaded_list.append(f"✅ Outer ({oid})")
            else:
                loaded_list.append(f"❌ Missing Outer: {oid}")

        # Inner
        inner_list = cfg.get("inner_rack", [])
        if inner_list:
            iid = inner_list[0].get("id")
            f_path = find_file_by_id(iid)
            if f_path:
                self._execute_load_inner(f_path)
                self.data_tabs.setTabText(1, iid)
                loaded_list.append(f"✅ Inner ({iid})")
            else:
                loaded_list.append(f"❌ Missing Inner: {iid}")

        # 清理旧 conveyors tabs
        while self.data_tabs.count() > 2:
            self.data_tabs.removeTab(2)
        self.conveyor_data.clear()

        conv_configs = cfg.get("conveyors", [])
        if not hasattr(self.phys_panel, "devices"):
            QtWidgets.QMessageBox.warning(self, "Error", "Physical Panel not ready.")
            return

        for c_cfg in conv_configs:
            cid = c_cfg.get("id")
            f_path = find_file_by_id(cid)
            real_widget = self.phys_panel.devices.get(cid)

            if f_path and real_widget:
                try:
                    df, frames, times, n = load_conveyor_frames(f_path, cid, ConveyorCellState)

                    view, model = self._add_table_tab_dynamic(cid)
                    model.set_df(df)
                    view.resizeColumnsToContents()

                    real_widget.set_total_slots(n)

                    self.conveyor_data[cid] = {
                        "frames": frames,
                        "times": times,
                        "widget": real_widget,
                        "model": model,
                        "view": view,
                    }
                    loaded_list.append(f"✅ Conv ({cid})")
                except Exception as e:
                    loaded_list.append(f"⚠️ Error {cid}: {e}")
            else:
                if not f_path:
                    loaded_list.append(f"⚪ No CSV for: {cid} (Skipped)")
                elif not real_widget:
                    loaded_list.append(f"❌ Widget Missing: {cid}")

        self.on_reset()
        QtCore.QTimer.singleShot(100, lambda: self.phys_panel.update())

        msg = "动态加载报告：\n" + ", ".join(loaded_list)
        QtWidgets.QMessageBox.information(self, "加载成功", msg)
        self.lbl_status.setText(f"Loaded {len(self.conveyor_data)} conveyors dynamically.")

    def _execute_load_outer(self, path: Path):
        try:
            self.outer_df, self.outer_frames = load_outer_frames(path)
            self.model_out.set_df(self.outer_df)
            self.view_out.resizeColumnsToContents()
            self.frame_slider.setMaximum(max(0, len(self.outer_frames) - 1))
            self.on_reset()
            if self.outer_frames and hasattr(self.phys_panel, "outer_widget") and self.phys_panel.outer_widget:
                self.phys_panel.outer_widget.set_total_slots(self.outer_frames[0].total)
                # 首帧把 items_head 喂给 UI（用于从右向左显示）
                if hasattr(self.phys_panel.outer_widget, "set_items_head"):
                    self.phys_panel.outer_widget.set_items_head(self.outer_frames[0].items_head)
                QtCore.QTimer.singleShot(50, lambda: self.phys_panel.update())
        except Exception as e:
            print(f"Error loading Outer: {e}")

    def _execute_load_inner(self, path: Path):
        try:
            self.inner_frames = load_inner_frames_raw(path)
            self.inner_df = pd.read_csv(path)
            self.model_in.set_df(self.inner_df)
            self.view_in.resizeColumnsToContents()
            if hasattr(self.phys_panel, "inner_widget") and self.phys_panel.inner_widget:
                self.phys_panel.inner_widget.set_frames(self.inner_frames)
        except Exception as e:
            print(f"Error loading Inner: {e}")

    # -------------------------
    # 播放渲染层
    # -------------------------
    def on_play(self):
        self.playing = True
        self.clock.restart()

    def on_pause(self):
        self.playing = False

    def on_reset(self):
        self.playing = False
        self.k = 0
        self.acc_ms = 0.0
        self._prev_upper = None
        self.frame_slider.setValue(0)

        for _, data in self.conveyor_data.items():
            w = data.get("widget")
            if w:
                w.clear()

        self._render_scene(logic_step=False)

    def on_step(self):
        self.playing = False
        if self.outer_frames and self.k < len(self.outer_frames) - 1:
            self.k += 1
            self.frame_slider.setValue(self.k)
            self._render_scene(logic_step=True)

    def on_seek(self, val: int):
        self.playing = False
        self.k = val
        self._render_scene(logic_step=False)

    def _tick(self):
        # outer 的动画 tick
        if hasattr(self.phys_panel, "outer_widget") and self.phys_panel.outer_widget:
            self.phys_panel.outer_widget.tick_anim()

        if not self.playing or not self.outer_frames:
            return

        dt = self.clock.restart()
        self.acc_ms += dt
        if self.acc_ms >= self.step_ms:
            steps = int(self.acc_ms // self.step_ms)
            self.acc_ms %= self.step_ms
            if self.k + steps < len(self.outer_frames):
                self.k += steps
            else:
                self.k = len(self.outer_frames) - 1
                self.playing = False

            self.frame_slider.blockSignals(True)
            self.frame_slider.setValue(self.k)
            self.frame_slider.blockSignals(False)

            self._render_scene(logic_step=True)
        else:
            self._render_scene(logic_step=False)

    def _render_scene(self, logic_step: bool = False):
        if not self.outer_frames:
            return

        f_curr = self.outer_frames[self.k]
        if self.k < len(self.outer_frames) - 1:
            f_next = self.outer_frames[self.k + 1]
            alpha = self.acc_ms / self.step_ms if self.step_ms > 1e-9 else 0.0
            cur_time = f_curr.t + (f_next.t - f_curr.t) * alpha
        else:
            cur_time = f_curr.t

        self.lbl_time.setText(f"t={cur_time:.2f}")

        # Outer：items_head(从右向左显示) + 红绿灯 + 掉球触发(掉的是上一帧 items_head[0])
        if hasattr(self.phys_panel, "outer_widget") and self.phys_panel.outer_widget:
            ow = self.phys_panel.outer_widget

            if hasattr(ow, "set_items_head"):
                ow.set_items_head(getattr(f_curr, "items_head", []))

            if logic_step:
                if self._prev_upper is not None and f_curr.upper < self._prev_upper:
                    drop_id = None
                    if self.k > 0:
                        prev_items = getattr(self.outer_frames[self.k - 1], "items_head", [])
                        if prev_items:
                            drop_id = prev_items[0]
                    try:
                        ow.transfer_one_from_right(drop_id)
                    except TypeError:
                        ow.transfer_one_from_right()
                self._prev_upper = f_curr.upper

            ow.set_state(f_curr.upper, f_curr.lower)
            ow.set_stall_status(f_curr.stall)

        # Inner：按时间更新
        if self.inner_frames and hasattr(self.phys_panel, "inner_widget") and self.phys_panel.inner_widget:
            self.phys_panel.inner_widget.set_time(cur_time)

        # Conveyors：按时间取帧更新
        for _, data in self.conveyor_data.items():
            frames = data.get("frames")
            times = data.get("times")
            widget = data.get("widget")
            if widget and frames:
                fr = pick_conveyor_frame(frames, times, cur_time)
                if fr:
                    widget.set_cells(fr.cells)


def main():
    app = QtWidgets.QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

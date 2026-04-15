# ======================
# chain_app_new.py  V2.9 (Main) - Rate Display Added
# ======================
# 基础配置与依赖层 + UI 组织层 + 播放渲染层（主文件）
from __future__ import annotations
import re
import sys
import glob
import json
import bisect
import time
from pathlib import Path
from typing import List, Dict, Any, Optional

import pandas as pd
from PyQt6 import QtCore, QtWidgets

try:
    from .AII_qt import (
        PhysicalPanel,
        Frame,
        load_frames_unified as load_inner_frames_raw,  # unified
        ConveyorCellState,
    )

    from .chain_app_components import (
        OuterFrame,
        load_outer_frames,
        ConveyorFrame,
        load_conveyor_frames,
        pick_conveyor_frame,
        DataFrameModel,
        SimulationWorker,
        JsonEditorPage,
        CsvEditorPage,
        load_device_rate_data,
        KnifeStateFrame,
        load_knife_state_frames,
        pick_knife_state_frame,
        SmallPackStateFrame,
        load_smallpack_state_frames,
        pick_smallpack_state_frame,
    )
except ImportError:
    from AII_qt import (
        PhysicalPanel,
        Frame,
        load_frames_unified as load_inner_frames_raw,  # unified
        ConveyorCellState,
    )

    from chain_app_components import (
        OuterFrame,
        load_outer_frames,
        ConveyorFrame,
        load_conveyor_frames,
        pick_conveyor_frame,
        DataFrameModel,
        SimulationWorker,
        JsonEditorPage,
        CsvEditorPage,
        load_device_rate_data,
        KnifeStateFrame,
        load_knife_state_frames,
        pick_knife_state_frame,
        SmallPackStateFrame,
        load_smallpack_state_frames,
        pick_smallpack_state_frame,
    )


# =========================================================
# [ADD] Folder Machine import
# =========================================================
try:
    from .chain_app_components import (
        FolderMachineFrame,
        load_folder_machine_frames,
        pick_folder_machine_frame,
    )
except Exception:
    try:
        from chain_app_components import (
            FolderMachineFrame,
            load_folder_machine_frames,
            pick_folder_machine_frame,
        )
    except Exception:
        FolderMachineFrame = None


        def load_folder_machine_frames(_csv_path: Path):
            return pd.DataFrame(), [], []


        def pick_folder_machine_frame(_frames, _times, _t):
            return None

# ==========================================
# [配置] 路径配置
# ==========================================
WEIJIA_BASE_DIR = Path(__file__).parent.parent.parent

DEFAULT_CSV_DIR = WEIJIA_BASE_DIR / r"weijia_sim\output"
INPUT_DIR = WEIJIA_BASE_DIR / r"weijia_sim\input"

# =========================
# 主窗口（UI 组织层 + 播放渲染层）
# =========================
class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Unified Sim: Dynamic Control & Visualization (V2.9 - Rate Display)")
        self.resize(1500, 900)

        # 动态数据存储
        self.conveyor_data: Dict[str, Any] = {}

        # -------- Folder Machine data --------
        # fid -> {df, frames, times, widget, model, view}
        self.folder_data: Dict[str, Any] = {}

        # Outer / Inner
        self.outer_frames: List[OuterFrame] = []
        self.outer_df = None
        self.inner_frames: List[Frame] = []
        self.inner_df = None

        # oid -> {df, frames, times, widget, model, view}
        self.outer_data: Dict[str, Any] = {}
        self.outer_primary_id: Optional[str] = None
        self._prev_upper_map: Dict[str, int] = {}

        # [新增] 速度数据映射: id -> {'times': [], 'intervals': [], 'widget': widget}
        self.rate_data_map: Dict[str, Any] = {}

        # 剪刀 / 刀具状态映射: dev_id -> {'frames': [], 'times': [], 'widget': widget}
        self.knife_state_map: Dict[str, Any] = {}

        # 小包机状态映射: dev_id -> {'frames': [], 'times': [], 'widget': widget}
        self.pack_state_map: Dict[str, Any] = {}

        # 播放状态
        self.playing = False
        self.step_ms = 300
        self.acc_ms = 0.0
        self.k = 0
        self._prev_upper = None
        self.current_scenario_config: Dict[str, Any] = {}

        # 顶层 tabs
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

        # 定时器
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(16)
        self.clock = QtCore.QElapsedTimer()
        self.clock.start()

        self.recording = False
        self.frame_idx = 0
        self.record_dir = Path("demo_frames")
        self.record_dir.mkdir(exist_ok=True)


    def start_recording(self):
        self.recording = True
        self.frame_idx = 0
        self.record_dir.mkdir(exist_ok=True)

    def stop_recording(self):
        self.recording = False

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
    # JSON 编辑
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
            except Exception:
                pass

    # -------------------------
    # CSV 编辑
    # -------------------------
    def _open_selected_csv_as_top_tab(self):
        csv_name = self.combo_events.currentText().strip()
        if not csv_name or "not found" in csv_name or "No .csv" in csv_name:
            QtWidgets.QMessageBox.warning(self, "提示", "请选择有效的 CSV 文件。")
            return

        csv_path = INPUT_DIR / csv_name
        if not csv_path.exists():
            QtWidgets.QMessageBox.critical(self, "错误", f"文件不存在：\n{csv_path}")
            return

        for i in range(2, self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, CsvEditorPage) and Path(w.csv_path) == csv_path:
                self.tabs.setCurrentIndex(i)
                self._hide_fixed_tab_close_buttons()
                return

        page = CsvEditorPage(csv_path, input_dir=INPUT_DIR)
        page.saved.connect(self._on_csv_saved_refresh)

        idx = self.tabs.addTab(page, f" {csv_path.name} ")
        self.tabs.setCurrentIndex(idx)
        self._hide_fixed_tab_close_buttons()

    def _on_csv_saved_refresh(self, saved_path_str: str):
        saved_path = Path(saved_path_str)
        self._refresh_scenarios()

        if saved_path.exists() and saved_path.suffix.lower() == ".csv":
            try:
                if INPUT_DIR.exists() and saved_path.parent.resolve() == INPUT_DIR.resolve():
                    fname = saved_path.name
                    idx = self.combo_events.findText(fname)
                    if idx >= 0:
                        self.combo_events.setCurrentIndex(idx)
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
        # 🔄 新增：刷新按钮
        self.btn_refresh_scen = QtWidgets.QPushButton("🔄 刷新")
        self.btn_refresh_scen.setFixedHeight(25)
        self.btn_refresh_scen.setFixedWidth(50)
        self.btn_refresh_scen.clicked.connect(self._refresh_scenarios)
        row_scn.addWidget(self.btn_refresh_scen, 0)

        self.btn_open_json = QtWidgets.QPushButton("📂 Open")
        self.btn_open_json.setFixedHeight(28)
        self.btn_refresh_scen.setFixedWidth(50)
        self.btn_open_json.setStyleSheet(
            "background:#1976D2; color:white; font-weight:bold; border-radius:4px; padding:4px 10px;"
        )
        self.btn_open_json.clicked.connect(self._open_selected_json_as_top_tab)
        row_scn.addWidget(self.btn_open_json, 0)
        l1.addLayout(row_scn)

        l1.addWidget(QtWidgets.QLabel("Select Event Source (input/*.csv):"))
        row_csv = QtWidgets.QHBoxLayout()
        self.combo_events = QtWidgets.QComboBox()
        row_csv.addWidget(self.combo_events, 1)
        self.btn_open_csv = QtWidgets.QPushButton("📂 Open")
        self.btn_open_csv.setFixedHeight(28)
        self.btn_open_csv.setStyleSheet(
            "background:#0097A7; color:white; font-weight:bold; border-radius:4px; padding:4px 10px;"
        )
        self.btn_open_csv.clicked.connect(self._open_selected_csv_as_top_tab)
        row_csv.addWidget(self.btn_open_csv, 0)
        l1.addLayout(row_csv)

        time_layout = QtWidgets.QHBoxLayout()
        time_layout.addWidget(QtWidgets.QLabel("Duration (s):"))
        self.spin_duration = QtWidgets.QSpinBox()
        self.spin_duration.setRange(1, 99999)
        self.spin_duration.setValue(30)
        time_layout.addWidget(self.spin_duration)
        l1.addLayout(time_layout)

        runid_layout = QtWidgets.QHBoxLayout()
        runid_layout.addWidget(QtWidgets.QLabel("Run ID:"))
        self.edit_run_id = QtWidgets.QLineEdit()
        self.edit_run_id.setPlaceholderText("e.g. r001 / test_A / mc_01")
        self.edit_run_id.setText("r001")
        runid_layout.addWidget(self.edit_run_id)
        l1.addLayout(runid_layout)

        self.btn_run_sim = QtWidgets.QPushButton("🚀 Run Simulation")
        self.btn_run_sim.setFixedHeight(40)
        self.btn_run_sim.setStyleSheet(
            "background-color: #4CAF50; color: white; font-weight: bold; border-radius: 4px;")
        self.btn_run_sim.clicked.connect(self.on_run_simulation)
        l1.addWidget(self.btn_run_sim)

        self.txt_sim_log = QtWidgets.QTextEdit()
        self.txt_sim_log.setPlaceholderText("Simulation logs will appear here...")
        self.txt_sim_log.setReadOnly(True)
        self.txt_sim_log.setMaximumHeight(500)
        self.txt_sim_log.setStyleSheet(
            "background-color: #222; color: #00E676; font-family: monospace; font-size: 11px; border-radius: 4px;"
        )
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

        # ---- Recording buttons (Start/Stop) ----
        row_rec = QtWidgets.QHBoxLayout()
        self.btn_rec_start = self._create_styled_btn("⏺ Rec Start", "#D32F2F")
        self.btn_rec_stop = self._create_styled_btn("⏹ Rec Stop", "#455A64")
        self.btn_rec_stop.setEnabled(False)

        row_rec.addWidget(self.btn_rec_start)
        row_rec.addWidget(self.btn_rec_stop)
        l3.addLayout(row_rec)

        self.lbl_rec = QtWidgets.QLabel("Recording: OFF")
        self.lbl_rec.setStyleSheet("color:#666; font-size:11px;")
        l3.addWidget(self.lbl_rec)

        self.chk_simplified = QtWidgets.QCheckBox("Simplified View")
        self.chk_simplified.setChecked(True)
        self.chk_simplified.stateChanged.connect(self.on_toggle_simplified_view)

        l3.addWidget(self.chk_simplified)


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

        right_panel = QtWidgets.QWidget()
        right_panel.setStyleSheet("background-color: white;")
        right_layout = QtWidgets.QVBoxLayout(right_panel)
        right_layout.setContentsMargins(10, 10, 10, 10)

        self.view_container = QtWidgets.QFrame()
        self.view_container.setStyleSheet("border: 1px solid #DDD; border-radius: 4px;")
        self.vc_layout = QtWidgets.QVBoxLayout(self.view_container)

        # ---- physical panel ----
        self.phys_panel = PhysicalPanel({})

        # ---- scroll area ----
        self.scroll_area = QtWidgets.QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setWidget(self.phys_panel)
        self.vc_layout.addWidget(self.scroll_area)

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

        self.btn_play.clicked.connect(self.on_play)
        self.btn_pause.clicked.connect(self.on_pause)
        self.btn_step.clicked.connect(self.on_step)
        self.btn_reset.clicked.connect(self.on_reset)
        self.speed_slider.valueChanged.connect(lambda v: setattr(self, "step_ms", v))
        self.frame_slider.valueChanged.connect(self.on_seek)
        self.btn_rec_start.clicked.connect(self.on_rec_start)
        self.btn_rec_stop.clicked.connect(self.on_rec_stop)

        QtCore.QTimer.singleShot(0, lambda: self.on_toggle_simplified_view(0))

        return wrapper

    def on_toggle_simplified_view(self, _state: int):
        flag = self.chk_simplified.isChecked()
        self.phys_panel.set_simplified_view(flag)  # 你已有

        # ✅ 关键：让 scrollarea 立刻更新内容大小/滚动条
        self.phys_panel.adjustSize()
        self.phys_panel.updateGeometry()

    def on_rec_start(self):
        # 默认输出到当前工作目录，也可以改成 DEFAULT_CSV_DIR / "demo_frames"
        self.record_dir = Path.cwd() / f"demo_frames"
        self.record_dir.mkdir(parents=True, exist_ok=True)

        self.recording = True
        self.record_frame_idx = 0

        self.btn_rec_start.setEnabled(False)
        self.btn_rec_stop.setEnabled(True)
        self.lbl_rec.setText(f"Recording: ON → {self.record_dir.name}")

        # 立即抓一帧（可选）
        self._capture_frame()

    def on_rec_stop(self):
        self.recording = False
        self.btn_rec_start.setEnabled(True)
        self.btn_rec_stop.setEnabled(False)

        if self.record_dir:
            self.lbl_rec.setText(f"Recording: OFF (saved in {self.record_dir.name})")
        else:
            self.lbl_rec.setText("Recording: OFF")

    def _capture_frame(self):
        """Capture one frame as PNG (even width/height)"""
        if not self.recording or not self.record_dir:
            return

        # ✅ 更清晰：只录物理画布（不录外层 view_container 边框/留白）
        target = self.phys_panel if self.phys_panel else self.view_container
        pm = target.grab()

        # ✅ 源头裁成偶数尺寸，避免 libx264 报错
        w, h = pm.width(), pm.height()
        pm = pm.copy(0, 0, w - (w % 2), h - (h % 2))

        fname = self.record_dir / f"frame_{self.record_frame_idx:05d}.png"
        pm.save(str(fname))
        self.record_frame_idx += 1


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

    def _refresh_scenarios(self):
        self.combo_scenarios.blockSignals(True)
        self.combo_scenarios.clear()
        if not INPUT_DIR.exists():
            self.combo_scenarios.addItem("input folder not found")
        else:
            files = sorted(glob.glob(str(INPUT_DIR / "*.json")))
            if not files:
                self.combo_scenarios.addItem("No .json files found")
            else:
                for f in files:
                    self.combo_scenarios.addItem(Path(f).stem)
        self.combo_scenarios.blockSignals(False)
        if self.combo_scenarios.count() > 0:
            self.on_scenario_changed(self.combo_scenarios.currentText())

        self.combo_events.blockSignals(True)
        self.combo_events.clear()
        if not INPUT_DIR.exists():
            self.combo_events.addItem("input folder not found")
        else:
            csv_files = sorted(glob.glob(str(INPUT_DIR / "*.csv")))
            if not csv_files:
                self.combo_events.addItem("No .csv files")
            else:
                for f in csv_files:
                    self.combo_events.addItem(Path(f).name)
        self.combo_events.blockSignals(False)

    def on_scenario_changed(self, scenario_name: str):
        if not scenario_name or "not found" in scenario_name or "No .json" in scenario_name:
            return
        json_path = INPUT_DIR / f"{scenario_name}.json"
        if not json_path.exists():
            return
        try:
            new_config = json.loads(json_path.read_text(encoding="utf-8"))
            self.current_scenario_config = new_config
            # ✅ 1) new 一个 panel
            new_panel = PhysicalPanel(new_config)

            # ✅ 2) 把 scroll_area 的内容换成 new_panel
            self.scroll_area.takeWidget()  # 解除旧 widget（避免泄漏/引用残留）
            self.phys_panel.deleteLater()  # 删除旧 panel（如果存在）
            self.phys_panel = new_panel
            self.scroll_area.setWidget(self.phys_panel)
            self.phys_panel.set_simplified_view(self.chk_simplified.isChecked())

            self.lbl_status.setText(f"Layout Updated: {scenario_name}")
            self.on_reset()
        except Exception as e:
            self.lbl_status.setText(f"Error loading layout: {e}")

    def on_run_simulation(self):
        name = self.combo_scenarios.currentText()
        if not name or "not found" in name or "No .json" in name:
            QtWidgets.QMessageBox.warning(self, "提示", "请选择有效的场景文件。")
            return
        self.btn_run_sim.setEnabled(False)
        self.btn_run_sim.setText("Running...")
        run_id = self.edit_run_id.text().strip()
        if not run_id:
            run_id = "r001"

        self.sim_worker = SimulationWorker(
            name,
            self.spin_duration.value(),
            run_id
        )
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

    def on_load_hardcoded_files(self):
        """
        [Modified] Auto-load CSV logic with Smart Priority & Full Debug Info.
        """
        if not DEFAULT_CSV_DIR.exists():
            QtWidgets.QMessageBox.critical(self, "错误", f"默认文件夹不存在:\n{DEFAULT_CSV_DIR}")
            return
        cfg = self.current_scenario_config
        if not cfg:
            QtWidgets.QMessageBox.warning(self, "警告", "当前配置为空，请检查 JSON 文件。")
            return

        self.lbl_status.setText("Auto matching files dynamically...")
        loaded_list = []

        # 1. 获取所有 CSV 文件
        # 1. 获取所有 CSV 文件（优先 out_1/<scenario_name>/，否则 fallback 到 output/）
        scenario_name = self.combo_scenarios.currentText().strip()

        OUT_1_DIR = DEFAULT_CSV_DIR.parent / "out"
        scenario_out_dir = OUT_1_DIR / scenario_name

        if scenario_out_dir.exists() and scenario_out_dir.is_dir():
            all_csvs = list(scenario_out_dir.glob("*.csv"))
        else:
            all_csvs = list(DEFAULT_CSV_DIR.glob("*.csv"))

        if not all_csvs:
            QtWidgets.QMessageBox.warning(
                self, "警告",
                f"未找到任何 CSV 文件。\n"
                f"优先路径: {scenario_out_dir}\n"
                f"fallback: {DEFAULT_CSV_DIR}\n"
                f"请先运行仿真或确认归档目录存在。"
            )
            return
        if not all_csvs:
            QtWidgets.QMessageBox.warning(self, "警告", "输出目录下没有找到任何 CSV 文件。\n请先运行仿真。")
            return

        # =========================================================
        # [核心修改] 智能优先匹配函数
        # =========================================================
        def find_file_by_id(target_id: str, prefer_keyword: str = None) -> Optional[Path]:
            """
            根据 ID 查找 CSV。
            策略：
            1. 筛选出所有文件名包含 target_id 的文件。
            2. 如果指定了 prefer_keyword (如 'made')，在筛选结果中优先找包含该关键字的。
            3. 如果找不到带关键字的，就返回任意一个包含 ID 的文件 (Fallback)。
            """
            if not target_id:
                return None

            tid = str(target_id).lower()

            # 第一步：找出所有文件名包含 ID 的文件
            candidates = [p for p in all_csvs if tid in p.name.lower()]

            if not candidates:
                return None

            # 第二步：如果有优先关键词，尝试筛选
            if prefer_keyword:
                key = prefer_keyword.lower()
                # 找同时包含 ID 和 关键词 的
                better = [c for c in candidates if key in c.name.lower()]
                if better:
                    return better[0]  # 找到了最佳匹配

            # 第三步：兜底，返回第一个包含 ID 的
            return candidates[0]

        # 清理旧数据
        while self.data_tabs.count() > 2:
            self.data_tabs.removeTab(2)

        self.conveyor_data.clear()
        self.folder_data.clear()
        self.outer_data.clear()
        self.outer_primary_id = None
        self._prev_upper_map.clear()
        # [新增] 清理速度数据
        self.rate_data_map.clear()

        if not hasattr(self.phys_panel, "devices"):
            QtWidgets.QMessageBox.warning(self, "Error", "Physical Panel not ready.")
            return

        t_start = time.perf_counter()
        # =========================================================
        # 1. 加载 Outer Rack / Storage Rack
        # =========================================================
        outer_list = cfg.get("outer_rack", []) + cfg.get("storage_rack", [])
        if outer_list:
            for ocfg in outer_list:
                oid = ocfg.get("id")
                f_path = find_file_by_id(oid)  # 普通查找
                w_outer = self.phys_panel.devices.get(oid)

                cfg_total_slots = ocfg.get("total_slots")
                if cfg_total_slots is not None:
                    cfg_total_slots = int(cfg_total_slots)

                if f_path and w_outer:
                    try:
                        df, frames = load_outer_frames(f_path, override_total=cfg_total_slots)
                        times = [fr.t for fr in frames]

                        if self.outer_primary_id is None:
                            self.outer_primary_id = oid
                            self.outer_df = df
                            self.outer_frames = frames
                            self.model_out.set_df(df)
                            # self.view_out.resizeColumnsToContents()
                            self.data_tabs.setTabText(0, oid)
                            self.frame_slider.setMaximum(max(0, len(frames) - 1))
                            model = self.model_out
                            view = self.view_out
                        else:
                            view, model = self._add_table_tab_dynamic(oid)
                            model.set_df(df)
                            # view.resizeColumnsToContents()

                        if frames:
                            w_outer.set_total_slots(frames[0].total)
                            if hasattr(w_outer, "set_items_head"):
                                w_outer.set_items_head(frames[0].items_head)

                        self.outer_data[oid] = {
                            "df": df, "frames": frames, "times": times,
                            "widget": w_outer, "model": model, "view": view,
                        }
                        # --- [Added Debug Info] ---
                        loaded_list.append(f"✅ Outer ({oid}) -> {f_path.name}")
                    except Exception as e:
                        loaded_list.append(f"⚠️ Error Outer {oid}: {e}")
                else:
                    loaded_list.append(f"❌ Missing Outer: {oid}")

        # =========================================================
        # 2. 加载 Inner Rack
        # =========================================================
        inner_list = cfg.get("inner_rack", [])
        if inner_list:
            iid = inner_list[0].get("id")
            f_path = find_file_by_id(iid)
            if f_path:
                self._execute_load_inner(f_path)
                self.data_tabs.setTabText(1, iid)
                # --- [Added Debug Info] ---
                loaded_list.append(f"✅ Inner ({iid}) -> {f_path.name}")

        # =========================================================
        # 3. [Folder Machine] 优先加载 'made' 文件
        # =========================================================
        folder_list = cfg.get("folder_machine", [])
        for f_cfg in folder_list:
            fid = f_cfg.get("id")

            # --- 使用优先匹配策略 ---
            f_path = find_file_by_id(fid, prefer_keyword="made")

            real_widget = self.phys_panel.devices.get(fid)

            if f_path and real_widget:
                try:
                    df, frames, times = load_folder_machine_frames(f_path)
                    real_widget.set_frames(frames)  # 注入数据

                    view, model = self._add_table_tab_dynamic(fid)
                    model.set_df(df)
                    # view.resizeColumnsToContents()

                    self.folder_data[fid] = {
                        "df": df, "frames": frames, "times": times,
                        "widget": real_widget, "model": model, "view": view,
                    }
                    # --- [Added Debug Info] ---
                    loaded_list.append(f"✅ Folder ({fid}) -> {f_path.name}")
                except Exception as e:
                    loaded_list.append(f"⚠️ Error Folder {fid}: {e}")
            else:
                loaded_list.append(f"⚪ Folder Not Found: {fid}")

        # =========================================================
        # 4. 加载 Conveyors / Batch
        # =========================================================
        all_conveyors_list = cfg.get("conveyors", []) + cfg.get("batchputgetdevices", [])
        for c_cfg in all_conveyors_list:
            cid = c_cfg.get("id")
            f_path = find_file_by_id(cid)
            real_widget = self.phys_panel.devices.get(cid)
            if f_path and real_widget:
                try:
                    df, frames, times, n = load_conveyor_frames(f_path, cid, ConveyorCellState)
                    view, model = self._add_table_tab_dynamic(cid)
                    model.set_df(df)
                    # view.resizeColumnsToContents()
                    real_widget.set_total_slots(n)
                    self.conveyor_data[cid] = {
                        "frames": frames, "times": times,
                        "widget": real_widget, "model": model, "view": view,
                    }
                    # --- [Added Debug Info] ---
                    loaded_list.append(f"✅ Conv/Batch ({cid}) -> {f_path.name}")
                except Exception as e:
                    loaded_list.append(f"⚠️ Error {cid}: {e}")

        # =========================================================
        # 5. [FIX] 严格加载速度变化文件（支持 monitor_ 前缀）
        # =========================================================
        if hasattr(self.phys_panel, "devices"):
            for dev_id, widget in self.phys_panel.devices.items():
                # regex：dev_id 后面必须紧跟 (_rate_change 或 __rate_change)
                # 并且 rate_change 后面可以是结尾或继续 "_xxx"
                pattern = re.compile(
                    rf"(?i)(?:^|_)"
                    rf"{re.escape(dev_id)}"
                    rf"(?:__|_)rate_change"
                    rf"(?:$|_)"  # 允许后面继续带后缀
                )

                candidates = [p for p in all_csvs if p.suffix.lower() == ".csv" and pattern.search(p.stem)]
                if not candidates:
                    continue

                # 如果同一设备多个版本：按名字排序取最后一个
                candidates.sort(key=lambda x: x.name.lower())
                rate_file = candidates[-1]

                try:
                    _, r_times, r_intervals = load_device_rate_data(rate_file)
                    if r_times and r_intervals:
                        self.rate_data_map[dev_id] = {
                            "times": list(r_times),
                            "intervals": list(r_intervals),
                            "widget": widget,
                        }
                        loaded_list.append(f"⚡ Rate ({dev_id}) -> {rate_file.name}")
                except Exception as e:
                    loaded_list.append(f"⚠️ Rate load error ({dev_id}) -> {rate_file.name}: {e}")
        # =========================================================
        # 6. 加载 KnifeEnd / 裁切机状态，并绑定到对应传送带
        # =========================================================
        self.knife_state_map.clear()

        # 简单的做法：在所有 CSV 里找名字包含 "knife" 的文件作为候选
        knife_candidates = [
            p for p in all_csvs
            if p.suffix.lower() == ".csv" and "k_1" in p.stem.lower()
        ]

        if knife_candidates and hasattr(self.phys_panel, "devices"):
            # 多个版本时，按名字排序取最后一个
            knife_candidates.sort(key=lambda x: x.name.lower())
            knife_file = knife_candidates[-1]

            for dev_id, widget in self.phys_panel.devices.items():
                # 只对传送带类组件尝试绑定
                if not hasattr(widget, "set_cutter_state"):
                    continue

                try:
                    _, k_frames, k_times = load_knife_state_frames(knife_file, dev_id=dev_id)
                    if k_frames and k_times:
                        self.knife_state_map[dev_id] = {
                            "frames": k_frames,
                            "times": k_times,
                            "widget": widget,
                        }
                        loaded_list.append(f"✂ KnifeState ({dev_id}) -> {knife_file.name}")
                except Exception as e:
                    loaded_list.append(f"⚠️ KnifeState load error ({dev_id}) -> {knife_file.name}: {e}")

        # =========================================================
        # 7. 加载 SmallPack / 小包机状态，并绑定到对应传送带
        # =========================================================
        self.pack_state_map.clear()

        # ✅ 把所有小包机 csv 都找出来（这里用文件名包含 "p_" 或 "smallpack" 来识别）
        pack_candidates = [
            p for p in all_csvs
            if p.suffix.lower() == ".csv"
               and ("p_" in p.stem.lower() or "smallpack" in p.stem.lower())
        ]

        if pack_candidates and hasattr(self.phys_panel, "devices"):
            # 为了可控，按文件名字母排序（比如 p_1, p_2, p_3, p_4）
            pack_candidates.sort(key=lambda x: x.name.lower())

            # 遍历所有设备；只对有 set_packer_state 的传送带挂小包机
            for dev_id, widget in self.phys_panel.devices.items():
                if not hasattr(widget, "set_packer_state"):
                    continue

                # 如果这个 dev_id 已经成功绑定过小包机，就不用再找了
                if dev_id in self.pack_state_map:
                    continue

                # 依次尝试所有小包机 csv，看哪一个里真的有这个 dev_id 的记录
                for pack_file in pack_candidates:
                    try:
                        _, p_frames, p_times = load_smallpack_state_frames(pack_file, dev_id=dev_id)
                        if p_frames and p_times:
                            # 找到了：把这一条线和这个文件绑定起来
                            self.pack_state_map[dev_id] = {
                                "frames": p_frames,
                                "times": p_times,
                                "widget": widget,
                            }
                            loaded_list.append(
                                f"📦 PackState ({dev_id}) -> {pack_file.name}"
                            )
                            break  # ✅ 这个 dev_id 已经匹配到一个文件，跳出 pack_file 循环
                    except Exception as e:
                        loaded_list.append(
                            f"⚠️ PackState load error ({dev_id}) -> {pack_file.name}: {e}"
                        )

        self.on_reset()
        QtCore.QTimer.singleShot(100, lambda: self.phys_panel.update())

        # short_msg = f"已处理 {len(loaded_list)} 个设备。\n"
        # if len(loaded_list) > 20:
        #     short_msg += "\n".join(loaded_list[:20]) + "\n... (more)"
        # else:
        #     short_msg += "\n".join(loaded_list)

        t_total = time.perf_counter() - t_start

        short_msg = (
            f"已处理 {len(loaded_list)} 个设备。\n"
            f"总耗时: {t_total:.3f} 秒\n\n"
        )

        QtWidgets.QMessageBox.information(self, "加载报告", short_msg)
        self.lbl_status.setText(f"Data Loaded. Outers: {len(self.outer_data)}")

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
        self._prev_upper_map.clear()
        self.frame_slider.setValue(0)

        for _, data in self.conveyor_data.items():
            w = data.get("widget")
            if w:
                w.clear()

        # -------- [ADD] folder reset --------
        for _, data in self.folder_data.items():
            w = data.get("widget")
            if w:
                if hasattr(w, "clear"):
                    w.clear()
                elif hasattr(w, "set_time"):
                    w.set_time(0)

        # -------------------------
        # [ADD] Reset 时清空速度显示
        # -------------------------
        for _, rdata in self.rate_data_map.items():
            w = rdata.get("widget")
            if w and hasattr(w, "set_speed_label"):
                w.set_speed_label("")


        self._render_scene(logic_step=False)

        # Reset 时清空剪刀状态
        for _, kdata in self.knife_state_map.items():
            w = kdata.get("widget")
            if w and hasattr(w, "set_cutter_state"):
                # 没有剪刀 or 不工作
                w.set_cutter_state(False, False, False, False)

        # Reset 时清空小包机状态
        for _, pdata in self.pack_state_map.items():
            w = pdata.get("widget")
            if w and hasattr(w, "set_packer_state"):
                w.set_packer_state(False, False, False, False)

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

    def _pick_outer_frame_by_time(self, frames: List[OuterFrame], times: List[float], t: float) -> Optional[OuterFrame]:
        if not frames or not times:
            return None
        i = bisect.bisect_right(times, t) - 1
        i = max(0, min(i, len(frames) - 1))
        return frames[i]

    def _render_scene(self, logic_step: bool = False):
        if not self.outer_frames:
            return

        # -------------------------
        # 计算当前时间 (Cur Time)
        # -------------------------
        f_curr = self.outer_frames[self.k]
        if self.k < len(self.outer_frames) - 1:
            f_next = self.outer_frames[self.k + 1]
            alpha = self.acc_ms / self.step_ms if self.step_ms > 1e-9 else 0.0
            cur_time = f_curr.t + (f_next.t - f_curr.t) * alpha
        else:
            cur_time = f_curr.t

        self.lbl_time.setText(f"t={cur_time:.2f}")

        # -------------------------
        # Outer 更新
        # -------------------------
        if self.outer_data:
            for oid, od in self.outer_data.items():
                ow = od.get("widget")
                frames = od.get("frames", [])
                times = od.get("times", [])
                if not ow or not frames:
                    continue
                fr = self._pick_outer_frame_by_time(frames, times, cur_time)
                if not fr:
                    continue

                if hasattr(ow, "set_items_head"):
                    ow.set_items_head(getattr(fr, "items_head", []))

                if logic_step and oid == self.outer_primary_id:
                    prev_u = self._prev_upper_map.get(oid, None)
                    if prev_u is not None and fr.upper < prev_u:
                        drop_id = None
                        k_prev = max(0, self.k - 1)
                        if 0 <= k_prev < len(frames):
                            prev_items = getattr(frames[k_prev], "items_head", [])
                            if prev_items:
                                drop_id = prev_items[0]
                        try:
                            ow.transfer_one_from_right(drop_id)
                        except TypeError:
                            ow.transfer_one_from_right()
                    self._prev_upper_map[oid] = fr.upper

                ow.set_state(fr.upper, fr.lower)
                ow.set_stall_status(fr.stall)

        else:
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

        # -------------------------
        # Inner 更新
        # -------------------------
        if self.inner_frames and hasattr(self.phys_panel, "inner_widget") and self.phys_panel.inner_widget:
            self.phys_panel.inner_widget.set_time(cur_time)

        # -------------------------
        # Conveyors 更新
        # -------------------------
        for _, data in self.conveyor_data.items():
            frames = data.get("frames")
            times = data.get("times")
            widget = data.get("widget")
            if widget and frames:
                fr = pick_conveyor_frame(frames, times, cur_time)
                if fr:
                    widget.set_cells(fr.cells)

        # =========================================================
        # Folder Machine 更新
        # =========================================================
        for _, data in self.folder_data.items():
            widget = data.get("widget")
            if widget and hasattr(widget, "set_time"):
                widget.set_time(cur_time)

        self._capture_frame()

        # =========================================================
        # [新增] 速度显示更新 (Rate Display)
        # =========================================================
        for rid, rdata in self.rate_data_map.items():
            r_times = rdata.get("times") or []
            r_vals = (
                rdata.get("values")
                or rdata.get("intervals")
                or rdata.get("rates")
                or []
            )
            widget = rdata.get("widget")

            if not r_times or not r_vals or not widget or not hasattr(widget, "set_speed_label"):
                continue

            # 二分查找当前时间对应的值（含边界兜底）
            idx = bisect.bisect_right(r_times, cur_time) - 1
            if idx < 0:
                val = r_vals[0]
            elif idx >= len(r_vals):
                val = r_vals[-1]
            else:
                val = r_vals[idx]

            # 转换为百分比字符串: 1.1 -> 110%
            widget.set_speed_label(f"{int(val * 100)}%")

        # =========================================================
        #  速度显示更新 (Rate Display)
        # =========================================================
        for rid, rdata in self.rate_data_map.items():
            r_times = rdata.get("times", [])
            r_intervals = rdata.get("intervals", [])
            w = rdata.get("widget")
            if not r_times or not r_intervals or not w or not hasattr(w, "set_speed_label"):
                continue

            # 简单按时间取最近一段 interval
            i = bisect.bisect_right(r_times, cur_time) - 1
            i = max(0, min(i, len(r_intervals) - 1))
            interval = r_intervals[i]
            # interval = 1.0 视为 100%，简单换算
            if interval > 0:
                percent = 1.0 / interval
                txt = f"{percent * 100:.0f}%"
            else:
                txt = ""
            w.set_speed_label(txt)

        # =========================================================
        # 新增：根据时间更新剪刀颜色 (Knife / Cutter)
        # =========================================================
        for dev_id, kdata in self.knife_state_map.items():
            frames = kdata.get("frames", [])
            times = kdata.get("times", [])
            w = kdata.get("widget")
            if not frames or not times or not w or not hasattr(w, "set_cutter_state"):
                continue

            kf = pick_knife_state_frame(frames, times, cur_time)
            if not kf:
                continue

            enabled = bool(kf.enabled)
            in_break = bool(kf.in_break)
            is_working = bool(kf.is_working)

            # 只要绑定到这个传送带，就认为“有剪刀”
            has_cutter = True

            w.set_cutter_state(has_cutter, enabled, in_break, is_working)

        # =================================================
        #   播放时更新 SmallPack / 小包机状态
        # =================================================
        for dev_id, data in self.pack_state_map.items():
            frames = data.get("frames", [])
            times = data.get("times", [])
            widget = data.get("widget")
            if not widget or not frames:
                continue

            pf = pick_smallpack_state_frame(frames, times, cur_time)
            if not pf:
                widget.set_packer_state(False, False, False, False)
            else:
                widget.set_packer_state(True, pf.enabled, pf.in_break, pf.is_working)





def main():
    app = QtWidgets.QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

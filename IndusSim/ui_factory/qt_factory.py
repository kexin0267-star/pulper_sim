# IndusSim/ui_factory/qt_factory.py
from __future__ import annotations
from typing import Callable, Dict, Tuple
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QGroupBox,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QSpinBox,
    QComboBox,
    QSlider,
    QWidget,
    QLineEdit,
)


def create_file_group(
    parent: QWidget,
    on_open_csv_clicked: Callable[[], None],
    on_open_json_clicked: Callable[[], None],
) -> Tuple[QGroupBox, QPushButton, QLabel, QPushButton, QLabel]:
    """
    1. Simulation Output / file selection group.
    Returns: (group_box, btn_open_csv, label_csv, btn_open_json, label_json)
    """
    group = QGroupBox("1. Simulation Output", parent)
    layout = QVBoxLayout(group)

    # --- CSV Section ---
    btn_open_csv = QPushButton("Open tank_recorder_*.csv", group)
    btn_open_csv.clicked.connect(on_open_csv_clicked)
    layout.addWidget(btn_open_csv)

    label_csv = QLabel("No CSV loaded.", group)
    label_csv.setWordWrap(True)
    layout.addWidget(label_csv)

    layout.addSpacing(10)

    # --- JSON Section ---
    btn_open_json = QPushButton("Open *.json", group)
    btn_open_json.clicked.connect(on_open_json_clicked)
    layout.addWidget(btn_open_json)

    label_json = QLabel("No JSON loaded.", group)
    label_json.setWordWrap(True)
    layout.addWidget(label_json)

    return group, btn_open_csv, label_csv, btn_open_json, label_json


def create_playback_group(
    parent: QWidget,
    on_play: Callable[[], None],
    on_pause: Callable[[], None],
    on_step: Callable[[], None],
    on_reset: Callable[[], None],
) -> Tuple[QGroupBox, Dict[str, QWidget]]:
    """
    2. Playback Settings group.
    Returns: (group_box, widgets_dict)
    """
    group = QGroupBox("2. Playback Settings", parent)
    layout = QVBoxLayout(group)

    # Mode
    row_mode = QHBoxLayout()
    row_mode.addWidget(QLabel("Mode:", group))
    mode_combo = QComboBox(group)
    mode_combo.addItems(["Autoplay", "Step"])
    row_mode.addWidget(mode_combo)
    row_mode.addStretch()
    layout.addLayout(row_mode)

    # Frame interval
    row_interval = QHBoxLayout()
    row_interval.addWidget(QLabel("Frame interval (ms):", group))
    spin_interval = QSpinBox(group)
    spin_interval.setRange(10, 2000)
    spin_interval.setValue(500)
    row_interval.addWidget(spin_interval)
    layout.addLayout(row_interval)

    # Max frames
    row_max_frames = QHBoxLayout()
    row_max_frames.addWidget(QLabel("Max frames (0 = full df):", group))
    spin_max_frames = QSpinBox(group)
    spin_max_frames.setRange(0, 1_000_000)
    spin_max_frames.setValue(0)
    row_max_frames.addWidget(spin_max_frames)
    layout.addLayout(row_max_frames)

    # Step size
    row_step = QHBoxLayout()
    row_step.addWidget(QLabel("Step size:", group))
    spin_step = QSpinBox(group)
    spin_step.setRange(1, 500)
    spin_step.setValue(1)
    row_step.addWidget(spin_step)
    layout.addLayout(row_step)

    # Buttons
    row_buttons = QHBoxLayout()
    btn_play = QPushButton("▶ Play", group)
    btn_play.clicked.connect(on_play)
    row_buttons.addWidget(btn_play)

    btn_pause = QPushButton("⏸ Pause", group)
    btn_pause.clicked.connect(on_pause)
    row_buttons.addWidget(btn_pause)

    btn_step = QPushButton("Step ▶", group)
    btn_step.clicked.connect(on_step)
    row_buttons.addWidget(btn_step)

    btn_reset = QPushButton("⏮ Reset", group)
    btn_reset.clicked.connect(on_reset)
    row_buttons.addWidget(btn_reset)

    layout.addLayout(row_buttons)

    widgets: Dict[str, QWidget] = {
        "mode_combo": mode_combo,
        "spin_interval": spin_interval,
        "spin_max_frames": spin_max_frames,
        "spin_step": spin_step,
        "btn_play": btn_play,
        "btn_pause": btn_pause,
        "btn_step": btn_step,
        "btn_reset": btn_reset,
    }
    return group, widgets

def create_time_filter_group(
    parent: QWidget,
    on_start_text_apply: Callable[[], None],
    on_end_changed: Callable[[int], None],
) -> Tuple[QGroupBox, QLineEdit, QSlider, QLabel]:
    """
    New Time / Frame Filter group:
      - Start: QLineEdit (HH:MM:SS) that triggers on Enter/Loss of focus
      - End: QSlider (Frame Index)
    Returns: (group, edit_start, slider_end, label_range)
    """
    time_group = QGroupBox("3. Time / Frame Filter", parent)
    tl = QVBoxLayout(time_group)

    # Start: line edit
    row1 = QHBoxLayout()
    row1.addWidget(QLabel("Start (HH:MM:SS):", parent))
    start_edit = QLineEdit(parent)
    start_edit.setText("00:00:00")
    # 这里的 editingFinished 会在用户按下回车或点击别处时触发
    start_edit.editingFinished.connect(on_start_text_apply)
    row1.addWidget(start_edit, 1)
    tl.addLayout(row1)

    # End: slider
    row2 = QHBoxLayout()
    row2.addWidget(QLabel("End (frame):", parent))
    end_slider = QSlider(Qt.Orientation.Horizontal, parent)
    end_slider.setEnabled(False)
    end_slider.valueChanged.connect(on_end_changed)
    row2.addWidget(end_slider, 1)
    tl.addLayout(row2)

    label_time_range = QLabel("Range: [N/A → N/A]", parent)
    tl.addWidget(label_time_range)

    return time_group, start_edit, end_slider, label_time_range


def create_info_group(
    parent: QWidget,
) -> Tuple[QGroupBox, QLabel, QLabel]:
    """
    4. Info group.
    Returns: (group_box, label_status, label_summary)
    """
    group = QGroupBox("4. Info", parent)
    layout = QVBoxLayout(group)

    label_status = QLabel("No data loaded.", group)
    label_status.setWordWrap(True)
    layout.addWidget(label_status)

    label_summary = QLabel("Frames: 0 | Tanks: 0", group)
    label_summary.setWordWrap(True)
    layout.addWidget(label_summary)

    return group, label_status, label_summary
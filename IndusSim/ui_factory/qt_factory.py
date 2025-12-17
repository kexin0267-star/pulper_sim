# qt_factory.py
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
    QWidget, QLineEdit,
)


def create_file_group(
    parent: QWidget,
    on_open_clicked: Callable[[], None],
) -> Tuple[QGroupBox, QPushButton, QLabel]:
    """
    1. Simulation Output / file selection group.
    Returns: (group_box, btn_open, label_file)
    """
    group = QGroupBox("1. Simulation Output", parent)
    layout = QVBoxLayout(group)

    btn_open = QPushButton("Open tank_recorder_*.csv", group)
    btn_open.clicked.connect(on_open_clicked)
    layout.addWidget(btn_open)

    label_file = QLabel("No file loaded.", group)
    label_file.setWordWrap(True)
    layout.addWidget(label_file)

    return group, btn_open, label_file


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
      widgets_dict keys:
        - mode_combo
        - spin_interval
        - spin_max_frames
        - spin_step
        - btn_play
        - btn_pause
        - btn_step
        - btn_reset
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
    on_start_changed: Callable[[int], None],
    on_end_changed: Callable[[int], None],
) -> Tuple[QGroupBox, QSlider, QSlider, QLabel]:
    """
    3. Time / Frame Filter group.
    Returns: (group_box, slider_start, slider_end, label_range)
    """
    group = QGroupBox("3. Time / Frame Filter", parent)
    layout = QVBoxLayout(group)

    slider_start = QSlider(Qt.Orientation.Horizontal, group)
    slider_end = QSlider(Qt.Orientation.Horizontal, group)
    slider_start.setEnabled(False)
    slider_end.setEnabled(False)

    slider_start.valueChanged.connect(on_start_changed)
    slider_end.valueChanged.connect(on_end_changed)

    # Start row
    row_start = QVBoxLayout()
    row_start.addWidget(QLabel("Start frame:", group))
    row_start.addWidget(slider_start)
    layout.addLayout(row_start)

    # End row
    row_end = QVBoxLayout()
    row_end.addWidget(QLabel("End frame:", group))
    row_end.addWidget(slider_end)
    layout.addLayout(row_end)

    # Range label
    label_range = QLabel("Range: [N/A → N/A]", group)
    label_range.setWordWrap(True)
    layout.addWidget(label_range)

    return group, slider_start, slider_end, label_range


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



def create_time_filter_group_new(parent, on_start_text_apply, on_end_changed):
        time_group = QGroupBox("3. Time / Frame Filter", parent)
        tl = QVBoxLayout(time_group)

        # Start: line edit
        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Start (HH:MM:SS):", parent))
        start_edit = QLineEdit(parent)
        start_edit.setText("00:00:00")  # ✅ default
        start_edit.editingFinished.connect(on_start_text_apply)  # ✅ 输入完回车/失焦触发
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
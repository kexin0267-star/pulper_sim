# animation_data.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Optional

import pandas as pd


@dataclass
class FrameData:
    sim_time: float
    timestamp_str: Optional[str]  # 用于在状态栏显示的时间戳
    levels: List[float]
    min_levels: List[Optional[float]]
    max_levels: List[Optional[float]]
    capacity: float


class TankAnimationData:
    """
    把 tank_recorder_*.csv 整理成帧序列。
    max_frames:
        - None 或 >= 总帧数：不采样，使用整张 df
        - 否则：按 max_frames 做均匀采样
    """

    def __init__(
        self,
        csv_path: str,
        max_frames: Optional[int] = None,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ):
        self.csv_path = csv_path
        self.max_frames = max_frames
        self.progress_callback = progress_callback

        self._emit_progress(0, 0, "Reading CSV...")
        self.df = self._load_and_preprocess(csv_path)
        self.tank_ids: List[str] = sorted(self.df["tank_id"].unique().tolist())
        self.frames: List[FrameData] = self._build_frames()
        self.total_frames = len(self.frames)
        self._emit_progress(self.total_frames, self.total_frames, "Ready")

    def _emit_progress(self, current: int, total: int, stage: str):
        if self.progress_callback is None:
            return
        try:
            self.progress_callback(current, total, stage)
        except Exception:
            # Ignore progress callback failures to avoid breaking the load path
            pass

    @staticmethod
    def _load_and_preprocess(csv_path: str) -> pd.DataFrame:
        df = pd.read_csv(csv_path)

        # 只用 monitor
        if "action" in df.columns:
            df = df[df["action"] == "monitor"].copy()

        needed = {"current_level", "tank_id", "sim_time"}
        if not needed.issubset(df.columns):
            raise ValueError(f"CSV missing required columns: {needed - set(df.columns)}")

        if df.empty:
            raise ValueError("No 'monitor' records found in CSV.")

        df = df.sort_values("sim_time").copy()
        return df

    def _build_frames(self) -> List[FrameData]:
        df = self.df
        tank_ids = self.tank_ids

        all_times = sorted(df["sim_time"].unique().tolist())
        total_frames = len(all_times)

        # ------------ max_frames 逻辑 ------------
        if self.max_frames is None or self.max_frames >= total_frames:
            # 不采样，整张 df
            sampled_times = all_times
        else:
            step = max(total_frames // self.max_frames, 1)
            sampled_times = all_times[::step][: self.max_frames]
        # -------------------------------------

        # capacity：有 capacity 列用其最大值，否则用 current_level 的 1.2 倍
        if "capacity" in df.columns:
            global_capacity = float(df["capacity"].max())
        else:
            global_capacity = float(df["current_level"].max() * 1.2)

        frames: List[FrameData] = []

        self._emit_progress(0, total_frames, "Building frames...")

        for idx, t in enumerate(sampled_times, start=1):
            fdf = df[df["sim_time"] == t].copy()

            levels: List[float] = []
            min_levels: List[Optional[float]] = []
            max_levels: List[Optional[float]] = []

            # 这一帧的 timestamp（取该时刻的第一条记录）
            if "timestamp" in fdf.columns:
                ts_val = fdf["timestamp"].iloc[0]
                ts_str = str(ts_val)
            else:
                ts_str = None

            for tank in tank_ids:
                row = fdf[fdf["tank_id"] == tank]
                if row.empty:
                    levels.append(0.0)
                    min_levels.append(None)
                    max_levels.append(None)
                else:
                    levels.append(float(row["current_level"].iloc[0]))
                    min_levels.append(
                        float(row["min_volume"].iloc[0])
                        if "min_volume" in row.columns and pd.notna(row["min_volume"].iloc[0])
                        else None
                    )
                    max_levels.append(
                        float(row["max_volume"].iloc[0])
                        if "max_volume" in row.columns and pd.notna(row["max_volume"].iloc[0])
                        else None
                    )

            frames.append(
                FrameData(
                    sim_time=float(t),
                    timestamp_str=ts_str,
                    levels=levels,
                    min_levels=min_levels,
                    max_levels=max_levels,
                    capacity=global_capacity,
                )
            )

            self._emit_progress(idx, total_frames, "Building frames...")

        return frames

# animation_data.py
from __future__ import annotations
import pandas as pd
from dataclasses import dataclass
from typing import List, Dict, Optional


@dataclass
class FrameData:
    sim_time: float
    # 每个 tank 对应 index（0,1,2,...）上的数值
    levels: List[float]
    min_levels: List[Optional[float]]
    max_levels: List[Optional[float]]
    capacity: float


class TankAnimationData:
    """
    把 tank_recorder_*.csv 整理成帧序列，逻辑对应 streamlit 的 page_bar_animation。
    """

    def __init__(self, csv_path: str, max_frames: int = 200):
        self.csv_path = csv_path
        self.max_frames = max_frames
        self.df = self._load_and_preprocess(csv_path)
        self.tank_ids: List[str] = sorted(self.df["tank_id"].unique().tolist())
        self.frames: List[FrameData] = self._build_frames()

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

        # 所有帧时间
        all_times = sorted(df["sim_time"].unique().tolist())
        total_frames = len(all_times)

        # 采样（对应 streamlit 里的 max_frames slider）
        if total_frames > self.max_frames:
            step = max(total_frames // self.max_frames, 1)
            sampled_times = all_times[::step][: self.max_frames]
        else:
            sampled_times = all_times

        # 全局 capacity（如果有 capacity 列，用全局最大；否则用 level max * 1.2）
        if "capacity" in df.columns:
            global_capacity = float(df["capacity"].max())
        else:
            global_capacity = float(df["current_level"].max() * 1.2)

        frames: List[FrameData] = []

        for t in sampled_times:
            fdf = df[df["sim_time"] == t].copy()

            levels = []
            min_levels = []
            max_levels = []

            for tank in tank_ids:
                row = fdf[fdf["tank_id"] == tank]
                if row.empty:
                    # 没有记录就当 0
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
                    levels=levels,
                    min_levels=min_levels,
                    max_levels=max_levels,
                    capacity=global_capacity,
                )
            )

        return frames

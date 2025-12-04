import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation

# ==== 1. 读取数据 ====
csv_file = r"D:\pulper_sim_new\IndusSim\sim_factory\output\tank_recorder_TwoPulperOneTank_20251204_1018.csv"
tank_to_show = "CQMQ1"

df = pd.read_csv(csv_file)
df = df[df["tank_id"] == tank_to_show].copy()
df = df.sort_values("sim_time").reset_index(drop=True)

times = df["sim_time"].values
levels = df["current_level"].values
actions = df["action"].values
max_volume = df["max_volume"].iloc[0] if "max_volume" in df.columns else levels.max()

# ==== 2. 创建图形 ====
fig, ax = plt.subplots()

# 一根柱子代表当前液位（x 位置随便给一个 0）
bars = ax.bar([0], [0])   # 初始高度 0
bar = bars[0]

ax.set_xlim(-0.5, 0.5)
ax.set_ylim(0, max_volume * 1.1)   # 比最大液位略高一点
ax.set_xticks([])  # 不需要 x 轴刻度
ax.set_ylabel("Tank level (m³)")
ax.set_title(f"Tank level (bar animation) - {tank_to_show}")

# 显示当前液位的文字
level_text = ax.text(0, max_volume * 1.02, "", ha="center", va="bottom")
info_text = ax.text(0.02, 0.95, "", transform=ax.transAxes, va="top")

# 如果有上/下限，可以画参考线（可选）
if "min_volume" in df.columns:
    min_v = df["min_volume"].iloc[0]
    ax.hlines(min_v, -0.5, 0.5, linestyles="dashed")
if "max_volume" in df.columns:
    max_v = df["max_volume"].iloc[0]
    ax.hlines(max_v, -0.5, 0.5, linestyles="dashed")


# ==== 3. 更新函数 ====
def update(frame):
    lvl = levels[frame]
    t = times[frame]
    act = actions[frame]

    # 更新柱子高度
    bar.set_height(lvl)

    # 更新顶部文字
    level_text.set_text(f"{lvl:.2f} m³")

    # 显示当前时间 & 动作
    info_text.set_text(f"t={t:.1f}s, action={act}")

    # 用不同 marker/文字来区分动作（这里不改颜色，只有形态和说明）
    return bar, level_text, info_text


# ==== 4. 创建动画 ====
ani = FuncAnimation(
    fig,
    update,
    frames=len(df),
    interval=150,   # 每帧 150ms，可以自己调快或调慢
)

plt.show()

# 如果想保存成视频（需要本地装 ffmpeg）
# ani.save("tank_level_bar.mp4", fps=10)

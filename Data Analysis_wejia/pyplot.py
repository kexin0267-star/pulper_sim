# -*- coding: utf-8 -*-
"""
IQR（四分位距）异常值剔除法：将小包机坏机事件和存纸率变化关系分布图画出
增强：支持读取多个CSV并合并后再统计/绘图
"""
import os
import glob
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

# ===== 中文显示修复 =====
plt.rcParams["font.sans-serif"] = ["SimHei"]  # 黑体（Windows 几乎必有）
plt.rcParams["axes.unicode_minus"] = False    # 解决负号 '-' 显示为方块的问题

# ======================
# 配置
# ======================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RESULT_DIR = os.path.join(BASE_DIR, "result")

X_COL = "bad_count"
Y_COL = "slope_pct_per_min"

JITTER = 0.08
MEAN_LINE_HALF_WIDTH = 0.18

# IQR 异常值剔除强度（越大越“宽松”）
IQR_K = 1.5

# ======================
# 新增：多CSV合并配置（你只需要改这里）
# ======================
# （1）你可以写一个pattern（通配符），也可以写多个pattern
CSV_PATTERNS = [
    os.path.join(RESULT_DIR, "2025-04-30-16-00-00_valid_segments_AE.csv"),
    os.path.join(RESULT_DIR, "2025-05-06-12-00-00_valid_segments_AE.csv"),
]

# （2）合并后是否保存“合并大表”到result里，便于检查
SAVE_MERGED_CSV = True
MERGED_CSV_NAME = "merged_valid_segments_for_plot.csv"

# （3）是否去重（一般不需要；如果你担心重复导出，可开True）
DEDUP = False
DEDUP_SUBSET = [X_COL, Y_COL, "source_file"]  # （去重依据）

# （4）如果你只想取“每个pattern最新1个文件”，开True；否则取全部匹配文件
LATEST_ONLY_PER_PATTERN = False

# ======================
# 工具函数：IQR 异常值剔除（按 bad_count 分组）
# ======================
def remove_outliers_iqr_by_group(df: pd.DataFrame, x_col: str, y_col: str, k: float = 1.5) -> pd.DataFrame:
    """
    按 x_col 分组，对 y_col 使用 IQR 法剔除异常值：
      保留范围 = [Q1 - k*IQR, Q3 + k*IQR]
    注意：
      - 每组样本数 < 4 时不做异常剔除（避免分位数不稳定）
    """
    kept_groups = []

    for val, g in df.groupby(x_col):
        g = g.copy()
        if len(g) < 4:
            kept_groups.append(g)
            continue

        q1 = g[y_col].quantile(0.25)
        q3 = g[y_col].quantile(0.75)
        iqr = q3 - q1

        # iqr=0 说明该组几乎全一样；此时也没必要剔除
        if iqr == 0 or not np.isfinite(iqr):
            kept_groups.append(g)
            continue

        low = q1 - k * iqr
        high = q3 + k * iqr

        g2 = g[(g[y_col] >= low) & (g[y_col] <= high)]
        kept_groups.append(g2)

    out = pd.concat(kept_groups, ignore_index=True) if kept_groups else df.iloc[0:0].copy()
    return out

# ======================
# 新增：读取多个CSV并合并
# ======================
def _expand_csv_files(patterns, latest_only_per_pattern=False):
    files = []
    for pat in patterns:
        lst = sorted(glob.glob(pat))
        if not lst:
            continue
        if latest_only_per_pattern:
            files.append(lst[-1])
        else:
            files.extend(lst)
    # 去重保持顺序
    seen = set()
    out = []
    for f in files:
        if f not in seen:
            out.append(f)
            seen.add(f)
    return out

def load_and_merge_csvs(csv_files):
    if not csv_files:
        raise FileNotFoundError("未找到任何匹配的结果 CSV（请检查CSV_PATTERNS）")

    frames = []
    for f in csv_files:
        d = pd.read_csv(f, encoding="utf-8-sig")
        d["source_file"] = os.path.basename(f)  # （来源文件名）
        frames.append(d)

    merged = pd.concat(frames, ignore_index=True)
    return merged

# ======================
# 读取CSV（多表合并）
# ======================
csv_files = _expand_csv_files(CSV_PATTERNS, latest_only_per_pattern=LATEST_ONLY_PER_PATTERN)
print("📄 将合并的CSV文件列表：")
for f in csv_files:
    print(" -", f)

df_all = load_and_merge_csvs(csv_files)

# 只取所需列（保留source_file便于追溯）
need_cols = [X_COL, Y_COL, "source_file"]
missing = [c for c in [X_COL, Y_COL] if c not in df_all.columns]
if missing:
    raise KeyError(f"合并后的表缺少列：{missing}（请确认每个CSV都有这些列）")

df = df_all[need_cols].copy()

# 基本清洗
df[X_COL] = pd.to_numeric(df[X_COL], errors="coerce")
df[Y_COL] = pd.to_numeric(df[Y_COL], errors="coerce")
df = df.dropna(subset=[X_COL, Y_COL])

# 可选：去重
if DEDUP:
    before_d = len(df)
    df = df.drop_duplicates(subset=DEDUP_SUBSET).copy()
    after_d = len(df)
    print(f"✅ 去重完成：{before_d} → {after_d}")

# 可选：保存合并大表
if SAVE_MERGED_CSV:
    merged_path = os.path.join(RESULT_DIR, MERGED_CSV_NAME)
    df.to_csv(merged_path, index=False, encoding="utf-8-sig")
    print(f"✅ 已输出合并CSV（用于检查）: {merged_path}")

# ======================
# 核心 1：删除负数
# ======================
before = len(df)
df = df[df[Y_COL] >= 0].copy()
after = len(df)
print(f"✅ 负数已删除：{before} → {after}")

if df.empty:
    raise ValueError("删除负数后无有效数据")

df[X_COL] = df[X_COL].astype(int)
# # 只保留 bad_count = 1 或 2-------如果以后想探究3个小包机坏了的情况，注释掉
# df = df[df[X_COL].isin([1, 2,3])].copy()


# ======================
# 新增规则：仅针对 bad_count == 3 的条件删除
# 规则：如果该组均值 < 7，则删除“低于该组均值”的点
# ======================
TARGET_BAD = 3
MEAN_THRESHOLD = 7.0

mask_3 = df[X_COL] == TARGET_BAD
df_3 = df[mask_3]

if not df_3.empty:
    mean_3 = df_3[Y_COL].mean()
    print(f"📌 bad_count=3 的均值为：{mean_3:.3f}")

    if mean_3 < MEAN_THRESHOLD:
        before_3 = len(df_3)

        df = df[~((df[X_COL] == TARGET_BAD) & (df[Y_COL] < mean_3))].copy()

        after_3 = len(df[df[X_COL] == TARGET_BAD])
        print(
            f"⚠️ bad_count=3 均值<{MEAN_THRESHOLD}，"
            f"已删除低于均值的数据：{before_3} → {after_3}"
        )
    else:
        print(f"✅ bad_count=3 均值≥{MEAN_THRESHOLD}，不做额外删除")
else:
    print("ℹ️ 数据中不存在 bad_count=3，跳过该规则")



# ======================
# 核心 2：IQR 分组异常值剔除（每个 bad_count 单独做）
# ======================
before_iqr = len(df)
df = remove_outliers_iqr_by_group(df, X_COL, Y_COL, k=IQR_K)
after_iqr = len(df)
print(f"✅ IQR 异常值已剔除（k={IQR_K}）：{before_iqr} → {after_iqr}")

if df.empty:
    raise ValueError("IQR 剔除异常值后无有效数据（可能 k 太小或数据量太少）")

# ======================
# 作图
# ======================
x = df[X_COL].to_numpy()
y = df[Y_COL].to_numpy()

rng = np.random.default_rng(20260209)
x_j = x + rng.uniform(-JITTER, JITTER, size=len(x))

plt.figure(figsize=(10, 6))
plt.scatter(x_j, y)

# 画均值线（剔除异常值后）
means = df.groupby(X_COL)[Y_COL].mean().sort_index()
for k_bad, mean_v in means.items():
    k_bad = int(k_bad)
    plt.plot([k_bad - MEAN_LINE_HALF_WIDTH, k_bad + MEAN_LINE_HALF_WIDTH],
             [mean_v, mean_v], linewidth=3)
    plt.text(k_bad + 0.22, mean_v, f"{mean_v:.3f}", va="center")

plt.xlabel("小包机坏的个数 bad_count")
plt.ylabel("存纸率斜率 slope (%/min)")
plt.title(f"小包机坏机数 vs 存纸率斜率（多表合并 + 负数删除 + IQR剔除 k={IQR_K}）")

plt.xticks(sorted(df[X_COL].unique()))
plt.grid(True, alpha=0.3)

out_png = os.path.join(RESULT_DIR, "scatter_badcount_vs_slope_positive_only_iqr_filtered.png")
plt.tight_layout()
plt.savefig(out_png, dpi=200)
plt.show()

print(f"✅ 输出图片: {out_png}")
print("✅ 各组均值（IQR剔除后）：")
print(means)
print("\n✅ 合并后样本量统计（按来源文件）：")
print(df["source_file"].value_counts())

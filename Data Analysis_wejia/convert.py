import os
from pathlib import Path
import pandas as pd
import numpy as np

# =========================
# 0) 配置区（你只需要改这里）
# =========================
base_dir = Path(__file__).resolve().parent
ROOT_DIR = base_dir / "iot_data"                # （输入目录）
OUT_DIR  = ROOT_DIR                              # （输出目录：同目录输出）
RECURSIVE = True                                 # （是否递归扫描子目录 True/False）
OVERWRITE = True                                 # （是否覆盖已有 CSV True/False）
KEEP_TEMP_CSV = False                            # （是否保留临时 CSV True/False）

# 点位 -> 中文名称（文件名 & 第二列列名都用这个）
POINT_TO_CN = {
    "root.L22.XBJ1.196_D0050": "1#小包机实际速度",
    "root.L22.XBJ2.199_D0050": "2#小包机实际速度",
    "root.L22.XBJ3.202_D0050": "3#小包机实际速度",
    "root.L22.XBJ4.205_D0050": "4#小包机实际速度",
    "root.L22.CQJ.192_D3100": "裁切机实际速度",
    "root.L22.ZDJ.186_D2001": "折叠机实际速度",
    "root.L22.186.186_D0962": "存纸率",
}

# =========================
# 1) 时间戳判定 + 转换（北京时间，自动判定 s/ms/us/ns）
# =========================
def parse_beijing_unix_timestamp(ts: pd.Series) -> pd.Series:
    """
    自动判断 Unix 时间戳单位（s/ms/us/ns）
    前提：时间戳本身就是【北京时间】，因此不做任何 tz_localize/tz_convert。
    """
    x = pd.to_numeric(ts, errors="coerce")

    if x.notna().sum() == 0:
        raise ValueError("时间戳列无法转换为数值（可能不是时间戳）")

    m = float(np.nanmedian(np.abs(x.to_numpy(dtype=float))))

    if 1e9 <= m < 1e11:
        unit = "s"
    elif 1e12 <= m < 1e14:
        unit = "ms"
    elif 1e15 <= m < 1e17:
        unit = "us"
    elif 1e18 <= m < 1e20:
        unit = "ns"
    else:
        raise ValueError(f"无法判定时间戳单位（数值量级异常）：{m:e}")

    print(f"🕒 判定时间戳单位为：{unit}")

    dt = pd.to_datetime(x, unit=unit, origin="unix", errors="coerce")
    return dt


# =========================
# 2) CSV 第一列时间戳 -> 正常日期，并输出最终两列 CSV
# =========================
def fix_csv_time_first_col(csv_in: Path, csv_out: Path, value_col_name: str) -> None:
    df = pd.read_csv(csv_in)

    if df.shape[1] < 2:
        raise ValueError(f"CSV 列数不足 2 列：{df.shape[1]}")

    ts = df.iloc[:, 0]
    val = df.iloc[:, 1]

    dt = parse_beijing_unix_timestamp(ts)

    if dt.notna().mean() < 0.9:
        raise ValueError("时间戳解析成功率过低（请确认第一列是 Unix 时间戳）")

    out_df = pd.DataFrame({
        "时间": dt.dt.strftime("%Y/%m/%d %H:%M:%S"),
        value_col_name: val
    }).dropna(subset=["时间"])

    # ✅ 常见需求：按时间排序（避免原数据乱序）
    out_df = out_df.sort_values("时间")

    out_df.to_csv(csv_out, index=False, encoding="utf-8-sig")


# =========================
# 3) 单文件：parquet -> 临时csv -> 修正时间 -> 中文csv
# =========================
def process_one(parquet_path: Path) -> bool:
    stem = parquet_path.stem

    if stem not in POINT_TO_CN:
        print(f"跳过（未在映射表中）: {parquet_path.name}")
        return False

    cn_name = POINT_TO_CN[stem]
    temp_csv = OUT_DIR / f"__temp__{stem}.csv"
    final_csv = OUT_DIR / f"{cn_name}.csv"

    if final_csv.exists() and not OVERWRITE:
        print(f"跳过（已存在且不覆盖）: {final_csv.name}")
        return False

    try:
        df = pd.read_parquet(parquet_path)

        # ✅ 防呆：如果 parquet 不是“前两列=时间+值”，这里会更早暴露问题
        if df.shape[1] < 2:
            raise ValueError(f"Parquet 列数不足 2 列：{df.shape[1]}")

        df.to_csv(temp_csv, index=False, encoding="utf-8-sig")
        print(f"① 原样导出: {parquet_path.name} -> {temp_csv.name}")

        fix_csv_time_first_col(temp_csv, final_csv, cn_name)
        print(f"② 完成输出: {final_csv.name}")

        if not KEEP_TEMP_CSV:
            try:
                temp_csv.unlink()
            except Exception:
                pass

        return True

    except Exception as e:
        print(f"❌ 处理失败: {parquet_path}")
        print(f"原因: {e}")
        return False


# =========================
# 4) 批量扫描
# =========================
def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    files = list(ROOT_DIR.rglob("*.parquet") if RECURSIVE else ROOT_DIR.glob("*.parquet"))
    if not files:
        print(f"未找到 parquet 文件: {ROOT_DIR}")
        return

    ok = 0
    for p in files:
        if process_one(p):
            ok += 1

    print(f"\n✅ 全部完成：成功 {ok} 个 / 扫描到 {len(files)} 个 parquet")


if __name__ == "__main__":
    main()

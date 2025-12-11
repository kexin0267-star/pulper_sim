import os
import pandas as pd
from datetime import datetime

class FlowrateProcessor:
    def __init__(self, input_dir, output_dir):
        """
        初始化
        :param input_dir: 原始CSV文件夹路径
        :param output_dir: 转换后文件夹路径
        """
        self.input_dir = input_dir
        self.output_dir = output_dir
        os.makedirs(self.output_dir, exist_ok=True)

    # ================================================================
    # ① 方法一：转换timestamp列
    # ================================================================
    def convert_timestamp(self):
        """
        遍历文件夹，转换符合要求文件的 timestamp 列为可读时间格式
        """
        for filename in os.listdir(self.input_dir):
            if not filename.lower().endswith(".csv"):
                continue

            file_path = os.path.join(self.input_dir, filename)
            try:
                df = pd.read_csv(file_path)
            except Exception as e:
                print(f"❌ 无法读取 {filename}：{e}")
                continue

            # 检查是否只有 timestamp 和 value 两列
            if len(df.columns) == 2 and list(df.columns) == ["timestamp", "value"]:
                print(f"✅ 正在处理：{filename}")

                # 尝试将 timestamp 转换为标准时间
                try:
                    df["timestamp"] = pd.to_datetime(df["timestamp"], unit='s', errors='coerce')
                except Exception:
                    df["timestamp"] = pd.to_datetime(df["timestamp"], errors='coerce')

                df = df.dropna(subset=["timestamp"])
                output_path = os.path.join(self.output_dir, filename)
                df.to_csv(output_path, index=False, encoding="utf-8-sig")

                print(f"💾 已保存至：{output_path}")
            else:
                print(f"⚠️ 跳过：{filename}（列名或列数不匹配）")

        print("✅ 时间戳转换完成。")

    # ================================================================
    # ② 方法二：计算平均流量
    # ================================================================
    def calculate_average_flowrate(self, start_time, end_time, debug=True):
        start_time = pd.to_datetime(start_time)
        end_time = pd.to_datetime(end_time)

        results = {}
        for filename in os.listdir(self.output_dir):
            # 仅处理文件名包含 flowrate 的 CSV 文件
            if "flowrate" not in filename.lower() or not filename.lower().endswith(".csv"):
                continue

            file_path = os.path.join(self.output_dir, filename)
            try:
                df = pd.read_csv(file_path)
            except Exception as e:
                if debug:
                    print(f"❌ 无法读取 {filename}：{e}")
                continue

            # 自动识别并重命名 value → flowrate
            if "value" in df.columns and "flowrate" not in df.columns:
                df.rename(columns={"value": "flowrate"}, inplace=True)

            # 确认是否含 flowrate 列
            has_flowrate_column = any("flowrate" in col.lower() for col in df.columns)
            if not has_flowrate_column:
                if debug:
                    print(f"⚠️ {filename} 无 flowrate 列，跳过")
                continue

            # 找到正确的 flowrate 列
            flow_col = [c for c in df.columns if "flowrate" in c.lower()][0]
            # 转换时间戳和流量值为正确类型，并删除无效值
            df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
            df[flow_col] = pd.to_numeric(df[flow_col], errors="coerce")
            df = df.dropna(subset=["timestamp", flow_col])

            # 时间过滤（筛选指定时间段内的数据）
            mask_time = (df["timestamp"] >= start_time) & (df["timestamp"] <= end_time)
            df_time_filtered = df.loc[mask_time]

            # 过滤掉流量值为0的数据（核心修改点）
            mask_non_zero = df_time_filtered[flow_col] != 0
            df_filtered = df_time_filtered.loc[mask_non_zero]

            # 检查过滤后是否还有有效数据
            if df_filtered.empty:
                if debug:
                    print(f"⚠️ {filename} 时间段内无有效数据（可能全为0或无数据）")
                continue

            # 计算非0数据的平均流量
            avg_flow = df_filtered[flow_col].mean()
            device_id = os.path.splitext(filename)[0]
            # 保留原转换公式（如果需要调整可在此修改）
            results[device_id] = (avg_flow / 3600) * 10

        print("\n=== 平均流速结果 ===")
        if results:
            for dev, flow in results.items():
                print(f"{dev}, flowrate={flow:.6f}")
        else:
            print("⚠️ 没有找到包含 flowrate 的文件或有效数据。")

        return results

if __name__ == "__main__":
    input_dir = r"C:\Users\msr\Desktop\IndusSim\data"            # 原始数据
    output_dir = r"C:\Users\msr\Desktop\IndusSim\processed_data"      # 转换后文件夹
    start = "2024-11-10 00:00:00"
    end = "2024-11-11 00:00:00"

    processor = FlowrateProcessor(input_dir, output_dir)
    # processor.convert_timestamp()                       # Step 1: 时间戳转换
    processor.calculate_average_flowrate(start, end)    # Step 2: 平均流速计算

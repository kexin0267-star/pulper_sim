import os
import glob
import pandas as pd
import pytest

from sim_manager import SimManager
from sim_settings import SimSetting
from data_loader import time_loader

REGRESSION_DIR = "regression_file"
OUTPUT_DIR = "output"


def get_latest_output_file(prefix: str):
    pattern = os.path.join(OUTPUT_DIR, f"tank_recorder_{prefix}_*.csv")
    output_dir = os.path.join(os.path.dirname(__file__), pattern)
    matched = glob.glob(output_dir)
    if not matched:
        raise FileNotFoundError(f"[ERROR] No output file found for: {pattern}")

    latest = max(matched, key=os.path.getctime)
    print(f"[INFO] Latest output: {latest}")
    return latest


def run_scenario(scenario_config: str):
    """
    这是你想要的普通函数：
    - 内部创建 SimSetting
    - 内部创建 SimManager
    - 内部跑仿真
    - 内部做 assert
    """

    print(f"\n========== RUNNING SCENARIO: {scenario_config} ==========")

    # 提取 prefix
    prefix = scenario_config.replace("scenario_config_", "").replace(".json", "")

    # 1. 构造 SimSetting
    sim_start, sim_end = time_loader()
    setting = SimSetting(sim_start, sim_end, scenario_config)

    # 2. 构造 SimManager
    manager = SimManager(setting)
    manager.run()

    # 可选
    if hasattr(manager, "show_info"):
        manager.show_info()

    # 3. 找最新输出
    output_file = get_latest_output_file(prefix)

    # 4. baseline
    baseline_file = os.path.join(os.path.dirname(__file__), REGRESSION_DIR,  f"tank_recorder_{prefix}.csv")

    assert os.path.exists(baseline_file), f"Missing baseline: {baseline_file}"

    # 5. load csv
    df_out = pd.read_csv(output_file)
    df_base = pd.read_csv(baseline_file)

    # 6. assert
    pd.testing.assert_frame_equal(
        df_out.reset_index(drop=True),
        df_base.reset_index(drop=True),
        check_dtype=False
    )

    print(f"[PASSED] Scenario OK: {prefix}")


# -----------------------------------------------------
# 这里是 pytest 测试函数（无 fixture）
# -----------------------------------------------------

@pytest.mark.parametrize("scenario_config", [
    "scenario_config_OnePulperTwoTanks.json",
    "scenario_config_TwoPulperTwoTanks.json",
])
def test_scenario(scenario_config):
    """
    pytest 的测试入口，只调用普通函数
    """
    run_scenario(scenario_config)

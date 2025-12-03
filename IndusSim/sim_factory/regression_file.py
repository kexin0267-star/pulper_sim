import os
import glob
import pandas as pd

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
        raise FileNotFoundError(f"[ERROR] No output file found: {output_dir}")

    latest = max(matched, key=os.path.getctime)
    print(f"[INFO] Latest output: {latest}")
    return latest


def run_single_test(prefix: str):
    print(f"\n========== RUNNING REGRESSION FOR: {prefix} ==========")

    # 1. Build SimSetting
    sim_start, sim_end = time_loader()
    scenario_config = f"scenario_config_{prefix}.json"
    setting = SimSetting(sim_start, sim_end, scenario_config)

    # 2. Run simulation
    manager = SimManager(setting)
    manager.run()
    manager.show_info()

    # 3. Locate latest simulation output
    output_file = get_latest_output_file(prefix)

    # 4. Baseline file path
    baseline_file = os.path.join(REGRESSION_DIR, f"tank_recorder_{prefix}.csv")
    if not os.path.exists(baseline_file):
        raise FileNotFoundError(f"[ERROR] Missing baseline file: {baseline_file}")

    # 5. Load data
    df_out = pd.read_csv(output_file)
    df_base = pd.read_csv(baseline_file)

    # 6. Compare
    try:
        pd.testing.assert_frame_equal(
            df_out.reset_index(drop=True),
            df_base.reset_index(drop=True),
            check_dtype=False
        )
    except AssertionError as e:
        print(f"[FAILED] Regression test failed for prefix={prefix}")
        raise e

    print(f"[PASSED] Regression test passed for prefix={prefix}")


def main():
    prefixes = [
        "OnePulperTwoTanks",
        "TwoPulperTwoTanks",
        # 如果你未来有更多场景，直接加
    ]

    for prefix in prefixes:
        run_single_test(prefix)

    print("\n🎉 ALL REGRESSION TESTS PASSED 🎉")


if __name__ == "__main__":
    main()

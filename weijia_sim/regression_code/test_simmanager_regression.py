import shutil
import os
import pytest

from weijia_sim.common.paths import WEIJIA_BASE_DIR
from weijia_sim.common.config_loader import load_scenario
from weijia_sim.sim_factory.sim_manager import SimManager
from weijia_sim.common.data_config import SimMonitorConfig, SimManagerConfig


@pytest.fixture(scope="module")
def prepare_regression_input():
    """
    把 regression_input/scenario_regression.json
    复制到 WEIJIA_BASE_DIR/input/
    """
    src = os.path.join(
        WEIJIA_BASE_DIR,
        "regression_input",
        "scenario_regression.json",
    )
    dst_dir = os.path.join(WEIJIA_BASE_DIR, "input")
    dst = os.path.join(dst_dir, "scenario_regression.json")

    assert os.path.exists(src), f"Missing regression input: {src}"

    os.makedirs(dst_dir, exist_ok=True)
    shutil.copyfile(src, dst)

    yield dst  # 给测试用

    # 可选：是否清理（一般回归测试不删，方便 debug）
    # os.remove(dst)


def test_simmanager_regression_smoke(prepare_regression_input):
    """
    Regression smoke test:
    - scenario 能 load
    - SimManager 能 init
    - env 能 run 到结束
    """
    # 1) load scenario（注意这里用文件名，不带 .json 也行）
    scenario = load_scenario("scenario_regression")

    # 2) init manager
    manager = SimManager(
        scenario_cfg=scenario,
    )

    # 3) run
    manager.run()

    # 4) basic assertion
    assert manager.env.now >= 30.0

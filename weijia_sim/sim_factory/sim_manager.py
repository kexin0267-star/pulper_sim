from __future__ import annotations

import simpy
from typing import Optional


from weijia_sim.common.config_loader import load_scenario
from weijia_sim.sim_factory.inner_rack import RotatingRack
from weijia_sim.sim_factory.outer_rack import OuterRack
from weijia_sim.sim_factory.folder_machine import FolderMachine
from weijia_sim.sim_factory.sim_monitor import SimMonitor
from weijia_sim.sim_factory.logger import get_logger, log
from weijia_sim.common.data_config import (
    OuterRackConfig,
    InnerRackConfig,
    FolderMachineConfig,
    SimMonitorConfig,
    SimManagerConfig,
)


class SimManager:
    """
    统一管理仿真生命周期：
    env -> rack -> machines -> monitor -> run
    """

    def __init__(
        self,
        outer_rack_cfg: OuterRackConfig,
        inner_rack_cfg: InnerRackConfig,
        folder_cfg: FolderMachineConfig,
        monitor_cfg: SimMonitorConfig,
        manager_cfg: Optional[SimManagerConfig] = None,
        log_fn=print,
    ):
        self.env = simpy.Environment()
        self.log = log_fn

        self.manager_cfg = manager_cfg or SimManagerConfig()

        # 1️⃣ OuterRack
        self.outer_rack = OuterRack(self.env, outer_rack_cfg)

        self.inner_rack = RotatingRack(self.env, inner_rack_cfg, outer_rack=self.outer_rack)


        # 2️⃣ FolderMachine（init 即启动）
        self.folder = FolderMachine(
            env=self.env,
            rack=self.outer_rack,
            cfg=folder_cfg,
        )

        # 3️⃣ Monitor
        self.monitor = SimMonitor(
            env=self.env,
            cfg=monitor_cfg,
            log_fn=self.log,
        )
        self.monitor.add_target("outer_rack", self.outer_rack)
        self.monitor.add_target("inner_rack", self.inner_rack)

        self.setup_process()


    def run(self, until: Optional[float] = None):
        t = until if until is not None else self.manager_cfg.until
        self.env.run(until=t)

    def results(self):
        """返回监控数据，后面直接 DataFrame"""
        return self.monitor.records

    def setup_process(self):
        """设置仿真过程（可选）"""
        self.folder.start_making()
        self.inner_rack.setup()
        self.monitor.start()

    def save_info(self):
        self.monitor.save_csv_per_target()
        log(self.folder.made_history)

if __name__ == "__main__":
    # 1️⃣ load from input/
    scenario = load_scenario("scenario_001")
    get_logger(filename='scenario_001')
    # 2️⃣ pass dataclass into manager
    manager = SimManager(
        outer_rack_cfg=scenario.outer_rack_cfg,
        inner_rack_cfg=scenario.inner_rack_cfg,
        folder_cfg=scenario.folder_cfg,
        monitor_cfg=SimMonitorConfig(
            interval=1.0,
            enable_log=True,
        ),
        manager_cfg=SimManagerConfig(
            until=10,
        ),
    )

    manager.run()

    # 直接看监控数据（后面你就 pd.DataFrame(manager.results())）
    print("records head:", manager.save_info())

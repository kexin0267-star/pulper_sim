from __future__ import annotations

import simpy
from typing import Optional, Dict
from weijia_sim.common.config_loader import load_scenario, ScenarioConfig
from weijia_sim.common.break_utils import merge_break_windows
from weijia_sim.common.data_config import BreakWindow
from weijia_sim.sim_factory.end_device import KnifeEnd
from weijia_sim.sim_factory.rotating_rack import RotatingRack
from weijia_sim.sim_factory.conveyor import Conveyor
from weijia_sim.sim_factory.outer_rack import OuterRack
from weijia_sim.sim_factory.folder_machine import FolderMachine
from weijia_sim.sim_factory.sim_monitor import SimMonitor
from weijia_sim.sim_factory.logger import get_logger
from weijia_sim.common.data_config import (
    RackToConveyorDropConfig,
    SimMonitorConfig,
    SimManagerConfig,
    DeviceRegistry
)


class SimManager:
    """
    统一管理仿真生命周期
    支持多个 outer / inner / folder / conveyors / end_devices
    """

    def __init__(
        self,
        scenario_cfg: ScenarioConfig,
        monitor_cfg: SimMonitorConfig,
        manager_cfg: Optional[SimManagerConfig] = None,
        log_fn=print,
    ):
        self.env = simpy.Environment()
        self.log = log_fn
        self.scenario_cfg = scenario_cfg
        self.manager_cfg = manager_cfg or SimManagerConfig()
        self.device_registry = DeviceRegistry()

        # -------- Monitor --------
        self.monitor = SimMonitor(
            env=self.env,
            cfg=monitor_cfg,
            log_fn=self.log,
        )

        self.run_id = manager_cfg.run_id
        if self.run_id and scenario_cfg.break_events is not None:
            if self.run_id not in scenario_cfg.break_events:
                raise KeyError(f"run_id not found in break_events: {self.run_id}")

        # ============================================================
        # 1) 初始化多个 OuterRack
        # ============================================================
        self.outer_racks: Dict[str, OuterRack] = {}
        for cfg in scenario_cfg.outer_rack_cfgs:
            rack = OuterRack(self.env, cfg)
            self.outer_racks[rack.id] = rack
            self.device_registry.set(rack.id, rack)
            self.monitor.add_target(rack.id, rack)

        # ============================================================
        # 2) 初始化多个 FolderMachine
        # ============================================================
        self.folders: Dict[str, FolderMachine] = {}
        for cfg in scenario_cfg.folder_cfgs:
            fm = FolderMachine(env=self.env, cfg=cfg)
            self.folders[fm.id] = fm
            self.device_registry.set(fm.id, fm)
            self.monitor.add_target(fm.id, fm)

        # ============================================================
        # 3) 初始化多个 InnerRack
        # ============================================================
        self.inner_racks: Dict[str, RotatingRack] = {}
        for cfg in scenario_cfg.inner_rack_cfgs:
            params = cfg.params or {}
            self.roll_length_slots = int(params.get("roll_length_slots"))
            ir = RotatingRack(self.env, cfg)
            self.inner_racks[ir.id] = ir
            self.device_registry.set(ir.id, ir)
            self.monitor.add_target(ir.id, ir)

        # ============================================================
        # 4) 初始化多个 Conveyor
        # ============================================================
        self.conveyors: Dict[str, Conveyor] = {}
        for c_cfg in scenario_cfg.conveyors:
            conv = Conveyor(
                env=self.env,
                cfg=c_cfg,
            )
            self.conveyors[conv.id] = conv
            self.device_registry.set(conv.id, conv)
            self.monitor.add_target(conv.id, conv)


        # ============================================================
        # 6) 多 EndDevices（Knife 或未来其它设备）
        # ============================================================
        self.end_devices: Dict[str, object] = {}

        for ed_cfg in scenario_cfg.end_devices:
            hook_ids = getattr(ed_cfg, "hook_device_ids", None)
            if not hook_ids:
                continue


            if ed_cfg.type == "KnifeEnd":
                # 如果 KnifeEnd 还有其他参数，可通过 params 扩展（这里先不强行注入）
                ed = KnifeEnd(cfg=ed_cfg)
            else:
                raise ValueError(f"Unknown end_device type: {ed_cfg.type}")
            for hook_id in hook_ids:

                target = self.device_registry.get(hook_id)
                if target is None:
                    raise ValueError(
                        f"EndDevice '{ed_cfg.id}' references unknown device '{hook_id}'"
                    )

                params = ed_cfg.params or {}
                hook_port = params.get("hook_port", "drop")
                if not hasattr(target, "set_end_device"):
                    raise ValueError(
                        f"Device '{hook_id}' does not support end devices (missing set_end_device)"
                    )

                target.set_end_device(ed, port=hook_port)
                ed.add_instance(target.id, target)


                # ---- ASSERT: cutter conveyor slots == roll_length_slots ----
                if isinstance(target, Conveyor):
                    if self.roll_length_slots is None:
                        raise ValueError(
                            "roll_length_slots must be defined in inner_rack params "
                            "when using KnifeEnd as cutter"
                        )

                    assert target.n == self.roll_length_slots, (
                        f"Cutter conveyor '{target.id}' n_slots={target.n} "
                        f"!= roll_length_slots={self.roll_length_slots}"
                    )
            self.end_devices[ed_cfg.id] = ed
            self.device_registry.set(ed_cfg.id, ed)
            self.monitor.add_target(ed_cfg.id, ed)

        for link in scenario_cfg.links:
            self._bind_link(link)

        self._apply_effective_breaks()


        # ============================================================
        # 启动所有设备
        # ============================================================
        for fm in self.folders.values():
            fm.start_making()
        for ir in self.inner_racks.values():
            ir.setup()
        for conv in self.conveyors.values():
            conv.setup()

        self.monitor.start()

    def _bind_link(self, link):
        """
        根据 LinkConfig 把 from_id/from_port → to_id/to_port 连起来。

        当前支持两种：
        1) InnerRack.drop -> Conveyor.upstream  （使用 RackToConveyorDropConfig）
        2) Conveyor.discharge -> 任意 target_device （设置 Conveyor.set_target_device）
        """
        from_dev = self.device_registry.get(link.from_id)
        to_dev = self.device_registry.get(link.to_id)

        # 1) RotatingRack(Inner) -> Conveyor
        if isinstance(from_dev, RotatingRack) \
           and link.from_port == "drop" \
           and isinstance(to_dev, Conveyor) \
           and link.to_port == 'upstream':

            params = link.params or {}
            # 若 params 里没给 rack_drop_pos，就用 inner_rack 的第一个 drop_positions
            rack_drop_pos = params.get(
                "rack_drop_pos",
            )

            drop_cfg = RackToConveyorDropConfig(
                inner_rack_id=from_dev.id,
                rack_drop_pos=int(rack_drop_pos),
                conveyor_name=to_dev.id,
                conv_start_slot=int(params.get("conv_start_slot", 0)),
                conveyor_instance=to_dev,
            )
            from_dev.add_rack_to_conveyor_drop(drop_cfg)
            to_dev.set_upstream(from_dev)

        # 2) Conveyor -> Conveyor
        elif isinstance(from_dev, Conveyor) and link.from_port == "drop" \
            and isinstance(to_dev, Conveyor) and link.to_port == 'upstream':
            from_dev.set_downstream(to_dev)
            to_dev.set_upstream(from_dev)

        # 3) OuterRack -> RotatingRack(Inner)
        elif isinstance(from_dev, OuterRack) \
           and link.from_port == "drop" \
           and isinstance(to_dev, RotatingRack) \
           and link.to_port == 'upstream':

            pickup_position = link.params.get('pickup_position', None)
            to_dev.set_upper_stream(upper_stream=from_dev,pickup_position=pickup_position)

        #4 FolderMachine -> OuterRack
        elif isinstance(from_dev, FolderMachine) \
           and link.from_port == "drop" \
           and isinstance(to_dev, OuterRack) \
           and link.to_port == 'upstream':
            from_dev.set_downstream(to_dev)

        else:
            self.log(
            f"[SimManager] Unsupported link: "
            f"{link.from_id}.{link.from_port} -> {link.to_id}.{link.to_port}"
        )

    def _apply_effective_breaks(self) -> None:
        """
        Apply effective break windows to all devices for this run_id:
            effective = planned(cfg.break_windows) + run(scenario.break_events[run_id][device_id])

        Must be called BEFORE starting any device processes (start_making/setup).
        """
        if self.run_id is None:
            return
        if self.scenario_cfg.break_events is None:
            return

        run_map = self.scenario_cfg.break_events.get(self.run_id, {}) or {}

        for dev_id, dev in self.device_registry.all().items():
            # planned windows from cfg (most devices)
            planned = []
            cfg = getattr(dev, "cfg", None)
            if cfg is not None and hasattr(cfg, "break_windows"):
                planned = list(cfg.break_windows or [])

            # planned windows from end_device_cfg (KnifeEnd etc.)
            ed_cfg = getattr(dev, "end_device_cfg", None)
            if ed_cfg is not None and hasattr(ed_cfg, "break_windows"):
                planned = list(ed_cfg.break_windows or [])

            run_wins = list(run_map.get(dev_id, []) or [])

            if not planned and not run_wins:
                continue

            effective = merge_break_windows(planned, run_wins)

            # Preferred: a public setter on the device
            if hasattr(dev, "set_break_windows"):
                dev.set_break_windows(effective)
            else:
                raise ValueError('Device does not support setting break windows: {dev_id}')


    def run(self, until: Optional[float] = None):
        t = until if until is not None else self.manager_cfg.until
        self.env.run(until=t)

    def save_info(self):
        self.monitor.save_csv_per_target()

if __name__ == "__main__":
    # 1️⃣ load from input/
    scenario = load_scenario("scenario_002")
    get_logger(filename='scenario_002')
    # 2️⃣ pass dataclass into manager
    manager = SimManager(
        scenario_cfg=scenario,
        monitor_cfg=SimMonitorConfig(
            interval=1.0,
            enable_log=True,
        ),
        manager_cfg=SimManagerConfig(
            until=30,
            run_id='',
        ),
    )

    manager.run()

    # 直接看监控数据（后面你就 pd.DataFrame(manager.results())）
    print("records head:", manager.save_info())
